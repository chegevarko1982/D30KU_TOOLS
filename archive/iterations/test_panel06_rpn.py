"""Verify the actual PANEL-06 XML calculator code against the reference router."""

import csv
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from panel06_route import Router
from panel06_rpn import FAMILIES, PREFIX, fallback, output, patch_model
from test_gpu_v4_rpn import exec_rpn, tokenize_rpn

ROOT = Path(__file__).resolve().parent
OLD = b'<Component ID="D30KU_PANEL04"><UseTemplate/></Component>'
START = b'<ModelInfo><Behaviors><Component ID="unrelated"/>\r\n'
END = b"\r\n</Behaviors></ModelInfo>"
MODEL = START + OLD + END
MAP = ROOT / ".astra/panel06/map.csv"


def _row(raw, family, mode=0):
    return {"lvar": raw, "family": family, "mode": str(mode)}


def _tokens(model):
    template = ET.fromstring(model).find(
        f".//Component[@ID='{PREFIX}']/UseTemplate[@Name='ASOBO_GT_Update']"
    )
    assert template.findtext("FREQUENCY") == "60"
    return tokenize_rpn(template.findtext("UPDATE_CODE"))


class Trace:
    def __init__(self, rows, tokens=None):
        self.tokens = _tokens(patch_model(MODEL, rows)) if tokens is None else tokens
        self.router = Router(rows)
        self.raw = dict.fromkeys(self.router.mapping, 0)
        self.counters = dict.fromkeys(FAMILIES, 0)
        self.env = {}
        self.destinations = {output(row): (row["family"], row["lvar"]) for row in rows}
        self.destinations.update({fallback(family): (family, None) for family in FAMILIES})

    def step(self, t, changes=None, clocks=None, ready=True, cut=False):
        self.raw.update(changes or {})
        self.counters.update(clocks or {})
        self.env.update({f"L:{name}": value for name, value in self.raw.items()})
        self.env.update({f"L:T154SND_clk_{name}": value for name, value in self.counters.items()})
        self.env["E:SIMULATION TIME"] = t / 1000
        self.env["L:T154_HOST_READY"] = int(ready)
        self.env["L:T154SND_master_cut"] = int(cut)
        before = {name: self.env.get(f"L:{name}", 0) for name in self.destinations}
        exec_rpn(self.tokens, self.env)
        result = {}
        for name, old in before.items():
            difference = self.env.get(f"L:{name}", 0) - old
            if difference:
                family, raw = self.destinations[name]
                assert difference == 1 and family not in result, (name, difference, result)
                result[family] = raw
        assert result == self.router.frame(t, self.raw, self.counters, ready, cut), result
        return result


