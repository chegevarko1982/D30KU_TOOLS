#!/usr/bin/env python3
"""Build, stage, and optionally apply WWISE-02 (Full E1 Inside Suite)
into F:\\D30KU_TOOLS\\WwiseProject and Tu154M-Audio-Dev PackageSources\\Audio.

Never modifies C:\\MSFS 2024 SDK, F:\\MSFS2024_ADDONS, Packages\\, or
Baseline\\before_wwise01_e0e4cbaf.xml.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import shutil
import struct
import subprocess
import tempfile
import time
import wave
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np

ROOT = Path(__file__).resolve().parent
DEV_PROJECT = ROOT / "Tu154M-v0.5.5-Full" / "SDK-Dev" / "SDKProject"
AUDIO_DIR = DEV_PROJECT / "PackageSources" / "Audio"
BASELINE_XML = DEV_PROJECT / "Baseline" / "before_wwise01_e0e4cbaf.xml"
BASELINE_SHA256 = "e0e4cbaf7d8a05e26bb3b88d59ebe71e6a656d50dd05ff0c5624eab2b0d7a6f4"

WWISE_PROJECT = ROOT / "WwiseProject"
STAGE_DIR = WWISE_PROJECT / "PilotStageW2"
E1_JSON = ROOT / "WWISE-01-E1.json"
NORM_JSON = ROOT / "WWISE-02-NORM.json"

TARGET_RMS_DBFS = -18.0
PEAK_CEIL_DBFS = -2.0
ONESHOT_WAVS = {
    "d30_e1_left_inside_starter.wav",
    "d30_e1_left_inside_ignition.wav",
    "d30_e1_left_inside_shutdown.wav",
}
PRE_NORM_PCK_SHA256 = "eff391b7ffea1574e000fde3c6fef6977acb75ded93bc2a38153e46634658df0"

WWISE_CONSOLE = Path(
    r"C:\Audiokinetic\Wwise2022.1.13.8454\Authoring\x64\Release\bin\WwiseConsole.exe"
)
FILE_PACKAGER = Path(
    r"C:\Audiokinetic\Wwise2022.1.13.8454\Authoring\x64\Release\bin\Tools\FilePackager.Console.exe"
)

BANK_NAME = "D30KU_Tu154M"

# Shared ShareSet & Bus IDs verified in WwiseSampleProject_MFS2024
ATTENUATION_SPREAD60 = (
    "aircraft_player_inside_3m_spread60",
    "{E5BA7825-D277-4FBD-82CE-959A935C914A}",
    "{60292DF5-73DF-4CD4-B755-61C8D02B90BD}",
)
CONVERSION_DEFAULT = (
    "Default Conversion Settings",
    "{6D1B890C-9826-4384-BF07-C15223E9FB56}",
    "{72C899CE-308C-4CA7-87C0-8E1504B1D757}",
)
BUS_WU = "{D8341C40-AF31-4D5B-9D65-E60D709F4609}"
BUS_PLAYER = ("aircraft_wwisedata_player", "{F4F38FB6-3CC3-4EE9-9F11-8CD46992EA96}", BUS_WU)
BUS_JETWHINE = ("jetwhine_inside_generic", "{5BB4ECC9-B3A0-4D98-9482-4067DE3E3006}", BUS_WU)
BUS_COMBUSTION = ("combustion_inside_generic", "{F900BE9D-5340-45F1-B91E-571D4C83E671}", BUS_WU)

GP_WU_ID = "{B1E10001-304B-4154-8001-000000000001}"
AM_WU_ID = "{B1E10010-304B-4154-8001-000000000010}"
EV_WU_ID = "{B1E10020-304B-4154-8001-000000000020}"

GP_ENG_MIX = ("D30KU_T154SND_ENG_MIX", "{B1E10002-304B-4154-8001-000000000002}")
GP_N2_1 = ("SIMVAR_TURB_ENG_N2_1", "{B1E10003-304B-4154-8001-000000000003}")
GP_E1_INT_G = ("D30KU_T154SND_E1_INT_G", "{B1E10004-304B-4154-8001-000000000004}")
GP_MASTER_CUT = ("D30KU_T154SND_MASTER_CUT", "{B1E10005-304B-4154-8001-000000000005}")

EXPECTED_EVENTS = [
    "Play_D30KU_Tu154M_eng1_starter_inside",
    "Play_D30KU_Tu154M_eng1_combustion_start_inside",
    "Play_D30KU_Tu154M_eng1_shutdown_inside",
    "Play_D30KU_Tu154M_e1_inside_continuous",
]
EXPECTED_GPS = [
    "D30KU_T154SND_ENG_MIX",
    "SIMVAR_TURB_ENG_N2_1",
    "D30KU_T154SND_E1_INT_G",
    "D30KU_T154SND_MASTER_CUT",
]


def fnv1_32(name: str) -> int:
    h = 2166136261
    for b in name.lower().encode("ascii"):
        h = ((h * 16777619) ^ b) & 0xFFFFFFFF
    return h


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def atomic_write_bump_mtime(target: Path, data: bytes) -> None:
    prev_sec = target.stat().st_mtime_ns // 1_000_000_000 if target.exists() else 0
    tmp = target.with_name(target.name + ".wwise02.tmp")
    try:
        tmp.write_bytes(data)
        now = time.time()
        if prev_sec and int(now) <= prev_sec:
            time.sleep(prev_sec + 1 - now + 0.02)
        os.utime(tmp, None)
        os.replace(tmp, target)
    finally:
        if tmp.exists():
            tmp.unlink()


def guid_seq(prefix_hex: int, idx: int) -> str:
    return f"{{B1E1{prefix_hex:04X}-304B-4154-8001-{idx:012X}}}"


class IdAllocator:
    def __init__(self, forbidden_ids: set[str]):
        self.forbidden = forbidden_ids
        self.used: set[str] = set()
        self.next_short = 100200001

    def alloc_short_id(self, fixed: Optional[int] = None) -> str:
        if fixed is not None:
            sid = str(fixed)
        else:
            while str(self.next_short) in self.forbidden or str(self.next_short) in self.used:
                self.next_short += 1
            sid = str(self.next_short)
            self.next_short += 1
        if sid in self.forbidden or sid in self.used:
            raise ValueError(f"ShortID collision: {sid}")
        self.used.add(sid)
        return sid


def legacy_vol_to_db(out_val: float) -> float:
    if out_val <= 0.0:
        return -200.0
    return round(20.0 * math.log10(out_val / 100.0), 2)


def legacy_pitch_to_cents(ratio: float) -> float:
    return round(1200.0 * math.log2(ratio), 1)


def extend_curve_to_range(
    pts: List[Tuple[float, float]], x_min: float = 0.0, x_max: float = 120.0
) -> List[Tuple[float, float]]:
    out = sorted(pts, key=lambda p: p[0])
    if out[0][0] > x_min:
        out.insert(0, (x_min, out[0][1]))
    if out[-1][0] < x_max:
        out.append((x_max, out[-1][1]))
    # Deduplicate identical X while keeping order
    dedup: List[Tuple[float, float]] = []
    for x, y in out:
        if dedup and abs(dedup[-1][0] - x) < 1e-6:
            dedup[-1] = (x, y)
        else:
            dedup.append((x, y))
    return dedup


def make_rtpc_element(
    rtpc_id: str,
    short_id: str,
    prop_name: str,
    gp_name: str,
    gp_id: str,
    curve_id: str,
    points: Sequence[Tuple[float, float]],
) -> ET.Element:
    assert prop_name in ("Volume", "Pitch")
    curve_flags = "3" if prop_name == "Volume" else "65537"

    rtpc = ET.Element("RTPC", {"Name": "", "ID": rtpc_id, "ShortID": short_id})
    pl = ET.SubElement(rtpc, "PropertyList")
    ET.SubElement(pl, "Property", {"Name": "PropertyName", "Type": "string", "Value": prop_name})

    rl = ET.SubElement(rtpc, "ReferenceList")
    r_ctrl = ET.SubElement(rl, "Reference", {"Name": "ControlInput"})
    ET.SubElement(
        r_ctrl,
        "ObjectRef",
        {"Name": gp_name, "ID": gp_id, "WorkUnitID": GP_WU_ID},
    )
    r_crv = ET.SubElement(rl, "Reference", {"Name": "Curve"})
    custom = ET.SubElement(r_crv, "Custom")
    curve = ET.SubElement(custom, "Curve", {"Name": "", "ID": curve_id})
    cpl = ET.SubElement(curve, "PropertyList")
    ET.SubElement(cpl, "Property", {"Name": "Flags", "Type": "int32", "Value": curve_flags})
    pt_list = ET.SubElement(curve, "PointList")

    n = len(points)
    for idx, (xp, yp) in enumerate(points):
        pt = ET.SubElement(pt_list, "Point")
        ET.SubElement(pt, "XPos").text = f"{xp:g}"
        ET.SubElement(pt, "YPos").text = f"{yp:g}"
        flags = "5" if idx == 0 else ("37" if idx == n - 1 else "0")
        ET.SubElement(pt, "Flags").text = flags
        if idx < n - 1:
            ET.SubElement(pt, "SegmentShape").text = "Linear"
    return rtpc


def make_sound_element(
    alloc: IdAllocator,
    name: str,
    wav_filename: str,
    sound_id: str,
    short_id: str,
    source_id: str,
    base_vol_db: float,
    bus: Tuple[str, str, str],
    loop: bool,
    rtpc_specs: Sequence[Tuple[str, str, str, Sequence[Tuple[float, float]]]],
    prefix_hex: int,
    override_positioning: bool = True,
    override_conversion: bool = True,
) -> ET.Element:
    snd = ET.Element("Sound", {"Name": name, "ID": sound_id, "ShortID": short_id})
    pl = ET.SubElement(snd, "PropertyList")
    if override_positioning:
        ET.SubElement(pl, "Property", {"Name": "3DSpatialization", "Type": "int16", "Value": "2"})
    ET.SubElement(
        pl,
        "Property",
        {"Name": "IsLoopingEnabled", "Type": "bool", "Value": "True" if loop else "False"},
    )
    if override_conversion:
        ET.SubElement(pl, "Property", {"Name": "OverrideConversion", "Type": "bool", "Value": "True"})
    ET.SubElement(pl, "Property", {"Name": "OverrideOutput", "Type": "bool", "Value": "True"})
    if override_positioning:
        ET.SubElement(pl, "Property", {"Name": "OverridePositioning", "Type": "bool", "Value": "True"})
    vol_prop = ET.SubElement(pl, "Property", {"Name": "Volume", "Type": "Real64"})
    vl = ET.SubElement(vol_prop, "ValueList")
    ET.SubElement(vl, "Value").text = f"{base_vol_db:g}"

    rl = ET.SubElement(snd, "ReferenceList")
    if override_positioning:
        r_att = ET.SubElement(rl, "Reference", {"Name": "Attenuation"})
        ET.SubElement(
            r_att,
            "ObjectRef",
            {
                "Name": ATTENUATION_SPREAD60[0],
                "ID": ATTENUATION_SPREAD60[1],
                "WorkUnitID": ATTENUATION_SPREAD60[2],
            },
        )
    if override_conversion:
        r_conv = ET.SubElement(rl, "Reference", {"Name": "Conversion"})
        ET.SubElement(
            r_conv,
            "ObjectRef",
            {
                "Name": CONVERSION_DEFAULT[0],
                "ID": CONVERSION_DEFAULT[1],
                "WorkUnitID": CONVERSION_DEFAULT[2],
            },
        )
    r_bus = ET.SubElement(rl, "Reference", {"Name": "OutputBus"})
    ET.SubElement(r_bus, "ObjectRef", {"Name": bus[0], "ID": bus[1], "WorkUnitID": bus[2]})

    cl = ET.SubElement(snd, "ChildrenList")
    stem = Path(wav_filename).stem
    afs = ET.SubElement(cl, "AudioFileSource", {"Name": stem, "ID": source_id})
    ET.SubElement(afs, "Language").text = "SFX"
    ET.SubElement(afs, "AudioFile").text = wav_filename

    if rtpc_specs:
        ol = ET.SubElement(snd, "ObjectLists")
        ol_rtpc = ET.SubElement(ol, "ObjectList", {"Name": "RTPC"})
        for ridx, (prop_name, gp_name, gp_id, pts) in enumerate(rtpc_specs):
            ref = ET.SubElement(ol_rtpc, "Reference")
            loc = ET.SubElement(ref, "Local")
            loc.append(
                make_rtpc_element(
                    guid_seq(prefix_hex, 10 + ridx * 2),
                    alloc.alloc_short_id(),
                    prop_name,
                    gp_name,
                    gp_id,
                    guid_seq(prefix_hex, 11 + ridx * 2),
                    pts,
                )
            )

    asl = ET.SubElement(snd, "ActiveSourceList")
    ET.SubElement(asl, "ActiveSource", {"Name": stem, "ID": source_id, "Platform": "Linked"})
    return snd


def _measure_wav(x: np.ndarray, sr: int) -> Tuple[float, float, float]:
    rms_db = 20.0 * math.log10(max(float(np.sqrt(np.mean(x * x))), 1e-12))
    pk_db = 20.0 * math.log10(max(float(np.max(np.abs(x))), 1e-12))
    win = sr
    hop = max(sr // 4, 1)
    w_rms = [
        20.0 * math.log10(max(float(np.sqrt(np.mean(x[st : st + win] ** 2))), 1e-12))
        for st in range(0, max(1, len(x) - win + 1), hop)
    ]
    act90_db = float(np.percentile(w_rms, 90)) if w_rms else rms_db
    return rms_db, act90_db, pk_db


def normalize_and_verify_wavs() -> Tuple[Dict[str, dict], Dict[str, float], List[dict]]:
    if not E1_JSON.is_file():
        raise FileNotFoundError(f"Missing {E1_JSON}")
    meta = json.loads(E1_JSON.read_text(encoding="utf-8"))
    sounds_by_name: Dict[str, dict] = {}
    norm_gains: Dict[str, float] = {}
    norm_records: List[dict] = []
    sfx_dir = WWISE_PROJECT / "Originals" / "SFX"
    sfx_dir.mkdir(parents=True, exist_ok=True)

    for s in sorted(meta["sounds"], key=lambda r: Path(r["file"]).name):
        fn = Path(s["file"]).name
        src_wav = AUDIO_DIR / fn
        if not src_wav.is_file():
            raise FileNotFoundError(f"Missing DEV WAV: {src_wav}")
        src_sha = sha256_file(src_wav)
        if src_sha.lower() != s["sha256"].lower():
            raise ValueError(f"WAV SHA256 mismatch for {fn}: {src_sha} != {s['sha256']}")

        with wave.open(str(src_wav), "rb") as w:
            ch, sw, sr, nframes = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()
            if (sr, ch, sw) != (48000, 1, 2):
                raise ValueError(f"Unexpected WAV format for {fn}: {(sr, ch, sw)}")
            raw = w.readframes(nframes)

        x = np.frombuffer(raw, dtype="<i2").astype(np.float64) / 32768.0
        if len(x) != nframes:
            raise ValueError(f"Frame count mismatch reading {fn}")

        rms0, act0, pk0 = _measure_wav(x, sr)
        is_oneshot = fn in ONESHOT_WAVS
        mode = "active_p90" if is_oneshot else "loop_rms"
        ref = act0 if is_oneshot else rms0
        desired = TARGET_RMS_DBFS - ref
        max_gain = PEAK_CEIL_DBFS - pk0
        gain_db = min(desired, max_gain)
        clamped = desired > max_gain

        scale = 10.0 ** (gain_db / 20.0)
        y_float = np.clip(x * scale, -1.0, 32767.0 / 32768.0)
        y_i16 = np.clip(np.rint(y_float * 32768.0), -32768, 32767).astype("<i2")

        dst_wav = sfx_dir / fn
        tmp_wav = dst_wav.with_name(dst_wav.name + ".norm.tmp")
        try:
            with wave.open(str(tmp_wav), "wb") as wo:
                wo.setparams((ch, sw, sr, 0, "NONE", "not compressed"))
                wo.writeframes(y_i16.tobytes())
            os.replace(tmp_wav, dst_wav)
        finally:
            if tmp_wav.exists():
                tmp_wav.unlink()

        with wave.open(str(dst_wav), "rb") as wv:
            if (wv.getframerate(), wv.getnchannels(), wv.getsampwidth(), wv.getnframes()) != (
                sr,
                ch,
                sw,
                nframes,
            ):
                raise RuntimeError(f"Post-write format/frame mismatch on {dst_wav}")
            raw_out = wv.readframes(nframes)
        x_out = np.frombuffer(raw_out, dtype="<i2").astype(np.float64) / 32768.0
        rms1, act1, pk1 = _measure_wav(x_out, sr)
        if pk1 > PEAK_CEIL_DBFS + 0.05:
            raise RuntimeError(f"Normalized peak {pk1:.2f} exceeds ceiling for {fn}")

        sounds_by_name[fn] = s
        norm_gains[fn] = gain_db
        norm_records.append(
            {
                "filename": fn,
                "source_path": str(src_wav),
                "source_sha256": src_sha,
                "output_path": str(dst_wav),
                "output_sha256": sha256_file(dst_wav),
                "mode": mode,
                "frames": nframes,
                "sample_rate": sr,
                "channels": ch,
                "bit_depth": sw * 8,
                "rms_before_dbfs": round(rms0, 2),
                "active90_before_dbfs": round(act0, 2),
                "peak_before_dbfs": round(pk0, 2),
                "applied_gain_db": round(gain_db, 4),
                "clamped": clamped,
                "rms_after_dbfs": round(rms1, 2),
                "active90_after_dbfs": round(act1, 2),
                "peak_after_dbfs": round(pk1, 2),
                "wwise_objects": [],
            }
        )

    if len(sounds_by_name) != 16:
        raise ValueError(f"Expected 16 E1 Inside WAVs, got {len(sounds_by_name)}")
    return sounds_by_name, norm_gains, norm_records


def write_wwise_xml(path: Path, root: ET.Element) -> None:
    ET.indent(root, space="\t")
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(delete=False) as tf:
        tmp = Path(tf.name)
    try:
        ET.ElementTree(root).write(tmp, encoding="utf-8", xml_declaration=True)
        data = tmp.read_bytes()
    finally:
        if tmp.exists():
            tmp.unlink()
    ET.fromstring(data)
    path.write_bytes(data)


def write_game_parameters() -> None:
    doc = ET.Element(
        "WwiseDocument",
        {"Type": "WorkUnit", "ID": GP_WU_ID, "SchemaVersion": "110"},
    )
    gps = ET.SubElement(doc, "GameParameters")
    wu = ET.SubElement(
        gps,
        "WorkUnit",
        {"Name": BANK_NAME, "ID": GP_WU_ID, "PersistMode": "Standalone"},
    )
    cl = ET.SubElement(wu, "ChildrenList")

    specs = [
        (GP_ENG_MIX[0], GP_ENG_MIX[1], "LocalVar T154SND_eng_mix (0..1)", "0", "0", "1"),
        (GP_N2_1[0], GP_N2_1[1], "TURB ENG N2:1 Percent (0..120)", "0", "0", "120"),
        (GP_E1_INT_G[0], GP_E1_INT_G[1], "LocalVar T154SND_e1_int_G (0..2)", "0", "0", "2"),
        (GP_MASTER_CUT[0], GP_MASTER_CUT[1], "LocalVar T154SND_master_cut (0..1)", "0", "0", "1"),
    ]
    for name, gid, comment, init, vmin, vmax in specs:
        gp = ET.SubElement(cl, "GameParameter", {"Name": name, "ID": gid})
        ET.SubElement(gp, "Comment").text = comment
        pl = ET.SubElement(gp, "PropertyList")
        ET.SubElement(pl, "Property", {"Name": "InitialValue", "Type": "Real64", "Value": init})
        ET.SubElement(pl, "Property", {"Name": "Max", "Type": "Real64", "Value": vmax})
        ET.SubElement(pl, "Property", {"Name": "Min", "Type": "Real64", "Value": vmin})

    write_wwise_xml(WWISE_PROJECT / "Game Parameters" / f"{BANK_NAME}.wwu", doc)


def extract_legacy_curves(entry: dict) -> Tuple[List[Tuple[float, float]], List[Tuple[float, float]]]:
    vol_pts: List[Tuple[float, float]] = []
    pitch_pts: List[Tuple[float, float]] = []
    for c in entry["controls"]:
        if c["type"] == "VolumeCurve":
            vol_pts = [(float(p["SimValue"]), legacy_vol_to_db(float(p["Output"]))) for p in c["points"]]
        elif c["type"] == "PitchCurve":
            pitch_pts = [
                (float(p["SimValue"]), legacy_pitch_to_cents(float(p["Output"]))) for p in c["points"]
            ]
    return extend_curve_to_range(vol_pts), extend_curve_to_range(pitch_pts)


def write_actor_mixer_and_events(
    sounds_by_name: Dict[str, dict], norm_gains: Dict[str, float]
) -> Dict[str, List[dict]]:
    forbidden = set((WWISE_PROJECT / "structureIDs.txt").read_text(encoding="utf-8").split())
    forbidden |= set((WWISE_PROJECT / "mediaIDs.txt").read_text(encoding="utf-8").split())
    alloc = IdAllocator(forbidden)
    wwise_objects_by_wav: Dict[str, List[dict]] = {}

    def comp_vol(obj_name: str, wav_fn: str, pre_norm_db: float) -> float:
        vol = round(pre_norm_db - norm_gains[wav_fn], 1)
        wwise_objects_by_wav.setdefault(wav_fn, []).append(
            {
                "object_name": obj_name,
                "pre_norm_vol_db": pre_norm_db,
                "wwise_base_vol_db": vol,
            }
        )
        return vol

    am_doc = ET.Element(
        "WwiseDocument",
        {"Type": "WorkUnit", "ID": AM_WU_ID, "SchemaVersion": "110"},
    )
    ao = ET.SubElement(am_doc, "AudioObjects")
    wu = ET.SubElement(
        ao,
        "WorkUnit",
        {"Name": BANK_NAME, "ID": AM_WU_ID, "PersistMode": "Standalone"},
    )
    wu_cl = ET.SubElement(wu, "ChildrenList")

    mixer = ET.SubElement(
        wu_cl,
        "ActorMixer",
        {
            "Name": BANK_NAME,
            "ID": "{B1E10011-304B-4154-8001-000000000011}",
            "ShortID": alloc.alloc_short_id(100000011),
        },
    )
    mpl = ET.SubElement(mixer, "PropertyList")
    ET.SubElement(mpl, "Property", {"Name": "OverrideConversion", "Type": "bool", "Value": "True"})
    ET.SubElement(mpl, "Property", {"Name": "OverrideOutput", "Type": "bool", "Value": "True"})
    mrl = ET.SubElement(mixer, "ReferenceList")
    rc = ET.SubElement(mrl, "Reference", {"Name": "Conversion"})
    ET.SubElement(
        rc,
        "ObjectRef",
        {"Name": CONVERSION_DEFAULT[0], "ID": CONVERSION_DEFAULT[1], "WorkUnitID": CONVERSION_DEFAULT[2]},
    )
    rb = ET.SubElement(mrl, "Reference", {"Name": "OutputBus"})
    ET.SubElement(rb, "ObjectRef", {"Name": BUS_PLAYER[0], "ID": BUS_PLAYER[1], "WorkUnitID": BUS_PLAYER[2]})
    mcl = ET.SubElement(mixer, "ChildrenList")

    # 1. Starter
    starter_id = "{B1E10012-304B-4154-8001-000000000012}"
    mcl.append(
        make_sound_element(
            alloc,
            "d30_e1_left_inside_starter",
            "d30_e1_left_inside_starter.wav",
            starter_id,
            alloc.alloc_short_id(100000012),
            "{B1E10013-304B-4154-8001-000000000013}",
            comp_vol("d30_e1_left_inside_starter", "d30_e1_left_inside_starter.wav", 12.0),
            BUS_JETWHINE,
            False,
            [
                ("Volume", GP_ENG_MIX[0], GP_ENG_MIX[1], [(0.0, -200.0), (1.0, 0.0)]),
                ("Volume", GP_N2_1[0], GP_N2_1[1], [(0.0, 0.0), (120.0, 0.0)]),
            ],
            prefix_hex=0x0100,
        )
    )

    # 2. Ignition
    ignition_id = "{B1E10101-304B-4154-8001-000000000001}"
    mcl.append(
        make_sound_element(
            alloc,
            "d30_e1_left_inside_ignition",
            "d30_e1_left_inside_ignition.wav",
            ignition_id,
            alloc.alloc_short_id(100000101),
            "{B1E10102-304B-4154-8001-000000000002}",
            comp_vol("d30_e1_left_inside_ignition", "d30_e1_left_inside_ignition.wav", 10.0),
            BUS_COMBUSTION,
            False,
            [
                ("Volume", GP_MASTER_CUT[0], GP_MASTER_CUT[1], [(0.0, 0.0), (1.0, -200.0)]),
                ("Volume", GP_N2_1[0], GP_N2_1[1], [(0.0, 0.0), (120.0, 0.0)]),
            ],
            prefix_hex=0x0200,
        )
    )

    # 3. Shutdown
    shutdown_id = "{B1E10201-304B-4154-8001-000000000001}"
    mcl.append(
        make_sound_element(
            alloc,
            "d30_e1_left_inside_shutdown",
            "d30_e1_left_inside_shutdown.wav",
            shutdown_id,
            alloc.alloc_short_id(100000201),
            "{B1E10202-304B-4154-8001-000000000002}",
            comp_vol("d30_e1_left_inside_shutdown", "d30_e1_left_inside_shutdown.wav", 4.0),
            BUS_COMBUSTION,
            False,
            [
                ("Volume", GP_MASTER_CUT[0], GP_MASTER_CUT[1], [(0.0, 0.0), (1.0, -200.0)]),
            ],
            prefix_hex=0x0300,
        )
    )

    # 4. Continuous BlendContainer (14 looping children)
    blend_id = "{B1E10300-304B-4154-8001-000000000000}"
    bc = ET.SubElement(
        mcl,
        "BlendContainer",
        {
            "Name": "d30_e1_inside_continuous",
            "ID": blend_id,
            "ShortID": alloc.alloc_short_id(100000300),
        },
    )
    bpl = ET.SubElement(bc, "PropertyList")
    ET.SubElement(bpl, "Property", {"Name": "3DSpatialization", "Type": "int16", "Value": "2"})
    ET.SubElement(bpl, "Property", {"Name": "OverrideConversion", "Type": "bool", "Value": "True"})
    ET.SubElement(bpl, "Property", {"Name": "OverrideOutput", "Type": "bool", "Value": "True"})
    ET.SubElement(bpl, "Property", {"Name": "OverridePositioning", "Type": "bool", "Value": "True"})

    brl = ET.SubElement(bc, "ReferenceList")
    ba = ET.SubElement(brl, "Reference", {"Name": "Attenuation"})
    ET.SubElement(
        ba,
        "ObjectRef",
        {
            "Name": ATTENUATION_SPREAD60[0],
            "ID": ATTENUATION_SPREAD60[1],
            "WorkUnitID": ATTENUATION_SPREAD60[2],
        },
    )
    bcnv = ET.SubElement(brl, "Reference", {"Name": "Conversion"})
    ET.SubElement(
        bcnv,
        "ObjectRef",
        {"Name": CONVERSION_DEFAULT[0], "ID": CONVERSION_DEFAULT[1], "WorkUnitID": CONVERSION_DEFAULT[2]},
    )
    bbus = ET.SubElement(brl, "Reference", {"Name": "OutputBus"})
    ET.SubElement(
        bbus,
        "ObjectRef",
        {"Name": BUS_COMBUSTION[0], "ID": BUS_COMBUSTION[1], "WorkUnitID": BUS_COMBUSTION[2]},
    )

    bcl = ET.SubElement(bc, "ChildrenList")

    # Helper to build each child
    def add_loop_child(
        idx: int,
        name: str,
        wav_file: str,
        bus: Tuple[str, str, str],
        base_vol: float,
        vol_pts: List[Tuple[float, float]],
        pitch_pts: List[Tuple[float, float]],
    ) -> None:
        prefix = 0x1000 + idx
        bcl.append(
            make_sound_element(
                alloc,
                name,
                wav_file,
                guid_seq(prefix, 1),
                alloc.alloc_short_id(),
                guid_seq(prefix, 2),
                comp_vol(name, wav_file, base_vol),
                bus,
                True,
                [
                    ("Volume", GP_N2_1[0], GP_N2_1[1], vol_pts),
                    ("Pitch", GP_N2_1[0], GP_N2_1[1], pitch_pts),
                ],
                prefix_hex=prefix,
                override_positioning=False,
                override_conversion=False,
            )
        )

    # Child 1: rising startup & idle compressor whine (calibrated to cockpit reference)
    add_loop_child(
        1,
        "e1_in_compressor_whine_startup_idle",
        "d30_e1_left_inside_compressor_harmonics_mid.wav",
        BUS_JETWHINE,
        2.0,
        [(0, -200), (18, -200), (25, -18), (40, -6), (55, 0), (60, 0), (65, -3), (72, -200), (120, -200)],
        [(0, -1200), (20, -1200), (35, -500), (45, -150), (52, 150), (60, 450), (72, 650), (120, 650)],
    )

    # Child 2: engine_body_idle (custom Vol, legacy Pitch)
    _, idle_pitch = extract_legacy_curves(sounds_by_name["d30_e1_left_inside_engine_body_idle.wav"])
    add_loop_child(
        2,
        "e1_in_engine_body_idle",
        "d30_e1_left_inside_engine_body_idle.wav",
        BUS_COMBUSTION,
        4.0,
        [(0, -200), (15, -200), (22, -18), (30, -6), (50, 0), (60.6, 0), (63, -3.5), (67.2, -200), (120, -200)],
        idle_pitch,
    )

    # Child 3: low_frequency_bed (custom Vol, legacy Pitch)
    _, lfb_pitch = extract_legacy_curves(sounds_by_name["d30_e1_left_inside_low_frequency_bed.wav"])
    add_loop_child(
        3,
        "e1_in_low_frequency_bed",
        "d30_e1_left_inside_low_frequency_bed.wav",
        BUS_COMBUSTION,
        -4.0,
        [(0, -200), (15, -200), (25, -24), (53.9, -14), (65.5, -12), (80.2, -9), (100, -6), (120, -6)],
        lfb_pitch,
    )

    # Children 4..14: exact legacy Vol/Pitch curves + calibrated base gains
    legacy_specs = [
        ("e1_in_engine_body_low", "d30_e1_left_inside_engine_body_low.wav", BUS_COMBUSTION, 4.0),
        ("e1_in_engine_body_mid", "d30_e1_left_inside_engine_body_mid.wav", BUS_COMBUSTION, 3.0),
        ("e1_in_engine_body_high", "d30_e1_left_inside_engine_body_high.wav", BUS_COMBUSTION, 2.0),
        ("e1_in_engine_body_takeoff", "d30_e1_left_inside_engine_body_takeoff.wav", BUS_COMBUSTION, 0.0),
        ("e1_in_compressor_harmonics_mid", "d30_e1_left_inside_compressor_harmonics_mid.wav", BUS_JETWHINE, 4.0),
        ("e1_in_compressor_harmonics_high", "d30_e1_left_inside_compressor_harmonics_high.wav", BUS_JETWHINE, 4.0),
        ("e1_in_compressor_harmonics_takeoff", "d30_e1_left_inside_compressor_harmonics_takeoff.wav", BUS_JETWHINE, 2.0),
        ("e1_in_structure_resonance_mid", "d30_e1_left_inside_structure_resonance_mid.wav", BUS_COMBUSTION, 2.0),
        ("e1_in_structure_resonance_high", "d30_e1_left_inside_structure_resonance_high.wav", BUS_COMBUSTION, 2.0),
        ("e1_in_structure_resonance_takeoff", "d30_e1_left_inside_structure_resonance_takeoff.wav", BUS_COMBUSTION, 2.0),
        ("e1_in_engine_texture_high", "d30_e1_left_inside_engine_texture_high.wav", BUS_COMBUSTION, 2.0),
    ]
    for offset, (cname, wav_fn, bus, bvol) in enumerate(legacy_specs, start=4):
        vp, pp = extract_legacy_curves(sounds_by_name[wav_fn])
        add_loop_child(offset, cname, wav_fn, bus, bvol, vp, pp)

    # BlendContainer parent gate RTPCs
    bol = ET.SubElement(bc, "ObjectLists")
    bol_rtpc = ET.SubElement(bol, "ObjectList", {"Name": "RTPC"})
    parent_rtpcs = [
        (
            GP_E1_INT_G[0],
            GP_E1_INT_G[1],
            [(0.0, -200.0), (0.05, -26.0), (0.25, -12.0), (0.5, -6.0), (0.76, -2.4), (1.0, 0.0), (2.0, 6.0)],
        ),
        (
            GP_MASTER_CUT[0],
            GP_MASTER_CUT[1],
            [(0.0, 0.0), (1.0, -200.0)],
        ),
    ]
    for ridx, (gname, gid, pts) in enumerate(parent_rtpcs):
        ref = ET.SubElement(bol_rtpc, "Reference")
        loc = ET.SubElement(ref, "Local")
        loc.append(
            make_rtpc_element(
                guid_seq(0x0300, 1 + ridx * 2),
                alloc.alloc_short_id(),
                "Volume",
                gname,
                gid,
                guid_seq(0x0300, 2 + ridx * 2),
                pts,
            )
        )

    am_path = (
        WWISE_PROJECT
        / "Actor-Mixer Hierarchy"
        / "AIRCRAFTS"
        / "AIRCRAFT_WWISEDATA"
        / "AIRCRAFT_PLAYER"
        / f"{BANK_NAME}.wwu"
    )
    write_wwise_xml(am_path, am_doc)

    # Events WWU
    ev_doc = ET.Element(
        "WwiseDocument",
        {"Type": "WorkUnit", "ID": EV_WU_ID, "SchemaVersion": "110"},
    )
    evs = ET.SubElement(ev_doc, "Events")
    ev_wu = ET.SubElement(
        evs,
        "WorkUnit",
        {"Name": BANK_NAME, "ID": EV_WU_ID, "PersistMode": "Standalone"},
    )
    ev_cl = ET.SubElement(ev_wu, "ChildrenList")

    event_defs = [
        (
            "Play_D30KU_Tu154M_eng1_starter_inside",
            "{B1E10021-304B-4154-8001-000000000021}",
            "{B1E10022-304B-4154-8001-000000000022}",
            100000022,
            "0.05",
            "d30_e1_left_inside_starter",
            starter_id,
        ),
        (
            "Play_D30KU_Tu154M_eng1_combustion_start_inside",
            "{B1E10023-304B-4154-8001-000000000023}",
            "{B1E10024-304B-4154-8001-000000000024}",
            100000024,
            "0.05",
            "d30_e1_left_inside_ignition",
            ignition_id,
        ),
        (
            "Play_D30KU_Tu154M_eng1_shutdown_inside",
            "{B1E10025-304B-4154-8001-000000000025}",
            "{B1E10026-304B-4154-8001-000000000026}",
            100000026,
            "0.05",
            "d30_e1_left_inside_shutdown",
            shutdown_id,
        ),
        (
            "Play_D30KU_Tu154M_e1_inside_continuous",
            "{B1E10027-304B-4154-8001-000000000027}",
            "{B1E10028-304B-4154-8001-000000000028}",
            100000028,
            "0.25",
            "d30_e1_inside_continuous",
            blend_id,
        ),
    ]
    for ename, eid, aid, asid, fade, tname, tid in event_defs:
        ev = ET.SubElement(ev_cl, "Event", {"Name": ename, "ID": eid})
        cl = ET.SubElement(ev, "ChildrenList")
        act = ET.SubElement(
            cl,
            "Action",
            {"Name": "", "ID": aid, "ShortID": alloc.alloc_short_id(asid)},
        )
        apl = ET.SubElement(act, "PropertyList")
        ET.SubElement(apl, "Property", {"Name": "ActionType", "Type": "int16", "Value": "1"})
        ET.SubElement(apl, "Property", {"Name": "FadeInCurve", "Type": "int16", "Value": "1"})
        ET.SubElement(apl, "Property", {"Name": "FadeTime", "Type": "Real64", "Value": fade})
        arl = ET.SubElement(act, "ReferenceList")
        rt = ET.SubElement(arl, "Reference", {"Name": "Target"})
        ET.SubElement(rt, "ObjectRef", {"Name": tname, "ID": tid, "WorkUnitID": AM_WU_ID})

    ev_path = (
        WWISE_PROJECT
        / "Events"
        / "AIRCRAFTS"
        / "AIRCRAFT_WWISEDATA"
        / "AIRCRAFT_PLAYER"
        / f"{BANK_NAME}.wwu"
    )
    write_wwise_xml(ev_path, ev_doc)
    return wwise_objects_by_wav


def generate_bank_and_pck(media_count=16) -> Path:
    if not WWISE_CONSOLE.is_file():
        raise FileNotFoundError(f"WwiseConsole.exe not found: {WWISE_CONSOLE}")
    wproj = WWISE_PROJECT / "FlightSim.wproj"
    cache_norm = WWISE_PROJECT / ".cache_norm"
    if cache_norm.exists():
        shutil.rmtree(cache_norm)
    base_cmd = [
        str(WWISE_CONSOLE),
        "generate-soundbank",
        str(wproj),
        "--bank",
        BANK_NAME,
        "--platform",
        "Windows",
        "--cache",
        ".cache_norm",
        "--no-wwise-dat",
        "--verbose",
    ]

    pck_out = WWISE_PROJECT / "GeneratedPCK" / f"{BANK_NAME}.PC.PCK"
    bnk_xml = WWISE_PROJECT / "GeneratedSoundBanks" / "Windows" / f"{BANK_NAME}.xml"
    bnk_bin = WWISE_PROJECT / "GeneratedSoundBanks" / "Windows" / f"{BANK_NAME}.bnk"

    proc = subprocess.run(base_cmd, capture_output=True, text=True)
    out_txt = (proc.stdout or "") + "\n" + (proc.stderr or "")

    # Verify our bank succeeded (Init bank may report benign MissingPlugin for Convolution Reverb)
    sb_ok = any(
        line.startswith("[SoundBank Log Info]")
        and f"Name: {BANK_NAME} " in line
        and "Platform: Windows" in line
        and "Status: Successful" in line
        for line in out_txt.splitlines()
    )
    if not sb_ok:
        raise RuntimeError(f"WwiseConsole failed for {BANK_NAME}:\n{out_txt[-2500:]}")
    for line in out_txt.splitlines():
        if "SoundBankGeneration\tError" in line and f"\t{BANK_NAME}" in line:
            raise RuntimeError(f"WwiseConsole error in {BANK_NAME}: {line}")

    # Always repack PCK cleanly via FilePackager.Console
    fp = subprocess.run(
        [str(FILE_PACKAGER), "-generate", str(WWISE_PROJECT / "PCK_PC.wfpproj")],
        capture_output=True,
        text=True,
    )
    if fp.returncode != 0 or not pck_out.is_file():
        raise RuntimeError(f"FilePackager failed:\n{fp.stdout}\n{fp.stderr}")
    if sha256_file(pck_out) == PRE_NORM_PCK_SHA256:
        raise RuntimeError(f"PCK SHA256 matches pre-norm build ({PRE_NORM_PCK_SHA256}); reconversion did not apply")

    if not bnk_xml.is_file() or not bnk_bin.is_file():
        raise RuntimeError("Generated D30KU_Tu154M.xml or .bnk missing")

    # Verify generated bank metadata and binary IDs
    xml_root = ET.parse(bnk_xml).getroot()
    if xml_root.attrib.get("SoundBankVersion") != "145":
        raise ValueError(f"Unexpected SoundBankVersion: {xml_root.attrib.get('SoundBankVersion')}")
    sb = xml_root.find(".//SoundBank")
    assert sb is not None
    media_files = sb.findall("./Media/File")
    if len(media_files) != media_count:
        raise ValueError(f"Expected {media_count} Media files in D30KU_Tu154M.xml, got {len(media_files)}")

    media_ids_forbidden = set((WWISE_PROJECT / "mediaIDs.txt").read_text(encoding="utf-8").split())
    for mf in media_files:
        if mf.get("Id") in media_ids_forbidden:
            raise ValueError(f"Media ID collision with mediaIDs.txt: {mf.get('Id')}")

    got_events = {e.get("Name") for e in sb.findall("./Events/Event")}
    if set(EXPECTED_EVENTS) != got_events:
        raise ValueError(f"Event mismatch: got {got_events}, expected {set(EXPECTED_EVENTS)}")

    got_gps = {g.get("Name") for g in sb.findall("./GameParameters/GameParameter")}
    if set(EXPECTED_GPS) != got_gps:
        raise ValueError(f"GameParameter mismatch: got {got_gps}, expected {set(EXPECTED_GPS)}")

    bnk_bytes = bnk_bin.read_bytes()
    for name in (
        EXPECTED_EVENTS
        + EXPECTED_GPS
        + [BANK_NAME, BUS_JETWHINE[0], BUS_COMBUSTION[0]]
    ):
        hid = fnv1_32(name)
        if struct.pack("<I", hid) not in bnk_bytes:
            raise ValueError(f"Missing FNV-1 ID for {name} ({hid}) inside D30KU_Tu154M.bnk")
    if struct.pack("<I", fnv1_32("Master Audio Bus")) in bnk_bytes:
        raise ValueError("Forbidden Master Audio Bus ID found inside D30KU_Tu154M.bnk")

    return pck_out


def build_wwise02_xml_bytes(baseline_xml: Path) -> bytes:
    if sha256_file(baseline_xml).lower() != BASELINE_SHA256:
        raise ValueError(f"Baseline SHA256 mismatch: {baseline_xml}")
    tree = ET.parse(baseline_xml)
    root = tree.getroot()
    if root.tag != "SoundInfo" or root.find("WwisePackages") is not None:
        raise ValueError("Invalid baseline SoundInfo structure")

    ww = ET.Element("WwisePackages")
    ET.SubElement(ww, "MainPackage", {"Name": BANK_NAME})
    root.insert(0, ww)

    # 1. EngineSoundPresets -> Starter E1 Inside
    esp = root.find("EngineSoundPresets")
    assert esp is not None
    starter_idx = [
        i
        for i, ch in enumerate(list(esp))
        if ch.tag == "Sound"
        and ch.get("WwiseEvent") == "Starter"
        and ch.get("EngineIndex") == "1"
        and ch.get("ViewPoint") == "Inside"
    ]
    if len(starter_idx) != 1:
        raise ValueError(f"Expected 1 E1 Inside Starter, found {len(starter_idx)}")
    s_el = ET.Element(
        "Sound",
        {
            "WwiseData": "true",
            "WwiseEvent": "Starter",
            "EngineIndex": "1",
            "Continuous": "false",
            "ViewPoint": "Inside",
            "FadeOutType": "2",
            "FadeOutTime": "0.7",
            "CustomSuffix": "inside",
        },
    )
    ET.SubElement(s_el, "WwiseRTPC", {"LocalVar": "T154SND_eng_mix", "RTPCName": GP_ENG_MIX[0]})
    ET.SubElement(
        s_el,
        "WwiseRTPC",
        {"SimVar": "TURB ENG N2", "Units": "PERCENT", "Index": "1", "RTPCName": GP_N2_1[0]},
    )
    esp[starter_idx[0]] = s_el

    # 2. EngineSoundTransitions -> ignition + shutdown E1 Inside
    est = root.find("EngineSoundTransitions")
    assert est is not None
    ign_idx = [
        i for i, ch in enumerate(list(est)) if ch.get("FileName") == "d30_e1_left_inside_ignition"
    ]
    shut_idx = [
        i for i, ch in enumerate(list(est)) if ch.get("FileName") == "d30_e1_left_inside_shutdown"
    ]
    if len(ign_idx) != 1 or len(shut_idx) != 1:
        raise ValueError(f"Expected 1 ignition and 1 shutdown in EngineSoundTransitions, got {ign_idx}, {shut_idx}")

    ign_el = ET.Element(
        "Sound",
        {
            "WwiseData": "true",
            "WwiseEvent": "eng1_combustion_start_inside",
            "StateFrom": "Start",
            "StateTo": "On",
            "EngineIndex": "1",
            "Continuous": "false",
            "ViewPoint": "Inside",
            "FadeOutType": "2",
            "FadeOutTime": "1.2",
        },
    )
    ET.SubElement(ign_el, "WwiseRTPC", {"LocalVar": "T154SND_master_cut", "RTPCName": GP_MASTER_CUT[0]})
    ET.SubElement(
        ign_el,
        "WwiseRTPC",
        {"SimVar": "TURB ENG N2", "Units": "PERCENT", "Index": "1", "RTPCName": GP_N2_1[0]},
    )
    est[ign_idx[0]] = ign_el

    shut_el = ET.Element(
        "Sound",
        {
            "WwiseData": "true",
            "WwiseEvent": "eng1_shutdown_inside",
            "StateFrom": "On",
            "StateTo": "Off",
            "EngineIndex": "1",
            "Continuous": "false",
            "ViewPoint": "Inside",
            "FadeOutType": "2",
            "FadeOutTime": "0.7",
        },
    )
    ET.SubElement(shut_el, "WwiseRTPC", {"LocalVar": "T154SND_master_cut", "RTPCName": GP_MASTER_CUT[0]})
    est[shut_idx[0]] = shut_el

    # 3. SimVarSounds -> consolidate 13 E1 Inside legacy entries into 1 BlendContainer event
    svs = root.find("SimVarSounds")
    assert svs is not None
    sv_indices = [
        i
        for i, ch in enumerate(list(svs))
        if ch.get("FileName", "").startswith("d30_e1_left_inside_")
    ]
    if len(sv_indices) != 13:
        raise ValueError(f"Expected 13 E1 Inside SimVarSounds entries, found {len(sv_indices)}")

    cont_el = ET.Element(
        "Sound",
        {
            "WwiseData": "true",
            "WwiseEvent": "e1_inside_continuous",
            "LocalVar": "T154SND_e1_int_G",
            "Continuous": "true",
            "ViewPoint": "Inside",
            "PositionX": "-3.0",
            "PositionY": "0.5",
            "PositionZ": "-13.6",
            "FadeOutType": "1",
            "FadeOutTime": "0.5",
        },
    )
    ET.SubElement(cont_el, "Range", {"LowerBound": "0.0005", "UpperBound": "10"})
    req = ET.SubElement(cont_el, "Requires", {"SimVar": "TURB ENG N2:1", "Units": "percent"})
    ET.SubElement(req, "Range", {"LowerBound": "10", "UpperBound": "120"})
    ET.SubElement(
        cont_el,
        "WwiseRTPC",
        {"SimVar": "TURB ENG N2", "Units": "PERCENT", "Index": "1", "RTPCName": GP_N2_1[0]},
    )
    ET.SubElement(cont_el, "WwiseRTPC", {"LocalVar": "T154SND_e1_int_G", "RTPCName": GP_E1_INT_G[0]})
    ET.SubElement(cont_el, "WwiseRTPC", {"LocalVar": "T154SND_master_cut", "RTPCName": GP_MASTER_CUT[0]})

    svs[sv_indices[0]] = cont_el
    for i in reversed(sv_indices[1:]):
        svs.remove(svs[i])

    # Sanity check: 0 legacy d30_e1_left_inside_ left anywhere
    for sec in root:
        for ch in sec:
            if ch.get("FileName", "").startswith("d30_e1_left_inside_"):
                raise RuntimeError(f"Stray legacy E1 Inside entry remains: {ch.get('FileName')}")

    ET.indent(root, space="  ")
    with tempfile.NamedTemporaryFile(delete=False) as tf:
        tmp = Path(tf.name)
    try:
        ET.ElementTree(root).write(tmp, encoding="utf-8", xml_declaration=True)
        data = tmp.read_bytes()
    finally:
        if tmp.exists():
            tmp.unlink()
    ET.fromstring(data)
    return data


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--apply",
        action="store_true",
        help="Also apply PilotStageW2 sound.xml and PCK to DEV PackageSources\\Audio",
    )
    args = ap.parse_args()

    sounds_by_name, norm_gains, norm_records = normalize_and_verify_wavs()
    write_game_parameters()
    wwise_map = write_actor_mixer_and_events(sounds_by_name, norm_gains)
    for rec in norm_records:
        rec["wwise_objects"] = wwise_map.get(rec["filename"], [])
    pck_path = generate_bank_and_pck()

    norm_payload = {
        "target_rms_dbfs": TARGET_RMS_DBFS,
        "peak_ceiling_dbfs": PEAK_CEIL_DBFS,
        "algorithm": "constant_scalar_gain_int16_48k_mono",
        "oneshot_window": "1.0s_hop_0.25s_p90",
        "loop_window": "full_file_rms",
        "generated_pck_sha256": sha256_file(pck_path),
        "files": norm_records,
    }
    NORM_JSON.write_text(json.dumps(norm_payload, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"PASS: wrote normalization provenance {NORM_JSON} ({len(norm_records)} files)")

    xml_bytes = build_wwise02_xml_bytes(BASELINE_XML)
    STAGE_DIR.mkdir(parents=True, exist_ok=True)
    for old_pck in STAGE_DIR.glob("*.pck"):
        old_pck.unlink()
    atomic_write_bump_mtime(STAGE_DIR / "sound.xml", xml_bytes)
    shutil.copyfile(pck_path, STAGE_DIR / f"{BANK_NAME}.PC.PCK")

    print(f"PASS: WWISE-02 bank & stage built in {STAGE_DIR}")
    print(f"  sound.xml SHA256={sha256_file(STAGE_DIR / 'sound.xml')} ({(STAGE_DIR / 'sound.xml').stat().st_size} B)")
    print(f"  {BANK_NAME}.PC.PCK SHA256={sha256_file(pck_path)} ({pck_path.stat().st_size} B)")

    if args.apply:
        if not BASELINE_XML.is_file() or sha256_file(BASELINE_XML) != BASELINE_SHA256:
            raise RuntimeError(f"Immutable backup missing or altered: {BASELINE_XML}")
        for old_pck in AUDIO_DIR.glob("*.pck"):
            old_pck.unlink()
        shutil.copyfile(STAGE_DIR / f"{BANK_NAME}.PC.PCK", AUDIO_DIR / f"{BANK_NAME}.PC.PCK")
        atomic_write_bump_mtime(AUDIO_DIR / "sound.xml", (STAGE_DIR / "sound.xml").read_bytes())
        print(f"PASS: WWISE-02 applied to {AUDIO_DIR}")
        print(f"  DEV sound.xml SHA256={sha256_file(AUDIO_DIR / 'sound.xml')} ({(AUDIO_DIR / 'sound.xml').stat().st_size} B)")
        print(f"  DEV {BANK_NAME}.PC.PCK SHA256={sha256_file(AUDIO_DIR / f'{BANK_NAME}.PC.PCK')} ({(AUDIO_DIR / f'{BANK_NAME}.PC.PCK').stat().st_size} B)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
