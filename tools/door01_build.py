"""Build the DOOR-01 candidate (Strategy A: Dual-Path Bulkhead Crossfade).

Derived cleanly from unmodified active SPACE-02 (Wwise03-R1B-Long2x, 76/200 media).
Builds ONLY into an isolated candidate output directory; never modifies
Wwise03-R1B-Long2x, Long2x-Rollback, SDK sources, or Packages.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import math
import shutil
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Dict, List, Sequence, Tuple

import numpy as np

import psy01 as p
import wwise02_build as b

ROOT = p.root
ACTIVE = ROOT / "Wwise03-R1B-Long2x"

AM_REL = Path("Actor-Mixer Hierarchy/AIRCRAFTS/AIRCRAFT_WWISEDATA/AIRCRAFT_PLAYER/D30KU_Tu154M.wwu")
GP_REL = Path("Game Parameters/D30KU_Tu154M.wwu")
ATT_REL = Path("Attenuations/D30KU_Tu154M.wwu")
META_REL = Path("GeneratedSoundBanks/Windows/D30KU_Tu154M.xml")
PCK_NAME = "D30KU_Tu154M.PC.PCK"
MEDIA_COUNT = 76

# Verified SPACE-02 active hashes in Wwise03-R1B-Long2x
SPACE02_HASHES = {
    AM_REL: "fc80145bc4ad6c4c3504ee3f61d129cb365d25f2cccd5c976a795ee0fee1dc40",
    GP_REL: "4da70352e9edacac68a7c4ba9a2c6c12ca706a395c6ede1025089d3b237935d6",
    ATT_REL: "3d4680b2ea8b206aef5c84d22a3eb5a4ac5ef8843b739d61783bd41c2ca1623f",
    Path("FlightSim.mediaid"): "569279878920d4ff7483053cc551b13d774d775e9ae76c16562e99c566239703",
    Path("Stage/sound.xml"): "6ba99512c20f8468735aea8f734382bbce4a7d10cdafb8f48eb26e6bef5cc9d4",
    Path("Stage/" + PCK_NAME): "a9ea2bfc8b93aafec99280ae27475a4565a875b97663d5b270becf6b80271969",
}

ATT_WU_ID = "{B1E1A000-304B-4154-8001-000000000001}"
GP_DOOR_NAME = "D30KU_COCKPIT_DOOR"
GP_DOOR_ID = b.guid_seq(0xA400, 1)
DOOR_UP, DOOR_DOWN = 0.18, 0.18
RADIUS_MAX = 45.0

FE_POS = (0.0, 0.76, 18.19)
FWD_CABIN_POS = (0.0, 0.76, 15.0)
REAR_CABIN_POS = (0.0, 0.76, -11.5)
DOOR_Z = 17.59

EMITTERS = {
    "E1": (-3.0, 0.5, -13.6),
    "E2": (0.0, 0.5, -18.2),
    "E3": (3.0, 0.5, -13.6),
    "APU": (0.0, 0.0, -19.5),
    "GPU": (1.72, -2.98, 19.22),
}

# 10 Custom Bulkhead Attenuation ShareSets (5 Open + 5 Closed, RadiusMax=45m, Linear segments)
SHARESETS = [
    # --- E1 / E3 Air (d_door=31.30m, d_FE=31.93m) ---
    {
        "name": "d30ku_inside_eng13_air_open_45m",
        "prefix": 0xA411,
        "radius_max": RADIUS_MAX,
        "volume_dry": [
            (0.0, 0.0), (4.0, 0.0), (8.0, -0.8), (16.0, -1.8),
            (24.0, -2.8), (30.8, -3.5), (31.93, -3.5), (45.0, -4.0),
        ],
        "lpf": [(0.0, 0.0), (5.0, 0.0), (16.0, 2.0), (30.8, 4.0), (31.93, 4.0), (45.0, 6.0)],
        "spread": [(0.0, 28.0), (5.0, 28.0), (16.0, 42.0), (30.8, 52.0), (31.93, 52.0), (45.0, 55.0)],
    },
    {
        "name": "d30ku_inside_eng13_air_closed_45m",
        "prefix": 0xA412,
        "radius_max": RADIUS_MAX,
        "volume_dry": [
            (0.0, 0.0), (4.0, 0.0), (8.0, -0.8), (16.0, -1.8),
            (24.0, -2.8), (30.8, -3.5), (31.93, -8.5), (36.39, -9.5), (45.0, -10.0),
        ],
        "lpf": [(0.0, 0.0), (5.0, 0.0), (16.0, 2.0), (30.8, 4.0), (31.93, 14.0), (45.0, 18.0)],
        "spread": [(0.0, 28.0), (5.0, 28.0), (16.0, 42.0), (30.8, 52.0), (31.93, 65.0), (45.0, 65.0)],
    },
    # --- E1 / E3 Body (d_door=31.30m, d_FE=31.93m) ---
    {
        "name": "d30ku_inside_eng13_body_open_45m",
        "prefix": 0xA413,
        "radius_max": RADIUS_MAX,
        "volume_dry": [
            (0.0, 0.0), (4.0, 0.0), (8.0, -0.6), (16.0, -1.4),
            (24.0, -2.1), (30.8, -2.5), (31.93, -2.5), (45.0, -3.0),
        ],
        "lpf": [(0.0, 0.0), (5.0, 0.0), (16.0, 2.0), (30.8, 3.0), (31.93, 3.0), (45.0, 4.0)],
        "spread": [(0.0, 40.0), (5.0, 40.0), (16.0, 54.0), (30.8, 65.0), (31.93, 65.0), (45.0, 68.0)],
    },
    {
        "name": "d30ku_inside_eng13_body_closed_45m",
        "prefix": 0xA414,
        "radius_max": RADIUS_MAX,
        "volume_dry": [
            (0.0, 0.0), (4.0, 0.0), (8.0, -0.6), (16.0, -1.4),
            (24.0, -2.1), (30.8, -2.5), (31.93, -4.5), (45.0, -5.5),
        ],
        "lpf": [(0.0, 0.0), (5.0, 0.0), (16.0, 2.0), (30.8, 3.0), (31.93, 8.0), (45.0, 10.0)],
        "spread": [(0.0, 40.0), (5.0, 40.0), (16.0, 54.0), (30.8, 65.0), (31.93, 75.0), (45.0, 75.0)],
    },
    # --- E2 Air (d_door=35.79m, d_FE=36.39m) ---
    {
        "name": "d30ku_inside_eng2_air_open_45m",
        "prefix": 0xA415,
        "radius_max": RADIUS_MAX,
        "volume_dry": [
            (0.0, 0.0), (4.0, 0.0), (8.0, -0.9), (16.0, -2.0),
            (24.0, -3.1), (35.3, -4.5), (36.39, -4.5), (45.0, -5.0),
        ],
        "lpf": [(0.0, 0.0), (5.0, 0.0), (16.0, 2.0), (35.3, 5.0), (36.39, 5.0), (45.0, 7.0)],
        "spread": [(0.0, 28.0), (5.0, 28.0), (16.0, 42.0), (35.3, 52.0), (36.39, 52.0), (45.0, 55.0)],
    },
    {
        "name": "d30ku_inside_eng2_air_closed_45m",
        "prefix": 0xA416,
        "radius_max": RADIUS_MAX,
        "volume_dry": [
            (0.0, 0.0), (4.0, 0.0), (8.0, -0.9), (16.0, -2.0),
            (24.0, -3.1), (35.3, -4.5), (36.39, -9.5), (45.0, -10.0),
        ],
        "lpf": [(0.0, 0.0), (5.0, 0.0), (16.0, 2.0), (35.3, 5.0), (36.39, 16.0), (45.0, 18.0)],
        "spread": [(0.0, 28.0), (5.0, 28.0), (16.0, 42.0), (35.3, 52.0), (36.39, 65.0), (45.0, 65.0)],
    },
    # --- E2 Body (d_door=35.79m, d_FE=36.39m) ---
    {
        "name": "d30ku_inside_eng2_body_open_45m",
        "prefix": 0xA417,
        "radius_max": RADIUS_MAX,
        "volume_dry": [
            (0.0, 0.0), (4.0, 0.0), (8.0, -0.6), (16.0, -1.4),
            (24.0, -2.2), (35.3, -3.0), (36.39, -3.0), (45.0, -3.5),
        ],
        "lpf": [(0.0, 0.0), (5.0, 0.0), (16.0, 2.0), (35.3, 3.0), (36.39, 3.0), (45.0, 4.0)],
        "spread": [(0.0, 40.0), (5.0, 40.0), (16.0, 54.0), (35.3, 65.0), (36.39, 65.0), (45.0, 68.0)],
    },
    {
        "name": "d30ku_inside_eng2_body_closed_45m",
        "prefix": 0xA418,
        "radius_max": RADIUS_MAX,
        "volume_dry": [
            (0.0, 0.0), (4.0, 0.0), (8.0, -0.6), (16.0, -1.4),
            (24.0, -2.2), (35.3, -3.0), (36.39, -5.0), (45.0, -5.5),
        ],
        "lpf": [(0.0, 0.0), (5.0, 0.0), (16.0, 2.0), (35.3, 3.0), (36.39, 9.0), (45.0, 10.0)],
        "spread": [(0.0, 40.0), (5.0, 40.0), (16.0, 54.0), (35.3, 65.0), (36.39, 75.0), (45.0, 75.0)],
    },
    # --- APU (d_door=37.09m, d_FE=37.70m) ---
    {
        "name": "d30ku_inside_apu_open_45m",
        "prefix": 0xA419,
        "radius_max": RADIUS_MAX,
        "volume_dry": [
            (0.0, 0.0), (5.0, 0.0), (10.0, -0.8), (18.0, -2.0),
            (28.0, -3.4), (36.6, -4.5), (37.70, -4.5), (45.0, -5.5),
        ],
        "lpf": [(0.0, 0.0), (5.0, 0.0), (18.0, 2.0), (36.6, 5.0), (37.70, 5.0), (45.0, 8.0)],
        "spread": [(0.0, 25.0), (5.0, 25.0), (18.0, 40.0), (36.6, 52.0), (37.70, 52.0), (45.0, 55.0)],
    },
    {
        "name": "d30ku_inside_apu_closed_45m",
        "prefix": 0xA41A,
        "radius_max": RADIUS_MAX,
        "volume_dry": [
            (0.0, 0.0), (5.0, 0.0), (10.0, -0.8), (18.0, -2.0),
            (28.0, -3.4), (36.6, -4.5), (37.70, -10.0), (45.0, -11.0),
        ],
        "lpf": [(0.0, 0.0), (5.0, 0.0), (18.0, 2.0), (36.6, 5.0), (37.70, 18.0), (45.0, 22.0)],
        "spread": [(0.0, 25.0), (5.0, 25.0), (18.0, 40.0), (36.6, 52.0), (37.70, 65.0), (45.0, 65.0)],
    },
    # --- GPU Inside (d_FE=4.24m, d_Capt=4.32m, d_door=4.43m, d_fwd_cabin=5.89m) ---
    {
        "name": "d30ku_inside_gpu_open_45m",
        "prefix": 0xA41B,
        "radius_max": RADIUS_MAX,
        "volume_dry": [
            (0.0, 0.0), (4.45, 0.0), (5.4, -1.2), (10.0, -3.2),
            (17.0, -6.0), (24.0, -8.5), (32.0, -10.5), (45.0, -12.5),
        ],
        "lpf": [(0.0, 0.0), (4.45, 0.0), (5.4, 4.0), (17.0, 14.0), (32.0, 24.0), (45.0, 28.0)],
        "spread": [(0.0, 90.0), (4.45, 90.0), (15.0, 68.0), (25.0, 50.0), (45.0, 50.0)],
    },
    {
        "name": "d30ku_inside_gpu_closed_45m",
        "prefix": 0xA41C,
        "radius_max": RADIUS_MAX,
        "volume_dry": [
            (0.0, 0.0), (4.45, 0.0), (5.4, -5.5), (10.0, -7.5),
            (17.0, -10.2), (24.0, -12.8), (32.0, -15.0), (45.0, -17.0),
        ],
        "lpf": [(0.0, 0.0), (4.45, 0.0), (5.4, 22.0), (17.0, 30.0), (32.0, 38.0), (45.0, 42.0)],
        "spread": [(0.0, 90.0), (4.45, 90.0), (5.4, 65.0), (15.0, 50.0), (25.0, 40.0), (45.0, 40.0)],
    },
]


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def dist3(a: Tuple[float, float, float], c: Tuple[float, float, float]) -> float:
    return math.sqrt((a[0] - c[0]) ** 2 + (a[1] - c[1]) ** 2 + (a[2] - c[2]) ** 2)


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


def db(gain: float) -> float:
    if gain <= 1e-10:
        return -200.0
    return max(-200.0, 20.0 * math.log10(gain))


def door_crossfade_curves() -> Tuple[List[Tuple[float, float]], List[Tuple[float, float]]]:
    """Raised-cosine (cos^2 / sin^2) amplitude crossfade for phase-locked dual-path loops.

    Why cos^2/sin^2 instead of cos/sin: both Closed and Open branches play identical
    sample-aligned WAV loops (`Play from elapsed time`). On the same side of the bulkhead
    (e.g. Rear Cabin for Engines/APU, or Cockpit for GPU), both branches are 100% coherent
    with identical attenuation, so `cos^2(theta) + sin^2(theta) == 1.000` guarantees exact
    0.000 dB invariance throughout the entire door swing (zero +3 dB mid-swing swell),
    while giving a smooth S-curve transition across the bulkhead.
    Dead-zone `-1.00..+0.10` keeps Closed=0.0 dB / Open=-200.0 dB (zero handle/lock change).
    """
    xs = [
        -1.0, 0.10, 0.11, 0.125, 0.15, 0.18, 0.22, 0.28, 0.35, 0.42,
        0.50, 0.55, 0.60, 0.68, 0.75, 0.82, 0.88, 0.92, 0.95, 0.975,
        0.99, 1.00, 2.0,
    ]
    closed_pts: List[Tuple[float, float]] = []
    open_pts: List[Tuple[float, float]] = []
    for x in xs:
        if x <= 0.10:
            c_db, o_db = 0.0, -200.0
        elif x >= 1.00:
            c_db, o_db = -200.0, 0.0
        else:
            theta = ((x - 0.10) / 0.90) * (math.pi / 2.0)
            c_db = round(db(math.cos(theta) ** 2), 4)
            o_db = round(db(math.sin(theta) ** 2), 4)
        closed_pts.append((x, c_db))
        open_pts.append((x, o_db))
    return closed_pts, open_pts


def door_oneshot_curve(max_boost_db: float) -> List[Tuple[float, float]]:
    xs = [-1.0, 0.10, 0.25, 0.45, 0.55, 0.75, 0.90, 1.00, 2.0]
    pts: List[Tuple[float, float]] = []
    for x in xs:
        if x <= 0.10:
            val = 0.0
        elif x >= 1.00:
            val = max_boost_db
        else:
            theta = ((x - 0.10) / 0.90) * (math.pi / 2.0)
            val = round(max_boost_db * (math.sin(theta) ** 2), 4)
        pts.append((x, val))
    return pts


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


def set_virtual_voice(elem: ET.Element) -> None:
    set_property(elem, "OverrideVirtualVoice", "bool", "True")
    set_property(elem, "BelowThresholdBehavior", "int16", "2")      # Send to virtual voice
    set_property(elem, "VirtualVoiceQueueBehavior", "int16", "1")   # Play from elapsed time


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


def append_rtpc(
    elem: ET.Element,
    alloc: b.IdAllocator,
    guid_counter: List[int],
    prop_name: str,
    gp_name: str,
    gp_id: str,
    pts: Sequence[Tuple[float, float]],
) -> None:
    ol = elem.find("ObjectLists")
    if ol is None:
        ol = ET.SubElement(elem, "ObjectLists")
    ol_rtpc = ol.find("./ObjectList[@Name='RTPC']")
    if ol_rtpc is None:
        ol_rtpc = ET.SubElement(ol, "ObjectList", {"Name": "RTPC"})
    ref = ET.SubElement(ol_rtpc, "Reference")
    loc = ET.SubElement(ref, "Local")
    idx = guid_counter[0]
    guid_counter[0] += 2
    loc.append(
        b.make_rtpc_element(
            b.guid_seq(0xA480, idx),
            alloc.alloc_short_id(),
            prop_name,
            gp_name,
            gp_id,
            b.guid_seq(0xA480, idx + 1),
            pts,
        )
    )


def clone_sound_for_open(
    src_sound: ET.Element,
    alloc: b.IdAllocator,
    guid_counter: List[int],
    shared_wobj_pairs: List[Tuple[str, str, str]],
) -> ET.Element:
    """Deep-clone a Sound for the Open branch with fresh unique GUIDs/ShortIDs,
    recording (wav_filename, orig_source_id, new_source_id) for FlightSim.mediaid dedup.
    """
    cloned = copy.deepcopy(src_sound)
    orig_name = cloned.get("Name")
    cloned.set("Name", orig_name + "_open")
    idx = guid_counter[0]
    guid_counter[0] += 1
    cloned.set("ID", b.guid_seq(0xA490, idx))
    cloned.set("ShortID", alloc.alloc_short_id())

    afs = cloned.find("./ChildrenList/AudioFileSource")
    assert afs is not None
    orig_afs_id = afs.get("ID")
    wav_fn = afs.findtext("AudioFile")
    idx = guid_counter[0]
    guid_counter[0] += 1
    new_afs_id = b.guid_seq(0xA490, idx)
    afs.set("ID", new_afs_id)
    shared_wobj_pairs.append((wav_fn, orig_afs_id, new_afs_id))

    active_src = cloned.find("./ActiveSourceList/ActiveSource")
    if active_src is not None:
        active_src.set("ID", new_afs_id)

    for rt in cloned.findall(".//RTPC"):
        idx = guid_counter[0]
        guid_counter[0] += 2
        rt.set("ID", b.guid_seq(0xA4A0, idx))
        rt.set("ShortID", alloc.alloc_short_id())
        crv = rt.find(".//Curve")
        if crv is not None:
            crv.set("ID", b.guid_seq(0xA4A0, idx + 1))
    return cloned


def make_branch_blend(
    name: str,
    alloc: b.IdAllocator,
    guid_counter: List[int],
    att_ref: Tuple[str, str, str],
    door_pts: Sequence[Tuple[float, float]],
    children: List[ET.Element],
) -> ET.Element:
    idx = guid_counter[0]
    guid_counter[0] += 1
    bc = ET.Element("BlendContainer", {"Name": name, "ID": b.guid_seq(0xA470, idx), "ShortID": alloc.alloc_short_id()})
    set_property(bc, "3DSpatialization", "int16", "2")
    set_property(bc, "OverridePositioning", "bool", "True")
    set_virtual_voice(bc)
    set_attenuation_ref(bc, att_ref)
    cl = ET.SubElement(bc, "ChildrenList")
    for ch in children:
        cl.append(ch)
    append_rtpc(bc, alloc, guid_counter, "Volume", GP_DOOR_NAME, GP_DOOR_ID, door_pts)
    return bc


def add_cockpit_door_gp(gp_root: ET.Element) -> None:
    params = gp_root.find(".//ChildrenList")
    assert params is not None
    assert params.find(f"GameParameter[@Name='{GP_DOOR_NAME}']") is None
    gp = ET.SubElement(params, "GameParameter", {"Name": GP_DOOR_NAME, "ID": GP_DOOR_ID})
    ET.SubElement(gp, "Comment").text = "LocalVar T154_anim_cockpit_door (-0.8..+1.0, DOOR-01)"
    pl = ET.SubElement(gp, "PropertyList")
    for key, val, ptype in [
        ("FilterTimeDown", str(DOOR_DOWN), "Real64"),
        ("FilterTimeUp", str(DOOR_UP), "Real64"),
        ("InitialValue", "0", "Real64"),
        ("Max", "2", "Real64"),
        ("Min", "-1", "Real64"),
        ("RTPCRamping", "2", "int16"),
    ]:
        ET.SubElement(pl, "Property", {"Name": key, "Type": ptype, "Value": val})


def update_mediaid_shared(path: Path, shared_wobj_pairs: List[Tuple[str, str, str]]) -> None:
    tree = ET.parse(path)
    root = tree.getroot()
    sfx = [el for el in root.findall(".//MediaIDs/Language") if el.get("ID") == "393239870" and el.get("Name") == "SFX"]
    assert len(sfx) == 1
    sfx_el = sfx[0]
    by_name = {f.get("Name"): f for f in sfx_el.findall("File")}
    assert len(by_name) == MEDIA_COUNT

    for wav_fn, orig_id, new_id in shared_wobj_pairs:
        f_el = by_name[wav_fn]
        orig_wo = f_el.find(f"./WObject[@ID='{orig_id}']")
        assert orig_wo is not None, f"Missing original WObject {orig_id} for {wav_fn}"
        mid_el = orig_wo.find("MediaID")
        assert mid_el is not None
        mid_val = mid_el.get("ID")
        new_wo = ET.SubElement(f_el, "WObject", {"ID": new_id})
        ET.SubElement(new_wo, "MediaID", {"ID": mid_val})
        hash_el = orig_wo.find("Hash")
        if hash_el is not None:
            ET.SubElement(new_wo, "Hash", dict(hash_el.attrib))

    assert len(sfx_el.findall("File")) == MEDIA_COUNT
    ET.indent(root, space="  ")
    tree.write(path, encoding="utf-8", xml_declaration=True)


def patch_sound_xml(raw: bytes) -> bytes:
    """Insert <WwiseRTPC LocalVar="T154_anim_cockpit_door" RTPCName="D30KU_COCKPIT_DOOR" />
    into all 16 WwiseData="true" ViewPoint="Inside" Sound elements cleanly.
    """
    text = raw.decode("utf-8")
    eol = "\r\n" if "\r\n" in text else "\n"
    rtpc_line = f'      <WwiseRTPC LocalVar="T154_anim_cockpit_door" RTPCName="{GP_DOOR_NAME}" />{eol}'

    targets = [
        'WwiseData="true" WwiseEvent="Starter" EngineIndex="1" Continuous="false" ViewPoint="Inside"',
        'WwiseData="true" WwiseEvent="Starter" EngineIndex="2" Continuous="false" ViewPoint="Inside"',
        'WwiseData="true" WwiseEvent="Starter" EngineIndex="3" Continuous="false" ViewPoint="Inside"',
        'WwiseData="true" WwiseEvent="eng1_combustion_start_inside"',
        'WwiseData="true" WwiseEvent="eng1_shutdown_inside"',
        'WwiseData="true" WwiseEvent="eng2_combustion_start_inside"',
        'WwiseData="true" WwiseEvent="eng2_shutdown_inside"',
        'WwiseData="true" WwiseEvent="eng3_combustion_start_inside"',
        'WwiseData="true" WwiseEvent="eng3_shutdown_inside"',
        'WwiseData="true" WwiseEvent="apu_inside_rpm"',
        'WwiseData="true" WwiseEvent="gpu_v4_inside"',
        'WwiseData="true" WwiseEvent="gpu_v4_ramp_up_inside"',
        'WwiseData="true" WwiseEvent="gpu_v4_ramp_down_inside"',
        'WwiseData="true" WwiseEvent="e1_inside_continuous"',
        'WwiseData="true" WwiseEvent="e2_inside_continuous"',
        'WwiseData="true" WwiseEvent="e3_inside_continuous"',
    ]
    assert len(targets) == 16
    for marker in targets:
        assert text.count(marker) == 1, f"Expected 1 occurrence of {marker!r}, got {text.count(marker)}"
        pos = text.index(marker)
        close_tag = "    </Sound>"
        close_pos = text.index(close_tag, pos)
        text = text[:close_pos] + rtpc_line + text[close_pos:]

    out_bytes = text.encode("utf-8")
    ET.fromstring(out_bytes)
    assert out_bytes.count(GP_DOOR_NAME.encode("utf-8")) == 16
    return out_bytes


def verify_bulkhead_math() -> dict:
    """Verify two-sided bulkhead attenuation and FE calibration math."""
    ss = {s["name"]: s for s in SHARESETS}
    checks = {}
    # 1. Closed at FE matches SPACE-02 exactly
    fe_expected = {
        ("E1", "d30ku_inside_eng13_air_closed_45m"): (-8.5, 14.0, 65.0),
        ("E1", "d30ku_inside_eng13_body_closed_45m"): (-4.5, 8.0, 75.0),
        ("E2", "d30ku_inside_eng2_air_closed_45m"): (-9.5, 16.0, 65.0),
        ("E2", "d30ku_inside_eng2_body_closed_45m"): (-5.0, 9.0, 75.0),
        ("APU", "d30ku_inside_apu_closed_45m"): (-10.0, 18.0, 65.0),
        ("GPU", "d30ku_inside_gpu_closed_45m"): (0.0, 0.0, 90.0),
    }
    for (ek, sname), (exp_v, exp_l, exp_s) in fe_expected.items():
        d = dist3(FE_POS, EMITTERS[ek])
        v = eval_curve(ss[sname]["volume_dry"], d)
        l = eval_curve(ss[sname]["lpf"], d)
        sp = eval_curve(ss[sname]["spread"], d)
        assert abs(v - exp_v) < 0.02, (ek, sname, d, v, exp_v)
        assert abs(l - exp_l) < 0.05, (ek, sname, d, l, exp_l)
        assert abs(sp - exp_s) < 0.05, (ek, sname, d, sp, exp_s)

    # 2. FE Open minus Closed deltas
    pairs = [
        ("E13_air", "E1", "d30ku_inside_eng13_air_open_45m", "d30ku_inside_eng13_air_closed_45m", 5.0),
        ("E13_body", "E1", "d30ku_inside_eng13_body_open_45m", "d30ku_inside_eng13_body_closed_45m", 2.0),
        ("E2_air", "E2", "d30ku_inside_eng2_air_open_45m", "d30ku_inside_eng2_air_closed_45m", 5.0),
        ("E2_body", "E2", "d30ku_inside_eng2_body_open_45m", "d30ku_inside_eng2_body_closed_45m", 2.0),
        ("APU", "APU", "d30ku_inside_apu_open_45m", "d30ku_inside_apu_closed_45m", 5.5),
        ("GPU", "GPU", "d30ku_inside_gpu_open_45m", "d30ku_inside_gpu_closed_45m", 0.0),
    ]
    for label, ek, open_s, closed_s, exp_fe_delta in pairs:
        d_fe = dist3(FE_POS, EMITTERS[ek])
        d_fwd = dist3(FWD_CABIN_POS, EMITTERS[ek])
        d_rear = dist3(REAR_CABIN_POS, EMITTERS[ek])
        fe_delta = eval_curve(ss[open_s]["volume_dry"], d_fe) - eval_curve(ss[closed_s]["volume_dry"], d_fe)
        fwd_delta = eval_curve(ss[open_s]["volume_dry"], d_fwd) - eval_curve(ss[closed_s]["volume_dry"], d_fwd)
        rear_delta = eval_curve(ss[open_s]["volume_dry"], d_rear) - eval_curve(ss[closed_s]["volume_dry"], d_rear)
        assert abs(fe_delta - exp_fe_delta) < 0.02, (label, fe_delta, exp_fe_delta)
        if ek != "GPU":
            assert abs(rear_delta) < 1e-9, (label, rear_delta)
            assert abs(fwd_delta) < 1e-9, (label, fwd_delta)
        else:
            assert abs(fe_delta) < 1e-9, (label, fe_delta)
            assert 4.2 <= fwd_delta <= 4.4, (label, fwd_delta)
        checks[label] = {
            "d_fe_m": round(d_fe, 3),
            "fe_open_minus_closed_db": round(fe_delta, 4),
            "fwd_cabin_open_minus_closed_db": round(fwd_delta, 4),
            "rear_cabin_open_minus_closed_db": round(rear_delta, 4),
        }
    return checks


def author_door01(dst: Path) -> dict:
    math_checks = verify_bulkhead_math()
    am = ET.parse(dst / AM_REL).getroot()
    gp = ET.parse(dst / GP_REL).getroot()

    forbidden = set((dst / "structureIDs.txt").read_text().split() + (dst / "mediaIDs.txt").read_text().split())
    forbidden.update(x.get("ShortID") for x in am.iter() if x.get("ShortID"))
    for wwu in (dst / "Attenuations").glob("*.wwu"):
        for x in ET.parse(wwu).getroot().iter():
            if x.get("ShortID"):
                forbidden.add(x.get("ShortID"))
    alloc = b.IdAllocator(forbidden)
    alloc.next_short = 108000001
    guid_counter = [1]

    # 1. GameParameter D30KU_COCKPIT_DOOR
    add_cockpit_door_gp(gp)

    # 2. 10 Bulkhead Attenuation ShareSets
    att_doc, att_refs = build_attenuations_wwu(alloc)
    b.write_wwise_xml(dst / ATT_REL, att_doc)

    closed_pts, open_pts = door_crossfade_curves()
    starter_boost_pts = door_oneshot_curve(4.5)
    body_oneshot_pts = door_oneshot_curve(2.0)

    shared_wobj_pairs: List[Tuple[str, str, str]] = []
    mixer = am.find(".//ActorMixer[@Name='D30KU_Tu154M']")
    assert mixer is not None
    mixer_cl = mixer.find("ChildrenList")
    assert mixer_cl is not None

    # 3. Engines E1, E2, E3 (dual-path continuous + additive one-shots)
    for i, side in ((1, "left"), (2, "center"), (3, "right")):
        tag = "eng2" if i == 2 else "eng13"
        air_closed = att_refs[f"d30ku_inside_{tag}_air_closed_45m"]
        air_open = att_refs[f"d30ku_inside_{tag}_air_open_45m"]
        body_closed = att_refs[f"d30ku_inside_{tag}_body_closed_45m"]
        body_open = att_refs[f"d30ku_inside_{tag}_body_open_45m"]

        # One-shot starter -> air_closed + additive +4.5 dB Volume RTPC
        starter = mixer_cl.find(f"./Sound[@Name='d30_e{i}_{side}_inside_starter']")
        assert starter is not None
        set_attenuation_ref(starter, air_closed)
        append_rtpc(starter, alloc, guid_counter, "Volume", GP_DOOR_NAME, GP_DOOR_ID, starter_boost_pts)

        # One-shot ignition & shutdown -> body_closed + additive +2.0 dB Volume RTPC
        for kind in ("ignition", "shutdown"):
            snd = mixer_cl.find(f"./Sound[@Name='d30_e{i}_{side}_inside_{kind}']")
            assert snd is not None
            set_attenuation_ref(snd, body_closed)
            append_rtpc(snd, alloc, guid_counter, "Volume", GP_DOOR_NAME, GP_DOOR_ID, body_oneshot_pts)

        # Continuous BlendContainer -> split into _closed and _open BlendContainers
        bc = mixer_cl.find(f"./BlendContainer[@Name='d30_e{i}_inside_continuous']")
        assert bc is not None
        set_attenuation_ref(bc, body_closed)
        bc_cl = bc.find("ChildrenList")
        orig_children = list(bc_cl.findall("./Sound"))
        assert len(orig_children) == (19 if i in (1, 3) else 18)

        closed_children: List[ET.Element] = []
        open_children: List[ET.Element] = []
        for ch in orig_children:
            bc_cl.remove(ch)
            bus_name = ch.find("./ReferenceList/Reference[@Name='OutputBus']/ObjectRef").get("Name")
            ch_open = clone_sound_for_open(ch, alloc, guid_counter, shared_wobj_pairs)
            if bus_name == b.BUS_JETWHINE[0]:
                set_property(ch, "3DSpatialization", "int16", "2")
                set_property(ch, "OverridePositioning", "bool", "True")
                set_attenuation_ref(ch, air_closed)
                set_property(ch_open, "3DSpatialization", "int16", "2")
                set_property(ch_open, "OverridePositioning", "bool", "True")
                set_attenuation_ref(ch_open, air_open)
            elif bus_name == b.BUS_COMBUSTION[0]:
                # Inherit body_closed / body_open from branch BlendContainer
                pass
            else:
                raise AssertionError(f"Unexpected bus {bus_name} on {ch.get('Name')}")
            closed_children.append(ch)
            open_children.append(ch_open)

        bc_closed = make_branch_blend(
            f"d30_e{i}_inside_continuous_closed", alloc, guid_counter, body_closed, closed_pts, closed_children
        )
        bc_open = make_branch_blend(
            f"d30_e{i}_inside_continuous_open", alloc, guid_counter, body_open, open_pts, open_children
        )
        bc_cl.append(bc_closed)
        bc_cl.append(bc_open)

    # 4. APU Inside -> wrap Sound in BlendContainer (same Name/ID/ShortID so Events WWU untouched)
    apu_idx = next(idx for idx, el in enumerate(list(mixer_cl)) if el.get("Name") == "d30_apu_run_inside_rpm")
    apu_orig = mixer_cl[apu_idx]
    apu_id = apu_orig.get("ID")
    apu_sid = apu_orig.get("ShortID")

    apu_closed = copy.deepcopy(apu_orig)
    apu_closed.set("Name", "d30_apu_run_inside_rpm_closed")
    idx = guid_counter[0]
    guid_counter[0] += 1
    apu_closed.set("ID", b.guid_seq(0xA470, idx))
    apu_closed.set("ShortID", alloc.alloc_short_id())
    set_virtual_voice(apu_closed)
    set_attenuation_ref(apu_closed, att_refs["d30ku_inside_apu_closed_45m"])
    append_rtpc(apu_closed, alloc, guid_counter, "Volume", GP_DOOR_NAME, GP_DOOR_ID, closed_pts)

    apu_open = clone_sound_for_open(apu_orig, alloc, guid_counter, shared_wobj_pairs)
    set_virtual_voice(apu_open)
    set_attenuation_ref(apu_open, att_refs["d30ku_inside_apu_open_45m"])
    append_rtpc(apu_open, alloc, guid_counter, "Volume", GP_DOOR_NAME, GP_DOOR_ID, open_pts)

    apu_bc = ET.Element("BlendContainer", {"Name": "d30_apu_run_inside_rpm", "ID": apu_id, "ShortID": apu_sid})
    set_property(apu_bc, "3DSpatialization", "int16", "2")
    set_property(apu_bc, "OverrideConversion", "bool", "True")
    set_property(apu_bc, "OverrideOutput", "bool", "True")
    set_property(apu_bc, "OverridePositioning", "bool", "True")
    apu_rl = ET.SubElement(apu_bc, "ReferenceList")
    r_att = ET.SubElement(apu_rl, "Reference", {"Name": "Attenuation"})
    ET.SubElement(r_att, "ObjectRef", {
        "Name": att_refs["d30ku_inside_apu_closed_45m"][0],
        "ID": att_refs["d30ku_inside_apu_closed_45m"][1],
        "WorkUnitID": att_refs["d30ku_inside_apu_closed_45m"][2],
    })
    r_conv = ET.SubElement(apu_rl, "Reference", {"Name": "Conversion"})
    ET.SubElement(r_conv, "ObjectRef", {
        "Name": b.CONVERSION_DEFAULT[0], "ID": b.CONVERSION_DEFAULT[1], "WorkUnitID": b.CONVERSION_DEFAULT[2],
    })
    orig_bus = apu_orig.find("./ReferenceList/Reference[@Name='OutputBus']/ObjectRef")
    r_bus = ET.SubElement(apu_rl, "Reference", {"Name": "OutputBus"})
    ET.SubElement(r_bus, "ObjectRef", dict(orig_bus.attrib))
    apu_cl = ET.SubElement(apu_bc, "ChildrenList")
    apu_cl.append(apu_closed)
    apu_cl.append(apu_open)
    mixer_cl[apu_idx] = apu_bc

    # 5. GPU Inside BlendContainer -> dual-path (_closed and _open) + single-sound ramps on _closed
    gpu_closed_ref = att_refs["d30ku_inside_gpu_closed_45m"]
    gpu_open_ref = att_refs["d30ku_inside_gpu_open_45m"]
    gpu_bc = mixer_cl.find("./BlendContainer[@Name='d30_gpu_v4_inside']")
    assert gpu_bc is not None
    set_attenuation_ref(gpu_bc, gpu_closed_ref)
    gpu_cl = gpu_bc.find("ChildrenList")
    gpu_orig_children = list(gpu_cl.findall("./Sound"))
    assert len(gpu_orig_children) == 3

    gpu_closed_children: List[ET.Element] = []
    gpu_open_children: List[ET.Element] = []
    for gch in gpu_orig_children:
        gpu_cl.remove(gch)
        gch_open = clone_sound_for_open(gch, alloc, guid_counter, shared_wobj_pairs)
        gpu_closed_children.append(gch)
        gpu_open_children.append(gch_open)

    gpu_cl.append(
        make_branch_blend(
            "d30_gpu_v4_inside_closed", alloc, guid_counter, gpu_closed_ref, closed_pts, gpu_closed_children
        )
    )
    gpu_cl.append(
        make_branch_blend(
            "d30_gpu_v4_inside_open", alloc, guid_counter, gpu_open_ref, open_pts, gpu_open_children
        )
    )

    for rname in ("gpu_v3_in_ramp_up", "gpu_v3_in_ramp_down"):
        rsnd = mixer_cl.find(f"./Sound[@Name='{rname}']")
        assert rsnd is not None
        set_attenuation_ref(rsnd, gpu_closed_ref)

    # Verify gpu_v4_outside 100% untouched
    gpu_out = mixer_cl.find("./BlendContainer[@Name='d30_gpu_v4_outside']")
    assert gpu_out.find("./ReferenceList/Reference[@Name='Attenuation']/ObjectRef").get("Name") == "aircraft_player_outside_100m"

    # 6. Update FlightSim.mediaid with shared WObject entries (exact 76 media!)
    update_mediaid_shared(dst / "FlightSim.mediaid", shared_wobj_pairs)

    b.write_wwise_xml(dst / AM_REL, am)
    b.write_wwise_xml(dst / GP_REL, gp)

    # 7. Patch sound.xml (+16 D30KU_COCKPIT_DOOR RTPCs on inside events only)
    (dst / "Stage").mkdir(exist_ok=True)
    (dst / "Stage/sound.xml").write_bytes(patch_sound_xml((ACTIVE / "Stage/sound.xml").read_bytes()))

    return {
        "architecture": "DOOR-01 Strategy A (Dual-Path Bulkhead Crossfade)",
        "door_lvar": "T154_anim_cockpit_door",
        "door_rtpc": GP_DOOR_NAME,
        "door_ramping": {"RTPCRamping": 2, "FilterTimeUp": DOOR_UP, "FilterTimeDown": DOOR_DOWN, "Min": -1, "Max": 2, "InitialValue": 0},
        "crossfade_law": "raised_cosine_amplitude_cos2_sin2_phase_locked",
        "dead_zone": [-1.0, 0.10],
        "open_range": [0.10, 1.00],
        "door_z_m": DOOR_Z,
        "fe_eyepoint_m": list(FE_POS),
        "shared_media_clones": len(shared_wobj_pairs),
        "sharesets": SHARESETS,
        "bulkhead_math": math_checks,
    }


def guard_space02(proj: Path) -> None:
    for rel, exp in SPACE02_HASHES.items():
        got = sha256_file(proj / rel)
        assert got == exp, f"SPACE-02 baseline guard failed on {rel}: {got} != {exp}"


def build(out: Path, force: bool = False) -> dict:
    guard_space02(ACTIVE)
    out = out.resolve()
    protected = [ACTIVE.resolve(), (ROOT / "Long2x-Rollback").resolve(), (ROOT / "Tu154M-v0.5.5-Full").resolve()]
    for pr in protected:
        if out == pr or out.is_relative_to(pr):
            raise ValueError(f"Refusing to write inside protected path: {out}")
    if out.exists():
        if not force:
            raise FileExistsError(out)
        shutil.rmtree(out)

    # Record baseline 76 media IDs to verify 100% deduplication
    base_xml = ET.parse(ACTIVE / META_REL)
    base_media_ids = {f.findtext("ShortName"): int(f.get("Id")) for f in base_xml.findall(".//Media/File")}
    assert len(base_media_ids) == MEDIA_COUNT

    with tempfile.TemporaryDirectory(dir=ROOT, prefix="door01_tmp_") as td:
        dst = Path(td) / ACTIVE.name
        shutil.copytree(
            ACTIVE,
            dst,
            ignore=shutil.ignore_patterns(
                ".cache*", "*.prof", "*.wsettings", "*.validationcache",
                "GeneratedPCK", "GeneratedSoundBanks", "Stage", "Stage.json",
            ),
        )
        meta = author_door01(dst)
        b.EXPECTED_EVENTS = [e.get("Name") for e in base_xml.findall(".//Events/Event")]
        b.EXPECTED_GPS = [e.get("Name") for e in base_xml.findall(".//GameParameters/GameParameter")] + [GP_DOOR_NAME]
        b.WWISE_PROJECT = dst
        bank = b.generate_bank_and_pck(MEDIA_COUNT)

        # Verify media deduplication (exact same 76 Media IDs) and MaxAttenuation
        gen_xml = ET.parse(dst / META_REL).getroot()
        gen_media_ids = {f.findtext("ShortName"): int(f.get("Id")) for f in gen_xml.findall(".//Media/File")}
        assert gen_media_ids == base_media_ids, f"Media ID mismatch: {len(gen_media_ids)} vs {len(base_media_ids)}"

        ev_max_att = {e.get("Name"): e.get("MaxAttenuation") for e in gen_xml.findall(".//Events/Event")}
        for ev_name, ma in ev_max_att.items():
            if ev_name.endswith("_outside"):
                assert ma == "100", f"Expected MaxAttenuation=100 on {ev_name}, got {ma}"
            else:
                assert ma == "45", f"Expected MaxAttenuation=45 on {ev_name}, got {ma}"

        shutil.copyfile(bank, dst / "Stage" / PCK_NAME)
        stage_hashes = {
            "sound.xml": sha256_file(dst / "Stage/sound.xml"),
            PCK_NAME: sha256_file(dst / "Stage" / PCK_NAME),
        }
        (dst / "Stage.json").write_text(json.dumps(stage_hashes, indent=2), encoding="utf-8")
        meta["media_count"] = MEDIA_COUNT
        meta["event_count"] = len(b.EXPECTED_EVENTS)
        meta["game_parameter_count"] = len(b.EXPECTED_GPS)
        meta["event_max_attenuation"] = ev_max_att
        meta["stage_hashes"] = stage_hashes
        meta["file_hashes"] = {
            str(AM_REL).replace("\\", "/"): sha256_file(dst / AM_REL),
            str(GP_REL).replace("\\", "/"): sha256_file(dst / GP_REL),
            str(ATT_REL).replace("\\", "/"): sha256_file(dst / ATT_REL),
            str(META_REL).replace("\\", "/"): sha256_file(dst / META_REL),
            "FlightSim.mediaid": sha256_file(dst / "FlightSim.mediaid"),
        }
        (dst / "DOOR-01.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")

        export_files = [
            AM_REL, GP_REL, ATT_REL, META_REL,
            Path("FlightSim.mediaid"), Path("DOOR-01.json"), Path("Stage.json"),
            Path("Stage/sound.xml"), Path("Stage/" + PCK_NAME),
        ]
        for rel in export_files:
            (out / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(dst / rel, out / rel)
        print("DOOR-01", MEDIA_COUNT, stage_hashes)
        return stage_hashes


def main() -> int:
    if not __debug__:
        raise RuntimeError("Assertions required")
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("out", type=Path, help="Output candidate directory")
    ap.add_argument("--force", action="store_true", help="Overwrite existing output directory")
    args = ap.parse_args()
    build(args.out, force=args.force)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
