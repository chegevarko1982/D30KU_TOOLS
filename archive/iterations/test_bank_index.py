"""Regression tests for the two private Tu-154 source archives."""
import csv
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import tempfile
import bank_index as b


class Banks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not all(list(b.SOURCE.glob(k + "-*.zip")) for k in b.BANKS):
            raise unittest.SkipTest("Local sound archives unavailable")
        cls.data = b.catalog(refresh=True)
        cls.rows = cls.data["files"]

    def find(self, query, **kwargs):
        options = dict(query=query.split(), bank=None, duplicates=False, unique=False)
        return list(b.search(self.data, SimpleNamespace(**(options | kwargs))))

    def test_inventory(self):
        self.assertEqual(len(self.rows), 528)
        self.assertEqual(len(set(x["id"] for x in self.rows)), 528)
        audio = [r for r in self.rows if "codec" in r]
        self.assertEqual(len(audio), 522)
        self.assertEqual(len({r["sha256"] for r in audio}), 429)
        self.assertTrue(all(r["seconds"] > 0 and r["channels"] in (1, 2) for r in audio))
        with (b.OUT / "files.csv").open(encoding="utf-8-sig", newline="") as f:
            self.assertEqual([x["sha256"] for x in csv.DictReader(f, delimiter=";")],
                             [x["sha256"] for x in self.rows])

    def test_search(self):
        hits = self.find("ветер", duplicates=True)
        self.assertEqual(len(hits), 2)
        self.assertEqual(hits[0]["same"], [hits[1]["id"]])
        self.assertEqual(self.find("7f4b31494d05", unique=True), hits[:1])
        self.assertEqual(self.find("wind_sound", bank="56076"), hits[1:])
        self.assertEqual(hits[0]["cfg"][0]["params"]["minimum_speed"], "50.00")
        self.assertEqual(self.find("шасси выпуск")[0]["name"], "154_GearDown_l.wav")
        self.assertEqual(self.find("Flaps154.wav")[0]["codec"], "MS ADPCM")
        self.assertEqual(len(self.find("OMI_")), 3)
        with patch.object(b, "scan", side_effect=AssertionError("unexpected ZIP scan")):
            self.assertEqual(b.catalog(), self.data)

    def test_extract(self):
        with tempfile.TemporaryDirectory() as td, patch.object(b, "OUT", Path(td)):
            for row in self.find("ветер"):
                dest = b.extract(row)
                self.assertEqual(b.file_sha(dest), row["sha256"])
                dest.write_bytes(b"edited")
                with self.assertRaises(ValueError):
                    b.extract(row)
                self.assertEqual(dest.read_bytes(), b"edited")
            with self.assertRaises(ValueError):
                b.extract(self.find("sound.cfg")[0])


if __name__ == "__main__":
    unittest.main()
