"""Manage only our OpenCode v2 project entry, preserving unrelated data."""

import json
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT.parent / "opencode.json"
SERVER = {
    "protocol": "legacy",
    "type": "local",
    "cwd": str(ROOT),
    "command": [
        str(ROOT / ".venv/Scripts/python.exe"),
        "-I",
        str(ROOT / "src/audio_mcp/entry.py"),
    ],
    "timeout": {"startup": 30000, "execution": 135000},
}


def update(action):
    if CONFIG.with_suffix(".jsonc").exists() or CONFIG.is_symlink():
        raise ValueError(
            "Check existing project JSONC or symlink manually; refusing to shadow it"
        )
    exists = CONFIG.exists()
    data = json.loads(CONFIG.read_text("utf-8-sig")) if exists else {}
    servers = data.get("mcp", {}).get("servers", {})
    old = servers.get("tu154_audio")
    if action == "status":
        print(
            "OpenCode project entry:",
            "PASS" if old == SERVER else "missing or different",
        )
        return old == SERVER
    if old is not None and old != SERVER:
        raise ValueError("Different tu154_audio entry exists; refusing to overwrite")
    if action == "add" and not old:
        data.setdefault("mcp", {}).setdefault("servers", {})["tu154_audio"] = SERVER
    elif action == "remove" and old:
        del servers["tu154_audio"]
        if not servers:
            del data["mcp"]["servers"]
        if not data["mcp"]:
            del data["mcp"]
    else:
        return True
    folder = ROOT / "backups" / str(time.time_ns())
    folder.mkdir(parents=True)
    if exists:
        shutil.copy2(CONFIG, folder / CONFIG.name)
    else:
        (folder / "opencode.json.absent").touch()
    if data:
        tmp = CONFIG.with_suffix(".json." + folder.name)
        with tmp.open("x", encoding="utf8") as f:
            json.dump(data, f, indent=2)
        tmp.replace(CONFIG)
    else:
        CONFIG.unlink()
    print(action, CONFIG, "backup", folder)
    return True


if __name__ == "__main__":
    sys.exit(0 if update(sys.argv[1]) else 1)
