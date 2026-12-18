import contextlib
from copy import deepcopy
import io
from pathlib import Path
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from sync_base_sound import diff, main, rebase, signature, validate


def sound_info(entries, packages=""):
    return ET.fromstring(f"<SoundInfo>{packages}<SimVarSounds>{entries}</SimVarSounds></SoundInfo>")


class RebaseTests(unittest.TestCase):
    def test_upstream_sound_and_disjoint_attribute_edit_preserved(self):
        old = sound_info('<Sound WwiseEvent="knob" FileName="click" LocalVar="Knob" Volume="1"/>')
        fresh = deepcopy(old)
        fresh.find(".//Sound").set("Volume", "2")
        fresh.find("SimVarSounds").append(ET.Element("Sound", WwiseEvent="latch", FileName="latch"))
        patched = sound_info(
            '<Sound WwiseData="true" WwiseEvent="knob" LocalVar="Knob" Volume="1">'
            '<WwiseRTPC RTPCName="KnobAmount" LocalVar="Knob"/></Sound>',
            '<WwisePackages><MainPackage Name="D30KU_Tu154M"/></WwisePackages>',
        )
        merged, conflicts = rebase(old, fresh, patched)
        self.assertEqual(conflicts, [])
        knob, latch = merged.findall(".//Sound")
        self.assertEqual((knob.get("Volume"), knob.get("WwiseData"), knob.get("FileName")),
                         ("2", "true", None))
        self.assertIsNotNone(knob.find("WwiseRTPC"))
        self.assertEqual(latch.get("FileName"), "latch")
        self.assertIsNotNone(merged.find("WwisePackages"))

    def test_duplicate_keys_and_renamed_trigger(self):
        old = sound_info(
            '<Sound WwiseEvent="click" FileName="first" LocalVar="Knob"/>'
            '<Sound WwiseEvent="click" FileName="second" LocalVar="Knob"/>'
        )
        fresh = deepcopy(old)
        fresh.findall(".//Sound")[1].set("LocalVar", "NewKnob")
        patched = deepcopy(old)
        patched.findall(".//Sound")[0].set("Volume", "7")
        patched.findall(".//Sound")[1].set("Volume", "9")
        merged, conflicts = rebase(old, fresh, patched)
        self.assertEqual(conflicts, [])
        self.assertEqual([(node.get("FileName"), node.get("LocalVar"), node.get("Volume"))
                          for node in merged.findall(".//Sound")],
                         [("first", "Knob", "7"), ("second", "NewKnob", "9")])
        changes = diff(old, fresh)
        self.assertEqual(len(changes["changed"]), 1)
        self.assertEqual(changes["variables"], {
            "added": {"LocalVar=NewKnob": 1}, "removed": {"LocalVar=Knob": 1},
        })

    def test_upstream_order_and_independent_local_addition(self):
        old = sound_info('<Sound FileName="first"/><Sound FileName="second"/>')
        fresh = sound_info('<Sound FileName="second"/><Sound FileName="new"/><Sound FileName="first"/>')
        patched = sound_info('<Sound FileName="first"/><Sound FileName="patch"/><Sound FileName="second"/>')
        merged, conflicts = rebase(old, fresh, patched)
        self.assertEqual(conflicts, [])
        self.assertEqual([node.get("FileName") for node in merged.iter("Sound")],
                         ["patch", "second", "new", "first"])

    def test_conflict_for_overlapping_edits_and_removed_override(self):
        old = sound_info('<Sound WwiseEvent="knob" FileName="click" Volume="1"/>')
        fresh = sound_info('<Sound WwiseEvent="knob" FileName="click" Volume="2"/>')
        patched = sound_info('<Sound WwiseEvent="knob" FileName="click" Volume="3"/>')
        _, conflicts = rebase(old, fresh, patched)
        self.assertEqual(len(conflicts), 1)
        self.assertIn("@Volume", conflicts[0])
        _, conflicts = rebase(old, sound_info(""), patched)
        self.assertEqual(len(conflicts), 1)
        self.assertIn("removal", conflicts[0])

    def test_new_independent_sounds_sharing_wav(self):
        old = sound_info("")
        fresh = sound_info('<Sound WwiseEvent="click" FileName="click" LocalVar="A"/>')
        patched = sound_info('<Sound WwiseEvent="click" FileName="click" LocalVar="B"/>')
        merged, conflicts = rebase(old, fresh, patched)
        self.assertEqual(conflicts, [])
        self.assertEqual({node.get("LocalVar") for node in merged.iter("Sound")}, {"A", "B"})

    def test_untouched_dev_mode_roundtrip(self):
        old = sound_info('<Sound WwiseEvent="old" FileName="old"/>')
        patched = sound_info('<Sound WwiseEvent="one"/><Sound WwiseEvent="two"/>')
        merged, conflicts = rebase(old, deepcopy(old), patched)
        self.assertEqual(conflicts, [])
        self.assertEqual(signature(merged), signature(patched))


