"""Run a real client session, independent of the current directory."""

import asyncio
import json
import os
import sys
from pathlib import Path

import numpy as np
import soundfile as sf
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parents[1]
ENTRY = ROOT / "src/audio_mcp/entry.py"
EXE = ROOT / ".venv/Scripts/python.exe"


async def probe():
    p = ROOT / "fixtures/440 Гц.wav"
    p.parent.mkdir(exist_ok=True)
    if not p.exists():
        sf.write(
            p,
            0.5 * np.sin(np.arange(48000) * 2 * np.pi * 440 / 48000),
            48000,
            subtype="PCM_24",
        )
    server = StdioServerParameters(
        command=str(EXE), args=["-I", str(ENTRY)], cwd=ROOT.parent, env=dict(os.environ)
    )
    async with stdio_client(server) as (r, w), ClientSession(r, w) as c:
        hello = await c.initialize()
        assert hello.capabilities.tools
        names = [t.name for t in (await c.list_tools()).tools]
        assert set(names) == set(json.loads((ROOT / "config/tools.json").read_text()))
        for name in ("audio_info", "audio_analyze", "audio_spectrogram"):
            response = await c.call_tool(name, {"path": str(p)})
            assert not response.isError, response.content
            d = response.structuredContent
            assert d
            if name == "audio_info":
                assert d["frames"] == 48000
            if name == "audio_analyze":
                assert abs(d["channels"][0]["dominant_hz"][0] - 440) < 1
            if name == "audio_spectrogram":
                assert Path(d["png"]).read_bytes()[:4] == b"\x89PNG"
        assert (await c.call_tool("audio_info", {"path": "missing.wav"})).isError
        assert (await c.call_tool("audio_info", {})).isError
    return {
        "protocol": hello.protocolVersion,
        "version": hello.serverInfo.version,
        "tools": names,
        "structured": True,
        "errors": True,
        "shutdown": True,
        "python": sys.version.split()[0],
    }


if __name__ == "__main__":
    report = asyncio.run(asyncio.wait_for(probe(), 90))
    (ROOT / "reports").mkdir(exist_ok=True)
    (ROOT / "reports/diagnostics.json").write_text(json.dumps(report, indent=2))
    print(report)
