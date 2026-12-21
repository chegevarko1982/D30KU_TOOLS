import json
import subprocess

import pytest

from scripts import register
from scripts.diag import ROOT


def test_registration(tmp_path, monkeypatch):
    cfg = tmp_path / "opencode.json"
    monkeypatch.setattr(register, "CONFIG", cfg)
    monkeypatch.setattr(register, "ROOT", tmp_path)
    other = {
        "providers": {"local": {}},
        "mcp": {"servers": {"other": {"type": "local", "command": ["test"]}}},
    }
    cfg.write_text(json.dumps(other))
    assert register.update("add")
    before = cfg.read_bytes()
    assert register.update("add") and cfg.read_bytes() == before
    assert register.update("remove") and json.loads(cfg.read_text()) == other
    assert len(list(tmp_path.glob("backups/*/opencode.json"))) == 2
    assert register.update("remove")
    cfg.unlink()
    assert register.update("add")
    assert register.update("remove") and not cfg.exists()
    cfg.with_suffix(".jsonc").write_text("// preserve")
    with pytest.raises(ValueError):
        register.update("add")


def test_start_and_cancel(tmp_path):
    # Exercise the actual START.cmd, cancellation and another request in one session.
    p = subprocess.Popen(
        [str(ROOT / "START.cmd")],
        cwd=tmp_path,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
        encoding="utf-8",
    )

    def send(method, params, id=None):
        msg = {"jsonrpc": "2.0", "method": method, "params": params}
        if id is not None:
            msg["id"] = id
        p.stdin.write(json.dumps(msg) + "\n")
        p.stdin.flush()

    def read():
        return json.loads(p.stdout.readline())

    try:
        send(
            "initialize",
            {
                "protocolVersion": "2025-11-25",
                "capabilities": {},
                "clientInfo": {"name": "qa", "version": "1"},
            },
            1,
        )
        assert read()["result"]["serverInfo"]["name"] == "tu154_audio"
        send("notifications/initialized", {})
        send(
            "tools/call",
            {
                "name": "audio_spectrogram",
                "arguments": {"path": "AudioMCP/fixtures/440 Гц.wav", "size": 4091},
            },
            2,
        )
        send("notifications/cancelled", {"requestId": 2, "reason": "QA"})
        send("tools/list", {}, 3)
        response = read()
        if response["id"] == 2:
            assert "error" in response
            response = read()
        assert response["id"] == 3 and len(response["result"]["tools"]) == 20
    finally:
        p.stdin.close()
        p.wait(timeout=10)
        assert p.returncode == 0
