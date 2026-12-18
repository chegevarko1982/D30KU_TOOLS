"""GSH-01 authoring only. No soundbank generation or MSFS package build."""

import hashlib
from tablet01_volume import bind_volume
import json
import os
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent
G = ROOT / ".astra/gsh01"
D = G / "design"
I = G / "integration"
S = ROOT / "Wwise03-CAL02"
P = ROOT / "Wwise03-GSH01"
C = I / "candidate"
SDK = ROOT / "Tu154M-v0.5.5-Full/SDK-Dev/SDKProject"
A = Path(
    "Actor-Mixer Hierarchy/AIRCRAFTS/AIRCRAFT_WWISEDATA/AIRCRAFT_PLAYER/D30KU_Tu154M.wwu"
)
FX = Path("Effects/D30KU_GSH_EQ.wwu")
changes = {
    A: "Actors.sandbox.wwu",
    FX: "D30KU_GSH_EQ.sandbox.wwu",
    Path("Stage/sound.xml"): "sound.sandbox.xml",
    Path(
        "Game Parameters/D30KU_Tu154M.wwu"
    ): "D30KU_Tu154M.game_parameters.sandbox.wwu",
}


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def load(p):
    return json.loads(p.read_text(encoding="utf-8-sig"))


def save(p, v):
    p.write_text(json.dumps(v, indent=2, ensure_ascii=False) + "\n", encoding="utf8")


def listing(p):
    return {
        str(x.relative_to(p)): sha(x)
        for x in p.rglob("*")
        if x.is_file()
        and ".cache" not in x.relative_to(p).parts
        and x.suffix.lower()
        in (".wwu", ".wproj", ".wfpproj", ".wav", ".mediaid", ".xml", ".txt")
    }


def verifyconsole(p):
    exe = Path(os.environ["WWISEROOT"]) / "Authoring/x64/Release/bin/WwiseConsole.exe"
    c = subprocess.run(
        [exe, "verify", p / "FlightSim.wproj"],
        capture_output=True,
        timeout=150,
        check=False,
    )
    lines = (c.stdout + c.stderr).decode(errors="replace").splitlines()
    warnings = Counter(
        v.replace(str(p), "ROOT") for v in lines if v.startswith("ProjectLoad")
    )
    print(
        "verify",
        p.name,
        c.returncode,
        Counter(v.split("\t")[2] for v in warnings.elements()),
        flush=True,
    )
    if c.returncode not in (0, 2):
        print(
            [
                l[:250]
                for l in lines
                if re.search("error|invalid", l, re.IGNORECASE)
                and not re.search("license|key|token", l, re.IGNORECASE)
            ][:6]
        )
        raise ValueError("Console verify failed")
    return warnings


def route_check(p):
    sys.path.insert(0, str(D))
    import generate as design
    from generate_fx import BYPASS, SHAPE, check_rtpc

    stage = ET.parse(p / "Stage/sound.xml").getroot()
    events = ET.parse(p / design.FILES["events"]).getroot()
    actors = ET.parse(p / A).getroot()
    game = ET.parse(p / design.FILES["parameters"])
    effects = ET.parse(p / FX)
    names = design.read_routes((S / "Stage/sound.xml").read_bytes())
    assert (
        bind_volume(design.bind_stage((S / "Stage/sound.xml").read_bytes(), names))
        == (p / "Stage/sound.xml").read_bytes()
    )
    records, shared = design.audit(stage, events, actors, names)
    targets = {e["target_id"] for e in records}
    assert (
        not shared
        and len(targets) == 47
        and len({e["sound_id"] for e in records}) == 164
    )
    parameter = game.find(".//GameParameter[@Name='D30KU_GSH_MODE']")
    assert parameter.get("ID") == design.PARAMETER_ID
    unit = game.find(".//WorkUnit").get("ID")
    properties = {
        e.get("Name"): float(e.get("Value"))
        for e in parameter.findall("./PropertyList/Property")
    }
    assert properties == {
        "InitialValue": 0,
        "Min": 0,
        "Max": 1,
        "RTPCRamping": 2,
        "FilterTimeUp": 0.18,
        "FilterTimeDown": 0.18,
    }
    effect = effects.find(".//Effect")
    assert effect.get("PluginID") == "105"
    assert {check_rtpc(node, SHAPE, unit) for node in effect.iter("RTPC")} == set(SHAPE)
    assert SHAPE == {
        "GainBand1": [(0, 0), (1, 1.5)],
        "GainBand2": [(0, 0), (1, -15)],
        "GainBand3": [(0, 0), (1, -7)],
        "OutputLevel": [(0, 0), (1, -4)],
    }
    assert BYPASS == [(0, 1), (0.002, 0), (1, 0)]
    actual = set()
    for node in actors.iter():
        ref = node.find("./ReferenceList/Reference[@Name='Effect0']/ObjectRef")
        if ref is None:
            continue
        assert ref.get("ID") == effect.get("ID") and ref.get(
            "WorkUnitID"
        ) == effects.find(".//WorkUnit").get("ID")
        assert (
            node.find("./PropertyList/Property[@Name='OverrideEffect']").get("Value")
            == "True"
        )
        assert (
            node.findtext(
                "./PropertyList/Property[@Name='BypassEffect0']/ValueList/Value"
            )
            == "True"
        )
        (bypass,) = [
            rt
            for rt in node.findall(
                "./ObjectLists/ObjectList[@Name='RTPC']/Reference/Local/RTPC"
            )
            if rt.find("./PropertyList/Property[@Value='BypassEffect0']") is not None
        ]
        check_rtpc(bypass, {"BypassEffect0": BYPASS}, unit)
        actual.add(node.get("ID"))
    assert targets == actual
    print("PASS 45 Inside events, 47 effects and bypasses, 164 exclusive sounds")


