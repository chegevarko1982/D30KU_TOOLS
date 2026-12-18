"""Exercise the injected RPN against synthetic Tu-154M APU RPM traces."""

import unittest
import xml.etree.ElementTree as ET

from apu_cycle import (
    COMPONENT_ID,
    CYCLE_MIX,
    FREQUENCY,
    RPM,
    RUN_RPM,
    START_MIX,
    START_TRIG,
    STOP_MIX,
    STOP_TRIG,
    patch,
)
from test_gpu_v4_rpn import XML_PATH, exec_rpn, tokenize_rpn


def load_update_code(raw):
    root = ET.fromstring(raw)
    template = root.find(
        f"./Behaviors/Component[@ID='{COMPONENT_ID}']/UseTemplate[@Name='ASOBO_GT_Update']"
    )
    assert template.findtext("FREQUENCY") == str(FREQUENCY)
    return tokenize_rpn(template.findtext("UPDATE_CODE"))


class Trace:
    def __init__(self, tokens):
        self.tokens = tokens
        self.values = {"E:SIMULATION TIME": 0}
        self.edges = {START_TRIG: 0, STOP_TRIG: 0}

    def __getitem__(self, name):
        return self.values.get(f"L:{name}", 0)

    def step(self, rpm, count=1, ready=True, step_time=1 / FREQUENCY):
        for _ in range(count):
            previous = {name: self[name] for name in self.edges}
            self.values.update({f"L:{RPM}": rpm, "L:T154_HOST_READY": ready})
            self.values["E:SIMULATION TIME"] += step_time
            exec_rpn(self.tokens, self.values)
            for name in previous:
                self.edges[name] += self[name] > previous[name]


class ApuCycleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import re
        cls.original = re.sub(rb'(?ms)^\t\t<Component ID="D30KU_APU_CYCLE_LOGIC">.*?</Component>\r?\n',
                              b'', XML_PATH.read_bytes())
        cls.tokens = load_update_code(patch(cls.original))

    def setUp(self):
        self.trace = Trace(self.tokens)

    def test_patch_preserves_model_bytes_and_is_idempotent(self):
        for original in (self.original, self.original.replace(b"\r\n", b"\n")):
            patched = patch(original)
            self.assertEqual(patch(patched), patched)
            prefix, tail = patched.split(b'\t\t<Component ID="D30KU_APU_CYCLE_LOGIC">', 1)
            closing = b"\r\n" if b"\r\n" in original else b"\n"
            _, suffix = tail.split(closing + b"\t</Behaviors>", 1)
            self.assertEqual(prefix + b"\t</Behaviors>" + suffix, original)

        broken = patch(self.original).replace(b"27 sp6", b"28 sp6")
        with self.assertRaisesRegex(ValueError, "Conflicting component"):
            patch(broken)

    def test_cold_start_and_normal_shutdown(self):
        t = self.trace
        t.step(0, 10)
        t.step(1.9)
        self.assertEqual(t[START_TRIG], 0)
        t.step(2)
        self.assertEqual(t[START_TRIG], 1)
        self.assertEqual(t[START_MIX], 0)
        t.step(25, 12)
        self.assertAlmostEqual(t[START_MIX], 1)
        self.assertAlmostEqual(t[RUN_RPM], 1)
        t.step(95)
        self.assertEqual(t[START_TRIG], 0)
        t.step(98.8, 12)
        self.assertAlmostEqual(t[CYCLE_MIX], 0)
        self.assertAlmostEqual(t[RUN_RPM], 98.8)
        t.step(97)
        self.assertEqual(t[STOP_TRIG], 0)
        t.step(94.8)
        self.assertEqual(t[STOP_TRIG], 1)
        t.step(55, 12)
        self.assertAlmostEqual(t[STOP_MIX], 1)
        t.step(0, 16)
        self.assertEqual(t[STOP_TRIG], 1)
        t.step(0, 200)
        self.assertEqual(t[STOP_TRIG], 0)
        self.assertAlmostEqual(t[CYCLE_MIX], 0)
        self.assertEqual(t.edges, {START_TRIG: 1, STOP_TRIG: 1})

    def test_hot_load_never_starts_and_spurious_small_changes_do_not_stop(self):
        t = self.trace
        t.step(105, 20, ready=False)
        self.assertEqual(t[RUN_RPM], 100)
        t.step(0, 20)
        t.step(72)
        t.step(98.8)
        for rpm in (97.5, 98.9, 97.4, 97.7, 99.1):
            t.step(rpm)
        self.assertEqual(t.edges, {START_TRIG: 0, STOP_TRIG: 0})
        t.step(94.9)
        self.assertEqual(t.edges, {START_TRIG: 0, STOP_TRIG: 1})

    def test_abort_and_reverse_drop_gates_without_chatter(self):
        t = self.trace
        t.step(0, 10)
        t.step(2)
        t.step(25, 12)
        t.step(24.6)
        self.assertEqual(t[START_TRIG], 1)
        t.step(24)
        self.assertEqual((t[START_TRIG], t[STOP_TRIG]), (0, 1))
        t.step(23.3, 12)
        self.assertAlmostEqual(t[START_MIX], 0)
        self.assertAlmostEqual(t[STOP_MIX], 1)
        t.step(24.3)
        self.assertEqual(t[STOP_TRIG], 0)
        t.step(24.4)
        t.step(23)
        t.step(22)
        self.assertEqual(t.edges, {START_TRIG: 1, STOP_TRIG: 1})
        t.step(0, 10)
        t.step(3)
        self.assertEqual(t.edges, {START_TRIG: 2, STOP_TRIG: 1})

    def test_timers_fade_with_simulation_time(self):
        t = self.trace
        t.step(0, 10)
        t.step(3)
        t.step(25, step_time=26.5)
        self.assertEqual(t[START_TRIG], 1)
        self.assertAlmostEqual(t[START_MIX], 0.5)
        t.step(25, step_time=0)
        self.assertAlmostEqual(t[START_MIX], 0.5)
        t.step(25, step_time=0.51)
        self.assertEqual(t[START_TRIG], 0)
        self.assertAlmostEqual(t[START_MIX], 0)
        t.step(95)
        t.step(94)
        t.step(90)
        t.step(70, step_time=10.6)
        self.assertEqual(t[STOP_TRIG], 1)
        self.assertAlmostEqual(t[STOP_MIX], 0.4)
        t.step(25, step_time=0.41)
        self.assertEqual(t[STOP_TRIG], 0)
        self.assertAlmostEqual(t[STOP_MIX], 0)

    def test_restart_cancels_stop_playback_and_host_reset_clears_mix(self):
        t = self.trace
        t.step(98.8)
        t.step(94)
        t.step(0, 15)
        self.assertEqual(t[STOP_TRIG], 1)
        t.step(3)
        self.assertEqual((t[START_TRIG], t[STOP_TRIG]), (1, 0))
        t.step(10, 5)
        self.assertGreater(t[CYCLE_MIX], 0)
        t.step(50, ready=False)
        self.assertEqual((t[START_TRIG], t[STOP_TRIG], t[CYCLE_MIX]), (0, 0, 0))
        self.assertEqual(t[RUN_RPM], 50)


if __name__ == "__main__":
    unittest.main()
