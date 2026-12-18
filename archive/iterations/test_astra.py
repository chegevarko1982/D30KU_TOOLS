"""Exercise CLI routing and failure paths without modifying DEV or starting MSFS."""
import contextlib
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import call, patch

import astra
import wwise_current as current


class CommandTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.local = Path(temp.name)
        self.enterContext(patch.object(astra, "LOCAL", self.local))
        self.output = self.enterContext(contextlib.redirect_stdout(io.StringIO()))

    def test_quick_fails_on_source_syntax_error(self):
        path = self.local / "modified.py"
        path.write_text("invalid python")
        with patch.object(astra, "changed_files", return_value=[path]), self.assertRaises(SyntaxError):
            astra.source_checks()

    def test_failed_check_replaces_previous_pass(self):
        with patch.object(astra, "git", return_value="abc"), patch.object(astra, "quick") as quick:
            astra.check("QUICK")
            quick.side_effect = ValueError("invalid input")
            with self.assertRaisesRegex(RuntimeError, "invalid input"):
                astra.check("QUICK")
        log = (self.local / "QUICK.txt").read_text(encoding="utf-8")
        self.assertIn("FAIL", log)
        self.assertNotIn("PASS", log)

    def test_full_always_rebuilds_and_verifies_audio(self):
        with patch.object(astra, "source_checks"), patch.object(astra, "run") as run:
            astra.full()
            astra.full()
        self.assertEqual(run.call_args_list.count(call("door01_check.py", "--promoted",
                                                     "--rebuild-test", "--check-audition")), 2)
        self.assertEqual(run.call_args_list.count(call("door_filter_preview.py", "--verify")), 2)

    def test_live_requires_process_and_deployed_files(self):
        with patch.object(astra.subprocess, "check_output", return_value=b"") as processes, \
                patch.object(astra, "run") as run:
            with self.assertRaisesRegex(RuntimeError, "not detected"):
                astra.live()
            run.assert_called_once_with("door01_check.py", "--deployed")
            processes.return_value = b'"FlightSimulator2024.exe","123"'
            run.side_effect = RuntimeError("no VFS")
            with self.assertRaisesRegex(RuntimeError, "no VFS"):
                astra.live()
            run.side_effect = None
            astra.live()
            self.assertIn("Playback NOT TESTED", self.output.getvalue())

    def test_preview_stays_local(self):
        with patch("sys.argv", ["astra.py", "preview", "--lpf", "50", "51", "52"]), \
                patch.object(astra, "run") as run:
            astra.main()
        script, flag, dst, *params = run.call_args.args
        self.assertEqual((script, flag, dst.parent), ("door_filter_preview.py", "--out", self.local / "previews"))
        self.assertEqual(params, ["--lpf", 50, 51, 52])

    def test_rollback_only_on_copy(self):
        import shutil
        folder = self.local / "PackageSources" / "Audio"
        shutil.copytree(current.projects["All"] / "Stage", folder)
        with patch.object(astra.door, "DEV_AUDIO_DIR", folder):
            with self.assertRaises(ValueError):
                astra.rollback("unknown")
            astra.rollback("PANEL")
            self.assertEqual(current.identify(folder), "PANEL")
            astra.rollback("AIR01")
            astra.rollback("MECH")
            wind = folder / next(iter(current.AIR))
            wind.unlink()
            astra.rollback("AIR01")
            self.assertEqual(current.identify(folder), "AIR01")
            astra.rollback("MECH")
            wind.write_bytes(b"edited")
            with self.assertRaises(ValueError):
                astra.rollback("AIR01")
            self.assertEqual(wind.read_bytes(), b"edited")
            wind.unlink()
            astra.rollback("PANEL")
            wav = folder / next(iter(current.BODY))
            wav.unlink()
            astra.rollback("All")
            self.assertEqual(current.identify(folder), "All")
            astra.rollback("PANEL")
            wav.write_bytes(b"unknown")
            with self.assertRaises(ValueError):
                astra.rollback("All")
            self.assertEqual(wav.read_bytes(), b"unknown")
            wav.unlink()
            astra.rollback("PATH")
            self.assertEqual(current.identify(folder), "PATH")
            astra.rollback("All")
            self.assertEqual(current.identify(folder), "All")
            (folder / "sound.xml").write_bytes(b"unknown")
            with self.assertRaises(ValueError):
                astra.rollback("PATH")
            self.assertEqual((folder / "sound.xml").read_bytes(), b"unknown")


if __name__ == "__main__":
    unittest.main()