class ValidationTests(unittest.TestCase):
    bank_xml = (
        '<SoundBanksInfo><SoundBanks><SoundBank><ShortName>D30KU_Tu154M</ShortName>'
        '<Events><Event Name="Play_D30KU_Tu154M_eng1_non_combustion"/>'
        '<Event Name="Play_D30KU_Tu154M_eng2_combustion_intake"/>'
        '<Event Name="Play_D30KU_Tu154M_button"/></Events>'
        '<GameParameters><GameParameter Name="PANEL_KNOB"/></GameParameters>'
        '</SoundBank></SoundBanks></SoundBanksInfo>'
    )

    def test_bank_event_routing_rtpc_and_legacy_wavs(self):
        root = sound_info(
            '<Sound WwiseData="true" WwiseEvent="NonCombustion" EngineIndex="1"/>'
            '<Sound WwiseData="true" WwiseEvent="Combustion" EngineIndex="2" CustomSuffix="intake"/>'
            '<Sound WwiseData="true" WwiseEvent="button"><WwiseRTPC RTPCName="PANEL_KNOB"/></Sound>'
            r'<Sound WwiseData="false" WwiseEvent="legacy_only" FileName="nested\button.WAV"/>',
            '<WwisePackages><MainPackage Name="D30KU_Tu154M"/></WwisePackages>',
        )
        bank = ET.fromstring(self.bank_xml)
        with tempfile.TemporaryDirectory() as temp_dir:
            directory = Path(temp_dir)
            (directory / "nested").mkdir()
            (directory / "nested/button.WAV").touch()
            self.assertEqual(validate(root, bank, [directory]), [])
            root.find(".//WwiseRTPC").set("RTPCName", "ABSENT")
            root.findall(".//Sound")[0].set("EngineIndex", "3")
            (directory / "nested/button.WAV").unlink()
            problems = validate(root, bank, [directory])
            self.assertEqual(len(problems), 3)
            for substring in ("eng3_non_combustion", "ABSENT", "missing WAV"):
                self.assertTrue(any(substring in message for message in problems))

    def test_cli_writes_new_candidate_and_never_clobbers(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            directory = Path(temp_dir)
            old, fresh, patch, bank, output = (directory / f"{stem}.xml" for stem in
                                               ("old", "new", "patch", "bank", "output"))
            original_xml = '<SoundInfo><SimVarSounds><Sound FileName="click"/></SimVarSounds></SoundInfo>'
            for path in (old, fresh, patch):
                path.write_text(original_xml, encoding="utf-8")
            bank.write_text(self.bank_xml, encoding="utf-8")
            args = [str(fresh), "--baseline", str(old), "--patch", str(patch), "--bank", str(bank),
                    "--output", str(output)]
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(main(args), 1)
                self.assertFalse(output.exists())
                (directory / "click.wav").touch()
                self.assertEqual(main(args), 0)
                self.assertEqual(main(args), 1)
            self.assertEqual(signature(ET.parse(output).getroot()), signature(ET.fromstring(original_xml)))


if __name__ == "__main__":
    unittest.main()
