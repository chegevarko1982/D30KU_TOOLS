import unittest
import xml.etree.ElementTree as ET

from gpu05_logic import (
    _UPDATE,
    HOST_READY,
    LAMP,
    MASTER_CUT,
    PRESENT,
    RAP_ON,
    demo_history,
)
from gpu05_logic import patch as patch_gpu05
from gpu06_logic import PRESENCE_SAMPLES, patch
from test_gpu05_logic import GPU_UPDATE, MODEL
from test_gpu_v4_rpn import run_steps, tokenize_rpn

ANIMATION = "L:T154_anim_gpu_present"
START = "L:D30KU_GPU_START_COUNT"
STOP = "L:D30KU_GPU_STOP_COUNT"
STATE = "L:D30KU_GPU_STATE"
STOP_GAIN = "L:D30KU_GPU_STOP_GAIN"
START_GAIN = "L:D30KU_GPU_START_GAIN"
UP_GAIN = "L:D30KU_GPU_RAMP_UP_GAIN"
DOWN_GAIN = "L:D30KU_GPU_RAMP_DN_GAIN"
IDLE_GAIN = "L:D30KU_GPU_IDLE_GAIN"
RUN_GAIN = "L:D30KU_GPU_RUN_GAIN"
DOWN_TRIGGER = "L:D30KU_GPU_RAMP_DN_TRIG"


