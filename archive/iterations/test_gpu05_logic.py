import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from gpu05_logic import (
    HOST_READY,
    LAMP,
    LAMP_TEST,
    MASTER_CUT,
    PRESENT,
    RAP_ON,
    demo_history,
    patch,
)
from test_gpu_v4_rpn import run_steps, tokenize_rpn

MODEL = Path(__file__).with_name("Wwise03-DOOR02") / "TU154M_2024_ext.xml"
GPU_UPDATE = ".//Component[@ID='D30KU_GPU_V4_LOGIC']/UseTemplate/UPDATE_CODE"
COUNT = "L:D30KU_GPU_START_COUNT"
AGE = "L:D30KU_GPU_AGE"
STATE = "L:D30KU_GPU_STATE"
RAMP = "L:D30KU_GPU_RAMP_UP_TRIG"


class GPU05LogicTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source = MODEL.read_bytes()
        if "L:D30KU_GPU_START_COUNT" in ET.fromstring(source).findtext(GPU_UPDATE):
            cls.model = source
        else:
            cls.model = patch(source)
        cls.tokens = tokenize_rpn(ET.fromstring(cls.model).findtext(GPU_UPDATE))

    def test_demo_matches_accepted_b_timeline(self):
        history = demo_history(self.model)
        self.assertEqual(len(history), 520)
        self.assertEqual(next(i for i, frame in enumerate(history) if frame.get(COUNT)), 6)
        self.assertEqual(next(i for i, frame in enumerate(history) if frame[RAMP]), 205)
        self.assertEqual(history[139][STATE], 1)
        self.assertEqual(history[-1][COUNT], 1)
        self.assertEqual(history[-1][STATE], 3)
        self.assertEqual(history[-1]["L:D30KU_GPU_RUN_GAIN"], 1)
        self.assertAlmostEqual(history[-1]["L:D30KU_GPU_LOAD"], 0.70, places=3)

    def test_master_cut_defers_only_the_initial_start(self):
        state = {PRESENT: 1, RAP_ON: 1, HOST_READY: 1, LAMP: 0.83, MASTER_CUT: 1}
        run_steps(self.tokens, state, 12)
        self.assertEqual(state.get(COUNT, 0), 0)
        self.assertEqual(state.get(AGE, 0), 0)
        self.assertEqual(state.get(STATE, 0), 0)

        state[MASTER_CUT] = 0
        run_steps(self.tokens, state, 0.4)
        self.assertEqual(state[COUNT], 1)
        self.assertEqual(state.get(STATE, 0), 0)
        state[MASTER_CUT] = 1
        run_steps(self.tokens, state, 12)
        self.assertEqual(state[STATE], 3)
        state[MASTER_CUT] = 0
        run_steps(self.tokens, state, 1)
        self.assertEqual(state[COUNT], 1)
        self.assertEqual(state[STATE], 3)

    def test_lamp_test_and_disconnect(self):
        state = {
            PRESENT: 1,
            RAP_ON: 1,
            HOST_READY: 1,
            "L:T154X_sim_custom_lights_small_apu_gen_on_new": 1,
        }
        run_steps(self.tokens, state, 8)
        self.assertEqual(state[STATE], 1)
        state[LAMP] = 0.83
        run_steps(self.tokens, state, 6)
        self.assertEqual(state[STATE], 3)

        state.update({LAMP_TEST: 1, LAMP: 0})
        run_steps(self.tokens, state, 1)
        self.assertEqual(state[STATE], 3)
        state[LAMP_TEST] = -77
        run_steps(self.tokens, state, 11)
        self.assertEqual(state[STATE], 1)

        state[PRESENT] = 0
        run_steps(self.tokens, state, 3)
        self.assertEqual(state["L:D30KU_GPU_ACTIVE"], 0)
        state.update({PRESENT: 1, LAMP: 0.83})
        run_steps(self.tokens, state, 12)
        self.assertEqual(state[COUNT], 2)
        self.assertEqual(state[STATE], 3)

    def test_rejects_repeated_patch(self):
        with self.assertRaisesRegex(ValueError, "already present"):
            patch(self.model)


if __name__ == "__main__":
    unittest.main()
