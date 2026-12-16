"""Verify the generated ELEC-04 XML and its actual RPN at 30 Hz."""

import itertools
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from elec04_logic import patch
from test_gpu_v4_rpn import exec_rpn, tokenize_rpn

MODEL = (
    b'<ModelInfo><Behaviors>\r\n<Component ID="Unrelated"/>\r\n</Behaviors></ModelInfo>'
)
PROJECT_MODEL = Path(__file__).with_name("Wwise03-DOOR02") / "TU154M_2024_ext.xml"
INV = "T154SND_inverters_LP"
RES = "T154SND_inverters_res_LP"
FAN = "T154SND_cockpit_fan_LP"
VU1 = "T154_switchers_eng_bus27_vu1"
VU2 = "T154_switchers_eng_bus27_vu2"
VENTS = tuple(f"T154_switchers_ovhd_vent_{index}" for index in (1, 2, 3))
READY = "T154_HOST_READY"
CUT = "T154SND_master_cut"
LOOPS = ("V1", "V2", "LOW", "F1", "F2", "F3")
COUNTERS = ("R1_ON", "R1_OFF", "R2_ON", "R2_OFF", "RR_ON", "RR_OFF")


def _template(model):
    root = ET.fromstring(model)
    return root.find(
        "Behaviors/Component[@ID='D30KU_ELEC04']/UseTemplate[@Name='ASOBO_GT_Update']"
    )


class Trace:
    def __init__(self):
        self.tokens = tokenize_rpn(_template(patch(MODEL)).findtext("UPDATE_CODE"))
        self.env = {"L:T154_HOST_READY": 1}
        self.time = 12345.0

    def tick(self, inputs=None, dt=1 / 30):
        self.env.update({f"L:{name}": value for name, value in (inputs or {}).items()})
        self.time += dt
        self.env["E:SIMULATION TIME"] = self.time
        exec_rpn(self.tokens, self.env)

    def advance(self, ticks):
        for _ in range(ticks):
            self.tick()

    def outputs(self, names):
        return tuple(self.env.get(f"L:D30KU_E04_{name}", 0) for name in names)


