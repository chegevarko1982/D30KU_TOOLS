"""Exercise the entire public catalog through a real STDIO client."""

import asyncio
import json
import os
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from scripts.diag import ENTRY, EXE, ROOT
from scripts.fixtures import generate


async def run():
    clips = generate(ROOT / "fixtures")
    tone = clips["440 Гц"]
    stereo = clips["stereo"]
    args = {
        "info": {"path": tone},
        "analyze": {"path": tone, "output_mode": "detailed"},
        "spectrogram": {"path": tone, "output_mode": "artifact_only"},
        "fft": {"path": stereo, "size": 48000},
        "harmonics": {"path": clips["series"]},
        "stereo": {"path": stereo},
        "spatial_compare": {"path": stereo, "other": clips["inverse"]},
        "compare": {"path": clips["white"], "other": clips["pink"]},
        "difference": {"path": clips["white"], "other": clips["white"]},
        "process": {"path": tone, "chain": [{"op": "gain", "db": -6}]},
        "layer": {"layers": [{"path": tone}, {"path": tone, "gain_db": -10}]},
        "trim": {"path": tone, "end": 0.5},
        "export": {"path": stereo, "fmt": "flac"},
        "loop": {"path": tone, "duration": 0.5, "candidates": 2},
        "loop_validate": {"path": clips["clean"]},
        "acoustic_transfer": {"distance_m": 2},
        "cabin_simulate": {"path": tone, "distance_m": 2},
        "provider_status": {},
        "listen": {"path": tone, "objective": "tones"},
        "ai_compare": {"paths": [tone, tone], "objective": "tones"},
    }
    env = dict(os.environ, TU154_AUDIO_NETWORK="0")
    server = StdioServerParameters(
        command=str(EXE), args=["-I", str(ENTRY)], cwd=ROOT.parent, env=env
    )
    checks = {}
    async with stdio_client(server) as (r, w), ClientSession(r, w) as c:
        await c.initialize()
        assert {t.name for t in (await c.list_tools()).tools} == {
            "audio_" + k for k in args
        }
        for name, params in args.items():
            reply = await c.call_tool("audio_" + name, params)
            if name in ("listen", "ai_compare"):
                assert reply.isError and "Network disabled" in reply.content[0].text
                checks[name] = "offline rejection"
                continue
            assert not reply.isError and reply.structuredContent, (name, reply.content)
            d = reply.structuredContent
            if name == "spectrogram":
                assert Path(d["report"]).exists()
            if name == "loop_validate":
                assert d["pass_boundary"]
            if name == "fft":
                assert abs(d["channels"][1]["peaks_hz_dbfs"][0][0] - 880) < 1
            if name == "acoustic_transfer":
                assert abs(d["spreading_db"] + 6.0206) < 0.0001
            checks[name] = "structured"
    (ROOT / "reports").mkdir(exist_ok=True)
    (ROOT / "reports/calls.json").write_text(json.dumps(checks, indent=2))


def test_all_tools():
    asyncio.run(asyncio.wait_for(run(), 180))
