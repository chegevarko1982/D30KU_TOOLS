import unittest
import csv
from wwise01_map import O, bank, lerp, family


def rows(name):
    with (O / (name + ".csv")).open(encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


class Audit(unittest.TestCase):
    def test_linear(self):
        self.assertEqual(
            [lerp([(1, -80), (3, -60)], x) for x in range(5)], [-80, -80, -70, -60, -60]
        )

    def test_bank(self):
        with self.assertRaises(AssertionError):
            list(bank(b"RIFF"))
        b = rows("bank")
        self.assertEqual(len({x["media"] for x in b}), 210)
        self.assertEqual(sum(int(x["bytes"]) for x in b), 75912767)

    def test_links(self):
        r = rows("routes")
        self.assertEqual(len({x["slot"] for x in r}), 263)
        self.assertEqual(len({x["id"] for x in r}), 357)
        self.assertEqual([x["kind"] for x in rows("issues")], ["none"])
        self.assertTrue(all(x["bus"] and not x["not_local"] for x in r))
        self.assertEqual(sum(int(x["direct_refs"]) for x in rows("profiles")), 196)
        self.assertEqual(sum(int(x["spatial_leaves"]) for x in rows("profiles")), 333)

    def test_inputs(self):
        for x in rows("inputs"):
            if x["SimVar"] in ("TURB ENG N1", "TURB ENG N2"):
                self.assertEqual(x["Index"], x["RTPCName"][-1])
        self.assertEqual(family("WIND_SOUND"), "air")
        self.assertEqual(family("custom_warning_headset_sound_11"), "signal")

    def test_distance(self):
        d = rows("distance")
        self.assertTrue(all(int(x["n70"]) <= int(x["n80"]) for x in d))
        self.assertTrue(any(int(x["lost"]) > 0 for x in d))
        self.assertTrue(any(int(x["over16"]) > 0 for x in d))

    def test_resources(self):
        s = rows("resources")
        self.assertEqual(len(s), 358)
        self.assertEqual(len({x["file"] for x in s}), 269)
        self.assertEqual(sum(x["codec"] == "PCM" for x in s), 24)

    def test_live(self):
        self.assertEqual(len(rows("live-template")), 120)


if __name__ == "__main__":
    unittest.main()