class Panel06RpnTests(unittest.TestCase):
    def test_patch_preserves_model_bytes_and_checks_routes(self):
        rows = [_row("switch_1", "metal")]
        patched = patch_model(MODEL, rows)
        self.assertTrue(patched.startswith(START))
        self.assertTrue(patched.endswith(END))
        self.assertIn(b"\r\n", patched[len(START):-len(END)])
        self.assertNotIn(OLD, patched)
        self.assertIn(output(rows[0]), _tokens_text(patched))
        with self.assertRaises(ValueError):
            patch_model(patched, rows)
        with self.assertRaises(ValueError):
            patch_model(MODEL.replace(OLD, OLD + OLD), rows)
        for bad in ([], rows + rows, [_row("switch_1", "metal", 5)], [_row("x)", "metal")]):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                patch_model(MODEL, bad)

    @unittest.skipUnless(MAP.is_file(), "PANEL-06 aircraft map is generated locally")
    def test_every_mapped_destination(self):
        with MAP.open(encoding="utf-8", newline="") as stream:
            rows = [
                row for row in csv.DictReader(stream)
                if row["family"] in FAMILIES and row["mode"] in ("0", "6", "7")
            ]
        self.assertEqual(len(rows), 164)
        tokens = _tokens(patch_model(MODEL, rows))
        for row in rows:
            name, family, mode = row["lvar"], row["family"], int(row["mode"])
            with self.subTest(raw=name, family=family, mode=mode):
                simulation = Trace(rows, tokens)
                self.assertEqual(simulation.step(100, {name: 0}), {})
                self.assertEqual(simulation.step(116, {name: -1 if mode == 7 else 1}), {})
                self.assertEqual(simulation.step(151, clocks={family: 1}), {family: name})
                self.assertEqual(simulation.step(151, clocks={family: 2}), {family: None})

    def test_mode_transitions_reset_and_window(self):
        rows = [_row("three_pos", "metal", 6), _row("three_pos", "metal2", 7)]
        for start, stop in ((0, 1), (1, 0), (0, -1), (-1, 0), (1, -1), (-1, 1)):
            family = "metal" if 1 in (start, stop) else "metal2"
            for delay in (0, 17, 35, 36):
                with self.subTest(start=start, stop=stop, delay=delay):
                    simulation = Trace(rows)
                    simulation.step(1000, {"three_pos": start}, {family: 12})
                    if delay:
                        simulation.step(1016, {"three_pos": stop})
                    self.assertEqual(
                        simulation.step(1016 + delay, {"three_pos": stop}, {family: 13}),
                        {family: "three_pos" if delay <= 35 else None},
                    )

        for interruption in ({"ready": False}, {"cut": True}):
            simulation = Trace(rows)
            simulation.step(0)
            simulation.step(16, {"three_pos": 1})
            self.assertEqual(simulation.step(17, clocks={"metal": 1}, **interruption), {})
            self.assertEqual(simulation.step(18, clocks={"metal": 2}), {})
            self.assertEqual(simulation.step(19, clocks={"metal": 3}), {"metal": None})

        simulation = Trace(rows)
        simulation.step(0)
        simulation.step(16, {"three_pos": 1})
        self.assertEqual(simulation.step(516, clocks={"metal": 1}), {"metal": None})
        self.assertEqual(simulation.step(1017, {"three_pos": 0}, {"metal": 2}), {})
        self.assertEqual(simulation.step(1018, clocks={"metal": 3}), {"metal": None})
        self.assertEqual(simulation.step(10, {"three_pos": 1}, {"metal": 4}), {})
        self.assertEqual(simulation.step(11, clocks={"metal": 5}), {"metal": None})

    def test_candidates_are_consumed_and_fallback_is_exclusive(self):
        rows = [_row("a", "metal"), _row("b", "metal"), _row("c", "rot")]
        simulation = Trace(rows)
        simulation.step(100)
        self.assertEqual(
            simulation.step(117, {"a": 1, "b": 1, "c": 1}, {"metal": 1, "rot": 1}),
            {"metal": None, "rot": "c"},
        )
        self.assertEqual(simulation.step(118, clocks={"metal": 2}), {"metal": None})
        self.assertEqual(simulation.step(119, {"a": 0}, {"metal": 5}), {"metal": None})
        self.assertEqual(simulation.step(120, clocks={"metal": 6}), {"metal": None})
        self.assertEqual(simulation.step(121, {"a": 1}, {"metal": 0}), {"metal": None})
        self.assertEqual(simulation.step(122, {"a": 0}, {"metal": 1}), {"metal": "a"})

    def test_one_raw_can_match_two_fired_families_or_refresh(self):
        rows = [_row("shared", "metal"), _row("shared", "metal2"), _row("shared", "rot", 6)]
        simulation = Trace(rows)
        simulation.step(100)
        self.assertEqual(
            simulation.step(117, {"shared": 1}, {"metal": 1, "metal2": 1, "rot": 1}),
            dict.fromkeys(FAMILIES),
        )
        self.assertEqual(simulation.step(118, clocks={"metal2": 2}), {"metal2": None})
        self.assertEqual(simulation.step(119, {"shared": 0}, {"rot": 2}), {"rot": "shared"})
        simulation.step(120, {"shared": 1})
        simulation.step(136, {"shared": 0})
        self.assertEqual(simulation.step(171, clocks={"metal": 2}), {"metal": "shared"})


def _tokens_text(model):
    return ET.fromstring(model).findtext(f".//Component[@ID='{PREFIX}']//UPDATE_CODE")


if __name__ == "__main__":
    unittest.main()