class GPU06LogicTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source = MODEL.read_bytes()
        if START not in ET.fromstring(source).findtext(GPU_UPDATE):
            source = patch_gpu05(source)
        installed = STOP in ET.fromstring(source).findtext(GPU_UPDATE)
        if installed:
            source = (MODEL.parent.parent / ".astra/gpu06/before-B" / MODEL.name).read_bytes()
        cls.original = source
        cls.model = patch(source)
        if installed and b"D30KU_ELEC03_LOGIC" in MODEL.read_bytes():
            from elec03_author import patch_model
            cls.model = patch_model(cls.model)
        if installed and b"D30KU_PANEL04" in MODEL.read_bytes():
            from panel04_author import patch_model as sleeves
            cls.model = sleeves(cls.model)
        if installed and cls.model != MODEL.read_bytes():
            raise AssertionError("Installed GPU06 differs from the patch")
        cls.tokens = tokenize_rpn(ET.fromstring(cls.model).findtext(GPU_UPDATE))

    def advance(self, state, seconds):
        return run_steps(self.tokens, state, seconds)

    def ready(self, loaded=False):
        state = {PRESENT: 1, ANIMATION: 1, HOST_READY: 1}
        if loaded:
            state.update({RAP_ON: 1, LAMP: 0.83})
        self.advance(state, 11)
        self.assertEqual(state[START], 1)
        self.assertEqual(state[STATE], 3 if loaded else 1)
        return state

    def test_b_retains_every_original_output_at_every_tick(self):
        before = demo_history(self.original)
        after = demo_history(self.model)
        self.assertEqual(before, [{key: entry[key] for key in old}
                                  for old, entry in zip(before, after, strict=True)])
        self.assertFalse(any(frame.get(STOP) for frame in after))

    def test_patch_preserves_the_rest_of_the_xml_and_the_line_endings(self):
        lf_source = self.original.replace(b"\r\n", b"\n")
        for source in (lf_source, lf_source.replace(b"\n", b"\r\n")):
            with self.subTest(crlf=b"\r\n" in source):
                result = patch(source)
                old_match = _UPDATE.search(source)
                new_match = _UPDATE.search(result)
                self.assertEqual(source[:old_match.start(1)], result[:new_match.start(1)])
                self.assertEqual(source[old_match.end(1):], result[new_match.end(1):])
                if b"\r\n" in source:
                    self.assertNotIn(b"\n", result.replace(b"\r\n", b""))

    def test_removal_fades_active_loop_after_single_stop_edge(self):
        for loaded, gain in ((False, IDLE_GAIN), (True, RUN_GAIN)):
            with self.subTest(loaded=loaded):
                state = self.ready(loaded)
                state.update({PRESENT: 0, ANIMATION: 0, RAP_ON: 0, LAMP: 0})
                history = self.advance(state, 0.8)
                edge = PRESENCE_SAMPLES - 1
                self.assertEqual([frame.get(STOP, 0) for frame in history],
                                 [0] * edge + [1] * (len(history) - edge))
                self.assertTrue(all(frame[gain] == 1 for frame in history[:edge + 1]))
                self.assertEqual(history[edge][STOP_GAIN], 1)
                self.assertAlmostEqual(history[edge + 1][gain], 8 / 9)
                self.assertAlmostEqual(history[edge + 9][gain], 0)
                self.assertFalse(any(frame[DOWN_TRIGGER] for frame in history))
                self.advance(state, 12)
                self.assertEqual(state[STOP], 1)
                self.assertEqual(state[STOP_GAIN], 0)

    def test_both_presence_flags_must_drop_and_a_short_dropout_is_ignored(self):
        state = self.ready(True)
        state[PRESENT] = 0
        self.advance(state, 0.7)
        self.assertEqual(state[STATE], 3)
        self.assertEqual(state.get(STOP, 0), 0)
        for _ in range(3):
            state.update({ANIMATION: 0, RAP_ON: 0})
            self.advance(state, 0.25)
            self.assertEqual(state[STATE], 3)
            self.assertEqual(state[RUN_GAIN], 1)
            state.update({ANIMATION: 1, RAP_ON: 1})
            self.advance(state, 0.05)
            self.assertEqual(state[STATE], 3)
            self.assertEqual(state[START], 1)
            self.assertEqual(state.get(STOP, 0), 0)

    def test_unloading_ramps_down_without_stop_and_removal_silences_ramp(self):
        state = self.ready(True)
        state[RAP_ON] = 0
        self.advance(state, 1)
        self.assertEqual(state[STATE], 4)
        self.assertEqual(state.get(STOP, 0), 0)
        self.assertEqual(state[DOWN_GAIN], 1)
        state.update({PRESENT: 0, ANIMATION: 0})
        history = self.advance(state, 0.3)
        self.assertAlmostEqual(history[-2][DOWN_GAIN], 1 / 3)
        self.assertEqual(state[DOWN_GAIN], 0)
        self.assertEqual(state[UP_GAIN], 0)
        self.assertEqual(state[START_GAIN], 0)
        self.assertEqual(state[STOP], 1)

    def test_startup_removal_does_not_trigger_stop(self):
        state = {PRESENT: 1, HOST_READY: 1}
        self.advance(state, 1)
        self.assertEqual(state[START], 1)
        self.assertEqual(state[START_GAIN], 1)
        state[PRESENT] = 0
        self.advance(state, 1)
        self.assertEqual(state.get(STOP, 0), 0)
        self.assertEqual(state[START_GAIN], 0)

    def test_removal_silences_a_running_ramp_up_before_the_stop(self):
        state = {PRESENT: 1, HOST_READY: 1, RAP_ON: 1, LAMP: 0.83}
        self.advance(state, 6)
        self.assertEqual(state[STATE], 2)
        self.assertEqual(state[UP_GAIN], 1)
        state[PRESENT] = 0
        history = self.advance(state, 0.3)
        self.assertAlmostEqual(history[-2][UP_GAIN], 1 / 3)
        self.assertEqual(state[UP_GAIN], 0)
        self.assertEqual(state[STOP], 1)

    def test_loading_host_reset_and_master_cut_do_not_trigger_stop(self):
        empty = {HOST_READY: 1}
        self.advance(empty, 10)
        self.assertEqual(empty.get(START, 0), 0)
        self.assertEqual(empty.get(STOP, 0), 0)
        for flag, value in ((MASTER_CUT, 1), (HOST_READY, 0)):
            with self.subTest(flag=flag):
                state = self.ready()
                state.update({PRESENT: 0, ANIMATION: 0})
                self.advance(state, 0.1)
                state[flag] = value
                self.advance(state, 0.05)
                state[flag] = 1 - value
                self.advance(state, 2)
                self.assertEqual(state.get(STOP, 0), 0)
                self.assertEqual(state[START], 1)

    def test_quick_return_interrupts_stop_before_restarting_and_can_stop_again(self):
        state = self.ready(True)
        state[RAP_ON] = 0
        self.advance(state, 0.5)
        state.update({PRESENT: 0, ANIMATION: 0})
        self.advance(state, 0.3)
        self.assertEqual(state[STOP], 1)
        self.assertEqual(state[STOP_GAIN], 1)

        state[PRESENT] = 1
        self.advance(state, 0.25)
        state[PRESENT] = 0
        self.advance(state, 0.05)
        self.assertEqual(state[STOP_GAIN], 1)
        self.assertEqual(state[START], 1)

        state[PRESENT] = 1
        history = self.advance(state, 1)
        start = next(index for index, frame in enumerate(history) if frame[START] == 2)
        self.assertAlmostEqual(history[5][STOP_GAIN], 2 / 3)
        self.assertAlmostEqual(history[7][STOP_GAIN], 0)
        self.assertGreater(start, 7)
        self.assertEqual(history[start][START_GAIN], 1)
        self.assertTrue(all(frame[DOWN_GAIN] == 0 for frame in history))

        self.advance(state, 3.5)
        state[PRESENT] = 0
        self.advance(state, 0.3)
        self.assertEqual(state[STOP], 2)
        self.assertEqual(state[STOP_GAIN], 1)

    def test_muting_an_active_stop_does_not_restore_it_on_unmute(self):
        state = self.ready()
        state.update({PRESENT: 0, ANIMATION: 0})
        self.advance(state, 0.3)
        self.assertEqual(state[STOP_GAIN], 1)
        state[MASTER_CUT] = 1
        self.advance(state, 0.05)
        self.assertEqual(state[STOP_GAIN], 0)
        state[MASTER_CUT] = 0
        self.advance(state, 0.5)
        self.assertEqual(state[STOP_GAIN], 0)
        self.assertEqual(state[STOP], 1)

    def test_rejects_repeated_patch(self):
        with self.assertRaisesRegex(ValueError, "already present"):
            patch(self.model)


if __name__ == "__main__":
    unittest.main()