def check(p):
    route_check(p)
    before = load(I / "base.json")
    assert listing(S) == before
    expected = before | {str(f): sha(D / n) for f, n in changes.items()}
    expected[str(Path("Stage/sound.xml"))] = hashlib.sha256(
        bind_volume((D / changes[Path("Stage/sound.xml")]).read_bytes())
    ).hexdigest()
    actual = listing(p)
    assert expected == actual, [
        k for k in set(expected) | set(actual) if expected.get(k) != actual.get(k)
    ][:6]
    original = verifyconsole(S)
    revised = verifyconsole(p)
    if original != revised:
        print(
            "new diagnostics",
            sum((revised - original).values()),
            [
                v[:260]
                for v in revised - original
                if not re.search("license|token|key", v, re.IGNORECASE)
            ][:4],
        )
        raise ValueError("Unexpected diagnostics")
    assert listing(p) == expected and listing(S) == before
    assert (
        len(
            ET.parse(p / "Stage/sound.xml").findall(
                ".//WwiseRTPC[@LocalVar='D30KU_GSH_MODE']"
            )
        )
        == 45
    )
    assert len(ET.parse(p / A).findall(".//ObjectRef[@Name='D30KU_GSH_EQ']")) == 47
    save(
        I / "author.json",
        {
            "project": p.name,
            "files": len(actual),
            "warnings": sum(revised.values()),
            "added": 0,
            "sha": {str(f): sha(p / f) for f in changes},
        },
    )


def main(action):
    assert __debug__ and Path.cwd() == ROOT and ROOT == Path("F:/D30KU_TOOLS")
    if action == "prepare":
        assert not C.exists() and not P.exists() and not (I / "base.json").exists()
        for name, h in load(ROOT / ".astra/cal02/integration/verification.json")[
            "sha256"
        ].items():
            assert sha(S / name) == h
        assert not (S / FX).exists()
        files = listing(S)
        save(I / "base.json", files)
        C.mkdir()
        for name in files:
            t = C / name
            t.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(S / name, t)
        assert listing(C) == files
    if action in ("prepare", "refresh"):
        assert C.is_dir() and not P.exists()
        for d in S.rglob("*"):
            if d.is_dir() and ".cache" not in d.parts:
                (C / d.relative_to(S)).mkdir(exist_ok=True, parents=True)
        for f, n in changes.items():
            if f == Path("Stage/sound.xml"):
                (C / f).write_bytes(bind_volume((D / n).read_bytes()))
            else:
                shutil.copyfile(D / n, C / f)
        check(C)
    elif action == "promote":
        check(C)
        assert not P.exists()
        C.rename(P)
        check(P)
    elif action == "verify":
        check(P)
    else:
        raise ValueError(action)


if __name__ == "__main__":
    main(*sys.argv[1:])
