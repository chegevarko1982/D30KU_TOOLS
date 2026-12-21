"""STDIO entry point and isolated one-shot worker."""

import asyncio
import contextlib
import hashlib
import importlib
import inspect
import json
import os
import sys
import typing
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE.parent))
os.environ.update(
    MPLBACKEND="Agg", MPLCONFIGDIR=str(ROOT / "logs/mpl"), OPENBLAS_NUM_THREADS="1"
)
from audio_mcp import __version__

MANIFEST = ROOT / "config/tools.json"
MODULES = (
    "analysis",
    "spectral",
    "processing",
    "loops",
    "comparison",
    "spatial",
    "acoustics",
    "providers",
)


def build(modules=MODULES):
    from pydantic import ConfigDict, create_model

    tools = {}
    for module in modules:
        m = importlib.import_module("audio_mcp." + module)
        for name, fn in inspect.getmembers(m, inspect.isfunction):
            if not name.startswith("audio_") or not fn.__module__.startswith(
                m.__name__
            ):
                continue
            hints = typing.get_type_hints(fn)
            fields = {
                k: (
                    hints[k],
                    p.default if p.default != inspect.Parameter.empty else ...,
                )
                for k, p in inspect.signature(fn).parameters.items()
            }
            fields["output_mode"] = (
                typing.Literal["summary", "detailed", "artifact_only"],
                "summary",
            )
            schema = create_model(
                name, __config__=ConfigDict(extra="forbid"), **fields
            ).model_json_schema()
            tools[name] = {
                "module": module,
                "description": inspect.getdoc(fn),
                "inputSchema": schema,
            }
    return tools


def execute(name, args):
    import numpy as np

    from audio_mcp.audio_io import OUTPUT, artifact, source

    spec = json.loads(MANIFEST.read_text("utf8"))[name]
    fn = getattr(importlib.import_module("audio_mcp." + spec["module"]), name)
    mode = args.pop("output_mode", "summary")
    cache = None
    if spec["module"] in ("analysis", "spectral"):
        p = source(args["path"])
        s = p.stat()
        key = [
            __version__,
            name,
            str(p),
            s.st_size,
            s.st_mtime_ns,
            args,
            Path(inspect.getfile(fn)).stat().st_mtime_ns,
            str(OUTPUT),
        ]
        digest = hashlib.sha256(json.dumps(key, sort_keys=True).encode()).hexdigest()
        cache = ROOT / "logs" / (digest + ".json")
        if cache.exists():
            try:
                record = json.loads(cache.read_text("utf8"))
                if all(Path(f).is_file() for f in record["files"]):
                    return record["responses"][mode] | {"cached": True}
            except (ValueError, KeyError, OSError):
                pass
    result = fn(**args)
    raw = json.dumps(
        result,
        ensure_ascii=False,
        allow_nan=False,
        default=lambda v: (
            v.tolist() if isinstance(v, (np.ndarray, np.generic)) else str(v)
        ),
    )
    full = json.loads(raw)
    files = []

    def collect(v):
        if isinstance(v, dict):
            for value in v.values():
                collect(value)
        elif isinstance(v, list):
            for value in v:
                collect(value)
        elif isinstance(v, str) and v.startswith(str(OUTPUT)):
            files.append(v)

    collect(full)
    responses = {"summary": full, "detailed": full}
    if cache or mode == "artifact_only" or len(raw) > 5500:
        report = artifact(name, "json")
        report.write_text(raw, encoding="utf8")
        files.append(str(report))
        small = {"report": str(report), "artifacts": files[:24]}
        responses["artifact_only"] = small
        for opt, limit in (("summary", 5500), ("detailed", 18000)):
            if len(raw) > limit:
                brief = dict(small)
                for k, v in full.items():
                    if (
                        len(json.dumps(v)) < 1200
                        and len(json.dumps(brief)) + len(json.dumps(v)) < limit
                    ):
                        brief[k] = v
                responses[opt] = brief
            else:
                responses[opt] = full | {"full_report": str(report)}
    if cache:
        cache.parent.mkdir(exist_ok=True)
        temp = cache.with_suffix(f".{os.getpid()}.tmp")
        temp.write_text(
            json.dumps({"files": files, "responses": responses}), encoding="utf8"
        )
        temp.replace(cache)
    return responses[mode]


def worker():
    try:
        name, args = json.loads(sys.stdin.buffer.read())
        with contextlib.redirect_stdout(sys.stderr):
            data = execute(name, args)
        print(json.dumps({"result": data}, allow_nan=False))
    except Exception as e:  # noqa: BLE001 - sanitize every worker failure at the protocol boundary
        msg = (
            str(e)[:320]
            if isinstance(e, (ValueError, TypeError, FileNotFoundError, ImportError))
            else type(e).__name__
        )
        for k, v in os.environ.items():
            if v and any(s in k.upper() for s in ("KEY", "TOKEN", "SECRET")):
                msg = msg.replace(v, "[redacted]")
        print(json.dumps({"error": msg}))


async def main():
    import anyio
    from mcp.server import Server
    from mcp.server.stdio import stdio_server
    from mcp.types import Tool

    server = Server("tu154_audio", version=__version__)
    manifest = json.loads(MANIFEST.read_text("utf8"))
    slots = asyncio.Semaphore(2)

    @server.list_tools()
    async def tools():
        return [
            Tool(name=n, description=s["description"], inputSchema=s["inputSchema"])
            for n, s in manifest.items()
        ]

    @server.call_tool()
    async def call(name, arguments):
        payload = json.dumps([name, arguments], allow_nan=False).encode()
        if name not in manifest or len(payload) > 131072:
            raise ValueError("Invalid tool or request too large")
        async with slots:
            proc = await asyncio.create_subprocess_exec(
                sys.executable,
                "-I",
                str(Path(__file__).resolve()),
                "worker",
                cwd=ROOT,
                stdin=-1,
                stdout=-1,
                stderr=-3,
            )
            try:
                out, _ = await asyncio.wait_for(proc.communicate(payload), 120)
            except TimeoutError:
                raise ValueError("Operation exceeded 120 s")
            finally:
                if proc.returncode is None:
                    with anyio.CancelScope(shield=True):
                        with contextlib.suppress(ProcessLookupError):
                            proc.kill()
                        await proc.wait()
            if proc.returncode:
                raise ValueError("Audio worker failed; check dependencies")
            data = json.loads(out)
            if "error" in data:
                raise ValueError(data["error"])
            return data["result"]

    async with stdio_server() as (r, w):
        await server.run(r, w, server.create_initialization_options())


if __name__ == "__main__":
    if sys.argv[1:] == ["worker"]:
        worker()
    elif sys.argv[1:2] == ["build"]:
        MANIFEST.write_text(
            json.dumps(build(sys.argv[2:] or MODULES), indent=2) + "\n", encoding="utf8"
        )
    else:
        asyncio.run(main())
