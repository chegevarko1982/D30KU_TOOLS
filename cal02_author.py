"""CAL-02 authoring only. No package writes or soundbank generation.

python -B cal02_author.py candidate | verify | promote
"""

import copy
import hashlib
import json
import os
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
from scipy.io import wavfile

import bleed01_preview as bleed
import cal01_audit as audit
from cal01_d import APPROVED
from cal02_media import WARNINGS, media
from space04_author import (
    AM,
    ATT,
    CUT,
    EV,
    GP,
    IDS,
    MODEL,
    PREFIX,
    PROJECT,
    SOUND,
    append,
    b,
    g,
    render,
    replace_node,
)

ROOT = Path(__file__).resolve().parent
OUT = ROOT / ".astra/cal02/integration"
DST = ROOT / "Wwise03-CAL02"
FILES = (AM, EV, ATT, GP, IDS, SOUND)
ORIG = Path("Originals/SFX")
CR = "D30KU_CAL02_TAS"
FLOW = "D30KU_CAL02_FLOW"
WARN = "D30KU_CAL02_WARNING_TEST"
REV = {i: f"D30KU_CAL02_REVERSE_{i}" for i in [1, 3]}
BUS = "miscellaneous_inside_generic"
CUTVAR = "T154SND_master_cut"
trim = [(0, 0), (250, 0), (300, -1), (345, -4), (390, -7), (420, -8), (600, -8)]
dual = [(0, 0), (9.99, 0), (10, -3.0103), (101, -3.0103), (101.01, 0), (120, 0)]
flow = [(0, -200), (0.002, -53.9794), (0.005, -46.0206)] + [
    (i / 100, 20 * np.log10(i / 100)) for i in range(1, 101)
]


