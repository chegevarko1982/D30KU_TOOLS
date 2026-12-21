"""Read-only GWwise v1.4.0 check for the Tu-154M startup RTPCs."""
import argparse
import asyncio
import hashlib
import json
import os
from pathlib import Path
import xml.etree.ElementTree as ET

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

SHA256 = "19f64cda1b43608bbdecf3eb2d27067320ec64fe422d7ba1625b60f8cfccc2ee"


async def probe(session, project, port):
    server = (await session.initialize()).serverInfo
    names = {t.name for t in (await session.list_tools()).tools}
    print(server.name, server.version, len(names), "tools")
    if not {"wwise_connect", "waapi_call"} <= names:
        raise ValueError("Missing connection or WAAPI tool")

    async def get(uri, args, fields=None):
        if uri not in ("ak.wwise.core.getInfo", "ak.wwise.core.object.get"):
            raise ValueError("Read-only probe")
        params = {"uri": uri, "args": args}
        if fields:
            params["options"] = {"return": fields}
        res = await session.call_tool("waapi_call", params)
        if res.isError:
            raise RuntimeError(f"Failed {uri}")
        data = json.loads(res.content[0].text.removeprefix(f"WAAPI_SUCCESS [{uri}]:").strip())
        if data.get("_truncated"):
            raise ValueError("Incomplete result, reduce query size")
        return data

    res = await session.call_tool("wwise_connect", {"host": "127.0.0.1", "port": port})
    if res.isError:
        raise RuntimeError("Cannot connect to Wwise")
    info = await get("ak.wwise.core.getInfo", {})
    print("Wwise", info["version"]["displayName"], info["version"]["build"])
    uri = "ak.wwise.core.object.get"
    current = await get(uri, {"from": {"ofType": ["Project"]}}, ["filePath"])
    if len(current["return"]) != 1 or Path(current["return"][0]["filePath"]).resolve() != project:
        raise ValueError("Unexpected project, check WAAPI port and active Wwise instance")
    unit, = (project.parent / "Actor-Mixer Hierarchy").rglob("D30KU_Tu154M.wwu")
    root = ET.parse(unit)
    suffixes = ("_inside_starter", "_inside_ignition", "_in_engine_body_idle",
                "_in_engine_body_idle_open")
    sounds = {x.get("ID"): x for x in root.iter("Sound") if x.get("Name", "").endswith(suffixes)}
    curves = {}
    for sound in sounds.values():
        for r in sound.iter("RTPC"):
            param = r.find("./ReferenceList/Reference[@Name='ControlInput']/ObjectRef")
            prop = r.find("./PropertyList/Property[@Name='PropertyName']")
            if param is None or prop is None or prop.get("Value") != "Volume":
                continue
            if param.get("Name").startswith(("SIMVAR_TURB_ENG_N2_", "SIMVAR_ENG_EGT_")):
                curves[r.get("ID")] = (param.get("ID"), r.find(".//Curve"))
    if len(sounds) != 12 or len(curves) != 15:
        raise ValueError("Unexpected local startup object set")
    for objects, fields in [(sounds, ["id", "name"]), (curves, ["id", "@ControlInput", "@Curve"])]:
        for i in range(0, len(objects), 3):
            ids = list(objects)[i:i+3]
            rows = (await get(uri, {"from": {"id": ids}}, fields))["return"]
            if sorted(x["id"] for x in rows) != sorted(ids):
                raise ValueError("Incomplete WAAPI read")
            for row in rows:
                key = row["id"]
                if key in sounds:
                    if sounds[key].get("Name") != row["name"]:
                        raise ValueError(f"Name mismatch {key}")
                    continue
                control, curve = curves[key]
                actual = row["@Curve"]
                if control != row["@ControlInput"]["id"] or curve.get("ID") != actual["id"]:
                    raise ValueError(f"Binding mismatch {key}")
                points = list(curve.iter("Point"))
                for p, q in zip(points, actual["points"], strict=True):
                    if (abs(float(p.findtext("XPos")) - q["x"]) > 0.0001
                            or abs(float(p.findtext("YPos")) - q["y"]) > 0.0001
                            or p.findtext("SegmentShape", "Linear") != q["shape"]):
                        raise ValueError(f"Curve mismatch {key}")
    print("PASS project path, 12 startup sounds and 15 volume curves")


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("exe", type=Path)
    parser.add_argument("project", type=Path)
    parser.add_argument("--port", type=int, default=8080)
    args = parser.parse_args()
    exe = args.exe.resolve(strict=True)
    project = args.project.resolve(strict=True)
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise ValueError("Expected the pinned Windows release of GWwise v1.4.0")
    params = StdioServerParameters(command=str(exe), cwd=str(exe.parent),
                                   args=["--wwise-host", "127.0.0.1", "--wwise-port", str(args.port)],
                                   env={"SYSTEMROOT": os.environ["SYSTEMROOT"]})
    async with stdio_client(params) as (r, w):
        async with ClientSession(r, w) as session:
            await asyncio.wait_for(probe(session, project, args.port), timeout=45)


if __name__ == "__main__":
    asyncio.run(main())
