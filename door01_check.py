#!/usr/bin/env python3
"""Independent static, binary, dual-path bulkhead math & determinism verifier for DOOR-01.

Strictly read-only with respect to active SPACE-02 (Wwise03-R1B-Long2x),
Long2x-Rollback, SDK-Dev, candidate, and EngineAcousticV2 outputs.

Usage:
  python -B door01_check.py --space02-only
  python -B door01_check.py --candidate <dir> [--rebuild-test] [--check-audition]
  python -B door01_check.py --promoted [--rebuild-test] [--check-audition]
  python -B door01_check.py --deployed
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import math
import os
import struct
import subprocess
import sys
import tempfile
import wave
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

import numpy as np

ROOT = Path(__file__).resolve().parent
ACTIVE_DIR = ROOT / "Wwise03-R1B-Long2x"
ROLLBACK_DOOR01 = ROOT / "Long2x-Rollback" / "Wwise03-R1B-Long2x-DOOR01"
ROLLBACK_PATH = ROOT / "Long2x-Rollback" / "Wwise03-R1B-Long2x-DOOR01-PATH"
ROLLBACK_SPACE02 = ROOT / "Long2x-Rollback" / "Wwise03-R1B-Long2x-SPACE02"
ROLLBACK_ACCEL02 = ROOT / "Long2x-Rollback" / "Wwise03-R1B-Long2x-ACCEL02"
ROLLBACK_GPUV4 = ROOT / "Long2x-Rollback" / "Wwise03-R1B-Long2x-GPUV4"
DEFAULT_CANDIDATE = Path(r"C:\Users\chege\.bb\thread-storage\thr_kiad35ezth\DOOR-01-candidate")
AUDITION_DIR = ROOT / "EngineAcousticV2"
SDK_PROJECT = ROOT / "Tu154M-v0.5.5-Full" / "SDK-Dev" / "SDKProject"
DEV_AUDIO_DIR = SDK_PROJECT / "PackageSources" / "Audio"
DEV_EXT_XML = SDK_PROJECT / "PackageSources" / "Model" / "TU154M_2024_ext.xml"
COMMON = Path("SimObjects/Airplanes/TU154M_NATIVE/common")
PACKAGE = Path("Packages/zz-tu154m-d30ku-sound-dev")
PACKAGES_SOUND_DIR = SDK_PROJECT / PACKAGE / COMMON / "sound"
WWISE_CURRENT_PY = ROOT / "wwise_current.py"
WWISE03_CHECK_PY = ROOT / "wwise03_check.py"
W2_BASELINE_XML = ROOT / "Long2x-Rollback" / "W2-sound.xml"
DOOR01_BUILD_PY = ROOT / "door01_build.py"

BANK_NAME = "D30KU_Tu154M"
PCK_NAME = f"{BANK_NAME}.PC.PCK"
AM_REL = Path("Actor-Mixer Hierarchy/AIRCRAFTS/AIRCRAFT_WWISEDATA/AIRCRAFT_PLAYER/D30KU_Tu154M.wwu")
GP_REL = Path("Game Parameters/D30KU_Tu154M.wwu")
ATT_REL = Path("Attenuations/D30KU_Tu154M.wwu")
META_REL = Path("GeneratedSoundBanks/Windows/D30KU_Tu154M.xml")
EV_REL = Path("Events/AIRCRAFTS/AIRCRAFT_WWISEDATA/AIRCRAFT_PLAYER/D30KU_Tu154M.wwu")
ORIG_REL = Path("Originals/SFX")

SPACE02_HASHES = {
    "Stage/sound.xml": "6ba99512c20f8468735aea8f734382bbce4a7d10cdafb8f48eb26e6bef5cc9d4",
    f"Stage/{PCK_NAME}": "a9ea2bfc8b93aafec99280ae27475a4565a875b97663d5b270becf6b80271969",
    ATT_REL.as_posix(): "3d4680b2ea8b206aef5c84d22a3eb5a4ac5ef8843b739d61783bd41c2ca1623f",
    AM_REL.as_posix(): "fc80145bc4ad6c4c3504ee3f61d129cb365d25f2cccd5c976a795ee0fee1dc40",
    GP_REL.as_posix(): "4da70352e9edacac68a7c4ba9a2c6c12ca706a395c6ede1025089d3b237935d6",
}
ACCEL02_STAGE_HASHES = {
    "Stage/sound.xml": "a899f2d475c98659893492064e85bc39c8db263ed6c053f4fa93ac4df4e90ccc",
    f"Stage/{PCK_NAME}": "d5e40fb93949f1a9a0e0e84e1f8cfdb3e5c1c44d8d2f85e047428f039d4fdda2",
}
GPUV4_STAGE_HASHES = {
    "Stage/sound.xml": "a878738e04abb647f219b5033f3bd7b5ac0403d006e6f17c0143bd20a2a36db6",
    f"Stage/{PCK_NAME}": "2c3a1b89d61d1a1fc311e01dc88b194b08881ed0af0f7b1e2129e9e797e1238f",
}
ORIGINAL_DOOR01_HASHES = {
    "Stage/sound.xml": "421d8fad1f6238e79a0a9ea12b4639d8b57c94b26ac69886a982e737de5875d7",
    f"Stage/{PCK_NAME}": "58ec28ebc16eddc981a71a0d1537d3df56206ca2f035175f2bc2e6bd00b83db2",
    f"GeneratedPCK/{PCK_NAME}": "58ec28ebc16eddc981a71a0d1537d3df56206ca2f035175f2bc2e6bd00b83db2",
    META_REL.as_posix(): "0ead059e2fcec1f0b1dc41d02c0bab4eb51f0528ee8e56f76a28c341abe8d80b",
    ATT_REL.as_posix(): "9e25fb024199f4b681b12abab9a4b1b4f63b4d976f4bcb1285edcd58541fcbf1",
    GP_REL.as_posix(): "2e03a474b779a2c0b9a20415b5acbea277b40f32eee47b01be18940fecfaf249",
    AM_REL.as_posix(): "0ce28f51e89da540c6e66af14512fadcdb61e0c1042e0e4247fb4ec5e5900332",
    "FlightSim.mediaid": "05e80b3e6b72cbdb1efc5e400ab034d6c2694ca0e80de57e72d5be43b6fe566e",
    "DOOR-01.json": "1de44c0245d928b1dfca4043ec77a549de8cc80d7edeaf94671c99eefd43424d",
    "Stage.json": "4d940bb28400534d28578797a0efb276ffa86cec2246acdb92b855d6924ec974",
}
PATH_HASHES = {
    **ORIGINAL_DOOR01_HASHES,
    f"Stage/{PCK_NAME}": "98030a0b3ceebb3bfb790bedf42466f2eef103f29d6e90b5b26cc5561ae3e73d",
    f"GeneratedPCK/{PCK_NAME}": "98030a0b3ceebb3bfb790bedf42466f2eef103f29d6e90b5b26cc5561ae3e73d",
    META_REL.as_posix(): "0d344093a545b10d9f7ed10e0e11413e5e90ca3cd46b75048364f483d72fb010",
    ATT_REL.as_posix(): "b1c8c9074fdfec25ddd507ad9757856d158ffdab8b0e8edf5c4e427428b1ab5d",
    AM_REL.as_posix(): "9e902d78e1a1e6a8f8187254c59e3a44770364ebf8d81de6952aed4d86f4577d",
    "DOOR-01.json": "c12fbe752115988dc7441086c93da761e23813bd488e3f30a468710fa2fbaaad",
    "Stage.json": "ea4850a54f6bff9af50a060cacf0af278387fc0fc19e17faa2567f2add5e8f08",
}
FILTER_PCK_SHA = "ac6b634ed484407a668e858cc25002c4c4716f5f29545b655c8225e6e23089a0"
PROMOTED_DOOR01_HASHES = {
    **PATH_HASHES,
    f"Stage/{PCK_NAME}": FILTER_PCK_SHA,
    f"GeneratedPCK/{PCK_NAME}": FILTER_PCK_SHA,
    META_REL.as_posix(): "42a5e1d34ef3ce83f5d28ebcecaf90995cbe56b91a29d0a6aac09dfb9349b2a0",
    ATT_REL.as_posix(): "76cadb9ab05e02e0028175d6556a3b49e2671f6283ade9d309b2c8d0226d1c68",
    "DOOR-01.json": "fd7bb1d5c1bc80d9434beac37e9d893688c033d945ecab73f8d6afbbbc715fe1",
    "Stage.json": "0c4d938a1ce59ec1d1f3a42a8647ee8982a8d8c679d722ac83d1a750eb34be46",
}
GPUV4_PACKAGES_HASHES = {
    "sound.xml": "a878738e04abb647f219b5033f3bd7b5ac0403d006e6f17c0143bd20a2a36db6",
    PCK_NAME: "2c3a1b89d61d1a1fc311e01dc88b194b08881ed0af0f7b1e2129e9e797e1238f",
}
DEV_EXT_XML_SHA256 = "c26f120d6fdbee009b15d5dbf3eb074afb3b437957185f4942c0cd5389b02e33"

DOOR_LVAR = "T154_anim_cockpit_door"
DOOR_GP = "D30KU_COCKPIT_DOOR"

# Listener positions (MSFS datum-relative meters, +X right, +Y up, +Z forward)
POS_FE = (0.0, 0.76, 18.19)
POS_FWD_CABIN = (0.0, 0.76, 15.0)
POS_REAR_CABIN = (0.0, 0.76, -11.5)

ENGINES_CFG_POS_MSFS = {
    1: (-3.017520, 0.487680, -13.623950),
    2: (0.000000, 0.792480, -18.195950),
    3: (3.017520, 0.487680, -13.623950),
}

INSIDE_EVENTS_16 = [
    f"Play_{BANK_NAME}_eng{i}_{kind}_inside"
    for i in (1, 2, 3)
    for kind in ("starter", "combustion_start", "shutdown")
] + [
    f"Play_{BANK_NAME}_e{i}_inside_continuous" for i in (1, 2, 3)
] + [
    f"Play_{BANK_NAME}_apu_inside_rpm",
    f"Play_{BANK_NAME}_gpu_v4_inside",
    f"Play_{BANK_NAME}_gpu_v4_ramp_up_inside",
    f"Play_{BANK_NAME}_gpu_v4_ramp_down_inside",
]

OUTSIDE_GPU_EVENTS = [
    f"Play_{BANK_NAME}_gpu_v4_outside",
    f"Play_{BANK_NAME}_gpu_v4_ramp_up_outside",
    f"Play_{BANK_NAME}_gpu_v4_ramp_down_outside",
]

DOOR01_WAVS = [
    "DOOR-01-cockpit-FE.wav",
    "DOOR-01-cabin-check.wav",
    "DOOR-01-walk-through-door.wav",
]
DOOR01_PNG = "DOOR-01-graph.png"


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
    radius_max: float
    vol_dry_pts: List[Tuple[float, float]]
    lpf_pts: List[Tuple[float, float]]
    spread_pts: List[Tuple[float, float]]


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


def get_direct_rtpcs(el: ET.Element) -> List[Tuple[str, str, List[Tuple[float, float]]]]:
    out = []
    for rt in el.findall("./ObjectLists/ObjectList[@Name='RTPC']/Reference/Local/RTPC"):
        prop_el = rt.find("./PropertyList/Property[@Name='PropertyName']")
        prop = prop_el.get("Value", "") if prop_el is not None else ""
        ref_el = rt.find("./ReferenceList/Reference[@Name='ControlInput']/ObjectRef")
        gp = ref_el.get("Name", "") if ref_el is not None else ""
        pts = [
            (float(pt.findtext("XPos")), float(pt.findtext("YPos")))
            for pt in rt.findall(".//Curve/PointList/Point")
        ]
        out.append((prop, gp, pts))
    return out


def eval_curve(pts: List[Tuple[float, float]], x: float) -> float:
    if not pts:
        return 0.0
    xs, ys = zip(*pts)
    return float(np.interp(x, np.asarray(xs, dtype=float), np.asarray(ys, dtype=float)))


def dist3(a: Tuple[float, float, float], b: Tuple[float, float, float]) -> float:
    return math.sqrt((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2)


def load_attenuations(proj_dir: Path, fallback_dir: Optional[Path] = None) -> Dict[str, AttenuationInfo]:
    out: Dict[str, AttenuationInfo] = {}
    search_dirs = []
    if fallback_dir and (fallback_dir / "Attenuations").is_dir():
        search_dirs.append(fallback_dir / "Attenuations")
    if (proj_dir / "Attenuations").is_dir():
        search_dirs.append(proj_dir / "Attenuations")
    for ad in search_dirs:
        for wwu in sorted(ad.rglob("*.wwu")):
            root = ET.parse(wwu).getroot()
            for att in root.iter("Attenuation"):
                name = att.get("Name", "")
                if not name:
                    continue
                rmax_s = get_prop(att, "RadiusMax")
                rmax = float(rmax_s) if rmax_s is not None else 100.0

                def pts_for(tag: str) -> List[Tuple[float, float]]:
                    cu = att.find(f"./CurveUsageInfoList/{tag}/CurveUsageInfo")
                    if cu is None or cu.get("CurveToUse", "None") != "Custom":
                        return []
                    return [
                        (float(pt.findtext("XPos")), float(pt.findtext("YPos")))
                        for pt in cu.findall(".//PointList/Point")
                    ]

                out[name] = AttenuationInfo(
                    name=name,
                    radius_max=rmax,
                    vol_dry_pts=pts_for("VolumeDryUsage"),
                    lpf_pts=pts_for("LowPassFilterUsage"),
                    spread_pts=pts_for("SpreadUsage"),
                )
    return out


# ---------------------------------------------------------------------------
# 1. Active Repo / SPACE-02 Safety Invariants
# ---------------------------------------------------------------------------
def check_space02_untouched(active_dir: Path, report: CheckReport) -> None:
    res = subprocess.run(
        [sys.executable, "-B", str(WWISE_CURRENT_PY), "status"],
        capture_output=True,
        text=True,
        check=False,
        cwd=str(ROOT),
    )
    out = (res.stdout + "\n" + res.stderr).strip()
    if res.returncode != 0 or "DEV source All" not in out:
        report.errors.append(f"[SPACE02] wwise_current.py status failed: {out}")
    else:
        report.info.append("[SPACE02] wwise_current.py status OK: DEV source All")

    ok = True
    for rel, exp in SPACE02_HASHES.items():
        fp = active_dir / rel
        if not fp.is_file() or sha256_file(fp) != exp:
            report.errors.append(f"[SPACE02] Active file modified or missing: {rel}")
            ok = False
    for fn, key in (("sound.xml", "Stage/sound.xml"), (PCK_NAME, f"Stage/{PCK_NAME}")):
        fp = DEV_AUDIO_DIR / fn
        if not fp.is_file() or sha256_file(fp) != SPACE02_HASHES[key]:
            report.errors.append(f"[SPACE02] DEV PackageSources/Audio/{fn} modified!")
            ok = False
    if not DEV_EXT_XML.is_file() or sha256_file(DEV_EXT_XML) != DEV_EXT_XML_SHA256:
        report.errors.append("[SPACE02] TU154M_2024_ext.xml modified!")
        ok = False
    for fn, exp in GPUV4_PACKAGES_HASHES.items():
        fp = PACKAGES_SOUND_DIR / fn
        if not fp.is_file() or sha256_file(fp) != exp:
            report.errors.append(f"[SPACE02] Packages/{fn} modified!")
            ok = False
    if ok:
        report.info.append(
            "[SPACE02] Active Wwise03-R1B-Long2x, DEV PackageSources/Audio, TU154M_2024_ext.xml & Packages/ 100% intact"
        )


# ---------------------------------------------------------------------------
# 2. Candidate sound.xml Invariance vs SPACE-02 (+16 DOOR RTPCs ONLY)
# ---------------------------------------------------------------------------
def check_sound_xml(active_dir: Path, cand_dir: Path, report: CheckReport) -> Dict[str, Tuple[float, float, float]]:
    base_path = active_dir / "Stage/sound.xml"
    cand_path = cand_dir / "Stage/sound.xml"
    if not cand_path.is_file():
        report.errors.append(f"[XML] Missing candidate Stage/sound.xml: {cand_path}")
        return {}
    report.hashes["Stage/sound.xml"] = sha256_file(cand_path)
    base_root = ET.parse(base_path).getroot()
    cand_root = ET.parse(cand_path).getroot()

    emitter_positions: Dict[str, Tuple[float, float, float]] = {}
    stripped = copy.deepcopy(cand_root)
    expected_attr = {"LocalVar": DOOR_LVAR, "RTPCName": DOOR_GP}

    def is_target_inside_event(sec_tag: str, s: ET.Element) -> Optional[str]:
        if s.tag != "Sound" or s.get("WwiseData", "").lower() != "true" or s.get("ViewPoint") != "Inside":
            return None
        ev = s.get("WwiseEvent", "")
        ei = s.get("EngineIndex", "")
        if sec_tag == "EngineSoundPresets" and ev == "Starter" and ei in ("1", "2", "3"):
            return f"eng{ei}_starter_inside"
        if sec_tag == "EngineSoundTransitions" and ev in (
            "eng1_combustion_start_inside",
            "eng2_combustion_start_inside",
            "eng3_combustion_start_inside",
            "eng1_shutdown_inside",
            "eng2_shutdown_inside",
            "eng3_shutdown_inside",
        ):
            return ev
        if sec_tag == "SimVarSounds" and ev in (
            "e1_inside_continuous",
            "e2_inside_continuous",
            "e3_inside_continuous",
            "apu_inside_rpm",
            "gpu_v4_inside",
            "gpu_v4_ramp_up_inside",
            "gpu_v4_ramp_down_inside",
        ):
            return ev
        return None

    found_targets: Set[str] = set()
    for sec in stripped:
        for s in sec.findall("Sound"):
            ev = s.get("WwiseEvent", "")
            if all(k in s.attrib for k in ("PositionX", "PositionY", "PositionZ")):
                emitter_positions[ev] = (
                    float(s.attrib["PositionX"]),
                    float(s.attrib["PositionY"]),
                    float(s.attrib["PositionZ"]),
                )
            key = is_target_inside_event(sec.tag, s)
            if key is None:
                continue
            found_targets.add(key)
            door_nodes = [
                r for r in s.findall("WwiseRTPC") if r.get("RTPCName") == DOOR_GP or r.get("LocalVar") == DOOR_LVAR
            ]
            if len(door_nodes) != 1:
                report.errors.append(f"[XML] {key}: expected exact 1 {DOOR_GP} WwiseRTPC, found {len(door_nodes)}")
                continue
            dn = door_nodes[0]
            if dict(dn.attrib) != expected_attr or (dn.text or "").strip() or list(dn):
                report.errors.append(f"[XML] {key}: malformed door WwiseRTPC attrib={dict(dn.attrib)}")
                continue
            s.remove(dn)

    if len(found_targets) != 16:
        report.errors.append(f"[XML] Expected 16 target inside events, matched {len(found_targets)}")
    elif canonical_element(base_root) != canonical_element(stripped):
        report.errors.append("[XML] Unintended change in candidate Stage/sound.xml vs SPACE-02 outside the 16 door RTPCs!")
    else:
        report.info.append(
            f"[XML] sound.xml invariance OK: exact +16 {DOOR_GP} WwiseRTPC additions on inside events ONLY "
            f"(sha256={report.hashes['Stage/sound.xml'][:12]}...)"
        )
    return emitter_positions


# ---------------------------------------------------------------------------
# 3. Wwise Bank, Media Deduplication (76/200), GP, PCK & Virtual Voices
# ---------------------------------------------------------------------------
def check_bank_and_project(active_dir: Path, cand_dir: Path, report: CheckReport) -> None:
    # 3a. SoundBank XML
    cand_meta_path = cand_dir / META_REL
    base_meta_path = active_dir / META_REL
    if not cand_meta_path.is_file():
        report.errors.append(f"[BANK] Missing SoundBank XML: {cand_meta_path}")
        return
    report.hashes[META_REL.as_posix()] = sha256_file(cand_meta_path)
    cand_meta = ET.parse(cand_meta_path).getroot()
    base_meta = ET.parse(base_meta_path).getroot()

    if cand_meta.get("SoundBankVersion") != "145":
        report.errors.append(f"[BANK] SoundBankVersion={cand_meta.get('SoundBankVersion')!r} != '145'")

    base_events = sorted(e.get("Name") for e in base_meta.findall(".//Events/Event"))
    base_gps = sorted(g.get("Name") for g in base_meta.findall(".//GameParameters/GameParameter"))
    exp_gps = sorted(base_gps + [DOOR_GP])

    cand_events_map = {e.get("Name"): e for e in cand_meta.findall(".//Events/Event")}
    cand_gps = sorted(g.get("Name") for g in cand_meta.findall(".//GameParameters/GameParameter"))
    cand_media = cand_meta.findall(".//Media/File")

    if sorted(cand_events_map.keys()) != base_events:
        report.errors.append(f"[BANK] Events mismatch vs SPACE-02")
    if cand_gps != exp_gps:
        report.errors.append(
            f"[BANK] GameParameters mismatch: missing={set(exp_gps)-set(cand_gps)}, extra={set(cand_gps)-set(exp_gps)}"
        )

    # Exact 76/200 Media deduplication check!
    base_media_sig = sorted(
        (int(f.get("Id")), f.findtext("ShortName", ""), f.findtext("CachePath", ""))
        for f in base_meta.findall(".//Media/File")
    )
    cand_media_sig = sorted(
        (int(f.get("Id")), f.findtext("ShortName", ""), f.findtext("CachePath", ""))
        for f in cand_media
    )
    if len(cand_media) != 76:
        report.errors.append(f"[MEDIA] Expected exact 76/200 Media (deduplicated!), got {len(cand_media)}")
    elif cand_media_sig != base_media_sig:
        report.errors.append("[MEDIA] SoundBank <Media> (Id, ShortName, CachePath) differs from SPACE-02!")
    else:
        report.info.append("[MEDIA] Media deduplication PASS: exact 76/200 Media (Id, ShortName, CachePath) identical to SPACE-02!")

    # MaxAttenuation check
    ma_errs = 0
    for ev in INSIDE_EVENTS_16:
        ma = cand_events_map.get(ev).get("MaxAttenuation") if ev in cand_events_map else None
        if ma is None or float(ma) < 45.0:
            report.errors.append(f"[BANK] {ev}: MaxAttenuation={ma!r} (expected >= 45)")
            ma_errs += 1
    for ev in OUTSIDE_GPU_EVENTS:
        ma = cand_events_map.get(ev).get("MaxAttenuation") if ev in cand_events_map else None
        if ma != "100":
            report.errors.append(f"[BANK] {ev}: outside GPU MaxAttenuation={ma!r} != '100'")
            ma_errs += 1
    if ma_errs == 0:
        report.info.append("[BANK] SoundBank XML OK: v145, 19 Events (16 inside MaxAtten=45m, 3 outside=100m), 18 GPs")

    # 3b. Binary PCK + Stage.json
    pck_path = cand_dir / "Stage" / PCK_NAME
    if not pck_path.is_file():
        report.errors.append(f"[BANK] Missing candidate PCK: {pck_path}")
    else:
        report.hashes[f"Stage/{PCK_NAME}"] = sha256_file(pck_path)
        data = pck_path.read_bytes()
        bkhd_pos = data.find(b"BKHD")
        bkhd_ver = struct.unpack("<II", data[bkhd_pos + 4 : bkhd_pos + 12])[1] if bkhd_pos != -1 else -1
        missing_fnv = [n for n in base_events + exp_gps if struct.pack("<I", fnv1_32(n)) not in data]
        has_master = struct.pack("<I", fnv1_32("Master Audio Bus")) in data
        if data[:4] != b"AKPK" or bkhd_ver != 145 or missing_fnv or has_master:
            report.errors.append(
                f"[BANK] Binary PCK check failed: magic={data[:4]!r} bkhd={bkhd_ver} "
                f"missing_fnv={missing_fnv[:5]} has_master={has_master}"
            )
        else:
            report.info.append(
                f"[BANK] Binary PCK OK: {len(data)} B, AKPK valid, BKHD v145, "
                f"19 Events + 18 GPs FNV-1 verified, no Master Audio Bus (sha256={report.hashes[f'Stage/{PCK_NAME}'][:12]}...)"
            )
    sj_path = cand_dir / "Stage.json"
    if sj_path.is_file():
        sj = json.loads(sj_path.read_text(encoding="utf-8"))
        if sj.get("sound.xml") != report.hashes.get("Stage/sound.xml") or sj.get(PCK_NAME) != report.hashes.get(f"Stage/{PCK_NAME}"):
            report.errors.append(f"[BANK] Stage.json mismatch: {sj}")

    # 3c. Game Parameters WWU
    cand_gp_path = cand_dir / GP_REL
    if not cand_gp_path.is_file():
        report.errors.append(f"[GP] Missing candidate Game Parameters WWU: {cand_gp_path}")
    else:
        report.hashes[GP_REL.as_posix()] = sha256_file(cand_gp_path)
        base_gp = {g.get("Name"): g for g in ET.parse(active_dir / GP_REL).getroot().findall(".//GameParameter")}
        cand_gp = {g.get("Name"): g for g in ET.parse(cand_gp_path).getroot().findall(".//GameParameter")}
        gp_errs_before = len(report.errors)
        if sorted(cand_gp.keys()) != exp_gps:
            report.errors.append(f"[GP] GameParameter keys mismatch")
        for n, bel in base_gp.items():
            if n not in cand_gp or canonical_element(bel) != canonical_element(cand_gp[n]):
                report.errors.append(f"[GP] Existing GameParameter {n} modified!")
        if DOOR_GP in cand_gp:
            props = {p.get("Name"): p.get("Value") for p in cand_gp[DOOR_GP].findall("./PropertyList/Property")}
            if (
                int(props.get("RTPCRamping", "0")) != 2
                or float(props.get("Min", "999")) != -1.0
                or float(props.get("Max", "-999")) != 2.0
                or float(props.get("InitialValue", "999")) != 0.0
                or float(props.get("FilterTimeUp", "0")) <= 0.0
                or float(props.get("FilterTimeDown", "0")) <= 0.0
            ):
                report.errors.append(f"[GP] {DOOR_GP} properties invalid: {props}")
            elif len(report.errors) == gp_errs_before:
                report.info.append(
                    f"[GP] GameParameters OK: 17 SPACE-02 intact + {DOOR_GP} "
                    f"(RTPCRamping=2, up={props['FilterTimeUp']}s, dn={props['FilterTimeDown']}s, Min=-1, Max=2, Init=0)"
                )

    # 3d. FlightSim.mediaid + ID collisions + Virtual Voice check
    cand_mid_path = cand_dir / "FlightSim.mediaid"
    if not cand_mid_path.is_file():
        report.errors.append("[MEDIAID] Missing candidate FlightSim.mediaid")
    else:
        report.hashes["FlightSim.mediaid"] = sha256_file(cand_mid_path)
        b_mid = ET.parse(active_dir / "FlightSim.mediaid").getroot()
        c_mid = ET.parse(cand_mid_path).getroot()
        b_other = b_mid.find(".//Language[@ID='8323075']")
        c_other = c_mid.find(".//Language[@ID='8323075']")
        c_sfx = c_mid.find(".//Language[@ID='393239870']")
        if b_other is None or c_other is None or canonical_element(b_other) != canonical_element(c_other):
            report.errors.append("[MEDIAID] Non-SFX Language ID='8323075' modified!")
        elif c_sfx is None:
            report.errors.append("[MEDIAID] Missing SFX Language ID='393239870'")
        else:
            sfx_files = c_sfx.findall("File")
            if len(sfx_files) != 76:
                report.errors.append(f"[MEDIAID] Expected 76 SFX <File> entries, found {len(sfx_files)}")
            else:
                multi_wobj = sum(1 for f in sfx_files if len(f.findall("WObject")) >= 2)
                report.info.append(
                    f"[MEDIAID] FlightSim.mediaid OK: 76 SFX <File> entries ({multi_wobj} shared across dual-path WObjects)"
                )

    blacklist: Set[str] = set()
    for fn in ("mediaIDs.txt", "structureIDs.txt"):
        blacklist.update((active_dir / fn).read_text(encoding="utf-8").split())

    am_path = cand_dir / AM_REL
    att_path = cand_dir / ATT_REL
    report.hashes[AM_REL.as_posix()] = sha256_file(am_path)
    report.hashes[ATT_REL.as_posix()] = sha256_file(att_path)
    am_root = ET.parse(am_path).getroot()
    att_root = ET.parse(att_path).getroot()

    am_sids = [el.get("ShortID") for el in am_root.iter() if el.get("ShortID")]
    att_sids = [el.get("ShortID") for el in att_root.iter() if el.get("ShortID")]
    all_sids = am_sids + att_sids
    bank_mids = {f.get("Id") for f in cand_media}
    am_guids = [
        el.get("ID")
        for el in am_root.iter()
        if el.get("ID") and el.tag not in ("ObjectRef", "ActiveSource", "WwiseDocument")
    ]
    att_guids = [
        el.get("ID")
        for el in att_root.iter()
        if el.get("ID") and el.tag not in ("ObjectRef", "WwiseDocument")
    ]

    if (bank_mids | set(all_sids)) & blacklist:
        report.errors.append(
            f"[IDS] Collision with mediaIDs/structureIDs.txt: {sorted((bank_mids | set(all_sids)) & blacklist)[:10]}"
        )
    elif len(all_sids) != len(set(all_sids)):
        dups = {x for x in all_sids if all_sids.count(x) > 1}
        report.errors.append(f"[IDS] Duplicate ShortID(s): {sorted(dups)[:10]}")
    elif len(am_guids) != len(set(am_guids)) or len(att_guids) != len(set(att_guids)):
        report.errors.append("[IDS] Duplicate object GUID(s) detected in AM or Attenuations WWU!")
    else:
        report.info.append(
            f"[IDS] Zero ID/GUID collisions ({len(bank_mids)} MediaIDs, {len(am_sids)} AM ShortIDs, {len(att_sids)} Atten ShortIDs)"
        )

    # Check gpu_v4_outside untouched
    base_am = ET.parse(active_dir / AM_REL).getroot()
    for tag, name in (
        ("BlendContainer", "d30_gpu_v4_outside"),
        ("Sound", "gpu_v3_out_ramp_up"),
        ("Sound", "gpu_v3_out_ramp_down"),
    ):
        b_el = base_am.find(f".//{tag}[@Name='{name}']")
        c_el = am_root.find(f".//{tag}[@Name='{name}']")
        if b_el is None or c_el is None or canonical_element(b_el) != canonical_element(c_el):
            report.errors.append(f"[AM] Outside GPU {name} was modified!")

    # Virtual voice check on dual-path branches (every BlendContainer/Sound that has a D30KU_COCKPIT_DOOR Volume crossfade going to -200 dB)
    vv_checked = 0
    vv_missing = []

    def check_vv_recursive(el: ET.Element, inherited_vv: str) -> None:
        nonlocal vv_checked
        cur_vv = inherited_vv
        if get_prop(el, "OverrideVirtualVoice") == "True":
            cur_vv = get_prop(el, "BelowThresholdBehavior") or "0"
        elif get_prop(el, "BelowThresholdBehavior") is not None and el.tag in ("ActorMixer", "BlendContainer", "Sound"):
            # Top-level or explicit setting
            cur_vv = get_prop(el, "BelowThresholdBehavior") or cur_vv
        door_vols = [pts for prop, gp, pts in get_direct_rtpcs(el) if prop == "Volume" and gp == DOOR_GP]
        if door_vols and any(min(y for _, y in pts) <= -100.0 for pts in door_vols):
            vv_checked += 1
            if cur_vv not in ("2", "3"):
                vv_missing.append(f"{el.tag}:{el.get('Name')}(BelowThresholdBehavior={cur_vv})")
        for ch in el.findall("./ChildrenList/*"):
            check_vv_recursive(ch, cur_vv)

    for top in am_root.findall(".//WorkUnit/ChildrenList/*"):
        check_vv_recursive(top, "0")

    if vv_checked == 0:
        report.errors.append("[VV] No dual-path D30KU_COCKPIT_DOOR crossfade branches (-200 dB) found in Actor-Mixer!")
    elif vv_missing:
        report.errors.append(f"[VV] Dual-path branch(es) missing BelowThresholdBehavior=2/3: {vv_missing[:6]}")
    else:
        report.info.append(f"[VV] Virtual Voice OK: all {vv_checked} dual-path branch nodes send muted path to virtual voice")


# ---------------------------------------------------------------------------
# 4. Two-Sided Bulkhead & FE Calibration Mathematical Audit
# ---------------------------------------------------------------------------
def check_bulkhead_and_calibration(
    active_dir: Path,
    cand_dir: Path,
    emitter_positions: Dict[str, Tuple[float, float, float]],
    report: CheckReport,
) -> None:
    base_atts = load_attenuations(active_dir)
    cand_atts = load_attenuations(cand_dir, fallback_dir=active_dir)
    base_am = ET.parse(active_dir / AM_REL).getroot()
    cand_am = ET.parse(cand_dir / AM_REL).getroot()

    # Map Event -> target object name (handle Events/D30KU_Tu154M.wwu in candidate if modified, else active)
    ev_path = cand_dir / EV_REL if (cand_dir / EV_REL).is_file() else active_dir / EV_REL
    ev_root = ET.parse(ev_path).getroot()
    ev_to_target: Dict[str, str] = {}
    for ev in ev_root.findall(".//Event"):
        ev_name = ev.get("Name", "")
        tgt = ev.find(".//Action/ReferenceList/Reference[@Name='Target']/ObjectRef")
        if tgt is not None:
            ev_to_target[ev_name] = tgt.get("Name", "")

    def find_node(root: ET.Element, name: str) -> Optional[ET.Element]:
        for el in root.iter():
            if el.tag in ("BlendContainer", "Sound", "ActorMixer", "SwitchContainer") and el.get("Name") == name:
                return el
        return None

    def eval_subtree_leaves(
        node: ET.Element,
        atts: Dict[str, AttenuationInfo],
        listener: Tuple[float, float, float],
        emitter: Tuple[float, float, float],
        door_x: float,
        acc_vol: float = 0.0,
        acc_lpf: float = 0.0,
        inh_sp: str = "0",
        inh_att: Optional[str] = None,
    ) -> Dict[Tuple[str, str], Tuple[float, float]]:
        """Return {(wav_name, bus_name): (combined_gain_dB, power_weighted_lpf_pct)} for a Wwise node."""
        vol = acc_vol + get_volume_db(node)
        lpf = acc_lpf
        for prop, gp, pts in get_direct_rtpcs(node):
            if gp == DOOR_GP:
                if prop == "Volume":
                    vol += eval_curve(pts, door_x)
                elif prop == "Lowpass":
                    lpf += eval_curve(pts, door_x)

        sp = inh_sp
        att_name = inh_att
        if get_prop(node, "OverridePositioning") == "True" or (inh_att is None and get_ref_name(node, "Attenuation")):
            sp = get_prop(node, "3DSpatialization") or sp
            att_name = get_ref_name(node, "Attenuation")

        if node.tag == "Sound":
            wav = node.findtext("./ChildrenList/AudioFileSource/AudioFile", "")
            bus = get_ref_name(node, "OutputBus") or ""
            d = dist3(listener, emitter)
            att_db = 0.0
            att_lpf = 0.0
            if sp == "2" and att_name and att_name in atts:
                att_db = eval_curve(atts[att_name].vol_dry_pts, d)
                att_lpf = eval_curve(atts[att_name].lpf_pts, d)
            eff_db = vol + att_db
            eff_lpf = max(0.0, min(100.0, lpf + att_lpf))
            return {(wav, bus): (eff_db, eff_lpf)}

        # Combine children: same (wav, bus) from dual-path closed/open branches share phase-locked identical WAVs
        # (VirtualVoiceQueueBehavior=1 Play from elapsed time), so they sum coherently in linear amplitude!
        accum_amp: Dict[Tuple[str, str], float] = {}
        accum_lpf_w: Dict[Tuple[str, str], float] = {}
        for ch in node.findall("./ChildrenList/*"):
            if ch.tag not in ("BlendContainer", "Sound", "SwitchContainer"):
                continue
            sub = eval_subtree_leaves(ch, atts, listener, emitter, door_x, vol, lpf, sp, att_name)
            for k, (db_v, lpf_v) in sub.items():
                a = 0.0 if db_v <= -150.0 else 10.0 ** (db_v / 20.0)
                accum_amp[k] = accum_amp.get(k, 0.0) + a
                accum_lpf_w[k] = accum_lpf_w.get(k, 0.0) + a * lpf_v

        out: Dict[Tuple[str, str], Tuple[float, float]] = {}
        for k, a in accum_amp.items():
            if a <= 1e-10:
                out[k] = (-200.0, 0.0)
            else:
                out[k] = (20.0 * math.log10(a), accum_lpf_w[k] / a)
        return out

    # Target inside events to audit mathematically
    audit_items = [
        (f"Play_{BANK_NAME}_e{i}_inside_continuous", emitter_positions[f"e{i}_inside_continuous"], f"E{i}_cont", True)
        for i in (1, 2, 3)
    ] + [
        (f"Play_{BANK_NAME}_apu_inside_rpm", emitter_positions["apu_inside_rpm"], "APU", True),
        (f"Play_{BANK_NAME}_gpu_v4_inside", emitter_positions["gpu_v4_inside"], "GPU_cont", True),
        (f"Play_{BANK_NAME}_gpu_v4_ramp_up_inside", emitter_positions["gpu_v4_ramp_up_inside"], "GPU_up", False),
        (f"Play_{BANK_NAME}_gpu_v4_ramp_down_inside", emitter_positions["gpu_v4_ramp_down_inside"], "GPU_dn", False),
    ] + [
        (f"Play_{BANK_NAME}_eng{i}_{kind}_inside", ENGINES_CFG_POS_MSFS[i], f"E{i}_{kind}", False)
        for i in (1, 2, 3)
        for kind in ("starter", "combustion_start", "shutdown")
    ]

    cal_errs_before = len(report.errors)
    max_fe_closed_err = 0.0
    max_deadzone_err = 0.0
    max_rear_door_err = 0.0
    max_mid_xface_err = 0.0
    fe_jumps: Dict[str, List[float]] = {"eng_air": [], "eng_body": [], "apu": [], "gpu": []}
    fwd_gpu_jumps: List[float] = []

    for ev_name, epos, label, is_continuous in audit_items:
        base_tgt_name = ev_to_target.get(ev_name)
        # Also resolve base target from active Events WWU (in case candidate wrapped APU in a new BlendContainer)
        active_ev_root = ET.parse(active_dir / EV_REL).getroot()
        active_tgt_el = active_ev_root.find(
            f".//Event[@Name='{ev_name}']//Action/ReferenceList/Reference[@Name='Target']/ObjectRef"
        )
        active_tgt_name = active_tgt_el.get("Name", "") if active_tgt_el is not None else ""
        b_node = find_node(base_am, active_tgt_name)
        c_node = find_node(cand_am, base_tgt_name or active_tgt_name)
        if b_node is None or c_node is None:
            report.errors.append(f"[MATH] Missing AM target for {ev_name}: base={active_tgt_name}, cand={base_tgt_name}")
            continue

        # 1. FE Closed (x=0.0) vs SPACE-02
        b_fe = eval_subtree_leaves(b_node, base_atts, POS_FE, epos, 0.0)
        c_fe_cl = eval_subtree_leaves(c_node, cand_atts, POS_FE, epos, 0.0)
        c_fe_op = eval_subtree_leaves(c_node, cand_atts, POS_FE, epos, 1.0)
        if set(b_fe.keys()) != set(c_fe_cl.keys()):
            report.errors.append(f"[MATH] {label}: WAV/Bus leaf set differs from SPACE-02!")
            continue

        for k in sorted(b_fe.keys()):
            wav, bus = k
            err_db = abs(c_fe_cl[k][0] - b_fe[k][0])
            err_lpf = abs(c_fe_cl[k][1] - b_fe[k][1])
            max_fe_closed_err = max(max_fe_closed_err, err_db)
            if err_db > 0.02 or err_lpf > 0.5:
                report.errors.append(
                    f"[MATH] {label}/{wav}: FE closed mismatch vs SPACE-02 "
                    f"(dB: {c_fe_cl[k][0]:.3f} vs {b_fe[k][0]:.3f}, LPF: {c_fe_cl[k][1]:.1f}% vs {b_fe[k][1]:.1f}%)"
                )

            # Record FE closed -> open jump
            jump = c_fe_op[k][0] - c_fe_cl[k][0]
            if label.startswith("E") and label.endswith("_cont"):
                if "jetwhine" in bus:
                    fe_jumps["eng_air"].append(jump)
                else:
                    fe_jumps["eng_body"].append(jump)
            elif label == "APU":
                fe_jumps["apu"].append(jump)
            elif label == "GPU_cont":
                fe_jumps["gpu"].append(jump)

        # 2. Handle/lock dead-zone [-1.0, -0.8, 0.0, 0.05, 0.10]
        for pos_label, pos in (("FE", POS_FE), ("FwdCab", POS_FWD_CABIN), ("RearCab", POS_REAR_CABIN)):
            ref_vals = eval_subtree_leaves(c_node, cand_atts, pos, epos, 0.0)
            for dx in (-1.0, -0.8, -0.3, 0.05, 0.10):
                cur_vals = eval_subtree_leaves(c_node, cand_atts, pos, epos, dx)
                for k in ref_vals:
                    d_err = abs(cur_vals[k][0] - ref_vals[k][0])
                    max_deadzone_err = max(max_deadzone_err, d_err)
                    if d_err > 1e-3:
                        report.errors.append(
                            f"[MATH] {label}/{k[0]} @ {pos_label} door={dx}: dead-zone leak {d_err:.4f} dB!"
                        )

        # 3. Rear cabin invariance on continuous Engines & APU (closed == open == mid-crossfade!)
        if is_continuous and (label.startswith("E") or label == "APU"):
            rc_cl = eval_subtree_leaves(c_node, cand_atts, POS_REAR_CABIN, epos, 0.0)
            rc_op = eval_subtree_leaves(c_node, cand_atts, POS_REAR_CABIN, epos, 1.0)
            rc_mid = eval_subtree_leaves(c_node, cand_atts, POS_REAR_CABIN, epos, 0.55)
            fc_cl = eval_subtree_leaves(c_node, cand_atts, POS_FWD_CABIN, epos, 0.0)
            fc_op = eval_subtree_leaves(c_node, cand_atts, POS_FWD_CABIN, epos, 1.0)
            for k in rc_cl:
                r_err = abs(rc_op[k][0] - rc_cl[k][0])
                r_lpf = abs(rc_op[k][1] - rc_cl[k][1])
                m_err = abs(rc_mid[k][0] - rc_cl[k][0])
                f_err = abs(fc_op[k][0] - fc_cl[k][0])
                max_rear_door_err = max(max_rear_door_err, r_err, f_err)
                max_mid_xface_err = max(max_mid_xface_err, m_err)
                if r_err > 1e-3 or r_lpf > 0.05:
                    report.errors.append(
                        f"[MATH] {label}/{k[0]}: Rear cabin NOT invariant to cockpit door! Δ={r_err:.4f} dB, ΔLPF={r_lpf:.2f}%"
                    )
                if f_err > 1e-3:
                    report.errors.append(
                        f"[MATH] {label}/{k[0]}: Forward cabin (Z=+15m) NOT invariant to cockpit door! Δ={f_err:.4f} dB"
                    )
                if m_err > 0.15:
                    report.errors.append(
                        f"[MATH] {label}/{k[0]}: Rear cabin mid-crossfade (x=0.55) dip/bump {m_err:.3f} dB > 0.15 dB!"
                    )

        # 4. Forward cabin GPU jump when door opens
        if label == "GPU_cont":
            fc_cl = eval_subtree_leaves(c_node, cand_atts, POS_FWD_CABIN, epos, 0.0)
            fc_op = eval_subtree_leaves(c_node, cand_atts, POS_FWD_CABIN, epos, 1.0)
            for k in fc_cl:
                fwd_gpu_jumps.append(fc_op[k][0] - fc_cl[k][0])

    # Verify expected physical step magnitudes
    if fe_jumps["eng_air"]:
        mn, mx = min(fe_jumps["eng_air"]), max(fe_jumps["eng_air"])
        if mn < 4.5 or mx > 5.5:
            report.errors.append(f"[MATH] FE Engine Whine open jump out of range (+4.5..+5.5 dB): [{mn:.2f}, {mx:.2f}]")
    if fe_jumps["eng_body"]:
        mn, mx = min(fe_jumps["eng_body"]), max(fe_jumps["eng_body"])
        if mn < 1.5 or mx > 2.5:
            report.errors.append(f"[MATH] FE Engine Body open jump out of range (+1.5..+2.5 dB): [{mn:.2f}, {mx:.2f}]")
    if fe_jumps["apu"]:
        v = fe_jumps["apu"][0]
        if v < 5.0 or v > 6.0:
            report.errors.append(f"[MATH] FE APU open jump out of range (+5.0..+6.0 dB): {v:.2f}")
    if fe_jumps["gpu"]:
        mx = max(abs(v) for v in fe_jumps["gpu"])
        if mx > 1e-3:
            report.errors.append(f"[MATH] FE Cockpit GPU changed on door toggle (expected 0.000 dB): {mx:.4f} dB")
    if fwd_gpu_jumps:
        v = sum(fwd_gpu_jumps) / len(fwd_gpu_jumps)
        if v < 3.8 or v > 4.8:
            report.errors.append(f"[MATH] Forward Cabin (Z=+15m) GPU open jump out of range (+3.8..+4.8 dB): {v:.2f} dB")

    if len(report.errors) == cal_errs_before:
        report.info.append(
            f"[MATH] Two-sided bulkhead & FE calibration PASS: "
            f"FE closed vs SPACE-02 max|err|={max_fe_closed_err:.4f} dB (<=0.02), "
            f"dead-zone max|err|={max_deadzone_err:.4f} dB, "
            f"cabin Eng/APU invariance max|err|={max_rear_door_err:.4f} dB (mid-xfade {max_mid_xface_err:.3f} dB), "
            f"FE open jumps: Whine +{fe_jumps['eng_air'][0]:.2f} dB / Body +{fe_jumps['eng_body'][0]:.2f} dB / "
            f"APU +{fe_jumps['apu'][0]:.2f} dB / GPU {fe_jumps['gpu'][0]:+.3f} dB; "
            f"FwdCab(Z=+15m) GPU open jump +{fwd_gpu_jumps[0]:.2f} dB"
        )


# ---------------------------------------------------------------------------
# 5. Deterministic Rebuild Test
# ---------------------------------------------------------------------------
def check_deterministic_rebuild(cand_dir: Path, report: CheckReport) -> None:
    if not DOOR01_BUILD_PY.is_file():
        report.errors.append(f"[REBUILD] door01_build.py not found: {DOOR01_BUILD_PY}")
        return
    with tempfile.TemporaryDirectory(prefix="door01_rebuild_check_") as td:
        tmp_out = Path(td) / "DOOR-01-rebuild"
        # Try `--out <dir>` or positional `<dir>` depending on CLI; inspect help first
        h = subprocess.run([sys.executable, "-B", str(DOOR01_BUILD_PY), "--help"], capture_output=True, text=True)
        cmd = (
            [sys.executable, "-B", str(DOOR01_BUILD_PY), "--out", str(tmp_out), "--force"]
            if "--out" in h.stdout
            else [sys.executable, "-B", str(DOOR01_BUILD_PY), str(tmp_out), "--force"]
        )
        res = subprocess.run(cmd, capture_output=True, text=True, check=False, cwd=str(ROOT))
        if res.returncode != 0:
            report.errors.append(
                f"[REBUILD] door01_build.py failed (rc={res.returncode}): {(res.stdout + res.stderr).strip()[-500:]}"
            )
            return
        compare = [
            "Stage/sound.xml",
            f"Stage/{PCK_NAME}",
            ATT_REL.as_posix(),
            AM_REL.as_posix(),
            GP_REL.as_posix(),
            "FlightSim.mediaid",
        ]
        bad = 0
        for rel in compare:
            cf = cand_dir / rel
            rf = tmp_out / rel
            if not cf.is_file() or not rf.is_file() or sha256_file(cf) != sha256_file(rf):
                report.errors.append(f"[REBUILD] Non-deterministic mismatch on {rel}")
                bad += 1
        if bad == 0:
            report.info.append(
                f"[REBUILD] Deterministic rebuild PASS: byte-identical across all {len(compare)} key artifacts "
                f"(sound.xml={sha256_file(cand_dir / 'Stage/sound.xml')[:12]}..., "
                f"PCK={sha256_file(cand_dir / 'Stage' / PCK_NAME)[:12]}...)"
            )


# ---------------------------------------------------------------------------
# 6. Audition Outputs & Repo Hygiene
# ---------------------------------------------------------------------------
def check_audition(cand_dir: Path, report: CheckReport) -> None:
    errs_before = len(report.errors)
    for fn in DOOR01_WAVS:
        fp = AUDITION_DIR / fn
        if not fp.is_file():
            report.errors.append(f"[AUDITION] Missing WAV: {fp}")
            continue
        report.hashes[f"EngineAcousticV2/{fn}"] = sha256_file(fp)
        with wave.open(str(fp), "rb") as w:
            sr, nch, sw, nframes, ct = w.getframerate(), w.getnchannels(), w.getsampwidth(), w.getnframes(), w.getcomptype()
            raw = w.readframes(nframes)
        if (sr, nch, sw, ct) != (48000, 2, 2, "NONE") or nframes < 48000:
            report.errors.append(f"[AUDITION] {fn}: invalid format sr={sr} ch={nch} sw={sw} ct={ct}")
            continue
        y = np.frombuffer(raw, dtype="<i2").reshape(-1, 2).astype(np.float64) / 32768.0
        if not np.isfinite(y).all():
            report.errors.append(f"[AUDITION] {fn}: non-finite samples")
            continue
        peak = float(np.max(np.abs(y)))
        rms_l = float(np.sqrt(np.mean(y[:, 0] ** 2)))
        rms_r = float(np.sqrt(np.mean(y[:, 1] ** 2)))
        if rms_l <= 1e-6 or rms_r <= 1e-6:
            report.errors.append(f"[AUDITION] {fn}: silent channel")
            continue
        peak_db = 20.0 * math.log10(peak)
        rms_db = 20.0 * math.log10(math.sqrt(0.5 * (rms_l ** 2 + rms_r ** 2)))
        max_dy = float(np.max(np.abs(np.diff(y, axis=0))))
        if peak >= 0.9999:
            report.errors.append(f"[AUDITION] {fn}: digital clipping ({peak_db:.2f} dBFS)")
        report.info.append(
            f"[AUDITION] {fn} OK: {nframes/sr:.2f}s 48kHz stereo PCM16, RMS={rms_db:.2f} dBFS, "
            f"peak={peak_db:.2f} dBFS, max|dy|={max_dy:.4f}, sha256={report.hashes[f'EngineAcousticV2/{fn}'][:12]}..."
        )

    png = AUDITION_DIR / DOOR01_PNG
    if not png.is_file():
        report.errors.append(f"[AUDITION] Missing PNG: {png}")
    else:
        sz = png.stat().st_size
        if png.read_bytes()[:8] != b"\x89PNG\r\n\x1a\n" or sz < 10240:
            report.errors.append(f"[AUDITION] {DOOR01_PNG}: invalid PNG ({sz} B)")
        else:
            report.hashes[f"EngineAcousticV2/{DOOR01_PNG}"] = sha256_file(png)
            report.info.append(
                f"[AUDITION] {DOOR01_PNG} OK ({sz} B, sha256={report.hashes[f'EngineAcousticV2/{DOOR01_PNG}'][:12]}...)"
            )

    stray_mp3s = []
    for d in (AUDITION_DIR, cand_dir, ACTIVE_DIR, ROOT / "Long2x-Rollback", ROOT / "Tu154M-v0.5.5-Full" / "SDK-Dev"):
        if d.is_dir():
            stray_mp3s.extend(str(p) for p in d.rglob("*.mp3"))
    if stray_mp3s:
        report.errors.append(f"[HYGIENE] Raw MP3 found: {stray_mp3s[:5]}")
    elif len(report.errors) == errs_before:
        report.info.append("[HYGIENE] Zero raw MP3 files inside EngineAcousticV2/candidate/active/rollback/SDK-Dev")


def check_bank_files(folder: Path, label: str, report: CheckReport, *, allow_gpuv4=False, current=False) -> None:
    """Only accept complete XML/PCK pairs. A partial rebuild must fail."""
    expected = {name: PROMOTED_DOOR01_HASHES[f"Stage/{name}"] for name in ("sound.xml", PCK_NAME)}
    title = "DOOR-01"
    if current:
        from wwise_current import expected as bank
        expected = bank("All")
        title = "PANEL-02 / MOTOR-06 C2"
    if allow_gpuv4 and all((folder/n).is_file() and sha256_file(folder/n)==v
                           for n,v in GPUV4_PACKAGES_HASHES.items()):
        report.info.append(f"[{label}] GPU V4 (pre-build only). {title} needs Build and Mount.")
        return
    actual = {}
    for name in expected:
        try:
            actual[name] = sha256_file(folder / name)
        except OSError as exc:
            report.errors.append(f"[{label}] {exc}")
    if actual == expected:
        report.info.append(f"[{label}] {title} XML/PCK verified")
    else:
        if actual == GPUV4_PACKAGES_HASHES:
            report.errors.append(f"[{label}] Still GPU V4, expected {title}")
        for name, digest in actual.items():
            if digest != expected[name]:
                report.errors.append(f"[{label}] {name}: {digest[:12]} != {title} {expected[name][:12]}")


def check_deployed(project: Path, vfs: Optional[Path], report: CheckReport) -> None:
    """Read-only check of the SDK build and the three projected files used by DOOR-01."""
    result = subprocess.run(
        [sys.executable, "-B", str(SDK_PROJECT.parent / "dev_project.py"), "check", "--workspace", str(project)],
        capture_output=True, text=True, errors="replace",
    )
    if result.returncode:
        report.errors.append(f"[SDK] {(result.stderr or result.stdout).strip()} Run Build and Mount in DevMode.")
    else:
        report.info.append(f"[SDK] {result.stdout.strip()}")

    locations = [
        ("DEV", project / "PackageSources", "Audio", "Model"),
        ("Packages", project / PACKAGE / COMMON, "sound", "model"),
    ]
    if vfs is None or not (vfs / COMMON).is_dir():
        report.errors.append("[VFS] TU154M_NATIVE projection unavailable. Check mount and VFS Projector.")
    else:
        locations.append(("VFS", vfs / COMMON, "sound", "model"))
    for label, base, sound, model in locations:
        check_bank_files(base / sound, label, report, current=True)
        try:
            if sha256_file(base / model / DEV_EXT_XML.name) != DEV_EXT_XML_SHA256:
                report.errors.append(f"[{label}] {DEV_EXT_XML.name} hash mismatch")
        except OSError as exc:
            report.errors.append(f"[{label}] {exc}")
    if report.ok:
        report.info.append("[DEPLOYED] MOTOR-06 C2 XML, PCK, WAVs and model match in DEV, Packages and VFS. Playback untested.")


def check_promoted_active(active_dir: Path, run_rebuild: bool, report: CheckReport) -> None:
    """Verify promoted DOOR-01 in Wwise03-R1B-Long2x, SPACE02/ACCEL02/GPUV4 rollbacks, DEV source, math & tooling."""
    # 1. Rollback archives intact
    for label, folder, exp in (
        ("PATH", ROLLBACK_PATH, PATH_HASHES),
        ("DOOR01", ROLLBACK_DOOR01, ORIGINAL_DOOR01_HASHES),
        ("SPACE02", ROLLBACK_SPACE02, SPACE02_HASHES),
        ("ACCEL02", ROLLBACK_ACCEL02, ACCEL02_STAGE_HASHES),
        ("GPUV4", ROLLBACK_GPUV4, GPUV4_STAGE_HASHES),
    ):
        ok = True
        files = ["Stage/sound.xml", f"Stage/{PCK_NAME}"]
        if label in ("DOOR01", "PATH"):
            files.extend(["DOOR-01.json", "Stage.json", AM_REL.as_posix(), ATT_REL.as_posix(),
                          GP_REL.as_posix(), META_REL.as_posix()])
        for rel in files:
            fp = folder / rel
            if not fp.is_file() or sha256_file(fp) != exp[rel]:
                report.errors.append(f"[ROLLBACK] {label} {rel} missing or hash mismatch!")
                ok = False
        sj_fp = folder / "Stage.json"
        if not sj_fp.is_file():
            report.errors.append(f"[ROLLBACK] Missing {label} Stage.json")
            ok = False
        else:
            sj = json.loads(sj_fp.read_text(encoding="utf-8"))
            if sj.get("sound.xml") != exp["Stage/sound.xml"] or sj.get(PCK_NAME) != exp[f"Stage/{PCK_NAME}"]:
                report.errors.append(f"[ROLLBACK] {label} Stage.json mismatch: {sj}")
                ok = False
        if ok:
            report.info.append(
                f"[ROLLBACK] {label} archive intact ({folder.name}: "
                f"xml={exp['Stage/sound.xml'][:12]}..., pck={exp[f'Stage/{PCK_NAME}'][:12]}...)"
            )

    # 2. Promoted DOOR-01 hashes in active Wwise03-R1B-Long2x & DEV PackageSources/Audio
    prom_ok = True
    for rel, exp in PROMOTED_DOOR01_HASHES.items():
        fp = active_dir / rel
        if not fp.is_file() or sha256_file(fp) != exp:
            report.errors.append(f"[PROMOTED] {rel} missing or hash mismatch!")
            prom_ok = False
        else:
            report.hashes[f"active/{rel}"] = exp
    if prom_ok:
        report.info.append(f"[PROMOTED] All {len(PROMOTED_DOOR01_HASHES)} promoted DOOR-01 hashes verified in {active_dir.name}")

    check_bank_files(DEV_AUDIO_DIR, "DEV", report, current=True)
    if not DEV_EXT_XML.is_file() or sha256_file(DEV_EXT_XML) != DEV_EXT_XML_SHA256:
        report.errors.append("[DEV] TU154M_2024_ext.xml modified!")
    check_bank_files(PACKAGES_SOUND_DIR, "Packages", report, allow_gpuv4=True, current=True)

    # 3. Exact 76 WAVs in Originals/SFX (all 45 ACCEL-02 hashes intact)
    wavs = sorted((active_dir / ORIG_REL).glob("*.wav"))
    if len(wavs) != 76:
        report.errors.append(f"[WAV] Expected 76 WAVs in active Originals/SFX, found {len(wavs)}")
    else:
        aj = json.loads((active_dir / "ACCEL-02.json").read_text(encoding="utf-8"))
        bad_w = sum(
            1
            for r in aj.get("media", [])
            if not (active_dir / ORIG_REL / (r["name"] + ".wav")).is_file()
            or sha256_file(active_dir / ORIG_REL / (r["name"] + ".wav")) != r["sha256"]
        )
        if bad_w:
            report.errors.append(f"[WAV] {bad_w} ACCEL-02 WAV(s) mismatched in active Originals/SFX")
        else:
            report.info.append("[WAV] Active Originals/SFX OK: exact 76 WAVs intact")

    # 4. Stage/sound.xml invariance vs SPACE02 rollback (+16 D30KU_COCKPIT_DOOR RTPCs)
    epos = check_sound_xml(ROLLBACK_SPACE02, active_dir, report)

    # 5. Binary PCK, SoundBank XML (76/200 Media, 19 Events, 18 GPs, MaxAtten=45/100), Virtual Voices & ID collisions
    meta = ET.parse(active_dir / META_REL).getroot()
    events_map = {e.get("Name"): e for e in meta.findall(".//Events/Event")}
    gps = sorted(g.get("Name") for g in meta.findall(".//GameParameters/GameParameter"))
    media_files = meta.findall(".//Media/File")
    pck_data = (active_dir / "Stage" / PCK_NAME).read_bytes()
    bkhd_pos = pck_data.find(b"BKHD")
    bkhd_ver = struct.unpack("<II", pck_data[bkhd_pos + 4 : bkhd_pos + 12])[1] if bkhd_pos != -1 else -1
    missing_fnv = [n for n in list(events_map.keys()) + gps if struct.pack("<I", fnv1_32(n)) not in pck_data]
    has_master = struct.pack("<I", fnv1_32("Master Audio Bus")) in pck_data
    bad_ma = [ev for ev in INSIDE_EVENTS_16 if float(events_map.get(ev, ET.Element("x")).get("MaxAttenuation", "0")) < 45.0]
    bad_ma += [ev for ev in OUTSIDE_GPU_EVENTS if events_map.get(ev, ET.Element("x")).get("MaxAttenuation") != "100"]
    if (
        meta.get("SoundBankVersion") != "145"
        or len(events_map) != 19
        or len(gps) != 18
        or len(media_files) != 76
        or pck_data[:4] != b"AKPK"
        or bkhd_ver != 145
        or missing_fnv
        or has_master
        or bad_ma
    ):
        report.errors.append(
            f"[BANK] Promoted DOOR-01 bank check failed: events={len(events_map)} gps={len(gps)} media={len(media_files)} "
            f"bkhd={bkhd_ver} missing_fnv={missing_fnv[:4]} master={has_master} bad_ma={bad_ma[:4]}"
        )
    else:
        report.info.append(
            f"[BANK] Promoted DOOR-01 PCK & XML OK: {len(pck_data)} B, BKHD v145, 76/200 Media, "
            f"19 Events (16 inside MaxAtten=45m, 3 outside=100m), 18 GPs FNV-1 verified, no Master Audio Bus"
        )

    # Virtual voice & bulkhead self-consistency check on promoted AM + Attenuations
    am_root = ET.parse(active_dir / AM_REL).getroot()
    atts = load_attenuations(active_dir)
    door_paths = {}
    vv_bad = []

    def walk_vv(el: ET.Element, inh_vv: str) -> None:
        cur_vv = inh_vv
        if get_prop(el, "OverrideVirtualVoice") == "True":
            cur_vv = get_prop(el, "BelowThresholdBehavior") or "0"
        door_vols = [pts for prop, gp, pts in get_direct_rtpcs(el) if prop == "Volume" and gp == DOOR_GP]
        if door_vols and any(min(y for _, y in pts) <= -100.0 for pts in door_vols):
            door_paths[el.get("Name")] = door_vols[0]
            if cur_vv not in ("2", "3"):
                vv_bad.append(el.get("Name"))
        for ch in el.findall("./ChildrenList/*"):
            walk_vv(ch, cur_vv)

    for top in am_root.findall(".//WorkUnit/ChildrenList/*"):
        walk_vv(top, "0")
    pairs = [name.removesuffix("_closed") for name in door_paths if name.endswith("_closed")]
    if len(door_paths) != 10 or len(pairs) != 5 or any(f"{name}_open" not in door_paths for name in pairs) or vv_bad:
        report.errors.append(f"[VV] Expected 5 virtual-voice pairs, got {len(door_paths)} paths, bad={vv_bad}")
    else:
        report.info.append("[VV] Promoted Virtual Voice OK: all 10 dual-path branch nodes configured (BelowThresholdBehavior=2)")
        # Equal attenuation, phase-aligned copies. Check between RTPC knots as well as endpoints.
        positions = np.linspace(-0.8, 1.0, 1801)
        worst = 0.0
        for name in pairs:
            closed, opened = (
                np.interp(positions, *zip(*door_paths[f"{name}_{side}"])) for side in ("closed", "open")
            )
            total_db = 20 * np.log10(10 ** (closed / 20) + 10 ** (opened / 20))
            error = float(np.max(np.abs(total_db)))
            if not np.isfinite(error) or error > 0.15:
                report.errors.append(f"[MATH] {name}: crossfade deviation {error:.4f} dB exceeds 0.15 dB")
            worst = max(worst, error)
        report.info.append(f"[MATH] Coherent crossfade: 5 pairs, 1801 positions, max deviation {worst:.4f} dB")

    # Check closed LPF separately from the +3 dB open branch compensation.
    baseline = load_attenuations(ROLLBACK_DOOR01)
    path_atts = load_attenuations(ROLLBACK_PATH)
    filtered = {
        "d30ku_inside_eng13_air_closed_45m": (30.80, 31.92, 53),
        "d30ku_inside_eng2_air_closed_45m": (35.30, 36.38, 53),
        "d30ku_inside_apu_closed_45m": (36.60, 37.69, 55),
        "d30ku_inside_gpu_closed_45m": (4.45, 5.85, 54),
    }
    if {key for key, att in path_atts.items() if att.lpf_pts != atts[key].lpf_pts} != set(filtered):
        report.errors.append("[LPF] Unexpected set of changed attenuation curves")
    for key, (start, end, target) in filtered.items():
        grid = np.linspace(0, 45, 4501)
        old_curve = np.interp(grid, *zip(*path_atts[key].lpf_pts))
        new_curve = np.interp(grid, *zip(*atts[key].lpf_pts))
        if (not np.allclose(old_curve[grid <= start], new_curve[grid <= start])
                or not np.allclose(new_curve[grid >= end], target)
                or np.min(np.diff(new_curve)) < -1e-6 or np.max(np.diff(new_curve)) > 0.8):
            report.errors.append(f"[LPF] {key}: invalid near/far response or transition")
    if not any(msg.startswith("[LPF]") for msg in report.errors):
        report.info.append("[LPF] Four closed filters verified: engines 53, APU 55, GPU 54")
    old_am = ET.parse(ROLLBACK_DOOR01 / AM_REL)
    for name in pairs:
        query = f".//*[@Name='{name}_open']"
        trim = float(get_prop(am_root.find(query), "Volume") or 0) - float(get_prop(old_am.find(query), "Volume") or 0)
        if trim != 3:
            report.errors.append(f"[PATH] {name}: open trim {trim} dB")
    for name, old in baseline.items():
        if not name.startswith("d30ku_inside_"):
            continue
        current = atts[name]
        if path_atts[name].vol_dry_pts != current.vol_dry_pts or old.spread_pts != current.spread_pts:
            report.errors.append(f"[PATH] {name}: VolumeDry/Spread changed")
        if "_closed_" in name:
            if old.vol_dry_pts != current.vol_dry_pts:
                report.errors.append(f"[PATH] {name}: closed level changed")
            continue
        current.vol_dry_pts = [(x, y + 3) for x, y in current.vol_dry_pts]
        grid = np.linspace(0, 45, 4501)
        extra = np.interp(grid, *zip(*current.vol_dry_pts)) - np.interp(grid, *zip(*old.vol_dry_pts))
        if abs(extra[0]) > 1e-6 or abs(extra[-1]-3) > 1e-6 or np.diff(extra).min() < -1e-6 or np.diff(extra).max() > 0.05:
            report.errors.append(f"[PATH] {name}: invalid 0..3 dB transition")
    if epos:
        d_e1_fe = dist3(POS_FE, epos["e1_inside_continuous"])
        d_e1_rc = dist3(POS_REAR_CABIN, epos["e1_inside_continuous"])
        d_apu_fe = dist3(POS_FE, epos["apu_inside_rpm"])
        d_apu_rc = dist3(POS_REAR_CABIN, epos["apu_inside_rpm"])
        d_gpu_fe = dist3(POS_FE, epos["gpu_v4_inside"])
        d_gpu_fc = dist3(POS_FWD_CABIN, epos["gpu_v4_inside"])
        e1_air_jump = eval_curve(atts["d30ku_inside_eng13_air_open_45m"].vol_dry_pts, d_e1_fe) - eval_curve(
            atts["d30ku_inside_eng13_air_closed_45m"].vol_dry_pts, d_e1_fe
        )
        e1_rc_diff = abs(
            eval_curve(atts["d30ku_inside_eng13_air_open_45m"].vol_dry_pts, d_e1_rc)
            - eval_curve(atts["d30ku_inside_eng13_air_closed_45m"].vol_dry_pts, d_e1_rc)
        )
        apu_jump = eval_curve(atts["d30ku_inside_apu_open_45m"].vol_dry_pts, d_apu_fe) - eval_curve(
            atts["d30ku_inside_apu_closed_45m"].vol_dry_pts, d_apu_fe
        )
        apu_rc_diff = abs(
            eval_curve(atts["d30ku_inside_apu_open_45m"].vol_dry_pts, d_apu_rc)
            - eval_curve(atts["d30ku_inside_apu_closed_45m"].vol_dry_pts, d_apu_rc)
        )
        gpu_fe_diff = abs(
            eval_curve(atts["d30ku_inside_gpu_open_45m"].vol_dry_pts, d_gpu_fe)
            - eval_curve(atts["d30ku_inside_gpu_closed_45m"].vol_dry_pts, d_gpu_fe)
        )
        gpu_fc_jump = eval_curve(atts["d30ku_inside_gpu_open_45m"].vol_dry_pts, d_gpu_fc) - eval_curve(
            atts["d30ku_inside_gpu_closed_45m"].vol_dry_pts, d_gpu_fc
        )
        if (
            abs(e1_air_jump - 8.0) > 0.1
            or e1_rc_diff > 1e-4
            or abs(apu_jump - 8.5) > 0.1
            or apu_rc_diff > 1e-4
            or gpu_fe_diff > 1e-4
            or abs(gpu_fc_jump - 7.3) > 0.2
        ):
            report.errors.append(
                f"[MATH] Promoted bulkhead curve check failed: e1_jump={e1_air_jump:.2f} e1_rc={e1_rc_diff:.4f} "
                f"apu_jump={apu_jump:.2f} apu_rc={apu_rc_diff:.4f} gpu_fe={gpu_fe_diff:.4f} gpu_fc={gpu_fc_jump:.2f}"
            )
        else:
            report.info.append(
                f"[MATH] Promoted bulkhead curves OK: FE Whine +{e1_air_jump:.2f}dB / APU +{apu_jump:.2f}dB / "
                f"GPU {gpu_fe_diff:.3f}dB; FwdCab GPU +{gpu_fc_jump:.2f}dB; RearCab diff {max(e1_rc_diff, apu_rc_diff):.4f}dB"
            )

    # 6. Tooling & determinism checks
    cmds = [
        ("wwise_current status", [sys.executable, "-B", str(WWISE_CURRENT_PY), "status"], "DEV source All"),
        ("wwise_current test", [sys.executable, "-B", str(WWISE_CURRENT_PY), "test"], "SPACE02"),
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
                str(active_dir / "Stage"),
            ],
            "RESULT: PASS",
        ),
    ]
    cmds.append(("window_check", [sys.executable, "-B", str(ROOT / "window_check.py")], "PASS WINDOW-01 A"))
    if run_rebuild:
        from wwise_current import banks
        cmds.append(
            (
                "wwise_current rebuild-test",
                [sys.executable, "-B", str(WWISE_CURRENT_PY), "rebuild-test"],
                banks["All"][0],
            )
        )
    for label, cmd, needle in cmds:
        res = subprocess.run(cmd, capture_output=True, text=True, check=False, cwd=str(ROOT))
        out = (res.stdout + "\n" + res.stderr).strip()
        if res.returncode != 0 or needle not in out:
            report.errors.append(f"[TOOLS] {label} failed (rc={res.returncode}): {out[-400:]}")
        else:
            report.info.append(f"[TOOLS] {label} OK")


def main() -> int:
    ap = argparse.ArgumentParser(description="Independent verifier for DOOR-01")
    ap.add_argument("--active-dir", type=Path, default=ACTIVE_DIR)
    ap.add_argument("--candidate", type=Path, default=DEFAULT_CANDIDATE)
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--space02-only", action="store_true", help="Only verify active SPACE-02 safety invariants")
    mode.add_argument("--promoted", action="store_true", help="Verify DOOR-01 sources and rollbacks before or after SDK build")
    mode.add_argument("--deployed", action="store_true", help="Require MOTOR-06 C2 in DEV, SDK output and VFSProjection")
    ap.add_argument("--rebuild-test", action="store_true", help="Run deterministic rebuild check")
    ap.add_argument("--check-audition", action="store_true", help="Verify DOOR-01 audition WAVs, PNG, hygiene")
    args = ap.parse_args()

    report = CheckReport()
    if args.deployed:
        if args.rebuild_test:
            ap.error("--rebuild-test applies to --promoted or a candidate, not --deployed")
        appdata = os.environ.get("APPDATA")
        vfs = Path(appdata) / "Microsoft Flight Simulator 2024" / "VFSProjection" if appdata else None
        check_deployed(SDK_PROJECT, vfs, report)
    elif args.promoted:
        check_promoted_active(args.active_dir, args.rebuild_test, report)
    else:
        check_space02_untouched(args.active_dir, report)
        if not args.space02_only:
            if not args.candidate.is_dir():
                report.errors.append(f"Candidate directory missing: {args.candidate}")
            else:
                epos = check_sound_xml(args.active_dir, args.candidate, report)
                check_bank_and_project(args.active_dir, args.candidate, report)
                if epos:
                    check_bulkhead_and_calibration(args.active_dir, args.candidate, epos, report)
                if args.rebuild_test:
                    check_deterministic_rebuild(args.candidate, report)

    if args.check_audition:
        check_audition(args.candidate, report)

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
