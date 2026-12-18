"""Exercise the actual SDK checker against a miniature project, without MSFS."""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import door01_check as door


class DeploymentTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.project = Path(temp.name) / "SDKProject"
        self.vfs = Path(temp.name) / "VFSProjection"
        output = self.project / door.PACKAGE
        self.built = output / door.COMMON
        self.projected = self.vfs / door.COMMON
        definition = self.project / "PackageDefinitions" / (output.name + ".xml")
        definition.parent.mkdir(parents=True)
        definition.write_text("<AssetPackage><PackageOrderHint>CUSTOM_SIMOBJECTS_PATCH</PackageOrderHint></AssetPackage>")
        files = {
            "sound/sound.xml": b'<SoundInfo><Sound WwiseData="false" FileName="test"/></SoundInfo>',
            "sound/test.wav": b"test",
            f"sound/{door.PCK_NAME}": b"new-bank",
            f"model/{door.DEV_EXT_XML.name}": b"<Model/>",
        }
        entries = []
        for rel, data in files.items():
            group, name = rel.split("/")
            source = self.project / "PackageSources" / ("Audio" if group == "sound" else "Model")
            for path in (source / name, self.built / rel, self.projected / rel):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
            entries.append({"path": (door.COMMON / rel).as_posix(), "size": len(data)})
        (output / "layout.json").write_text(json.dumps({"content": entries}))
        (output / "manifest.json").write_text(json.dumps({
            "package_order_hint": "CUSTOM_SIMOBJECTS_PATCH", "dependencies": [{"name": "tu154m-fs-native"}],
        }))
        hashes = {f"Stage/{name}": door.sha256_file(self.built / "sound" / name)
                  for name in ("sound.xml", door.PCK_NAME)}
        self.enterContext(patch.dict(door.PROMOTED_DOOR01_HASHES, hashes))
        self.enterContext(patch("wwise_current.expected", return_value={
            name: hashes[f"Stage/{name}"] for name in ("sound.xml", door.PCK_NAME)
        }))
        self.enterContext(patch.object(door, "DEV_EXT_XML_SHA256",
                                       door.sha256_file(self.built / "model" / door.DEV_EXT_XML.name)))

    def check(self):
        report = door.CheckReport()
        door.check_deployed(self.project, self.vfs, report)
        return report.errors

    def test_complete_build(self):
        self.assertEqual(self.check(), [])

    def test_sdk_still_checks_legacy_audio(self):
        (self.built / "sound/test.wav").write_bytes(b"oops")
        self.assertIn("[SDK]", self.check()[0])

    def test_missing_projection(self):
        self.vfs = None
        self.assertIn("[VFS]", self.check()[0])

    def test_incomplete_or_stale_projection(self):
        (self.projected / "sound" / door.PCK_NAME).unlink()
        (self.projected / "model" / door.DEV_EXT_XML.name).write_bytes(b"stale")
        errors = self.check()
        self.assertEqual(len(errors), 2)
        self.assertTrue(all(error.startswith("[VFS]") for error in errors))

    def test_prebuild_accepts_only_intact_pairs(self):
        folder = self.built / "sound"

        def accepted():
            report = door.CheckReport()
            door.check_bank_files(folder, "Packages", report, allow_gpuv4=True)
            return report.ok

        self.assertTrue(accepted())
        (folder / door.PCK_NAME).write_bytes(b"old-bank")
        old_xml = b"<SoundInfo/>"
        old = {door.PCK_NAME: door.sha256_file(folder / door.PCK_NAME),
               "sound.xml": hashlib.sha256(old_xml).hexdigest()}
        with patch.dict(door.GPUV4_PACKAGES_HASHES, old):
            self.assertFalse(accepted())
            (folder / "sound.xml").write_bytes(old_xml)
            self.assertTrue(accepted())
            self.assertTrue(any("Still GPU V4" in error for error in self.check()))


if __name__ == "__main__":
    unittest.main()
