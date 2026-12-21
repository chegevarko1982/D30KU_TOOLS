"""Offline installation audit. Never print account values."""

import importlib.metadata
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts")]
from register import SERVER, update

from audio_mcp import __version__


def status():
    print("tu154_audio", __version__, "Python", sys.version.split()[0])
    ok = update("status")
    for p in (SERVER["command"][0], SERVER["command"][-1]):
        print(p, Path(p).is_file())
        ok &= Path(p).is_file()
    for line in (ROOT / "requirements.txt").read_text().splitlines():
        if not line:
            continue
        name, pin = line.split("==")
        try:
            actual = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            actual = "missing"
        if pin != actual:
            print(name, actual, "expected", pin)
            ok = False
    for cmd in ("ffmpeg", "ffprobe", "opencode2"):
        print(cmd, shutil.which(cmd) or "missing (optional for core DSP)")
    if ok:
        from audio_mcp.entry import build
        from audio_mcp.providers import audio_provider_status

        ok &= build() == json.loads((ROOT / "config/tools.json").read_text())
        data = audio_provider_status()
        print("Network opt-in:", data["network_enabled"])
        for name, v in data["providers"].items():
            print(
                name,
                "key configured:",
                v["key_configured"],
                "last successful call:",
                v["last_success_utc"],
            )
    print("PASS" if ok else "FAIL - check environment, manifest and project entry")
    return ok


if __name__ == "__main__":
    sys.exit(0 if status() else 1)