def sha(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def save(name, data):
    (OUT / name).write_text(
        json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8"
    )


def get(name):
    return json.loads((OUT / name).read_text(encoding="utf-8"))


def stage_block(x):
    ET.indent(x, space="  ", level=2)
    return ET.tostring(x, encoding="utf-8").strip().replace(b"\n", b"\r\n")


def one(tree, path):
    (x,) = tree.findall(path)
    return x


def addparam(node, key, kind, source, units=None, index=None):
    a = {kind: source, "RTPCName": key}
    if units:
        a["Units"] = units
    if index:
        a["Index"] = str(index)
    ET.SubElement(node, "WwiseRTPC", a)


def checkbase():
    before = json.loads((ROOT / ".astra/wwise01/before.json").read_text())
    for name, h in before.items():
        p = ROOT / name
        if p.is_relative_to(PROJECT) or p == bleed.SDK / "D30KU_Tu154M.PC.PCK":
            assert sha(p) == h, name
    assert sha(PROJECT / ATT) == APPROVED
    assert __debug__
    assert (
        subprocess.run(
            ["git", "check-ignore", "-q", "Wwise03-CAL02/FlightSim.wproj"],
            cwd=ROOT,
            check=False,
        ).returncode
        == 0
    )


def prepare(dst):
    assert dst.parent == OUT
    checkbase()
    dst.mkdir(parents=True, exist_ok=False)
    for p in PROJECT.rglob("*"):
        if p.is_dir():
            (dst / p.relative_to(PROJECT)).mkdir(exist_ok=True, parents=True)
            continue
        if not p.is_file() or p.suffix.lower() not in {
            ".wwu",
            ".wproj",
            ".wfpproj",
            ".wav",
            ".mediaid",
            ".xml",
            ".txt",
        }:
            continue
        rel = p.relative_to(PROJECT)
        target = dst / rel
        target.parent.mkdir(exist_ok=True, parents=True)
        shutil.copy2(p, target)
        assert sha(p) == sha(target)
    assert (dst / "FlightSim.wproj").exists()
    assert (dst / MODEL).exists()


import re


def repair(raw):
    return re.sub(rb"(<CurveUsageInfo [^<>]*?)>\s*</CurveUsageInfo>", rb"\1 />", raw)


def generate(dst):
    assert dst.parent == OUT
    am, ev, att, gp, ids, stage = [ET.parse(PROJECT / f) for f in FILES]
    raw = {f: (PROJECT / f).read_bytes() for f in FILES}
    alloc = b.IdAllocator(
        {n.get("ShortID") for tree in (am, ev, att, gp) for n in tree.iter()}
        | {n.get("ID") for n in ids.iter("MediaID")}
        | set((PROJECT / "structureIDs.txt").read_text().split())
        | set((PROJECT / "mediaIDs.txt").read_text().split())
    )
    alloc.next_short = 148000000
    sid = alloc.alloc_short_id
    guid = b.guid_seq

    def category(cat, tag):
        return {
            x.name: x for x in audit.read_units(PROJECT, cat)[0] if x.node.tag in tag
        }

    buses = category("Master-Mixer Hierarchy", ("Bus", "AuxBus"))
    dop = category("Game Parameters", ("GameParameter",))["ENV_DOPPLERCENTS"]
    ref = buses["reflections"]
    newparams = []
    params = {x.get("Name"): x.get("ID") for x in gp.iter("GameParameter")}
    for k, (name, hi, time) in enumerate(
        [
            (CR, 600, 0.2),
            (FLOW, 1, 0.1),
            (REV[1], 120, 0.05),
            (REV[3], 120, 0.05),
            (WARN, 1, 0.2),
        ]
    ):
        params[name] = guid(0xF200, k + 1)
        obj = ET.Element("GameParameter", Name=name, ID=params[name])
        pl = ET.SubElement(obj, "PropertyList")
        for key, val in [("Min", 0), ("Max", hi), ("InitialValue", 0)]:
            ET.SubElement(pl, "Property", Name=key, Type="Real64", Value=str(val))
        if time:
            template = one(gp, ".//GameParameter[@Name='D30KU_WINDOW_TAS']")
            for key in ("RTPCRamping", "FilterTimeUp", "FilterTimeDown"):
                prop = copy.deepcopy(one(template, f".//Property[@Name='{key}']"))
                if key != "RTPCRamping":
                    prop.set("Value", str(time))
                pl.append(prop)
        newparams.append(obj)
    raw[GP] = append(raw[GP], newparams)

    def rtpc(obj, uid, param, pts):
        ol = obj.find("./ObjectLists/ObjectList[@Name='RTPC']")
        if ol is None:
            lists = obj.find("ObjectLists")
            if lists is None:
                lists = ET.SubElement(obj, "ObjectLists")
            ol = ET.SubElement(lists, "ObjectList", Name="RTPC")
        pitch = param == dop.name
        ctrl = b.make_rtpc_element(
            guid(uid, 1),
            sid(),
            "Pitch" if pitch else "Volume",
            param,
            dop.id if pitch else params[param],
            guid(uid, 2),
            pts,
        )
        if pitch:
            ctrl.find(".//ObjectRef").set("WorkUnitID", dop.unit)
        ET.SubElement(ET.SubElement(ol, "Reference"), "Local").append(ctrl)

    def replace_stage(key, items, field="WwiseEvent"):
        nonlocal raw
        raw[SOUND] = replace_node(
            raw[SOUND],
            f'{field}="{key}"'.encode(),
            b"Sound",
            lambda old: b"\r\n    ".join(stage_block(x) for x in items),
        )

    def route(name):
        return copy.deepcopy(one(stage, f".//Sound[@WwiseEvent='{name}']"))

    def edit_sound(name, fn):
        raw[AM] = replace_node(
            raw[AM],
            f'<Sound Name="{name}"'.encode(),
            b"Sound",
            lambda x: render(fn(x), 6),
        )

    # Add the trim just once per parent, never to its 112 individual children.
    for i in (1, 2, 3):
        name = f"e{i}_inside_continuous"
        obj = one(am, f".//BlendContainer[@Name='d30_{name}']")
        rtpc(obj, 0xF210 + i, CR, trim)
        # Preserve the complete nested ChildrenList byte for byte.
        marker = f'<BlendContainer Name="d30_{name}"'.encode()
        assert raw[AM].count(marker) == 1
        ol = obj.find("./ObjectLists/ObjectList[@Name='RTPC']")
        rid = ol.find("./Reference/Local/RTPC").get("ID")
        pos = raw[AM].index(
            b"</ObjectList>", raw[AM].index(f'<RTPC Name="" ID="{rid}"'.encode())
        )
        raw[AM] = (
            raw[AM][:pos]
            + b"\t"
            + render(ol[-1], 9)
            + b"\r\n"
            + b"\t" * 8
            + raw[AM][pos:]
        )
        s = route(name)
        addparam(s, CR, "SimVar", "AIRSPEED TRUE", "knots")
        replace_stage(name, [s])
    # One shared Doppler RTPC, one Early Reflections send per external source.
    targets = [
        x.get("Name")
        for e in ev.iter("Event")
        if "_combustion_motor_" in e.get("Name")
        for x in e.findall(".//Reference[@Name='Target']/ObjectRef")
    ]
    assert len(set(targets)) == len(targets) == 35
    for j, name in enumerate(targets):

        def exterior(x, j=j):
            assert not x.findall(".//ObjectRef[@Name='ENV_DOPPLERCENTS']")
            rtpc(x, 0xF220 + j, dop.name, [(-4800, -4800), (0, 0), (4800, 4800)])
            pl = x.find("PropertyList")
            ET.SubElement(
                pl,
                "Property",
                Name="OverrideEarlyReflections",
                Type="bool",
                Value="True",
            )
            p = ET.SubElement(pl, "Property", Name="ReflectionsVolume", Type="Real64")
            ET.SubElement(ET.SubElement(p, "ValueList"), "Value").text = "-10"
            link = ET.SubElement(
                x.find("ReferenceList"), "Reference", Name="ReflectionsAuxSend"
            )
            ET.SubElement(
                link, "ObjectRef", Name=ref.name, ID=ref.id, WorkUnitID=ref.unit
            )
            return x

        edit_sound(name, exterior)

    def rev_route(i):
        s = route("eng1_reverse_inside")
        s.attrib.update(
            WwiseEvent=f"eng{i}_reverse_inside",
            SimVar=f"TURB ENG REVERSE NOZZLE PERCENT:{i}",
            PositionX=route(f"eng{i}_reverse_outside").get("PositionX"),
        )
        s.find("WwiseRTPC").attrib.update(
            Index=str(i), RTPCName=f"D30KU_MOTOR_AUX_N1_{i}"
        )
        addparam(
            s, REV[4 - i], "SimVar", "TURB ENG REVERSE NOZZLE PERCENT", "percent", 4 - i
        )
        return s

    def reverse(x):
        rtpc(x, 0xF250, REV[3], dual)
        return x

    edit_sound("motor_aux_eng1_reverse_inside", reverse)
    replace_stage("eng1_reverse_inside", [rev_route(1), rev_route(3)])
    profiles = {}
    atten = []

    def profile(reach, spread, limit):
        key = (reach, spread, limit)
        if key in profiles:
            return profiles[key]
        j = len(profiles)
        uid = 0xF260 + j
        x = copy.deepcopy(one(att, ".//Attenuation[@Name='e04_near']"))
        x.attrib.update(Name="cal02_space_" + str(j), ID=guid(uid, 1), ShortID=sid())
        x.find(".//Property[@Name='RadiusMax']").set("Value", str(limit))
        points = (
            [(0, 0), (reach, 0)]
            + [
                (t, 20 * np.log10(reach / t))
                for t in np.linspace(reach, limit - 1, 24)[1:]
            ]
            + [(limit, -200)]
        )
        for k, (curve, pts) in enumerate(
            [("VolumeDry", points), ("Spread", [(0, spread), (limit, spread)])]
        ):
            c = one(x, f".//Curve[@Name='{curve}']")
            c.set("ID", guid(uid, k + 2))
            pl = c.find("PointList")
            pl.clear()
            for n, (distance, level) in enumerate(pts):
                pt = ET.SubElement(pl, "Point")
                ET.SubElement(pt, "XPos").text = f"{distance:.7g}"
                ET.SubElement(pt, "YPos").text = f"{level:.7g}"
                ET.SubElement(pt, "Flags").text = (
                    "5" if n == 0 else "37" if n == len(pts) - 1 else "0"
                )
                if n < len(pts) - 1:
                    ET.SubElement(pt, "SegmentShape").text = "Linear"
        atten.append(x)
        profiles[key] = x
        return x

    sounds = []
    events = []
    entries = []
    notes = {}

    def add(name, samples, bus, pr, controls, loop=True, volume=0):
        uid = 0xF280 + len(sounds)
        path = ORIG / (name + ".wav")
        assert not (PROJECT / path).exists()
        sr, data = samples
        assert data.dtype == np.int16 and data.ndim == 1
        if not (dst / path).exists():
            wavfile.write(dst / path, sr, data)
        assert np.array_equal(wavfile.read(dst / path)[1], data)
        target = buses[bus]
        specs = [("Volume", k, params[k], pts) for k, pts in controls]
        obj = b.make_sound_element(
            alloc,
            name,
            path.name,
            guid(uid, 1),
            sid(),
            guid(uid, 2),
            volume,
            (target.name, target.id, target.unit),
            loop,
            specs,
            uid,
            override_positioning=pr is not None,
        )
        if pr is not None:
            obj.find(".//Reference[@Name='Attenuation']/ObjectRef").attrib.update(
                Name=pr.get("Name"),
                ID=pr.get("ID"),
                WorkUnitID=att.find(".//WorkUnit").get("ID"),
            )
        else:
            pl = obj.find("PropertyList")
            ET.SubElement(
                pl, "Property", Name="OverridePositioning", Type="bool", Value="True"
            )
            ET.SubElement(
                pl, "Property", Name="3DSpatialization", Type="int16", Value="0"
            )
            ET.SubElement(
                pl, "Property", Name="OverridePriority", Type="bool", Value="True"
            )
            ET.SubElement(pl, "Property", Name="Priority", Type="int16", Value="90")
        if loop:
            g.limit(obj)
        event = copy.deepcopy(one(ev, f".//Event[@Name='{PREFIX}eng1_reverse_inside']"))
        event.attrib.update(Name=PREFIX + name, ID=guid(uid, 3))
        action = one(event, ".//Action")
        action.attrib.update(ID=guid(uid, 4), ShortID=sid())
        action.find(".//Property[@Name='FadeTime']").set(
            "Value",
            "0" if not loop else ".045" if name == "eng3_reverse_inside" else ".12",
        )
        action.find(".//Reference[@Name='Target']/ObjectRef").attrib.update(
            Name=name, ID=obj.get("ID")
        )
        events.append(event)
        sounds.append(render(obj, 6))
        entry = ET.Element("File", Name=path.name)
        ET.SubElement(
            ET.SubElement(entry, "WObject", ID=guid(uid, 2)), "MediaID", ID=sid()
        )
        ET.indent(entry, space="  ", level=4)
        entries.append(ET.tostring(entry, encoding="utf-8").replace(b"\n", b"\r\n"))
        notes[name] = {"rate": sr, "frames": len(data), "sha256": sha(dst / path)}

    samples, calibration = media()
    old = one(am, ".//Sound[@Name='motor_aux_eng1_reverse_inside']")
    n1 = [
        (float(p.findtext("XPos")), float(p.findtext("YPos")))
        for p in old.iter("Point")
    ]
    add(
        "eng3_reverse_inside",
        samples.pop("eng3_reverse_inside"),
        "engine_inside",
        one(att, ".//Attenuation[@Name='motor_attenuation_4']"),
        [("D30KU_MOTOR_AUX_N1_3", n1), (REV[1], dual)],
    )
    cut = (CUT, [(0, 0), (1, -200)])
    for name in WARNINGS:
        legacy = "t154_s_" + name
        s = copy.deepcopy(one(stage, f".//Sound[@FileName='{legacy}']"))
        assert s.get("Continuous") == "false" and s.get("ViewPoint") == "Inside"
        s.remove(one(s, "VolumeCurve[@LocalVar='T154SND_master_cut']"))
        assert len(s) == 0
        del s.attrib["FileName"]
        evname = "cal02_warn_" + name
        s.attrib.update(WwiseData="true", WwiseEvent=evname)
        addparam(s, CUT, "LocalVar", CUTVAR)
        addparam(s, WARN, "LocalVar", WARN)
        replace_stage(legacy, [s], "FileName")
        add(
            evname,
            samples.pop(name),
            "warning_inside_generic",
            None,
            [cut, (WARN, [(0, 0), (1, calibration[name])])],
            False,
        )
    routes = []
    for name, (audio, xyz, spread, reach, limit) in samples.items():
        reo = name.startswith("cal02_reo")
        s = ET.Element(
            "Sound",
            WwiseData="true",
            WwiseEvent=name,
            LocalVar="T154SND_inverters_LP" if reo else "T154SND_air_cond_LP",
            Continuous="true",
            ViewPoint="Inside",
            FadeOutType="1",
            FadeOutTime="0.25",
        )
        for axis, v in zip("XYZ", xyz):
            s.set("Position" + axis, str(v))
        ET.SubElement(s, "Range", LowerBound="0.5", UpperBound="1.5")
        addparam(s, CUT, "LocalVar", CUTVAR)
        controls = [cut]
        if not reo:
            addparam(s, FLOW, "LocalVar", "T154SND_air_cond_G")
            controls.append((FLOW, flow))
        routes.append(s)
        add(name, audio, BUS, profile(reach, round(spread * 100), limit), controls)
    replace_stage("t154_s_air_noise", routes, "FileName")
    raw[EV] = append(raw[EV], events)
    raw[ATT] = append(raw[ATT], atten)
    for f, marker, pad, items in [
        (
            AM,
            b"\t" * 5 + b"</ChildrenList>\r\n" + b"\t" * 4 + b"</ActorMixer>",
            b"\t" * 6,
            sounds,
        ),
        (IDS, b"      </Language>\r\n    </MediaIDs>", b" " * 8, entries),
    ]:
        assert raw[f].count(marker) == 1
        raw[f] = raw[f].replace(
            marker, b"".join(pad + item + b"\r\n" for item in items) + marker
        )
    # Wwise 2022 refuses whitespace-only CurveUsageInfo with no curve.
    raw[ATT] = repair(raw[ATT])
    for f, data in raw.items():
        ET.fromstring(data)
        (dst / f).write_bytes(data)
    save("media.json", notes)
    save("warning-gains.json", calibration)


def console(p):
    from collections import Counter

    exe = Path(os.environ["WWISEROOT"]) / "Authoring/x64/Release/bin/WwiseConsole.exe"
    proc = subprocess.run(
        [exe, "verify", p / "FlightSim.wproj"],
        capture_output=True,
        timeout=120,
        check=False,
    )
    assert proc.returncode in (0, 2), ("WwiseConsole verify failed", proc.returncode)
    lines = (proc.stdout + proc.stderr).decode(errors="replace").splitlines()
    return Counter(
        x.replace(str(p), "ROOT") for x in lines if x.startswith("ProjectLoad")
    )


def verify(p):
    from collections import Counter

    import cal01_flight as flight
    import wwise01_snapshot as snap

    checkbase()
    old = json.loads((ROOT / ".astra/wwise01/before.json").read_text())
    now = snap.snapshot()
    assert all(now.get(k) == v for k, v in old.items())
    for f in PROJECT.rglob("*"):
        rel = f.relative_to(PROJECT)
        if (
            f.is_file()
            and rel not in FILES
            and f.suffix.lower()
            in {".wwu", ".wproj", ".wfpproj", ".wav", ".mediaid", ".xml", ".txt"}
        ):
            assert sha(f) == sha(p / rel), rel
    z = audit.audit(p)
    assert [len(x) for x in z[:7]] == [95, 211, 378, 315, 283, 5, 0]
    am, ev, att, gp, ids, stage = [ET.parse(p / f) for f in FILES]

    def counts(trees, key):
        return Counter(
            o.get(key)
            for t in trees
            for o in t.iter()
            if o.get(key)
            and o.tag not in ("ObjectRef", "ActiveSource", "WObject", "WwiseDocument")
        )

    for key in ["ID", "ShortID"]:
        previous = counts([ET.parse(PROJECT / f) for f in FILES[:5]], key)
        current = counts([am, ev, att, gp, ids], key)
        assert not previous - current
        assert all(current[k] == 1 for k in current - previous)
    for param, num in [(CR, 3), (FLOW, 12), (WARN, 5), (REV[1], 1), (REV[3], 1)]:
        uid = one(gp, f".//GameParameter[@Name='{param}']").get("ID")
        assert len(am.findall(f".//ObjectRef[@ID='{uid}']")) == num
        assert len(stage.findall(f".//WwiseRTPC[@RTPCName='{param}']")) == num
    assert len(am.findall(".//ObjectRef[@Name='ENV_DOPPLERCENTS']")) == 35
    assert len(am.findall(".//Reference[@Name='ReflectionsAuxSend']")) == 35
    notes = get("media.json")
    assert len(notes) == 20
    for name, v in notes.items():
        path = p / ORIG / (name + ".wav")
        assert sha(path) == v["sha256"]
        s = one(am, f".//Sound[@Name='{name}']")
        assert one(
            ev, f".//Event[@Name='{PREFIX}{name}']//Reference[@Name='Target']/ObjectRef"
        ).get("ID") == s.get("ID")
        assert (
            one(stage, f".//Sound[@WwiseEvent='{name}']").get("ViewPoint") == "Inside"
        )
        assert one(ids, f".//File[@Name='{name}.wav']/WObject").get("ID") == one(
            s, ".//AudioFileSource"
        ).get("ID")
    original = flight.Flight()
    flight.PROJECT = p
    try:
        candidate = flight.Flight()
    finally:
        flight.PROJECT = PROJECT
    results = {}
    for speed, door, db in [(250, 0, 0), (440, 0, -8), (440, 1, -8)]:
        for obj in [original, candidate]:
            obj._controls["D30KU_COCKPIT_DOOR"] = door
            obj._controls[CR] = speed
        (x, _), (y, _) = [
            obj.render(bleed.CAM["Captain"]["xyz_m"], 1)
            for obj in [original, candidate]
        ]
        results[f"{speed}/{door}"] = float(
            20 * np.log10(np.linalg.norm(y) / np.linalg.norm(x))
        )
        assert np.allclose(y, x * 10 ** (db / 20), atol=1e-7), results
    control = OUT / "control"
    if not control.exists():
        prepare(control)
        f = control / ATT
        f.write_bytes(repair(f.read_bytes()))
    assert (control / ATT).read_bytes() == repair((PROJECT / ATT).read_bytes())
    before = console(control)
    after = console(p)
    assert before == after, ("changed diagnostics", sum((after - before).values()))
    warnings = Counter(k.split("\t")[2] for k in after.elements())
    report = {
        "project": p.name,
        "protected": len(old),
        "engine_db": results,
        "warnings": warnings,
        "added_warnings": 0,
        "inventory": [len(x) for x in z[:7]],
        "sha256": {str(f): sha(p / f) for f in FILES},
    }
    if (OUT / "verification.json").exists():
        assert report["sha256"] == get("verification.json")["sha256"]
    save("verification.json", report)
    print(report)


if __name__ == "__main__":
    if not __debug__ or Path.cwd() != ROOT:
        raise SystemExit("Run from project root without -O")
    src = OUT / "candidate"
    (action,) = sys.argv[1:]
    if action == "candidate":
        prepare(src)
        generate(src)
        verify(src)
    elif action == "verify":
        verify(DST if DST.exists() else src)
    elif action == "promote":
        assert not DST.exists()
        verify(src)
        shutil.copytree(src, DST, ignore=shutil.ignore_patterns("*.validationcache"))
        verify(DST)
    else:
        raise SystemExit("candidate | verify | promote")
