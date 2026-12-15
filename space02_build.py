"""Build and optionally promote SPACE-02 (cabin-to-tail 3D spatialization for Engines, APU, GPU).

Derived cleanly from promoted ACCEL-02 (Wwise03-R1B-Long2x, 76/200 media).
Zero WAV mutations: pure Wwise Attenuation ShareSets (45 m), split air/body/APU/GPU
positioning, Flight Engineer seat gain compensation (~0.00 dB delta), and exact
sound.xml emitter coordinates.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import shutil
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Dict, List, Sequence, Tuple

import psy01 as p
import wwise02_build as b

ROOT = p.root
ACTIVE = ROOT / "Wwise03-R1B-Long2x"
HISTORY = ROOT / "Long2x-Rollback"
ARCHIVE_ACCEL02 = HISTORY / "Wwise03-R1B-Long2x-ACCEL02"

AM_REL = Path("Actor-Mixer Hierarchy/AIRCRAFTS/AIRCRAFT_WWISEDATA/AIRCRAFT_PLAYER/D30KU_Tu154M.wwu")
GP_REL = Path("Game Parameters/D30KU_Tu154M.wwu")
ATT_REL = Path("Attenuations/D30KU_Tu154M.wwu")
META_REL = Path("GeneratedSoundBanks/Windows/D30KU_Tu154M.xml")
PCK_NAME = "D30KU_Tu154M.PC.PCK"
MEDIA_COUNT = 76

# Verified ACCEL-02 baseline SHA256 hashes (promoted in Wwise03-R1B-Long2x)
ACCEL02_HASHES = {
    AM_REL: "990488915b82693b6be8833e713ffccd68ef4f64731dda62c80403e77108e618",
    GP_REL: "4da70352e9edacac68a7c4ba9a2c6c12ca706a395c6ede1025089d3b237935d6",
    Path("FlightSim.mediaid"): "569279878920d4ff7483053cc551b13d774d775e9ae76c16562e99c566239703",
    Path("Stage/sound.xml"): "a899f2d475c98659893492064e85bc39c8db263ed6c053f4fa93ac4df4e90ccc",
    Path("Stage/" + PCK_NAME): "d5e40fb93949f1a9a0e0e84e1f8cfdb3e5c1c44d8d2f85e047428f039d4fdda2",
}

ATT_WU_ID = "{B1E1A000-304B-4154-8001-000000000001}"
RADIUS_MAX = 45.0

# Flight Engineer eyepoint in MSFS sound.xml coordinates (+X right, +Y up, +Z forward)
# Matches GPU_V3_geometry.json Flight_Engineer eye_m [-0.0127, 0.7595, 18.1888] (glTF +X left)
FE_POS = (0.0, 0.76, 18.19)

EMITTER_POSITIONS = {
    "e1_inside_continuous": (-3.0, 0.5, -13.6),
    "e2_inside_continuous": (0.0, 0.5, -18.2),
    "e3_inside_continuous": (3.0, 0.5, -13.6),
    "apu_inside_rpm": (0.0, 0.0, -19.5),
    "gpu_v4_inside": (1.72, -2.98, 19.22),
    "gpu_v4_ramp_up_inside": (1.72, -2.98, 19.22),
    "gpu_v4_ramp_down_inside": (1.72, -2.98, 19.22),
}


def dist3(a: Tuple[float, float, float], c: Tuple[float, float, float]) -> float:
    return math.sqrt((a[0] - c[0]) ** 2 + (a[1] - c[1]) ** 2 + (a[2] - c[2]) ** 2)


D_FE_E13 = round(dist3(FE_POS, EMITTER_POSITIONS["e1_inside_continuous"]), 2)  # 31.93 m
D_FE_E2 = round(dist3(FE_POS, EMITTER_POSITIONS["e2_inside_continuous"]), 2)   # 36.39 m
D_FE_APU = round(dist3(FE_POS, EMITTER_POSITIONS["apu_inside_rpm"]), 2)        # 37.70 m
D_FE_GPU = round(dist3(FE_POS, EMITTER_POSITIONS["gpu_v4_inside"]), 2)         # 4.24 m

# Custom SPACE-02 Attenuation ShareSets (all Linear segments for exact Wwise/offline parity)
SHARESETS = [
    {
        "name": "d30ku_inside_eng_air_45m",
        "prefix": 0xA301,
        "radius_max": RADIUS_MAX,
        "volume_dry": [
            (0.0, 0.0), (4.0, 0.0), (8.0, -1.8), (16.0, -4.6),
            (24.0, -6.8), (D_FE_E13, -8.5), (D_FE_E2, -9.5), (45.0, -10.0),
        ],
        "lpf": [
            (0.0, 0.0), (5.0, 0.0), (16.0, 7.0), (D_FE_E13, 14.0),
            (D_FE_E2, 16.0), (45.0, 18.0),
        ],
        "spread": [
            (0.0, 28.0), (5.0, 28.0), (16.0, 46.0), (32.0, 65.0), (45.0, 65.0),
        ],
    },
    {
        "name": "d30ku_inside_eng_body_45m",
        "prefix": 0xA302,
        "radius_max": RADIUS_MAX,
        "volume_dry": [
            (0.0, 0.0), (4.0, 0.0), (8.0, -0.9), (16.0, -2.4),
            (24.0, -3.6), (D_FE_E13, -4.5), (D_FE_E2, -5.0), (45.0, -5.5),
        ],
        "lpf": [
            (0.0, 0.0), (5.0, 0.0), (16.0, 4.0), (32.0, 8.0),
            (D_FE_E2, 9.0), (45.0, 10.0),
        ],
        "spread": [
            (0.0, 40.0), (5.0, 40.0), (16.0, 58.0), (32.0, 75.0), (45.0, 75.0),
        ],
    },
    {
        "name": "d30ku_inside_apu_45m",
        "prefix": 0xA303,
        "radius_max": RADIUS_MAX,
        "volume_dry": [
            (0.0, 0.0), (5.0, 0.0), (10.0, -2.0), (18.0, -5.0),
            (28.0, -7.8), (D_FE_APU, -10.0), (45.0, -11.0),
        ],
        "lpf": [
            (0.0, 0.0), (5.0, 0.0), (18.0, 9.0), (D_FE_APU, 18.0), (45.0, 22.0),
        ],
        "spread": [
            (0.0, 25.0), (5.0, 25.0), (18.0, 45.0), (D_FE_APU, 65.0), (45.0, 65.0),
        ],
    },
    {
        "name": "d30ku_inside_gpu_45m",
        "prefix": 0xA304,
        "radius_max": RADIUS_MAX,
        "volume_dry": [
            (0.0, 0.0), (5.0, 0.0), (10.0, -2.5), (17.0, -6.0),
            (24.0, -9.8), (32.0, -13.0), (45.0, -15.0),
        ],
        "lpf": [
            (0.0, 0.0), (5.0, 0.0), (17.0, 20.0), (25.0, 29.0),
            (32.0, 35.0), (45.0, 38.0),
        ],
        "spread": [
            (0.0, 90.0), (5.0, 90.0), (15.0, 65.0), (25.0, 45.0), (45.0, 45.0),
        ],
    },
]

# FE-seat gain compensation (+dB added to Wwise Voice Volume so FE seat delta = 0.00 dB)
COMP_DB = {
    ("air", 1): 8.5,
    ("air", 2): 9.5,
    ("air", 3): 8.5,
    ("body", 1): 4.5,
    ("body", 2): 5.0,
    ("body", 3): 4.5,
    ("apu", 0): 10.0,
    ("gpu", 0): 0.0,
}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def eval_curve(pts: Sequence[Tuple[float, float]], x: float) -> float:
    if x <= pts[0][0]:
        return pts[0][1]
    if x >= pts[-1][0]:
        return pts[-1][1]
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        if x0 <= x <= x1:
            t = (x - x0) / (x1 - x0) if x1 > x0 else 0.0
            return y0 + t * (y1 - y0)
    return pts[-1][1]


def make_curve_usage(
    tag: str, curve_name: str, curve_id: str, flags: str, pts: Sequence[Tuple[float, float]]
) -> ET.Element:
    usage = ET.Element(tag)
    info = ET.SubElement(usage, "CurveUsageInfo", {"Platform": "Linked", "CurveToUse": "Custom"})
    curve = ET.SubElement(info, "Curve", {"Name": curve_name, "ID": curve_id})
    cpl = ET.SubElement(curve, "PropertyList")
    ET.SubElement(cpl, "Property", {"Name": "Flags", "Type": "int32", "Value": flags})
    pl = ET.SubElement(curve, "PointList")
    n = len(pts)
    for idx, (xp, yp) in enumerate(pts):
        pt = ET.SubElement(pl, "Point")
        ET.SubElement(pt, "XPos").text = f"{xp:g}"
        ET.SubElement(pt, "YPos").text = f"{yp:g}"
        ET.SubElement(pt, "Flags").text = "5" if idx == 0 else ("37" if idx == n - 1 else "0")
        if idx < n - 1:
            ET.SubElement(pt, "SegmentShape").text = "Linear"
    return usage


def build_attenuations_wwu(alloc: b.IdAllocator) -> Tuple[ET.Element, Dict[str, Tuple[str, str, str]]]:
    doc = ET.Element("WwiseDocument", {"Type": "WorkUnit", "ID": ATT_WU_ID, "SchemaVersion": "110"})
    atts = ET.SubElement(doc, "Attenuations")
    wu = ET.SubElement(atts, "WorkUnit", {"Name": "D30KU_Tu154M", "ID": ATT_WU_ID, "PersistMode": "Standalone"})
    cl = ET.SubElement(wu, "ChildrenList")
    refs: Dict[str, Tuple[str, str, str]] = {}

    for spec in SHARESETS:
        name = spec["name"]
        pref = spec["prefix"]
        att_id = b.guid_seq(pref, 1)
        sid = alloc.alloc_short_id()
        att = ET.SubElement(cl, "Attenuation", {"Name": name, "ID": att_id, "ShortID": sid})
        pl = ET.SubElement(att, "PropertyList")
        ET.SubElement(pl, "Property", {"Name": "RadiusMax", "Type": "Real64", "Value": f"{spec['radius_max']:g}"})
        cuil = ET.SubElement(att, "CurveUsageInfoList")
        cuil.append(make_curve_usage("VolumeDryUsage", "VolumeDry", b.guid_seq(pref, 2), "3", spec["volume_dry"]))
        vwg = ET.SubElement(cuil, "VolumeWetGameUsage")
        ET.SubElement(vwg, "CurveUsageInfo", {"Platform": "Linked", "CurveToUse": "UseVolumeDry"})
        vwu = ET.SubElement(cuil, "VolumeWetUserUsage")
        ET.SubElement(vwu, "CurveUsageInfo", {"Platform": "Linked", "CurveToUse": "None"})
        cuil.append(make_curve_usage("LowPassFilterUsage", "LowPassFilter", b.guid_seq(pref, 3), "65537", spec["lpf"]))
        hpf = ET.SubElement(cuil, "HighPassFilterUsage")
        ET.SubElement(hpf, "CurveUsageInfo", {"Platform": "Linked", "CurveToUse": "None"})
        cuil.append(make_curve_usage("SpreadUsage", "Spread", b.guid_seq(pref, 4), "1", spec["spread"]))
        foc = ET.SubElement(cuil, "FocusUsage")
        ET.SubElement(foc, "CurveUsageInfo", {"Platform": "Linked", "CurveToUse": "None"})
        for proj_tag in (
            "ObstructionVolumeUsage", "ObstructionLPFUsage", "ObstructionHPFUsage",
            "OcclusionVolumeUsage", "OcclusionLPFUsage", "OcclusionHPFUsage",
            "DiffractionVolumeUsage", "DiffractionLPFUsage", "DiffractionHPFUsage",
            "TransmissionVolumeUsage", "TransmissionLPFUsage", "TransmissionHPFUsage",
        ):
            el = ET.SubElement(cuil, proj_tag)
            ET.SubElement(el, "CurveUsageInfo", {"Platform": "Linked", "CurveToUse": "UseProject"})
        refs[name] = (name, att_id, ATT_WU_ID)
    return doc, refs


def set_property(elem: ET.Element, name: str, ptype: str, value: str) -> None:
    pl = elem.find("PropertyList")
    if pl is None:
        pl = ET.Element("PropertyList")
        elem.insert(0, pl)
    prop = pl.find(f"./Property[@Name='{name}']")
    if prop is None:
        prop = ET.SubElement(pl, "Property", {"Name": name, "Type": ptype, "Value": value})
    else:
        prop.set("Type", ptype)
        prop.set("Value", value)


def add_volume_db(elem: ET.Element, delta_db: float) -> Tuple[float, float]:
    pl = elem.find("PropertyList")
    assert pl is not None, f"Missing PropertyList on {elem.get('Name')}"
    prop = pl.find("./Property[@Name='Volume']")
    if prop is None:
        old_val = 0.0
        prop = ET.SubElement(pl, "Property", {"Name": "Volume", "Type": "Real64"})
        vl = ET.SubElement(prop, "ValueList")
        v_el = ET.SubElement(vl, "Value")
    else:
        vl = prop.find("ValueList")
        assert vl is not None
        v_el = vl.find("Value")
        assert v_el is not None and v_el.text is not None
        old_val = float(v_el.text)
    new_val = round(old_val + delta_db, 5)
    v_el.text = f"{new_val:g}"
    return old_val, new_val


def set_attenuation_ref(elem: ET.Element, ref: Tuple[str, str, str]) -> None:
    rl = elem.find("ReferenceList")
    if rl is None:
        rl = ET.SubElement(elem, "ReferenceList")
    r_att = rl.find("./Reference[@Name='Attenuation']")
    if r_att is None:
        r_att = ET.Element("Reference", {"Name": "Attenuation"})
        rl.insert(0, r_att)
    else:
        r_att.clear()
        r_att.set("Name", "Attenuation")
    ET.SubElement(r_att, "ObjectRef", {"Name": ref[0], "ID": ref[1], "WorkUnitID": ref[2]})


def patch_sound_xml(raw: bytes) -> bytes:
    """Apply exact coordinate updates in sound.xml without altering formatting elsewhere."""
    text = raw.decode("utf-8")

    def replace_once(old: str, new: str) -> None:
        nonlocal text
        assert text.count(old) == 1, f"Expected 1 occurrence of {old!r}, got {text.count(old)}"
        text = text.replace(old, new, 1)

    # 1. e2_inside_continuous: PositionZ="-13.6" -> "-18.2"
    replace_once(
        'WwiseEvent="e2_inside_continuous" LocalVar="T154SND_e2_int_G" Continuous="true" ViewPoint="Inside" PositionX="0.0" PositionY="0.5" PositionZ="-13.6"',
        'WwiseEvent="e2_inside_continuous" LocalVar="T154SND_e2_int_G" Continuous="true" ViewPoint="Inside" PositionX="0.0" PositionY="0.5" PositionZ="-18.2"',
    )
    # 2. apu_inside_rpm: PositionZ="-13.65" -> "-19.5"
    replace_once(
        'WwiseEvent="apu_inside_rpm" PositionX="0" PositionY="0" PositionZ="-13.65"',
        'WwiseEvent="apu_inside_rpm" PositionX="0" PositionY="0" PositionZ="-19.5"',
    )
    # 3. gpu_v4_inside, gpu_v4_ramp_up_inside, gpu_v4_ramp_down_inside: add PositionX/Y/Z
    replace_once(
        'WwiseEvent="gpu_v4_inside" LocalVar="D30KU_GPU_ACTIVE" Continuous="true" ViewPoint="Inside" FadeOutType="1" FadeOutTime="1.5">',
        'WwiseEvent="gpu_v4_inside" LocalVar="D30KU_GPU_ACTIVE" Continuous="true" ViewPoint="Inside" PositionX="1.72" PositionY="-2.98" PositionZ="19.22" FadeOutType="1" FadeOutTime="1.5">',
    )
    replace_once(
        'WwiseEvent="gpu_v4_ramp_up_inside" LocalVar="D30KU_GPU_RAMP_UP_TRIG" Continuous="false" ViewPoint="Inside">',
        'WwiseEvent="gpu_v4_ramp_up_inside" LocalVar="D30KU_GPU_RAMP_UP_TRIG" Continuous="false" ViewPoint="Inside" PositionX="1.72" PositionY="-2.98" PositionZ="19.22">',
    )
    replace_once(
        'WwiseEvent="gpu_v4_ramp_down_inside" LocalVar="D30KU_GPU_RAMP_DN_TRIG" Continuous="false" ViewPoint="Inside">',
        'WwiseEvent="gpu_v4_ramp_down_inside" LocalVar="D30KU_GPU_RAMP_DN_TRIG" Continuous="false" ViewPoint="Inside" PositionX="1.72" PositionY="-2.98" PositionZ="19.22">',
    )
    out_bytes = text.encode("utf-8")
    ET.fromstring(out_bytes)
    return out_bytes


def author_space02(dst: Path) -> dict:
    am = ET.parse(dst / AM_REL).getroot()
    forbidden = set((dst / "structureIDs.txt").read_text().split() + (dst / "mediaIDs.txt").read_text().split())
    forbidden.update(x.get("ShortID") for x in am.iter() if x.get("ShortID"))
    for wwu in (dst / "Attenuations").glob("*.wwu"):
        for x in ET.parse(wwu).getroot().iter():
            if x.get("ShortID"):
                forbidden.add(x.get("ShortID"))
    alloc = b.IdAllocator(forbidden)
    alloc.next_short = 107000001

    att_doc, att_refs = build_attenuations_wwu(alloc)
    b.write_wwise_xml(dst / ATT_REL, att_doc)

    shareset_by_name = {s["name"]: s for s in SHARESETS}
    audit_log: List[dict] = []

    def record_audit(name: str, shareset: str, d_fe: float, old_v: float, new_v: float) -> None:
        vol_delta = new_v - old_v
        att_db = eval_curve(shareset_by_name[shareset]["volume_dry"], d_fe)
        fe_err = vol_delta + att_db
        assert abs(fe_err) < 0.01, f"FE calibration mismatch on {name}: vol_delta={vol_delta}, att_db={att_db}"
        audit_log.append({
            "name": name,
            "shareset": shareset,
            "d_fe_m": round(d_fe, 3),
            "old_vol_db": round(old_v, 4),
            "new_vol_db": round(new_v, 4),
            "comp_db": round(vol_delta, 4),
            "att_at_fe_db": round(att_db, 4),
            "fe_delta_db": round(fe_err, 4),
        })

    mixer = am.find(".//ActorMixer[@Name='D30KU_Tu154M']")
    assert mixer is not None
    d_fe_map = {1: D_FE_E13, 2: D_FE_E2, 3: D_FE_E13}

    # 1. Engines E1, E2, E3 inside continuous + one-shots
    for i, side in ((1, "left"), (2, "center"), (3, "right")):
        d_fe = d_fe_map[i]
        # Starter -> air
        starter = mixer.find(f"./ChildrenList/Sound[@Name='d30_e{i}_{side}_inside_starter']")
        assert starter is not None
        set_attenuation_ref(starter, att_refs["d30ku_inside_eng_air_45m"])
        ov, nv = add_volume_db(starter, COMP_DB[("air", i)])
        record_audit(starter.get("Name"), "d30ku_inside_eng_air_45m", d_fe, ov, nv)

        # Ignition & Shutdown -> body
        for kind in ("ignition", "shutdown"):
            snd = mixer.find(f"./ChildrenList/Sound[@Name='d30_e{i}_{side}_inside_{kind}']")
            assert snd is not None
            set_attenuation_ref(snd, att_refs["d30ku_inside_eng_body_45m"])
            ov, nv = add_volume_db(snd, COMP_DB[("body", i)])
            record_audit(snd.get("Name"), "d30ku_inside_eng_body_45m", d_fe, ov, nv)

        # BlendContainer continuous -> parent gets body attenuation; air children override with air attenuation
        bc = mixer.find(f"./ChildrenList/BlendContainer[@Name='d30_e{i}_inside_continuous']")
        assert bc is not None
        set_property(bc, "3DSpatialization", "int16", "2")
        set_property(bc, "OverridePositioning", "bool", "True")
        set_attenuation_ref(bc, att_refs["d30ku_inside_eng_body_45m"])

        children = bc.findall("./ChildrenList/Sound")
        assert len(children) == (19 if i in (1, 3) else 18)
        for ch in children:
            bus_ref = ch.find("./ReferenceList/Reference[@Name='OutputBus']/ObjectRef")
            assert bus_ref is not None
            bus_name = bus_ref.get("Name")
            if bus_name == b.BUS_JETWHINE[0]:
                set_property(ch, "3DSpatialization", "int16", "2")
                set_property(ch, "OverridePositioning", "bool", "True")
                set_attenuation_ref(ch, att_refs["d30ku_inside_eng_air_45m"])
                ov, nv = add_volume_db(ch, COMP_DB[("air", i)])
                record_audit(ch.get("Name"), "d30ku_inside_eng_air_45m", d_fe, ov, nv)
            elif bus_name == b.BUS_COMBUSTION[0]:
                # Inherits d30ku_inside_eng_body_45m from parent BlendContainer (no double attenuation)
                pl = ch.find("PropertyList")
                assert pl is None or pl.find("./Property[@Name='OverridePositioning']") is None
                ov, nv = add_volume_db(ch, COMP_DB[("body", i)])
                record_audit(ch.get("Name"), "d30ku_inside_eng_body_45m", d_fe, ov, nv)
            else:
                raise AssertionError(f"Unexpected child bus {bus_name} on {ch.get('Name')}")

    # 2. APU Inside
    apu = mixer.find("./ChildrenList/Sound[@Name='d30_apu_run_inside_rpm']")
    assert apu is not None
    set_property(apu, "3DSpatialization", "int16", "2")
    set_property(apu, "OverridePositioning", "bool", "True")
    set_attenuation_ref(apu, att_refs["d30ku_inside_apu_45m"])
    ov, nv = add_volume_db(apu, COMP_DB[("apu", 0)])
    record_audit(apu.get("Name"), "d30ku_inside_apu_45m", D_FE_APU, ov, nv)

    # 3. GPU Inside (BlendContainer + 2 ramps) -> 3D spatialization + d30ku_inside_gpu_45m (0.0 dB at FE)
    gpu_bc = mixer.find("./ChildrenList/BlendContainer[@Name='d30_gpu_v4_inside']")
    assert gpu_bc is not None
    set_property(gpu_bc, "3DSpatialization", "int16", "2")
    set_property(gpu_bc, "OverridePositioning", "bool", "True")
    set_attenuation_ref(gpu_bc, att_refs["d30ku_inside_gpu_45m"])
    gpu_bc_vol = float(gpu_bc.findtext("./PropertyList/Property[@Name='Volume']/ValueList/Value"))
    record_audit("d30_gpu_v4_inside", "d30ku_inside_gpu_45m", D_FE_GPU, gpu_bc_vol, gpu_bc_vol)
    for gch in gpu_bc.findall("./ChildrenList/Sound"):
        pl = gch.find("PropertyList")
        assert pl is None or pl.find("./Property[@Name='OverridePositioning']") is None

    for rname in ("gpu_v3_in_ramp_up", "gpu_v3_in_ramp_down"):
        rsnd = mixer.find(f"./ChildrenList/Sound[@Name='{rname}']")
        assert rsnd is not None
        set_property(rsnd, "3DSpatialization", "int16", "2")
        set_property(rsnd, "OverridePositioning", "bool", "True")
        set_attenuation_ref(rsnd, att_refs["d30ku_inside_gpu_45m"])
        rvol = float(rsnd.findtext("./PropertyList/Property[@Name='Volume']/ValueList/Value"))
        record_audit(rname, "d30ku_inside_gpu_45m", D_FE_GPU, rvol, rvol)

    # Verify gpu_v4_outside untouched
    gpu_out_bc = mixer.find("./ChildrenList/BlendContainer[@Name='d30_gpu_v4_outside']")
    assert gpu_out_bc is not None
    assert gpu_out_bc.find("./ReferenceList/Reference[@Name='Attenuation']/ObjectRef").get("Name") == "aircraft_player_outside_100m"

    b.write_wwise_xml(dst / AM_REL, am)

    # 4. Patch sound.xml
    (dst / "Stage").mkdir(exist_ok=True)
    new_xml = patch_sound_xml((ACTIVE / "Stage/sound.xml").read_bytes())
    (dst / "Stage/sound.xml").write_bytes(new_xml)

    return {
        "fe_eyepoint_m": list(FE_POS),
        "emitter_positions_m": {k: list(v) for k, v in EMITTER_POSITIONS.items()},
        "fe_distances_m": {
            "E1_E3": D_FE_E13,
            "E2": D_FE_E2,
            "APU": D_FE_APU,
            "GPU": D_FE_GPU,
        },
        "sharesets": SHARESETS,
        "calibration_audit": audit_log,
    }


def build_into_temp(base_proj: Path) -> Tuple[Path, dict, dict]:
    td = Path(tempfile.mkdtemp(dir=ROOT, prefix="space02_tmp_"))
    dst = td / base_proj.name
    shutil.copytree(
        base_proj,
        dst,
        ignore=shutil.ignore_patterns(
            ".cache*", "*.prof", "*.wsettings", "*.validationcache",
            "GeneratedPCK", "GeneratedSoundBanks", "Stage", "Stage.json",
        ),
    )
    meta = author_space02(dst)

    xml_base = ET.parse(base_proj / META_REL)
    b.EXPECTED_EVENTS = [e.get("Name") for e in xml_base.findall(".//Events/Event")]
    b.EXPECTED_GPS = [e.get("Name") for e in xml_base.findall(".//GameParameters/GameParameter")]
    b.WWISE_PROJECT = dst
    pck_out = b.generate_bank_and_pck(MEDIA_COUNT)

    # Verify MaxAttenuation on all 19 Events in generated D30KU_Tu154M.xml
    gen_xml = ET.parse(dst / META_REL).getroot()
    ev_max_att = {e.get("Name"): e.get("MaxAttenuation") for e in gen_xml.findall(".//Events/Event")}
    for ev_name, ma in ev_max_att.items():
        if ev_name.endswith("_outside"):
            assert ma == "100", f"Expected MaxAttenuation=100 on {ev_name}, got {ma}"
        else:
            assert ma == "45", f"Expected MaxAttenuation=45 on {ev_name}, got {ma}"

    shutil.copyfile(pck_out, dst / "Stage" / PCK_NAME)
    stage_hashes = {
        "sound.xml": sha256_file(dst / "Stage/sound.xml"),
        PCK_NAME: sha256_file(dst / "Stage" / PCK_NAME),
    }
    (dst / "Stage.json").write_text(json.dumps(stage_hashes, indent=2), encoding="utf-8")
    meta["media_count"] = MEDIA_COUNT
    meta["event_max_attenuation"] = ev_max_att
    meta["stage_hashes"] = stage_hashes
    meta["file_hashes"] = {
        str(AM_REL).replace("\\", "/"): sha256_file(dst / AM_REL),
        str(ATT_REL).replace("\\", "/"): sha256_file(dst / ATT_REL),
        str(META_REL).replace("\\", "/"): sha256_file(dst / META_REL),
    }
    (dst / "SPACE-02.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return td, meta, stage_hashes


def guard_accel02(proj: Path) -> None:
    for rel, exp in ACCEL02_HASHES.items():
        got = sha256_file(proj / rel)
        assert got == exp, f"ACCEL-02 baseline guard failed on {rel}: {got} != {exp}"


def archive_accel02() -> None:
    assert not ARCHIVE_ACCEL02.exists(), f"Archive already exists: {ARCHIVE_ACCEL02}"
    (ARCHIVE_ACCEL02 / "Stage").mkdir(parents=True)
    shutil.copyfile(ACTIVE / "Stage/sound.xml", ARCHIVE_ACCEL02 / "Stage/sound.xml")
    shutil.copyfile(ACTIVE / "Stage" / PCK_NAME, ARCHIVE_ACCEL02 / "Stage" / PCK_NAME)
    shutil.copyfile(ACTIVE / "Stage.json", ARCHIVE_ACCEL02 / "Stage.json")
    assert sha256_file(ARCHIVE_ACCEL02 / "Stage/sound.xml") == ACCEL02_HASHES[Path("Stage/sound.xml")]
    assert sha256_file(ARCHIVE_ACCEL02 / "Stage" / PCK_NAME) == ACCEL02_HASHES[Path("Stage/" + PCK_NAME)]
    print("Archived ACCEL-02 rollback:", ARCHIVE_ACCEL02)


def main() -> int:
    if not __debug__:
        raise RuntimeError("Assertions required")
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--promote", action="store_true", help="Archive ACCEL-02 and promote SPACE-02 into Wwise03-R1B-Long2x")
    ap.add_argument("--out", type=Path, help="Optional scratch output directory")
    args = ap.parse_args()

    guard_accel02(ACTIVE)
    print("Guard ACCEL-02 baseline PASS")

    # Record SHA256 of all 76 WAVs to guarantee zero WAV mutations
    wavs_before = {w.name: sha256_file(w) for w in sorted((ACTIVE / "Originals/SFX").glob("*.wav"))}
    assert len(wavs_before) == MEDIA_COUNT

    td1 = td2 = None
    try:
        td1, meta1, hashes1 = build_into_temp(ACTIVE)
        td2, meta2, hashes2 = build_into_temp(ACTIVE)
        dst1, dst2 = td1 / ACTIVE.name, td2 / ACTIVE.name
        for rel in (AM_REL, ATT_REL, META_REL, Path("Stage/sound.xml"), Path("Stage/" + PCK_NAME)):
            assert sha256_file(dst1 / rel) == sha256_file(dst2 / rel), f"Non-deterministic build on {rel}"
        print("Deterministic SPACE-02 build PASS:", hashes1)

        if args.out:
            out = args.out.resolve()
            if out.exists():
                shutil.rmtree(out)
            for rel in (AM_REL, GP_REL, ATT_REL, META_REL, Path("FlightSim.mediaid"),
                        Path("SPACE-02.json"), Path("Stage.json"), Path("Stage/sound.xml"), Path("Stage/" + PCK_NAME)):
                (out / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(dst1 / rel, out / rel)
            print("Exported scratch candidate to", out)

        if args.promote:
            archive_accel02()
            # Copy authored SPACE-02 files into active Wwise03-R1B-Long2x
            for rel in (AM_REL, ATT_REL, Path("SPACE-02.json"), Path("Stage.json"),
                        Path("Stage/sound.xml"), Path("Stage/" + PCK_NAME)):
                (ACTIVE / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(dst1 / rel, ACTIVE / rel)
            # Clear stale caches and rebuild in-place inside Wwise03-R1B-Long2x
            for cache_dir in ACTIVE.glob(".cache*"):
                if cache_dir.is_dir():
                    shutil.rmtree(cache_dir)
            xml_gen = ET.parse(dst1 / META_REL)
            b.EXPECTED_EVENTS = [e.get("Name") for e in xml_gen.findall(".//Events/Event")]
            b.EXPECTED_GPS = [e.get("Name") for e in xml_gen.findall(".//GameParameters/GameParameter")]
            b.WWISE_PROJECT = ACTIVE
            in_place_pck = b.generate_bank_and_pck(MEDIA_COUNT)
            assert sha256_file(in_place_pck) == hashes1[PCK_NAME], "In-place PCK SHA mismatch"
            assert sha256_file(ACTIVE / META_REL) == sha256_file(dst1 / META_REL), "In-place XML SHA mismatch"

            # Verify all 76 WAVs untouched
            wavs_after = {w.name: sha256_file(w) for w in sorted((ACTIVE / "Originals/SFX").glob("*.wav"))}
            assert wavs_after == wavs_before, "Originals/SFX WAV mutation detected!"
            print("Promoted SPACE-02 into Wwise03-R1B-Long2x PASS (76 WAVs untouched)")
    finally:
        for td in (td1, td2):
            if td and td.exists():
                shutil.rmtree(td, ignore_errors=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