class Elec04LogicTests(unittest.TestCase):
    def test_synchronous_transport(self):
        t = Trace()
        t.tick()
        t.tick({INV: 1, VU1: 1})
        t.advance(6)
        self.assertEqual(t.outputs(("LOW", "V1_GAIN", "V2_GAIN")), (1, 1, 0))
        t.tick({VU2: 1, VU1: 0})
        self.assertAlmostEqual(t.outputs(("V2_GAIN",))[0], 1 / 6)
        t.advance(6)
        self.assertEqual(t.outputs(("LOW", "V1_GAIN", "V2_GAIN")), (1, 0, 1))
        t.tick({CUT: 1})
        self.assertEqual(t.outputs(("LOW", "V1_GAIN", "V2_GAIN")), (0, 0, 0))

    def test_patch_preserves_model_bytes_and_requires_one_component(self):
        project_model = PROJECT_MODEL.read_bytes()
        models = [MODEL]
        # The authoring model can already contain the generated component.
        installed = _template(project_model)
        if installed is None:
            models.append(project_model)
        else:
            self.assertEqual(installed.findtext("FREQUENCY"), "30")
            self.assertEqual(
                installed.findtext("UPDATE_CODE"),
                _template(patch(MODEL)).findtext("UPDATE_CODE"),
            )
            with self.assertRaises(ValueError):
                patch(project_model)

        for model in models:
            with self.subTest(model_size=len(model)):
                prefix, suffix = model.split(b"</Behaviors>")
                result = patch(model)
                self.assertEqual(prefix, result[: len(prefix)])
                self.assertTrue(result.endswith(b"</Behaviors>" + suffix))
                self.assertEqual(_template(result).findtext("FREQUENCY"), "30")
                token_count = len(
                    tokenize_rpn(_template(result).findtext("UPDATE_CODE"))
                )
                self.assertGreater(token_count, 0)
                with self.assertRaises(ValueError):
                    patch(result)
        with self.assertRaises(ValueError):
            patch(b"<ModelInfo/>")
        with self.assertRaises(ValueError):
            patch(
                MODEL.replace(b"</Behaviors>", b"</Behaviors><Behaviors></Behaviors>")
            )

    def test_loop_level_boundaries_and_inverter_commands(self):
        positions = (-1, 0, 1)
        for level, cmd1, cmd2 in itertools.product(
            (0.49, 0.5, 1, 1.5, 1.51), positions, positions
        ):
            with self.subTest(level=level, commands=(cmd1, cmd2)):
                trace = Trace()
                trace.tick({INV: level, VU1: cmd1, VU2: cmd2})
                route = (int(cmd1 == 1), int(cmd2 == 1))
                if route == (0, 0):
                    route = (1, 1)
                expected = (*route, 1) if 0.5 <= level <= 1.5 else (0, 0, 0)
                self.assertEqual(trace.outputs(LOOPS), expected + (0, 0, 0))

    def test_fans_route_to_commands_with_f3_as_fallback(self):
        for level, bits in itertools.product(
            (0.49, 0.5, 1, 1.5, 1.51), itertools.product((0, 1), repeat=3)
        ):
            with self.subTest(level=level, commands=bits):
                trace = Trace()
                inputs = dict(zip(VENTS, bits, strict=True))
                trace.tick(inputs | {FAN: level})
                route = bits if any(bits) else (0, 0, 1)
                expected = route if 0.5 <= level <= 1.5 else (0, 0, 0)
                self.assertEqual(trace.outputs(LOOPS), (0, 0, 0) + expected)
        trace = Trace()
        trace.tick({FAN: 1, VENTS[0]: 1, VENTS[1]: 1})
        self.assertEqual(trace.outputs(LOOPS), (0, 0, 0, 1, 1, 0))
        trace.tick({VENTS[0]: 0, VENTS[1]: 0})
        trace.advance(5)
        self.assertEqual(trace.outputs(LOOPS), (0, 0, 0, 1, 1, 0))
        trace.tick({FAN: 0})
        self.assertEqual(trace.outputs(LOOPS), (0, 0, 0, 0, 0, 0))
        trace.tick({FAN: 1})
        self.assertEqual(trace.outputs(LOOPS), (0, 0, 0, 0, 0, 1))

    def test_relay_edges_wait_100_ms_and_fire_once(self):
        trace = Trace()
        trace.tick({VU1: 1, VU2: 1})
        trace.advance(6)
        self.assertEqual(trace.outputs(COUNTERS), (0, 0, 0, 0, 0, 0))
        trace.tick({INV: 1, RES: 1})
        trace.advance(2)
        self.assertEqual(trace.outputs(COUNTERS), (0, 0, 0, 0, 0, 0))
        trace.advance(1)
        self.assertEqual(trace.outputs(COUNTERS), (1, 0, 1, 0, 1, 0))
        trace.advance(12)
        trace.tick({INV: 0, RES: 0})
        trace.advance(2)
        self.assertEqual(trace.outputs(COUNTERS), (1, 0, 1, 0, 1, 0))
        trace.advance(12)
        self.assertEqual(trace.outputs(COUNTERS), (1, 1, 1, 1, 1, 1))

    def test_fallback_never_acts_as_confirmed_relay_state(self):
        trace = Trace()
        trace.tick()
        trace.tick({INV: 1})
        trace.advance(5)
        self.assertEqual(trace.outputs(LOOPS), (1, 1, 1, 0, 0, 0))
        self.assertEqual(trace.outputs(COUNTERS), (0, 0, 0, 0, 0, 0))
        trace.tick({VU1: 1})
        trace.advance(5)
        self.assertEqual(trace.outputs(LOOPS), (1, 0, 1, 0, 0, 0))
        self.assertEqual(trace.outputs(COUNTERS), (1, 0, 0, 0, 0, 0))
        trace.tick({VU1: 0, VU2: 1})
        trace.advance(5)
        self.assertEqual(trace.outputs(LOOPS), (0, 1, 1, 0, 0, 0))
        self.assertEqual(trace.outputs(COUNTERS), (1, 1, 1, 0, 0, 0))
        trace.tick({VU2: 0})
        trace.advance(5)
        self.assertEqual(trace.outputs(LOOPS), (0, 1, 1, 0, 0, 0))
        self.assertEqual(trace.outputs(COUNTERS), (1, 1, 1, 1, 0, 0))
        trace.tick({INV: 0})
        self.assertEqual(trace.outputs(LOOPS), (0, 0, 0, 0, 0, 0))
        trace.tick({INV: 1})
        self.assertEqual(trace.outputs(LOOPS), (1, 1, 1, 0, 0, 0))

    def test_short_pulses_cancel_the_debounce(self):
        trace = Trace()
        trace.tick({VU1: 1})
        for on in (1, 0, 1, 0):
            trace.tick({INV: on, RES: on})
            trace.advance(1)
        trace.advance(5)
        self.assertEqual(trace.outputs(COUNTERS), (0, 0, 0, 0, 0, 0))

    def test_initial_active_state_is_silent(self):
        trace = Trace()
        trace.tick({INV: 1, VU1: 1, VU2: 1, RES: 1, FAN: 1})
        trace.advance(12)
        self.assertEqual(trace.outputs(LOOPS), (1, 1, 1, 0, 0, 1))
        self.assertEqual(trace.outputs(COUNTERS), (0, 0, 0, 0, 0, 0))

    def test_cut_and_ready_loss_mute_loops_and_cancel_pending_events(self):
        for gate, closed in ((READY, 0), (CUT, 1)):
            with self.subTest(gate=gate):
                trace = Trace()
                trace.tick({VU1: 1, FAN: 1})
                trace.tick({INV: 1, RES: 1})
                trace.advance(2)
                self.assertEqual(trace.outputs(LOOPS), (1, 0, 1, 0, 0, 1))
                trace.tick({gate: closed})
                self.assertEqual(trace.outputs(LOOPS), (0, 0, 0, 0, 0, 0))
                trace.tick({VU2: 1})
                trace.tick({gate: 1 - closed})
                trace.advance(12)
                self.assertEqual(trace.outputs(LOOPS), (1, 1, 1, 0, 0, 1))
                self.assertEqual(trace.outputs(COUNTERS), (0, 0, 0, 0, 0, 0))
                trace.tick({INV: 0, RES: 0})
                trace.advance(3)
                self.assertEqual(trace.outputs(COUNTERS), (0, 1, 0, 1, 0, 1))

    def test_clock_jumps_and_pause_cancel_pending_events(self):
        for dt in (0, 0.3, -0.5):
            with self.subTest(dt=dt):
                trace = Trace()
                trace.tick({VU1: 1})
                trace.tick({INV: 1, RES: 1})
                trace.advance(2)
                trace.tick(dt=dt)
                if dt == 0:
                    trace.tick({INV: 0}, dt=0)
                    trace.tick({INV: 1})
                trace.advance(12)
                self.assertEqual(trace.outputs(COUNTERS), (0, 0, 0, 0, 0, 0))
                trace.tick({INV: 0, RES: 0})
                trace.advance(3)
                self.assertEqual(trace.outputs(COUNTERS), (0, 1, 0, 0, 0, 1))


if __name__ == "__main__":
    unittest.main()
