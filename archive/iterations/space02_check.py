#!/usr/bin/env python3
"""Independent static, binary, spatial-calibration & determinism verifier for SPACE-02.

Strictly read-only with respect to active Wwise03-R1B-Long2x, Long2x-Rollback,
SDK-Dev, and EngineAcousticV2 outputs.

Usage:
  python -B space02_check.py [--rebuild-test] [--check-audition]
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import math
import struct
import subprocess
import sys
import wave
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

import numpy as np

ROOT = Path(__file__).resolve().parent
ACTIVE_DIR = ROOT / "Wwise03-R1B-Long2x"
ROLLBACK_ACCEL02 = ROOT / "Long2x-Rollback" / "Wwise03-R1B-Long2x-ACCEL02"
ROLLBACK_GPUV4 = ROOT / "Long2x-Rollback" / "Wwise03-R1B-Long2x-GPUV4"
ACCEL02_CANDIDATE = Path(r"C:\Users\chege\.bb\thread-storage\thr_kiad35ezth\ACCEL-02-candidate")
AUDITION_DIR = ROOT / "EngineAcousticV2"
DEV_AUDIO_DIR = ROOT / "Tu154M-v0.5.5-Full" / "SDK-Dev" / "SDKProject" / "PackageSources" / "Audio"
DEV_EXT_XML = ROOT / "Tu154M-v0.5.5-Full" / "SDK-Dev" / "SDKProject" / "PackageSources" / "Model" / "TU154M_2024_ext.xml"
PACKAGES_SOUND_DIR = (
    ROOT
    / "Tu154M-v0.5.5-Full"
    / "SDK-Dev"
    / "SDKProject"
    / "Packages"
    / "zz-tu154m-d30ku-sound-dev"
    / "SimObjects"
    / "Airplanes"
    / "TU154M_NATIVE"
    / "common"
    / "sound"
)
WWISE_CURRENT_PY = ROOT / "wwise_current.py"
WWISE03_CHECK_PY = ROOT / "wwise03_check.py"
W2_BASELINE_XML = ROOT / "Long2x-Rollback" / "W2-sound.xml"

BANK_NAME = "D30KU_Tu154M"
PCK_NAME = f"{BANK_NAME}.PC.PCK"
AM_REL = Path("Actor-Mixer Hierarchy/AIRCRAFTS/AIRCRAFT_WWISEDATA/AIRCRAFT_PLAYER/D30KU_Tu154M.wwu")
GP_REL = Path("Game Parameters/D30KU_Tu154M.wwu")
META_REL = Path("GeneratedSoundBanks/Windows/D30KU_Tu154M.xml")
ORIG_REL = Path("Originals/SFX")

ACCEL02_HASHES = {
    "Stage/sound.xml": "a899f2d475c98659893492064e85bc39c8db263ed6c053f4fa93ac4df4e90ccc",
    f"Stage/{PCK_NAME}": "d5e40fb93949f1a9a0e0e84e1f8cfdb3e5c1c44d8d2f85e047428f039d4fdda2",
    GP_REL.as_posix(): "4da70352e9edacac68a7c4ba9a2c6c12ca706a395c6ede1025089d3b237935d6",
}
GPUV4_HASHES = {
    "Stage/sound.xml": "a878738e04abb647f219b5033f3bd7b5ac0403d006e6f17c0143bd20a2a36db6",
    f"Stage/{PCK_NAME}": "2c3a1b89d61d1a1fc311e01dc88b194b08881ed0af0f7b1e2129e9e797e1238f",
}
DEV_EXT_XML_SHA256 = "af3caacdfcd4c3d6b7d5ebf62c85010ae5bcba89a0b83838ba1a93233b8bbf64"

# Flight Engineer eyepoint in MSFS coordinates (+X right, +Y up, +Z forward), meters relative to datum
FE_POS_MSFS = (-0.012728, 0.759520, 18.188842)
# engines.cfg Engine.{0,1,2} in MSFS meters (converted from feet)
ENGINES_CFG_POS_MSFS = {
    1: (-3.017520, 0.487680, -13.623950),
    2: (0.000000, 0.792480, -18.195950),
    3: (3.017520, 0.487680, -13.623950),
}

SPACE02_WAVS = [
    "SPACE-02-cabin-walk.wav",
    "SPACE-02-AB-seats.wav",
]
SPACE02_PNG = "SPACE-02-graph.png"

INSIDE_ENGINE_APU_EVENTS = [
    f"Play_{BANK_NAME}_eng{i}_{kind}_inside"
    for i in (1, 2, 3)
    for kind in ("starter", "combustion_start", "shutdown")
] + [
    f"Play_{BANK_NAME}_e{i}_inside_continuous" for i in (1, 2, 3)
] + [
    f"Play_{BANK_NAME}_apu_inside_rpm",
]

INSIDE_GPU_EVENTS = [
    f"Play_{BANK_NAME}_gpu_v4_inside",
    f"Play_{BANK_NAME}_gpu_v4_ramp_up_inside",
    f"Play_{BANK_NAME}_gpu_v4_ramp_down_inside",
]

OUTSIDE_GPU_EVENTS = [
    f"Play_{BANK_NAME}_gpu_v4_outside",
    f"Play_{BANK_NAME}_gpu_v4_ramp_up_outside",
    f"Play_{BANK_NAME}_gpu_v4_ramp_down_outside",
]


@dataclass
class CheckReport:
    errors: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    info: List[str] = field(default_factory=list)
    hashes: Dict[str, str] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return not self.errors


@dataclass
class AttenuationInfo:
    name: str
    source_file: str
    radius_max: float
    vol_dry_use: str
    vol_dry_pts: List[Tuple[float, float]]
    lpf_use: str
    lpf_pts: List[Tuple[float, float]]
    hpf_use: str
    hpf_pts: List[Tuple[float, float]]
    spread_use: str
    spread_pts: List[Tuple[float, float]]
    focus_use: str
    focus_pts: List[Tuple[float, float]]


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def fnv1_32(name: str) -> int:
    h = 2166136261
    for b in name.lower().encode("ascii"):
        h = ((h * 16777619) ^ b) & 0xFFFFFFFF
    return h


def canonical_element(elem: ET.Element) -> Tuple:
    text = (elem.text or "").strip()
    attrs = tuple(sorted(elem.attrib.items()))
    children = tuple(canonical_element(c) for c in list(elem))
    return (elem.tag, attrs, text, children)


def get_prop(el: ET.Element, name: str) -> Optional[str]:
    for p in el.findall("./PropertyList/Property"):
        if p.get("Name") == name:
            val = p.get("Value")
            if val is not None:
                return val
            vl = p.find("./ValueList/Value")
            if vl is not None and vl.text is not None:
                return vl.text.strip()
    return None


def get_volume_db(el: ET.Element) -> float:
    v = get_prop(el, "Volume")
    return float(v) if v is not None else 0.0


def get_ref_name(el: ET.Element, ref_name: str) -> Optional[str]:
    r = el.find(f"./ReferenceList/Reference[@Name='{ref_name}']/ObjectRef")
    return r.get("Name") if r is not None else None


def eval_curve(pts: List[Tuple[float, float]], x: float) -> float:
    if not pts:
        return 0.0
    xs, ys = zip(*pts)
    return float(np.interp(x, np.asarray(xs, dtype=float), np.asarray(ys, dtype=float)))


def dist3(a: Tuple[float, float, float], b: Tuple[float, float, float]) -> float:
    return math.sqrt((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2)


def load_attenuations(proj_dir: Path) -> Dict[str, AttenuationInfo]:
    out: Dict[str, AttenuationInfo] = {}
    for wwu in sorted((proj_dir / "Attenuations").rglob("*.wwu")):
        root = ET.parse(wwu).getroot()
        for att in root.iter("Attenuation"):
            name = att.get("Name", "")
            if not name:
                continue
            rmax_str = get_prop(att, "RadiusMax")
            rmax = float(rmax_str) if rmax_str is not None else 100.0

            def parse_usage(tag: str) -> Tuple[str, List[Tuple[float, float]]]:
                cu = att.find(f"./CurveUsageInfoList/{tag}/CurveUsageInfo")
                if cu is None:
                    return ("None", [])
                use = cu.get("CurveToUse", "None")
                pts = [
                    (float(pt.findtext("XPos")), float(pt.findtext("YPos")))
                    for pt in cu.findall(".//PointList/Point")
                ]
                return (use, pts)

            vd_u, vd_p = parse_usage("VolumeDryUsage")
            lpf_u, lpf_p = parse_usage("LowPassFilterUsage")
            hpf_u, hpf_p = parse_usage("HighPassFilterUsage")
            sp_u, sp_p = parse_usage("SpreadUsage")
            fo_u, fo_p = parse_usage("FocusUsage")
            out[name] = AttenuationInfo(
                name=name,
                source_file=wwu.relative_to(proj_dir).as_posix(),
                radius_max=rmax,
                vol_dry_use=vd_u,
                vol_dry_pts=vd_p,
                lpf_use=lpf_u,
                lpf_pts=lpf_p,
                hpf_use=hpf_u,
                hpf_pts=hpf_p,
                spread_use=sp_u,
                spread_pts=sp_p,
                focus_use=fo_u,
                focus_pts=fo_p,
            )
    return out


# ---------------------------------------------------------------------------
# 1. Rollback Archives & Untouched Files
# ---------------------------------------------------------------------------
def check_rollbacks_and_dev(active_dir: Path, report: CheckReport) -> None:
    for label, folder, expected in (
        ("ACCEL02", ROLLBACK_ACCEL02, ACCEL02_HASHES),
        ("GPUV4", ROLLBACK_GPUV4, GPUV4_HASHES),
    ):
        ok = True
        for rel in ("Stage/sound.xml", f"Stage/{PCK_NAME}"):
            fp = folder / rel
            if not fp.is_file():
                report.errors.append(f"[ROLLBACK] Missing {label} file: {fp}")
                ok = False
            else:
                act = sha256_file(fp)
                if act != expected[rel]:
                    report.errors.append(f"[ROLLBACK] {label} {rel} hash mismatch: {act} != {expected[rel]}")
                    ok = False
        sj_fp = folder / "Stage.json"
        if not sj_fp.is_file():
            report.errors.append(f"[ROLLBACK] Missing {label} Stage.json: {sj_fp}")
            ok = False
        else:
            sj = json.loads(sj_fp.read_text(encoding="utf-8"))
            if sj.get("sound.xml") != expected["Stage/sound.xml"] or sj.get(PCK_NAME) != expected[f"Stage/{PCK_NAME}"]:
                report.errors.append(f"[ROLLBACK] {label} Stage.json mismatch: {sj}")
                ok = False
        if ok:
            report.info.append(
                f"[ROLLBACK] {label} archive intact ({folder.name}: "
                f"xml={expected['Stage/sound.xml'][:12]}..., pck={expected[f'Stage/{PCK_NAME}'][:12]}...)"
            )

    # Active Stage == GeneratedPCK == DEV PackageSources/Audio
    stage_xml = active_dir / "Stage/sound.xml"
    stage_pck = active_dir / "Stage" / PCK_NAME
    gen_pck = active_dir / "GeneratedPCK" / PCK_NAME
    if not stage_xml.is_file() or not stage_pck.is_file():
        report.errors.append(f"[ACTIVE] Missing Stage files in {active_dir}")
        return
    xml_sha = sha256_file(stage_xml)
    pck_sha = sha256_file(stage_pck)
    report.hashes["Stage/sound.xml"] = xml_sha
    report.hashes[f"Stage/{PCK_NAME}"] = pck_sha

    if pck_sha == ACCEL02_HASHES[f"Stage/{PCK_NAME}"]:
        report.errors.append("[ACTIVE] Stage PCK is still identical to ACCEL-02 (SPACE-02 not built/promoted?)")
    if xml_sha == ACCEL02_HASHES["Stage/sound.xml"]:
        report.errors.append("[ACTIVE] Stage sound.xml is still identical to ACCEL-02 (coordinates not updated?)")

    if not gen_pck.is_file() or sha256_file(gen_pck) != pck_sha:
        report.errors.append(f"[ACTIVE] GeneratedPCK/{PCK_NAME} missing or differs from Stage/{PCK_NAME}")
    sj_act = active_dir / "Stage.json"
    if not sj_act.is_file():
        report.errors.append("[ACTIVE] Missing Stage.json in active project")
    else:
        sj = json.loads(sj_act.read_text(encoding="utf-8"))
        if sj.get("sound.xml") != xml_sha or sj.get(PCK_NAME) != pck_sha:
            report.errors.append(f"[ACTIVE] Stage.json mismatch vs Stage files: {sj}")

    for fn, exp_sha in (("sound.xml", xml_sha), (PCK_NAME, pck_sha)):
        dev_fp = DEV_AUDIO_DIR / fn
        if not dev_fp.is_file() or sha256_file(dev_fp) != exp_sha:
            report.errors.append(f"[DEV] PackageSources/Audio/{fn} does not match promoted active Stage/{fn}")

    # TU154M_2024_ext.xml & Packages/ untouched
    if not DEV_EXT_XML.is_file() or sha256_file(DEV_EXT_XML) != DEV_EXT_XML_SHA256:
        report.errors.append("[DEV] TU154M_2024_ext.xml was modified or missing!")
    pkg_ok = True
    for fn, key in (("sound.xml", "Stage/sound.xml"), (PCK_NAME, f"Stage/{PCK_NAME}")):
        pfp = PACKAGES_SOUND_DIR / fn
        if not pfp.is_file() or sha256_file(pfp) != GPUV4_HASHES[key]:
            report.errors.append(f"[DEV] Packages/ {fn} was modified unexpectedly!")
            pkg_ok = False
    if pkg_ok:
        report.info.append(
            f"[DEV] Active DEV PackageSources/Audio matches SPACE-02 "
            f"(xml={xml_sha[:12]}..., pck={pck_sha[:12]}...); TU154M_2024_ext.xml & Packages/ untouched"
        )


# ---------------------------------------------------------------------------
# 2. Attenuation ShareSets, Binary Bank & Zero WAV Mutations
# ---------------------------------------------------------------------------
def check_attenuations_and_bank(
    active_dir: Path, accel02_cand_dir: Path, report: CheckReport
) -> Dict[str, AttenuationInfo]:
    atts = load_attenuations(active_dir)

    # Check custom SPACE-02 attenuations (d30ku_inside_*)
    custom_atts = {k: v for k, v in atts.items() if k.startswith("d30ku_inside_")}
    if len(custom_atts) < 4:
        report.errors.append(
            f"[ATTEN] Expected >= 4 custom d30ku_inside_* Attenuation ShareSets, found {sorted(custom_atts)}"
        )
    else:
        att_errs_before = len(report.errors)
        summary = []
        for name, a in sorted(custom_atts.items()):
            if a.radius_max < 45.0:
                report.errors.append(f"[ATTEN] {name}: RadiusMax={a.radius_max} < 45 m")
            if a.vol_dry_use != "Custom" or len(a.vol_dry_pts) < 2:
                report.errors.append(f"[ATTEN] {name}: VolumeDryUsage not Custom ({a.vol_dry_use})")
            else:
                ys = [y for _, y in a.vol_dry_pts]
                if max(ys) > 0.01:
                    report.errors.append(f"[ATTEN] {name}: VolumeDry exceeds 0 dB (max={max(ys):.2f})")
                if min(ys) >= -3.0:
                    report.errors.append(f"[ATTEN] {name}: VolumeDry too flat (min={min(ys):.2f} dB >= -3 dB)")
                if abs(eval_curve(a.vol_dry_pts, 0.0)) > 0.05:
                    report.errors.append(f"[ATTEN] {name}: VolumeDry(0 m)={eval_curve(a.vol_dry_pts, 0.0):.2f} != 0 dB")
            if a.lpf_use != "Custom" or len(a.lpf_pts) < 2 or max(y for _, y in a.lpf_pts) <= 0.0:
                report.errors.append(f"[ATTEN] {name}: missing/flat LowPassFilterUsage ({a.lpf_use}, {a.lpf_pts})")
            if a.spread_use != "Custom" or len(a.spread_pts) < 2:
                report.errors.append(f"[ATTEN] {name}: missing SpreadUsage ({a.spread_use})")
            else:
                svals = [y for _, y in a.spread_pts]
                if abs(max(svals) - min(svals)) < 5.0:
                    report.errors.append(f"[ATTEN] {name}: SpreadUsage is flat ({svals})")
            summary.append(
                f"{name}(R={a.radius_max:g}m, dry_min={min(y for _,y in a.vol_dry_pts):g}dB, "
                f"lpf_max={max(y for _,y in a.lpf_pts):g}%)"
            )
        if len(report.errors) == att_errs_before:
            report.info.append(f"[ATTEN] Custom ShareSets OK ({len(custom_atts)}): " + ", ".join(summary))

    # GeneratedSoundBanks/Windows/D30KU_Tu154M.xml checks
    meta_path = active_dir / META_REL
    meta_root = ET.parse(meta_path).getroot()
    report.hashes[META_REL.as_posix()] = sha256_file(meta_path)
    if meta_root.get("SoundBankVersion") != "145":
        report.errors.append(f"[BANK] SoundBankVersion={meta_root.get('SoundBankVersion')!r} != '145'")

    events_map = {e.get("Name"): e for e in meta_root.findall(".//Events/Event")}
    gps = sorted(g.get("Name") for g in meta_root.findall(".//GameParameters/GameParameter"))
    media_files = meta_root.findall(".//Media/File")

    if len(events_map) != 19 or len(gps) != 17 or len(media_files) != 76:
        report.errors.append(
            f"[BANK] Unexpected counts: events={len(events_map)} (exp 19), gps={len(gps)} (exp 17), media={len(media_files)} (exp 76)"
        )

    # MaxAttenuation checks on all 19 events
    ma_errs_before = len(report.errors)
    for ev in INSIDE_ENGINE_APU_EVENTS:
        el = events_map.get(ev)
        if el is None:
            report.errors.append(f"[BANK] Missing event {ev}")
            continue
        ma = el.get("MaxAttenuation")
        if ma is None or float(ma) < 45.0:
            report.errors.append(f"[BANK] {ev}: MaxAttenuation={ma!r} (expected >= 45, no longer '3'!)")
    for ev in INSIDE_GPU_EVENTS:
        el = events_map.get(ev)
        if el is None:
            report.errors.append(f"[BANK] Missing event {ev}")
            continue
        ma = el.get("MaxAttenuation")
        if ma is None or float(ma) < 45.0:
            report.errors.append(f"[BANK] {ev}: MaxAttenuation={ma!r} (expected >= 45 for 3D inside GPU!)")
    for ev in OUTSIDE_GPU_EVENTS:
        el = events_map.get(ev)
        if el is None or el.get("MaxAttenuation") != "100":
            report.errors.append(
                f"[BANK] {ev}: outside GPU MaxAttenuation changed ({el.get('MaxAttenuation') if el is not None else None!r} != '100')"
            )
    if len(report.errors) == ma_errs_before:
        report.info.append(
            "[BANK] MaxAttenuation OK on all 19 Events: 13 Engine/APU Inside >=45m, 3 GPU Inside >=45m, 3 GPU Outside =100m"
        )

    # Zero WAV mutations check: compare all 76 Media entries (Id, ShortName, CachePath) vs ACCEL-02 + Originals/SFX count & ACCEL-02.json hashes
    accel_meta_path = accel02_cand_dir / META_REL
    if accel_meta_path.is_file():
        a_meta = ET.parse(accel_meta_path).getroot()
        a_media = sorted(
            (int(f.get("Id")), f.findtext("ShortName", ""), f.findtext("CachePath", ""))
            for f in a_meta.findall(".//Media/File")
        )
        s_media = sorted(
            (int(f.get("Id")), f.findtext("ShortName", ""), f.findtext("CachePath", ""))
            for f in media_files
        )
        if a_media != s_media:
            report.errors.append("[WAV] SoundBank <Media> (Id, ShortName, CachePath) changed vs ACCEL-02!")
        else:
            report.info.append("[WAV] Zero WAV/WEM mutations verified: all 76 Media (Id, ShortName, CachePath) identical to ACCEL-02")
    else:
        report.warnings.append(f"[WAV] ACCEL-02 baseline meta not found at {accel_meta_path}; skipping Media CachePath diff")

    wavs = sorted((active_dir / ORIG_REL).glob("*.wav"))
    if len(wavs) != 76:
        report.errors.append(f"[WAV] Expected 76 WAVs in Originals/SFX, found {len(wavs)}")
    aj = json.loads((active_dir / "ACCEL-02.json").read_text(encoding="utf-8"))
    for r in aj.get("media", []):
        wf = active_dir / ORIG_REL / (r["name"] + ".wav")
        if not wf.is_file() or sha256_file(wf) != r["sha256"]:
            report.errors.append(f"[WAV] ACCEL-02 WAV modified or missing: {wf.name}")

    # Binary PCK checks
    pck_path = active_dir / "Stage" / PCK_NAME
    data = pck_path.read_bytes()
    bkhd_pos = data.find(b"BKHD")
    bkhd_ver = struct.unpack("<II", data[bkhd_pos + 4 : bkhd_pos + 12])[1] if bkhd_pos != -1 else -1
    missing_fnv = [n for n in list(events_map.keys()) + gps if struct.pack("<I", fnv1_32(n)) not in data]
    has_master = struct.pack("<I", fnv1_32("Master Audio Bus")) in data
    if data[:4] != b"AKPK" or bkhd_ver != 145 or missing_fnv or has_master:
        report.errors.append(
            f"[BANK] Binary PCK check failed: magic={data[:4]!r} bkhd={bkhd_ver} "
            f"missing_fnv={missing_fnv[:5]} has_master={has_master}"
        )
    else:
        report.info.append(
            f"[BANK] Binary PCK OK: {len(data)} B, AKPK valid, BKHD v145, 19 Events + 17 GPs FNV-1 verified, no Master Audio Bus"
        )

    # Zero ID collisions across AM + Attenuations + Bank Media
    blacklist: Set[str] = set()
    for fn in ("mediaIDs.txt", "structureIDs.txt"):
        blacklist.update((active_dir / fn).read_text(encoding="utf-8").split())
    am_root = ET.parse(active_dir / AM_REL).getroot()
    am_sids = [el.get("ShortID") for el in am_root.iter() if el.get("ShortID")]
    att_sids: List[str] = []
    for wwu in sorted((active_dir / "Attenuations").rglob("*.wwu")):
        if wwu.name.lower() in ("aircraft.wwu", "default work unit.wwu"):
            continue
        r = ET.parse(wwu).getroot()
        att_sids.extend(el.get("ShortID") for el in r.iter() if el.get("ShortID"))
    bank_mids = {f.get("Id") for f in media_files}
    collisions = (bank_mids | set(am_sids) | set(att_sids)) & blacklist
    if collisions:
        report.errors.append(f"[IDS] Collision with mediaIDs/structureIDs.txt: {sorted(collisions)[:10]}")
    elif len(am_sids) != len(set(am_sids)):
        report.errors.append("[IDS] Duplicate ShortID in Actor-Mixer WWU")
    else:
        report.info.append(
            f"[IDS] Zero collisions with mediaIDs/structureIDs.txt "
            f"({len(bank_mids)} MediaIDs, {len(am_sids)} AM ShortIDs, {len(att_sids)} custom Atten ShortIDs)"
        )

    # Game Parameters unchanged vs ACCEL-02
    gp_sha = sha256_file(active_dir / GP_REL)
    report.hashes[GP_REL.as_posix()] = gp_sha
    if gp_sha != ACCEL02_HASHES[GP_REL.as_posix()]:
        report.errors.append(
            f"[GP] Game Parameters WWU changed vs ACCEL-02: {gp_sha} != {ACCEL02_HASHES[GP_REL.as_posix()]}"
        )
    else:
        report.info.append(f"[GP] Game Parameters WWU identical to ACCEL-02 ({gp_sha[:12]}...)")

    return atts


# ---------------------------------------------------------------------------
# 3. sound.xml Strict Diff vs ACCEL-02
# ---------------------------------------------------------------------------
def check_sound_xml_diff(active_dir: Path, report: CheckReport) -> Dict[str, Tuple[float, float, float]]:
    base_root = ET.parse(ROLLBACK_ACCEL02 / "Stage/sound.xml").getroot()
    cand_root = ET.parse(active_dir / "Stage/sound.xml").getroot()

    emitter_positions: Dict[str, Tuple[float, float, float]] = {}
    for s in cand_root.iter("Sound"):
        ev = s.get("WwiseEvent", "")
        if ev in (
            "e1_inside_continuous",
            "e2_inside_continuous",
            "e3_inside_continuous",
            "apu_inside_rpm",
            "gpu_v4_inside",
            "gpu_v4_ramp_up_inside",
            "gpu_v4_ramp_down_inside",
            "gpu_v4_outside",
        ):
            if all(k in s.attrib for k in ("PositionX", "PositionY", "PositionZ")):
                emitter_positions[ev] = (
                    float(s.attrib["PositionX"]),
                    float(s.attrib["PositionY"]),
                    float(s.attrib["PositionZ"]),
                )
            else:
                report.errors.append(f"[XML] {ev} missing PositionX/Y/Z in promoted sound.xml!")

    # Validate expected coordinate updates
    if "e2_inside_continuous" in emitter_positions and emitter_positions["e2_inside_continuous"][2] > -17.0:
        report.errors.append(f"[XML] e2_inside_continuous PositionZ not updated aft: {emitter_positions['e2_inside_continuous']}")
    if "apu_inside_rpm" in emitter_positions and emitter_positions["apu_inside_rpm"][2] > -18.5:
        report.errors.append(f"[XML] apu_inside_rpm PositionZ not updated to tail cone: {emitter_positions['apu_inside_rpm']}")
    if "gpu_v4_outside" in emitter_positions:
        g_out = emitter_positions["gpu_v4_outside"]
        for gev in ("gpu_v4_inside", "gpu_v4_ramp_up_inside", "gpu_v4_ramp_down_inside"):
            if gev in emitter_positions:
                if dist3(emitter_positions[gev], g_out) > 1.0:
                    report.warnings.append(f"[XML] {gev} pos {emitter_positions[gev]} differs >1m from gpu_v4_outside {g_out}")

    # Strict canonical diff: restore PositionX/Y/Z on ONLY the allowed 5 Sound entries and compare to ACCEL-02!
    allowed_pos_events = {
        "e2_inside_continuous",
        "apu_inside_rpm",
        "gpu_v4_inside",
        "gpu_v4_ramp_up_inside",
        "gpu_v4_ramp_down_inside",
    }
    base_by_ev: Dict[str, ET.Element] = {}
    for s in base_root.iter("Sound"):
        ev = s.get("WwiseEvent", "")
        if ev in allowed_pos_events:
            base_by_ev[ev] = s

    restored = copy.deepcopy(cand_root)
    for s in restored.iter("Sound"):
        ev = s.get("WwiseEvent", "")
        if ev in allowed_pos_events and ev in base_by_ev:
            bs = base_by_ev[ev]
            for k in ("PositionX", "PositionY", "PositionZ"):
                if k in bs.attrib:
                    s.attrib[k] = bs.attrib[k]
                elif k in s.attrib:
                    del s.attrib[k]

    if canonical_element(base_root) != canonical_element(restored):
        report.errors.append("[XML] Unintended change in Stage/sound.xml vs ACCEL-02 outside PositionX/Y/Z on target events!")
    else:
        report.info.append(
            f"[XML] sound.xml invariance vs ACCEL-02 OK: ONLY PositionX/Y/Z updated on "
            f"e2({emitter_positions.get('e2_inside_continuous')}), "
            f"apu({emitter_positions.get('apu_inside_rpm')}), "
            f"gpu_inside({emitter_positions.get('gpu_v4_inside')})"
        )
    return emitter_positions


# ---------------------------------------------------------------------------
# 4. FE-Seat Calibration & Positioning Audit
# ---------------------------------------------------------------------------
def check_fe_calibration_and_positioning(
    active_dir: Path,
    accel02_cand_dir: Path,
    atts: Dict[str, AttenuationInfo],
    emitter_positions: Dict[str, Tuple[float, float, float]],
    report: CheckReport,
) -> None:
    am_path = active_dir / AM_REL
    report.hashes[AM_REL.as_posix()] = sha256_file(am_path)
    cand_am = ET.parse(am_path).getroot()
    base_am = ET.parse(accel02_cand_dir / AM_REL).getroot()

    # 4a. Verify gpu_v4_outside & out_ramp_{up,down} 100% untouched
    for out_tag, out_name in (
        ("BlendContainer", "d30_gpu_v4_outside"),
        ("Sound", "gpu_v3_out_ramp_up"),
        ("Sound", "gpu_v3_out_ramp_down"),
    ):
        b_el = base_am.find(f".//{out_tag}[@Name='{out_name}']")
        c_el = cand_am.find(f".//{out_tag}[@Name='{out_name}']")
        if b_el is None or c_el is None or canonical_element(b_el) != canonical_element(c_el):
            report.errors.append(f"[AM] Outside GPU object {out_name} was modified vs ACCEL-02!")
    if not any("Outside GPU" in e for e in report.errors):
        report.info.append("[AM] gpu_v4_outside + ramp_{up,down}_outside 100% canonically identical to ACCEL-02")

    # 4b. Verify NO object still references flat aircraft_player_inside_3m_spread60
    old_refs = [
        ref.get("Name")
        for ref in cand_am.findall(".//Reference[@Name='Attenuation']/ObjectRef")
        if ref.get("Name") == "aircraft_player_inside_3m_spread60"
    ]
    if old_refs:
        report.errors.append(f"[AM] {len(old_refs)} object(s) still reference flat aircraft_player_inside_3m_spread60!")

    # Helper: verify RTPC ObjectLists on an element did not change vs ACCEL-02
    def check_rtpcs_unchanged(b_el: ET.Element, c_el: ET.Element, label: str) -> None:
        b_ol = b_el.find("./ObjectLists")
        c_ol = c_el.find("./ObjectLists")
        if (b_ol is None) != (c_ol is None) or (b_ol is not None and canonical_element(b_ol) != canonical_element(c_ol)):
            report.errors.append(f"[AM] {label}: RTPC ObjectLists changed vs ACCEL-02!")

    # Helper: resolve effective Attenuation and 3DSpatialization for a Sound (possibly inside a BlendContainer)
    def resolve_positioning(parent: Optional[ET.Element], snd: ET.Element) -> Tuple[str, Optional[str]]:
        if get_prop(snd, "OverridePositioning") == "True" or parent is None:
            sp = get_prop(snd, "3DSpatialization") or "0"
            att_name = get_ref_name(snd, "Attenuation")
            return (sp, att_name)
        # Child inherits parent positioning; ensure child does not also declare a stray Attenuation
        if get_ref_name(snd, "Attenuation") is not None:
            report.errors.append(
                f"[AM] {snd.get('Name')}: has Attenuation ref without OverridePositioning='True'!"
            )
        sp = get_prop(parent, "3DSpatialization") or "0"
        att_name = get_ref_name(parent, "Attenuation")
        return (sp, att_name)

    cal_errs_before = len(report.errors)
    checked_sounds = 0
    max_abs_fe_err = 0.0
    fe_summary: List[str] = []

    def verify_sound_fe(
        b_parent: Optional[ET.Element],
        c_parent: Optional[ET.Element],
        b_snd: ET.Element,
        c_snd: ET.Element,
        emitter_pos: Tuple[float, float, float],
        label: str,
        expect_att_prefix: str = "d30ku_inside_",
    ) -> float:
        nonlocal checked_sounds, max_abs_fe_err
        check_rtpcs_unchanged(b_snd, c_snd, label)
        sp, att_name = resolve_positioning(c_parent, c_snd)
        if sp != "2":
            report.errors.append(f"[CAL] {label}: effective 3DSpatialization={sp!r} != '2'")
            return 999.0
        if not att_name or not att_name.startswith(expect_att_prefix) or att_name not in atts:
            report.errors.append(f"[CAL] {label}: unexpected Attenuation={att_name!r}")
            return 999.0
        a = atts[att_name]
        d_fe = dist3(FE_POS_MSFS, emitter_pos)
        att_db = eval_curve(a.vol_dry_pts, d_fe)
        parent_dv = (get_volume_db(c_parent) - get_volume_db(b_parent)) if (b_parent is not None and c_parent is not None) else 0.0
        child_dv = get_volume_db(c_snd) - get_volume_db(b_snd)
        net_fe = parent_dv + child_dv + att_db
        checked_sounds += 1
        max_abs_fe_err = max(max_abs_fe_err, abs(net_fe))
        if abs(net_fe) > 0.25:
            report.errors.append(
                f"[CAL] {label}: FE calibration error {net_fe:+.3f} dB > ±0.25 dB "
                f"(d_FE={d_fe:.2f}m, att={att_name} {att_db:+.3f}dB, dv={parent_dv+child_dv:+.3f}dB)"
            )
        return net_fe

    # 1. Engines E1/E2/E3 continuous BlendContainers + children
    for i in (1, 2, 3):
        bc_name = f"d30_e{i}_inside_continuous"
        b_bc = base_am.find(f".//BlendContainer[@Name='{bc_name}']")
        c_bc = cand_am.find(f".//BlendContainer[@Name='{bc_name}']")
        check_rtpcs_unchanged(b_bc, c_bc, bc_name)
        epos = emitter_positions[f"e{i}_inside_continuous"]
        b_children = {s.get("Name"): s for s in b_bc.findall("./ChildrenList/Sound")}
        c_children = {s.get("Name"): s for s in c_bc.findall("./ChildrenList/Sound")}
        if set(b_children) != set(c_children):
            report.errors.append(f"[AM] {bc_name}: child Sound set changed vs ACCEL-02!")
            continue
        air_errs = []
        body_errs = []
        for sname, c_s in sorted(c_children.items()):
            err = verify_sound_fe(b_bc, c_bc, b_children[sname], c_s, epos, f"{bc_name}/{sname}")
            bus = get_ref_name(c_s, "OutputBus") or ""
            if "jetwhine" in bus:
                air_errs.append(err)
            else:
                body_errs.append(err)
        fe_summary.append(
            f"E{i}(d={dist3(FE_POS_MSFS, epos):.1f}m, air_err={max(air_errs, key=abs):+.2f}dB, body_err={max(body_errs, key=abs):+.2f}dB)"
        )

        # Starters, ignitions, shutdowns (bound by MSFS to engines.cfg Engine.{0,1,2})
        side = {1: "left", 2: "center", 3: "right"}[i]
        for kind in ("starter", "ignition", "shutdown"):
            sname = f"d30_e{i}_{side}_inside_{kind}"
            b_s = base_am.find(f".//Sound[@Name='{sname}']")
            c_s = cand_am.find(f".//Sound[@Name='{sname}']")
            verify_sound_fe(None, None, b_s, c_s, ENGINES_CFG_POS_MSFS[i], sname)

    # 2. APU Inside
    b_apu = base_am.find(".//Sound[@Name='d30_apu_run_inside_rpm']")
    c_apu = cand_am.find(".//Sound[@Name='d30_apu_run_inside_rpm']")
    apu_pos = emitter_positions["apu_inside_rpm"]
    apu_err = verify_sound_fe(None, None, b_apu, c_apu, apu_pos, "d30_apu_run_inside_rpm")
    fe_summary.append(f"APU(d={dist3(FE_POS_MSFS, apu_pos):.1f}m, err={apu_err:+.2f}dB)")

    # 3. GPU Inside BlendContainer + children + ramps
    b_gbc = base_am.find(".//BlendContainer[@Name='d30_gpu_v4_inside']")
    c_gbc = cand_am.find(".//BlendContainer[@Name='d30_gpu_v4_inside']")
    check_rtpcs_unchanged(b_gbc, c_gbc, "d30_gpu_v4_inside")
    gpu_pos = emitter_positions["gpu_v4_inside"]
    b_gch = {s.get("Name"): s for s in b_gbc.findall("./ChildrenList/Sound")}
    c_gch = {s.get("Name"): s for s in c_gbc.findall("./ChildrenList/Sound")}
    gpu_errs = []
    for sname, c_s in sorted(c_gch.items()):
        gpu_errs.append(verify_sound_fe(b_gbc, c_gbc, b_gch[sname], c_s, gpu_pos, f"d30_gpu_v4_inside/{sname}"))
    for rkind, ev in (("up", "gpu_v4_ramp_up_inside"), ("down", "gpu_v4_ramp_down_inside")):
        sname = f"gpu_v3_in_ramp_{rkind}"
        gpu_errs.append(
            verify_sound_fe(
                None,
                None,
                base_am.find(f".//Sound[@Name='{sname}']"),
                cand_am.find(f".//Sound[@Name='{sname}']"),
                emitter_positions[ev],
                sname,
            )
        )
    fe_summary.append(f"GPU(d={dist3(FE_POS_MSFS, gpu_pos):.1f}m, err={max(gpu_errs, key=abs):+.2f}dB)")

    if len(report.errors) == cal_errs_before:
        report.info.append(
            f"[CAL] FE-seat calibration PASS across all {checked_sounds} inside Sounds "
            f"(max |err|={max_abs_fe_err:.3f} dB <= 0.25 dB): " + "; ".join(fe_summary)
        )


# ---------------------------------------------------------------------------
# 5. Tooling & Determinism
# ---------------------------------------------------------------------------
def check_tooling(run_rebuild: bool, report: CheckReport) -> None:
    pck_sha = report.hashes.get(f"Stage/{PCK_NAME}", "")
    cmds = [
        ("wwise_current status", [sys.executable, "-B", str(WWISE_CURRENT_PY), "status"], "DEV source All"),
        ("wwise_current test", [sys.executable, "-B", str(WWISE_CURRENT_PY), "test"], "ACCEL02"),
        (
            "wwise03_check self-test",
            [sys.executable, "-B", str(WWISE03_CHECK_PY), "--self-test", "--baseline", str(W2_BASELINE_XML)],
            "ALL PASS",
        ),
        (
            "wwise03_check active Stage",
            [
                sys.executable,
                "-B",
                str(WWISE03_CHECK_PY),
                "--baseline",
                str(W2_BASELINE_XML),
                "--test-dir",
                str(ACTIVE_DIR / "Stage"),
            ],
            "RESULT: PASS",
        ),
    ]
    if run_rebuild:
        cmds.append(
            ("wwise_current rebuild-test", [sys.executable, "-B", str(WWISE_CURRENT_PY), "rebuild-test"], pck_sha)
        )
    for label, cmd, needle in cmds:
        res = subprocess.run(cmd, capture_output=True, text=True, check=False, cwd=str(ROOT))
        out = (res.stdout + "\n" + res.stderr).strip()
        if res.returncode != 0 or needle not in out:
            report.errors.append(f"[TOOLS] {label} failed (rc={res.returncode}): {out[-400:]}")
        else:
            report.info.append(f"[TOOLS] {label} OK")


# ---------------------------------------------------------------------------
# 6. Audition Outputs & Repo Hygiene
# ---------------------------------------------------------------------------
def check_audition(report: CheckReport) -> None:
    errs_before = len(report.errors)
    for fn in SPACE02_WAVS:
        fp = AUDITION_DIR / fn
        if not fp.is_file():
            report.errors.append(f"[AUDITION] Missing WAV: {fp}")
            continue
        report.hashes[f"EngineAcousticV2/{fn}"] = sha256_file(fp)
        try:
            with wave.open(str(fp), "rb") as w:
                sr, nch, sw, nframes, ct = w.getframerate(), w.getnchannels(), w.getsampwidth(), w.getnframes(), w.getcomptype()
                raw = w.readframes(nframes)
        except Exception as exc:
            report.errors.append(f"[AUDITION] {fn}: open error: {exc}")
            continue
        if (sr, nch, sw, ct) != (48000, 2, 2, "NONE") or nframes < 48000:
            report.errors.append(f"[AUDITION] {fn}: invalid format sr={sr} ch={nch} sw={sw} ct={ct} nframes={nframes}")
            continue
        y = np.frombuffer(raw, dtype="<i2").reshape(-1, 2).astype(np.float64) / 32768.0
        if not np.isfinite(y).all():
            report.errors.append(f"[AUDITION] {fn}: non-finite samples!")
            continue
        peak_l = float(np.max(np.abs(y[:, 0])))
        peak_r = float(np.max(np.abs(y[:, 1])))
        peak = max(peak_l, peak_r)
        rms_l = float(np.sqrt(np.mean(y[:, 0] ** 2)))
        rms_r = float(np.sqrt(np.mean(y[:, 1] ** 2)))
        if rms_l <= 1e-6 or rms_r <= 1e-6:
            report.errors.append(f"[AUDITION] {fn}: silent channel (L={rms_l:.2e}, R={rms_r:.2e})")
            continue
        peak_db = 20.0 * math.log10(peak)
        rms_db = 20.0 * math.log10(math.sqrt(0.5 * (rms_l ** 2 + rms_r ** 2)))
        if peak >= 0.9999:
            report.errors.append(f"[AUDITION] {fn}: digital clipping (peak={peak_db:.2f} dBFS)")
        report.info.append(
            f"[AUDITION] {fn} OK: {nframes/sr:.2f}s 48kHz stereo PCM16, RMS={rms_db:.2f} dBFS, "
            f"peak={peak_db:.2f} dBFS, sha256={report.hashes[f'EngineAcousticV2/{fn}'][:12]}..."
        )

    png = AUDITION_DIR / SPACE02_PNG
    if not png.is_file():
        report.errors.append(f"[AUDITION] Missing PNG: {png}")
    else:
        sz = png.stat().st_size
        if png.read_bytes()[:8] != b"\x89PNG\r\n\x1a\n" or sz < 10240:
            report.errors.append(f"[AUDITION] {SPACE02_PNG}: invalid PNG or too small ({sz} B)")
        else:
            report.hashes[f"EngineAcousticV2/{SPACE02_PNG}"] = sha256_file(png)
            report.info.append(
                f"[AUDITION] {SPACE02_PNG} OK ({sz} B, sha256={report.hashes[f'EngineAcousticV2/{SPACE02_PNG}'][:12]}...)"
            )

    stray_mp3s = []
    for d in (AUDITION_DIR, ACTIVE_DIR, ROOT / "Long2x-Rollback", ROOT / "Tu154M-v0.5.5-Full" / "SDK-Dev"):
        if d.is_dir():
            stray_mp3s.extend(str(p) for p in d.rglob("*.mp3"))
    if stray_mp3s:
        report.errors.append(f"[HYGIENE] Raw MP3 found: {stray_mp3s[:5]}")
    elif len(report.errors) == errs_before:
        report.info.append("[HYGIENE] Zero raw MP3 files inside EngineAcousticV2/active/rollback/SDK-Dev")


def main() -> int:
    ap = argparse.ArgumentParser(description="Independent verifier for SPACE-02")
    ap.add_argument("--active-dir", type=Path, default=ACTIVE_DIR)
    ap.add_argument("--accel02-baseline", type=Path, default=ACCEL02_CANDIDATE)
    ap.add_argument("--rebuild-test", action="store_true", help="Run wwise_current.py rebuild-test")
    ap.add_argument("--check-audition", action="store_true", help="Verify SPACE-02 audition WAVs, PNG, hygiene")
    args = ap.parse_args()

    report = CheckReport()
    check_rollbacks_and_dev(args.active_dir, report)
    atts = check_attenuations_and_bank(args.active_dir, args.accel02_baseline, report)
    emitter_positions = check_sound_xml_diff(args.active_dir, report)
    if emitter_positions:
        check_fe_calibration_and_positioning(args.active_dir, args.accel02_baseline, atts, emitter_positions, report)
    check_tooling(args.rebuild_test, report)
    if args.check_audition:
        check_audition(report)

    for line in report.info:
        print(f"[INFO] {line}")
    for line in report.warnings:
        print(f"[WARN] {line}")
    for line in report.errors:
        print(f"[FAIL] {line}")
    print(f"RESULT: {'PASS' if report.ok else 'FAIL'} (errors={len(report.errors)}, warnings={len(report.warnings)})")
    return 0 if report.ok else 1


if __name__ == "__main__":
    sys.exit(main())
