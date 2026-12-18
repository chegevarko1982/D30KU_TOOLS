#!/usr/bin/env python3
"""Independent static, binary, acoustic-curve & determinism verifier for ACCEL-02.

Strictly read-only with respect to active V4 (Wwise03-R1B-Long2x), SDK-Dev, and
candidate outputs. Optional --rebuild-test builds into a fresh temporary
directory and compares SHA256 hashes against the candidate.

Usage:
  python -B accel02_check.py --v4-only
  python -B accel02_check.py --candidate <candidate_dir> [--rebuild-test] [--check-audition]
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
import tempfile
import wave
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

import numpy as np

ROOT = Path(__file__).resolve().parent
DEFAULT_V4_DIR = ROOT / "Wwise03-R1B-Long2x"
DEFAULT_GPUV4_ROLLBACK = ROOT / "Long2x-Rollback" / "Wwise03-R1B-Long2x-GPUV4"
DEFAULT_CANDIDATE = Path(r"C:\Users\chege\.bb\thread-storage\thr_kiad35ezth\ACCEL-02-candidate")
DEFAULT_AUDITION_DIR = ROOT / "EngineAcousticV2"
DEV_AUDIO_DIR = ROOT / "Tu154M-v0.5.5-Full" / "SDK-Dev" / "SDKProject" / "PackageSources" / "Audio"
DEV_EXT_XML = ROOT / "Tu154M-v0.5.5-Full" / "SDK-Dev" / "SDKProject" / "PackageSources" / "Model" / "TU154M_2024_ext.xml"
DEV_PROJECT_PY = ROOT / "Tu154M-v0.5.5-Full" / "SDK-Dev" / "dev_project.py"
WWISE_CURRENT_PY = ROOT / "wwise_current.py"
WWISE03_CHECK_PY = ROOT / "wwise03_check.py"
W2_BASELINE_XML = ROOT / "Long2x-Rollback" / "W2-sound.xml"
ACCEL02_BUILD_PY = ROOT / "accel02_build.py"

BANK_NAME = "D30KU_Tu154M"
PCK_NAME = f"{BANK_NAME}.PC.PCK"
AM_REL = Path("Actor-Mixer Hierarchy/AIRCRAFTS/AIRCRAFT_WWISEDATA/AIRCRAFT_PLAYER/D30KU_Tu154M.wwu")
GP_REL = Path("Game Parameters/D30KU_Tu154M.wwu")
META_REL = Path("GeneratedSoundBanks/Windows/D30KU_Tu154M.xml")
ORIG_REL = Path("Originals/SFX")

V4_HASHES = {
    AM_REL.as_posix(): "cb675c97b22e573dd1a5d0ceb758eda20ac555b79051ca8fcfbea147a54bccd3",
    GP_REL.as_posix(): "3b98891a9872e0d54f4fe69ec0e918007a14850b847a757d5d9b2257df168b6b",
    "FlightSim.mediaid": "2d795afb739c3e18559df5d1140726eda350788e58d86fc43100860c0bbb7861",
    "Stage/sound.xml": "a878738e04abb647f219b5033f3bd7b5ac0403d006e6f17c0143bd20a2a36db6",
    f"Stage/{PCK_NAME}": "2c3a1b89d61d1a1fc311e01dc88b194b08881ed0af0f7b1e2129e9e797e1238f",
}

PROMOTED_ACCEL02_HASHES = {
    AM_REL.as_posix(): "990488915b82693b6be8833e713ffccd68ef4f64731dda62c80403e77108e618",
    GP_REL.as_posix(): "4da70352e9edacac68a7c4ba9a2c6c12ca706a395c6ede1025089d3b237935d6",
    META_REL.as_posix(): "6aa501ed35e4fe8a06c088523e3180d4f587ae7666a09e8dc794d7a131069e32",
    "FlightSim.mediaid": "569279878920d4ff7483053cc551b13d774d775e9ae76c16562e99c566239703",
    "ACCEL-02.json": "ce531ec8946e316fda0a7ffc41c865d2cd05ab1777cd19b6aa210a07178c398a",
    "Stage.json": "919a2cf8d05956837c27ff2166e03392fb0988c04237e732fdd465274b7883d2",
    "Stage/sound.xml": "a899f2d475c98659893492064e85bc39c8db263ed6c053f4fa93ac4df4e90ccc",
    f"Stage/{PCK_NAME}": "d5e40fb93949f1a9a0e0e84e1f8cfdb3e5c1c44d8d2f85e047428f039d4fdda2",
    f"GeneratedPCK/{PCK_NAME}": "d5e40fb93949f1a9a0e0e84e1f8cfdb3e5c1c44d8d2f85e047428f039d4fdda2",
}
DEV_EXT_XML_SHA256 = "af3caacdfcd4c3d6b7d5ebf62c85010ae5bcba89a0b83838ba1a93233b8bbf64"

REF_MP3_SHA256 = "fd06535ad1b1a5891ee3200ed56c2c8cbc3dede2d485aab754d5c6951524ecb4"

WWISE_TRIAL_MEDIA_LIMIT = 200
AUDITION_WAVS = [
    "ACCEL-02-sweep-AB.wav",
    "ACCEL-02-async-3eng.wav",
    "ACCEL-02-engines-E1-E2-E3.wav",
]
FULL_CYCLE_WAV = "ACCEL-02-full-cycle.wav"
AUDITION_PNG = "ACCEL-02-graph.png"

LEGACY_HIGH_POWER_SUFFIXES = (
    "engine_body_low",
    "engine_body_mid",
    "engine_body_high",
    "engine_body_takeoff",
    "compressor_harmonics_mid",
    "compressor_harmonics_high",
    "compressor_harmonics_takeoff",
    "structure_resonance_mid",
    "structure_resonance_high",
    "structure_resonance_takeoff",
    "engine_texture_high",
)


@dataclass
class CheckReport:
    errors: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    info: List[str] = field(default_factory=list)
    hashes: Dict[str, str] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return not self.errors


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


def find_ref_mp3() -> Optional[Path]:
    ref_dir = ROOT / "Исходники" / "Референсы"
    if not ref_dir.is_dir():
        return None
    for p in sorted(ref_dir.glob("*.mp3")):
        if sha256_file(p) == REF_MP3_SHA256:
            return p
    return None


def _get_sound_prop(sound: ET.Element, name: str) -> Optional[str]:
    for p in sound.findall("./PropertyList/Property"):
        if p.get("Name") == name:
            val = p.get("Value")
            if val is not None:
                return val
            vl = p.find("./ValueList/Value")
            if vl is not None and vl.text is not None:
                return vl.text.strip()
    return None


def _get_sound_rtpcs(sound: ET.Element) -> List[Tuple[str, str, List[Tuple[float, float]]]]:
    """Return list of (property_name, gp_name, [(x, y), ...]) for direct RTPCs on a Sound or BlendContainer."""
    out: List[Tuple[str, str, List[Tuple[float, float]]]] = []
    for rt in sound.findall("./ObjectLists/ObjectList[@Name='RTPC']/Reference/Local/RTPC"):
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


def _eval_curve(pts: List[Tuple[float, float]], xs: np.ndarray) -> np.ndarray:
    if not pts:
        raise ValueError("Empty RTPC curve PointList")
    px, py = zip(*pts)
    return np.interp(xs, np.asarray(px, dtype=float), np.asarray(py, dtype=float))


# ---------------------------------------------------------------------------
# 1. Active Repo & V4 Safety Invariants
# ---------------------------------------------------------------------------
def check_v4_invariants(v4_dir: Path, report: CheckReport) -> None:
    # 1a. wwise_current.py status
    try:
        res = subprocess.run(
            [sys.executable, "-B", str(WWISE_CURRENT_PY), "status"],
            capture_output=True,
            text=True,
            check=False,
            cwd=str(ROOT),
        )
        out = (res.stdout + "\n" + res.stderr).strip()
        if res.returncode != 0 or "DEV source All" not in out:
            report.errors.append(f"[V4] wwise_current.py status failed (rc={res.returncode}): {out}")
        else:
            report.info.append("[V4] wwise_current.py status OK: DEV source All")
    except Exception as exc:
        report.errors.append(f"[V4] wwise_current.py status exception: {exc}")

    # 1b. Wwise03-R1B-Long2x file hashes
    v4_ok = True
    for rel, expected in V4_HASHES.items():
        fp = v4_dir / rel
        if not fp.is_file():
            report.errors.append(f"[V4] Missing V4 file: {fp}")
            v4_ok = False
            continue
        actual = sha256_file(fp)
        if actual != expected:
            report.errors.append(f"[V4] Modified V4 file {rel}: got {actual}, expected {expected}")
            v4_ok = False
    if v4_ok:
        report.info.append(f"[V4] All {len(V4_HASHES)} V4 SHA256 hashes verified intact in {v4_dir.name}")

    # 1c. Active DEV PackageSources/Audio matches V4 Stage
    for fn, key in (("sound.xml", "Stage/sound.xml"), (PCK_NAME, f"Stage/{PCK_NAME}")):
        fp = DEV_AUDIO_DIR / fn
        if not fp.is_file():
            report.errors.append(f"[V4] Missing DEV audio file: {fp}")
        else:
            actual = sha256_file(fp)
            if actual != V4_HASHES[key]:
                report.errors.append(
                    f"[V4] Active DEV {fn} modified: got {actual}, expected V4 {V4_HASHES[key]}"
                )

    # 1d. dev_project.py check
    try:
        res = subprocess.run(
            [sys.executable, "-B", str(DEV_PROJECT_PY), "check"],
            capture_output=True,
            text=True,
            check=False,
            cwd=str(ROOT),
        )
        out = (res.stdout + "\n" + res.stderr).strip()
        if res.returncode != 0 or "PASS" not in out or "1022 WAV" not in out:
            report.errors.append(f"[V4] dev_project.py check failed (rc={res.returncode}): {out}")
        else:
            report.info.append(f"[V4] dev_project.py check OK: {out.splitlines()[-1]}")
    except Exception as exc:
        report.errors.append(f"[V4] dev_project.py check exception: {exc}")


# ---------------------------------------------------------------------------
# 2. Candidate sound.xml Strict Invariance vs V4
# ---------------------------------------------------------------------------
def check_sound_xml(v4_dir: Path, cand_dir: Path, report: CheckReport) -> None:
    v4_xml_path = v4_dir / "Stage/sound.xml"
    cand_xml_path = cand_dir / "Stage/sound.xml"
    if not cand_xml_path.is_file():
        report.errors.append(f"[XML] Candidate Stage/sound.xml missing: {cand_xml_path}")
        return

    report.hashes["Stage/sound.xml"] = sha256_file(cand_xml_path)
    try:
        v4_root = ET.parse(v4_xml_path).getroot()
        cand_root = ET.parse(cand_xml_path).getroot()
    except ET.ParseError as exc:
        report.errors.append(f"[XML] XML parse error: {exc}")
        return

    stripped = copy.deepcopy(cand_root)
    simvar_sec = stripped.find("SimVarSounds")
    if simvar_sec is None:
        report.errors.append("[XML] Candidate sound.xml missing <SimVarSounds>")
        return

    removed_count = 0
    for i in (1, 2, 3):
        ev = f"e{i}_inside_continuous"
        matches = [s for s in simvar_sec.findall("Sound") if s.get("WwiseEvent") == ev]
        if len(matches) != 1:
            report.errors.append(f"[XML] Expected exactly 1 <Sound WwiseEvent='{ev}'>, found {len(matches)}")
            continue
        snd = matches[0]
        expected_attr = {
            "SimVar": "TURB ENG N1",
            "Units": "PERCENT",
            "Index": str(i),
            "RTPCName": f"SIMVAR_TURB_ENG_N1_{i}",
        }
        rtpc_names: Set[str] = set()
        n1_nodes: List[ET.Element] = []
        for r in snd.findall("WwiseRTPC"):
            rname = r.get("RTPCName", "").strip()
            if not rname:
                report.errors.append(f"[XML] {ev}: WwiseRTPC missing RTPCName")
            elif rname in rtpc_names:
                report.errors.append(f"[XML] {ev}: duplicate RTPCName {rname}")
            else:
                rtpc_names.add(rname)
            if "LocalVar" in r.attrib and ("Units" in r.attrib or "Index" in r.attrib):
                report.errors.append(f"[XML] {ev}: LocalVar WwiseRTPC has forbidden Units/Index: {r.attrib}")
            if "SimVar" in r.attrib and "Units" not in r.attrib:
                report.errors.append(f"[XML] {ev}: SimVar WwiseRTPC missing Units: {r.attrib}")
            if r.get("RTPCName") == expected_attr["RTPCName"] or r.get("SimVar") == "TURB ENG N1":
                n1_nodes.append(r)

        if len(n1_nodes) != 1:
            report.errors.append(
                f"[XML] {ev}: expected exactly 1 TURB ENG N1 WwiseRTPC, found {len(n1_nodes)}"
            )
            continue
        n1_el = n1_nodes[0]
        if dict(n1_el.attrib) != expected_attr or (n1_el.text or "").strip() or list(n1_el):
            report.errors.append(
                f"[XML] {ev}: N1 WwiseRTPC mismatch: got attrib={dict(n1_el.attrib)}, expected={expected_attr}"
            )
            continue
        snd.remove(n1_el)
        removed_count += 1

    if removed_count == 3:
        if canonical_element(v4_root) != canonical_element(stripped):
            # Locate first differing section/element for clear diagnostics
            v4_secs = list(v4_root)
            st_secs = list(stripped)
            if len(v4_secs) != len(st_secs):
                report.errors.append(
                    f"[XML] Section count differs vs V4: {len(st_secs)} vs {len(v4_secs)}"
                )
            else:
                for vs, cs in zip(v4_secs, st_secs):
                    if canonical_element(vs) != canonical_element(cs):
                        report.errors.append(
                            f"[XML] Unintended change vs V4 in <{vs.tag}> (v4 children={len(vs)}, cand={len(cs)})"
                        )
                        for idx, (ve, ce) in enumerate(zip(list(vs), list(cs))):
                            if canonical_element(ve) != canonical_element(ce):
                                report.errors.append(
                                    f"[XML]   First diff at <{vs.tag}>[{idx}]: "
                                    f"v4={ve.attrib} vs cand={ce.attrib}"
                                )
                                break
                        break
        else:
            report.info.append(
                f"[XML] sound.xml invariance OK: exact 3 N1 WwiseRTPC additions, "
                f"all other elements canonically identical to V4 (sha256={report.hashes['Stage/sound.xml'][:12]}...)"
            )


# ---------------------------------------------------------------------------
# 3. Wwise Project, Metadata, FlightSim.mediaid & Binary PCK Checks
# ---------------------------------------------------------------------------
def check_bank_and_project(v4_dir: Path, cand_dir: Path, report: CheckReport) -> None:
    v4_meta = ET.parse(v4_dir / META_REL).getroot()
    v4_events = [e.get("Name") for e in v4_meta.findall(".//Events/Event")]
    v4_gps = [e.get("Name") for e in v4_meta.findall(".//GameParameters/GameParameter")]
    expected_events = sorted(v4_events)
    expected_gps = sorted(v4_gps + [f"SIMVAR_TURB_ENG_N1_{i}" for i in (1, 2, 3)])

    if len(expected_events) != 19:
        report.errors.append(f"[BANK] Internal sanity: expected 19 V4 events, got {len(expected_events)}")
    if len(v4_gps) != 14:
        report.errors.append(f"[BANK] Internal sanity: expected 14 V4 GPs, got {len(v4_gps)}")

    # 3a. Binary PCK checks
    pck_path = cand_dir / "Stage" / PCK_NAME
    if not pck_path.is_file():
        report.errors.append(f"[BANK] Missing candidate PCK: {pck_path}")
    else:
        report.hashes[f"Stage/{PCK_NAME}"] = sha256_file(pck_path)
        data = pck_path.read_bytes()
        size = len(data)
        pck_errs_before = len(report.errors)
        if size < 24:
            report.errors.append(f"[BANK] PCK too small ({size} B)")
        elif data[:4] != b"AKPK":
            report.errors.append(f"[BANK] PCK invalid magic {data[:4]!r}")
        else:
            hdr_sz, endian, lang_sz, banks_sz, streams_sz = struct.unpack("<IIIII", data[4:24])
            if endian != 1:
                report.errors.append(f"[BANK] PCK unexpected endian flag {endian} (expected 1)")
            if hdr_sz < 16 or (8 + hdr_sz) > size:
                report.errors.append(f"[BANK] PCK invalid header_size={hdr_sz} for size={size}")
            if banks_sz == 0:
                report.errors.append("[BANK] PCK banks_table_size is 0")
            bkhd_pos = data.find(b"BKHD")
            if bkhd_pos == -1 or bkhd_pos + 12 > size:
                report.errors.append("[BANK] PCK missing BKHD chunk")
            else:
                _, bkhd_ver = struct.unpack("<II", data[bkhd_pos + 4 : bkhd_pos + 12])
                if bkhd_ver != 145:
                    report.errors.append(f"[BANK] PCK BKHD version {bkhd_ver} != 145")

            for name in expected_events + expected_gps:
                hid = fnv1_32(name)
                if struct.pack("<I", hid) not in data:
                    report.errors.append(f"[BANK] PCK missing FNV-1 hash {hid} for {name}")

            master_id = fnv1_32("Master Audio Bus")
            if struct.pack("<I", master_id) in data:
                report.errors.append(f"[BANK] PCK contains forbidden Master Audio Bus FNV-1 hash {master_id}")

        if len(report.errors) == pck_errs_before:
            report.info.append(
                f"[BANK] PCK OK: {PCK_NAME} ({size} B, AKPK valid, BKHD v145, "
                f"19 Events + 17 GPs FNV-1 verified, no Master Audio Bus, sha256={report.hashes[f'Stage/{PCK_NAME}'][:12]}...)"
            )

    # 3b. Stage.json consistency
    stage_json_path = cand_dir / "Stage.json"
    if stage_json_path.is_file():
        try:
            sj = json.loads(stage_json_path.read_text(encoding="utf-8"))
            for key, rel in (("sound.xml", "Stage/sound.xml"), (PCK_NAME, f"Stage/{PCK_NAME}")):
                if rel in report.hashes and sj.get(key) != report.hashes[rel]:
                    report.errors.append(
                        f"[BANK] Stage.json mismatch for {key}: json={sj.get(key)} vs actual={report.hashes[rel]}"
                    )
        except Exception as exc:
            report.errors.append(f"[BANK] Stage.json parse error: {exc}")
    else:
        report.warnings.append("[BANK] Stage.json not present in candidate dir")

    # 3c. GeneratedSoundBanks/Windows/D30KU_Tu154M.xml
    cand_meta_path = cand_dir / META_REL
    bank_media: Dict[str, int] = {}
    if not cand_meta_path.is_file():
        report.errors.append(f"[BANK] Missing SoundBank XML: {cand_meta_path}")
    else:
        cand_meta = ET.parse(cand_meta_path).getroot()
        if cand_meta.get("SoundBankVersion") != "145":
            report.errors.append(
                f"[BANK] SoundBank XML SoundBankVersion={cand_meta.get('SoundBankVersion')!r} != '145'"
            )
        cand_events = sorted(e.get("Name") for e in cand_meta.findall(".//Events/Event"))
        cand_gps = sorted(e.get("Name") for e in cand_meta.findall(".//GameParameters/GameParameter"))
        if cand_events != expected_events:
            report.errors.append(
                f"[BANK] SoundBank XML Events mismatch: missing={set(expected_events)-set(cand_events)}, "
                f"extra={set(cand_events)-set(expected_events)}"
            )
        if cand_gps != expected_gps:
            report.errors.append(
                f"[BANK] SoundBank XML GameParameters mismatch: missing={set(expected_gps)-set(cand_gps)}, "
                f"extra={set(cand_gps)-set(expected_gps)}"
            )
        media_files = cand_meta.findall(".//Media/File")
        media_count = len(media_files)
        if media_count > WWISE_TRIAL_MEDIA_LIMIT:
            report.errors.append(
                f"[BANK] Media count {media_count} exceeds Wwise Trial limit ({WWISE_TRIAL_MEDIA_LIMIT})"
            )
        elif media_count == 0:
            report.errors.append("[BANK] Media count is 0")
        else:
            report.info.append(
                f"[BANK] SoundBank XML OK: SoundBankVersion=145, {len(cand_events)} Events, "
                f"{len(cand_gps)} GPs, {media_count}/{WWISE_TRIAL_MEDIA_LIMIT} Media files"
            )
        seen_ids: Set[int] = set()
        for mf in media_files:
            mid = int(mf.get("Id"))
            sname = mf.findtext("ShortName", "").strip()
            if mid in seen_ids:
                report.errors.append(f"[BANK] Duplicate Media Id {mid} in SoundBank XML ({sname})")
            seen_ids.add(mid)
            bank_media[sname] = mid

    # 3d. FlightSim.mediaid checks
    v4_mid_path = v4_dir / "FlightSim.mediaid"
    cand_mid_path = cand_dir / "FlightSim.mediaid"
    sfx_mediaid: Dict[str, Set[int]] = {}
    if not cand_mid_path.is_file():
        report.errors.append(f"[MEDIAID] Missing candidate FlightSim.mediaid: {cand_mid_path}")
    else:
        try:
            v4_mid_root = ET.parse(v4_mid_path).getroot()
            cand_mid_root = ET.parse(cand_mid_path).getroot()
            v4_langs = v4_mid_root.findall(".//Language")
            cand_langs = cand_mid_root.findall(".//Language")
            if len(cand_langs) != 2:
                report.errors.append(f"[MEDIAID] Expected 2 <Language> blocks, found {len(cand_langs)}")
            else:
                v4_other = next((l for l in v4_langs if l.get("ID") == "8323075"), None)
                c_other = next((l for l in cand_langs if l.get("ID") == "8323075"), None)
                c_sfx = next((l for l in cand_langs if l.get("ID") == "393239870" and l.get("Name") == "SFX"), None)
                if c_other is None or c_sfx is None:
                    report.errors.append("[MEDIAID] Missing expected Language blocks (8323075 and 393239870/SFX)")
                else:
                    if canonical_element(v4_other) != canonical_element(c_other):
                        report.errors.append("[MEDIAID] Non-SFX <Language ID='8323075'> was modified vs V4!")
                    id_to_file: Dict[int, str] = {}
                    for f_el in c_sfx.findall("File"):
                        fname = f_el.get("Name", "")
                        mids_for_file = {int(m.get("ID")) for m in f_el.findall(".//MediaID")}
                        if fname in sfx_mediaid:
                            report.errors.append(f"[MEDIAID] Duplicate SFX <File Name='{fname}'>")
                        sfx_mediaid[fname] = mids_for_file
                        for m in mids_for_file:
                            if m in id_to_file and id_to_file[m] != fname:
                                report.errors.append(
                                    f"[MEDIAID] Duplicate SFX MediaID {m} shared by {id_to_file[m]} and {fname}"
                                )
                            id_to_file[m] = fname
                    # Verify every bank media entry exists in SFX section with matching ID
                    missing_in_mediaid = 0
                    for sname, mid in bank_media.items():
                        if sname not in sfx_mediaid or mid not in sfx_mediaid[sname]:
                            report.errors.append(
                                f"[MEDIAID] Bank media {sname} (Id={mid}) missing/mismatched in FlightSim.mediaid SFX"
                            )
                            missing_in_mediaid += 1
                    if missing_in_mediaid == 0 and bank_media:
                        report.info.append(
                            f"[MEDIAID] FlightSim.mediaid OK: Language 8323075 intact, "
                            f"SFX has {len(sfx_mediaid)} entries covering all {len(bank_media)} bank media"
                        )
        except ET.ParseError as exc:
            report.errors.append(f"[MEDIAID] FlightSim.mediaid XML parse error: {exc}")

    # 3e. ACCEL-02.json + ID collision check against mediaIDs.txt & structureIDs.txt
    accel_json_path = cand_dir / "ACCEL-02.json"
    accel_records: List[dict] = []
    if not accel_json_path.is_file():
        report.errors.append(f"[MEDIA] Missing ACCEL-02.json: {accel_json_path}")
    else:
        try:
            aj = json.loads(accel_json_path.read_text(encoding="utf-8"))
            accel_records = aj.get("media", [])
            if not accel_records:
                report.errors.append("[MEDIA] ACCEL-02.json has empty 'media' list")
            for r in accel_records:
                fname = r["name"] + ".wav"
                mid = int(r["media_id"])
                if fname not in bank_media:
                    report.errors.append(f"[MEDIA] ACCEL-02.json entry {fname} missing from SoundBank XML <Media>")
                elif bank_media[fname] != mid:
                    report.errors.append(
                        f"[MEDIA] ACCEL-02.json {fname} media_id={mid} != SoundBank XML Id={bank_media[fname]}"
                    )
                if sfx_mediaid and (fname not in sfx_mediaid or mid not in sfx_mediaid[fname]):
                    report.errors.append(
                        f"[MEDIA] ACCEL-02.json {fname} (Id={mid}) missing/mismatched in FlightSim.mediaid SFX"
                    )
        except Exception as exc:
            report.errors.append(f"[MEDIA] ACCEL-02.json parse error: {exc}")

    # ID collision audit against MSFS base-sim blacklists
    blacklist: Set[str] = set()
    for fn in ("mediaIDs.txt", "structureIDs.txt"):
        bp = v4_dir / fn
        if not bp.is_file():
            report.errors.append(f"[IDS] Missing V4 blacklist file: {bp}")
        else:
            blacklist.update(bp.read_text(encoding="utf-8").split())

    bank_id_strs = {str(mid) for mid in bank_media.values()}
    rec_id_strs = {str(r["media_id"]) for r in accel_records}
    cand_am_path = cand_dir / AM_REL
    am_short_ids: List[str] = []
    if cand_am_path.is_file():
        am_root = ET.parse(cand_am_path).getroot()
        am_short_ids = [el.get("ShortID") for el in am_root.iter() if el.get("ShortID")]
        if len(am_short_ids) != len(set(am_short_ids)):
            dups = {x for x in am_short_ids if am_short_ids.count(x) > 1}
            report.errors.append(f"[IDS] Duplicate ShortID(s) in candidate Actor-Mixer WWU: {sorted(dups)[:10]}")
        am_guids = [
            el.get("ID")
            for el in am_root.iter()
            if el.get("ID") and el.tag not in ("ObjectRef", "ActiveSource", "WwiseDocument")
        ]
        if len(am_guids) != len(set(am_guids)):
            dups = {x for x in am_guids if am_guids.count(x) > 1}
            report.errors.append(f"[IDS] Duplicate object GUID(s) in candidate Actor-Mixer WWU: {sorted(dups)[:5]}")

    mid_collisions = (bank_id_strs | rec_id_strs) & blacklist
    sid_collisions = set(am_short_ids) & blacklist
    if mid_collisions:
        report.errors.append(f"[IDS] Media ID collision with mediaIDs/structureIDs.txt: {sorted(mid_collisions)[:10]}")
    if sid_collisions:
        report.errors.append(f"[IDS] ShortID collision with mediaIDs/structureIDs.txt: {sorted(sid_collisions)[:10]}")
    if not mid_collisions and not sid_collisions and blacklist:
        report.info.append(
            f"[IDS] Zero collisions with mediaIDs.txt + structureIDs.txt "
            f"({len(bank_id_strs)} bank MediaIDs, {len(set(am_short_ids))} AM ShortIDs checked)"
        )

    # 3f. Game Parameters WWU checks
    cand_gp_path = cand_dir / GP_REL
    if not cand_gp_path.is_file():
        report.errors.append(f"[GP] Missing candidate Game Parameters WWU: {cand_gp_path}")
    else:
        v4_gp_root = ET.parse(v4_dir / GP_REL).getroot()
        cand_gp_root = ET.parse(cand_gp_path).getroot()
        v4_gp_map = {g.get("Name"): g for g in v4_gp_root.findall(".//GameParameter")}
        cand_gp_map = {g.get("Name"): g for g in cand_gp_root.findall(".//GameParameter")}

        if sorted(cand_gp_map.keys()) != expected_gps:
            report.errors.append(
                f"[GP] GameParameter set mismatch: missing={set(expected_gps)-set(cand_gp_map)}, "
                f"extra={set(cand_gp_map)-set(expected_gps)}"
            )

        # Verify all 14 V4 GPs unchanged (specifically N2 remains unramped)
        gp_errs_before = len(report.errors)
        for name, v4_el in v4_gp_map.items():
            if name not in cand_gp_map:
                report.errors.append(f"[GP] Missing V4 GameParameter {name}")
                continue
            if canonical_element(v4_el) != canonical_element(cand_gp_map[name]):
                report.errors.append(f"[GP] V4 GameParameter {name} was modified!")
        for i in (1, 2, 3):
            n2_name = f"SIMVAR_TURB_ENG_N2_{i}"
            n2_el = cand_gp_map.get(n2_name)
            if n2_el is not None:
                props = {p.get("Name"): p.get("Value") for p in n2_el.findall("./PropertyList/Property")}
                ramp = props.get("RTPCRamping", "0")
                if ramp not in ("0", ""):
                    report.errors.append(f"[GP] {n2_name} must remain unramped, got RTPCRamping={ramp!r}")

        # Verify N1_{1,2,3} have RTPCRamping=2, FilterTimeUp > 0, FilterTimeDown > 0, Min=0, Max=120
        n1_summary = []
        for i in (1, 2, 3):
            n1_name = f"SIMVAR_TURB_ENG_N1_{i}"
            n1_el = cand_gp_map.get(n1_name)
            if n1_el is None:
                report.errors.append(f"[GP] Missing {n1_name}")
                continue
            props = {p.get("Name"): p.get("Value") for p in n1_el.findall("./PropertyList/Property")}
            ramp = int(props.get("RTPCRamping", "0"))
            ft_up = float(props.get("FilterTimeUp", "0"))
            ft_dn = float(props.get("FilterTimeDown", "0"))
            vmin = float(props.get("Min", "-999"))
            vmax = float(props.get("Max", "-999"))
            if ramp != 2:
                report.errors.append(f"[GP] {n1_name}: expected RTPCRamping=2, got {ramp}")
            if ft_up <= 0:
                report.errors.append(f"[GP] {n1_name}: expected FilterTimeUp > 0, got {ft_up}")
            if ft_dn <= 0:
                report.errors.append(f"[GP] {n1_name}: expected FilterTimeDown > 0, got {ft_dn}")
            if vmin != 0.0 or vmax != 120.0:
                report.errors.append(f"[GP] {n1_name}: expected Min=0 Max=120, got Min={vmin} Max={vmax}")
            n1_summary.append(f"N1_{i}(up={ft_up}s,dn={ft_dn}s)")

        if len(report.errors) == gp_errs_before:
            report.info.append(
                f"[GP] GameParameters OK: 14 V4 intact (N2_{{1,2,3}} unramped), "
                + ", ".join(n1_summary)
            )


# ---------------------------------------------------------------------------
# 4. Per-Engine Independence, Long2x Preservation & WAV Quality
# ---------------------------------------------------------------------------
def check_actor_mixer_and_wavs(v4_dir: Path, cand_dir: Path, report: CheckReport) -> None:
    v4_am_path = v4_dir / AM_REL
    cand_am_path = cand_dir / AM_REL
    if not cand_am_path.is_file():
        report.errors.append(f"[AM] Missing candidate Actor-Mixer WWU: {cand_am_path}")
        return

    v4_am = ET.parse(v4_am_path).getroot()
    cand_am = ET.parse(cand_am_path).getroot()

    # 4a. Everything outside d30_e{1,2,3}_inside_continuous must match V4 canonically
    v4_strip = copy.deepcopy(v4_am)
    cand_strip = copy.deepcopy(cand_am)
    for root_copy in (v4_strip, cand_strip):
        for parent in root_copy.iter():
            for ch in list(parent):
                if ch.tag == "BlendContainer" and ch.get("Name") in (
                    "d30_e1_inside_continuous",
                    "d30_e2_inside_continuous",
                    "d30_e3_inside_continuous",
                ):
                    parent.remove(ch)
    if canonical_element(v4_strip) != canonical_element(cand_strip):
        report.errors.append(
            "[AM] Unintended modification in Actor-Mixer WWU outside d30_e{1,2,3}_inside_continuous!"
        )
    else:
        report.info.append(
            "[AM] Non-target Actor-Mixer hierarchy OK (starters/ignitions/shutdowns/APU/GPU V4 identical to V4)"
        )

    # 4b. Per-engine independence & Long2x N2 <= 60.6% preservation
    dense_idle = np.unique(np.round(np.linspace(0.0, 60.6, 607), 4))
    am_errs_before = len(report.errors)
    legacy_status: List[str] = []
    accel_counts: Dict[int, int] = {}

    for i in (1, 2, 3):
        bc_name = f"d30_e{i}_inside_continuous"
        v4_bc = v4_am.find(f".//BlendContainer[@Name='{bc_name}']")
        cand_bc = cand_am.find(f".//BlendContainer[@Name='{bc_name}']")
        if cand_bc is None:
            report.errors.append(f"[AM] Missing BlendContainer {bc_name}")
            continue

        # Check BlendContainer direct RTPCs (only own INT_G and MASTER_CUT)
        v4_bc_rtpcs = _get_sound_rtpcs(v4_bc)
        cand_bc_rtpcs = _get_sound_rtpcs(cand_bc)
        if v4_bc_rtpcs != cand_bc_rtpcs:
            report.errors.append(f"[AM] {bc_name} container-level RTPCs changed vs V4")

        allowed_gps = {f"SIMVAR_TURB_ENG_N1_{i}", f"SIMVAR_TURB_ENG_N2_{i}"}
        v4_sounds = {s.get("Name"): s for s in v4_bc.findall("./ChildrenList/Sound")}
        cand_sounds = {s.get("Name"): s for s in cand_bc.findall("./ChildrenList/Sound")}

        # Strict per-engine RTPC isolation on EVERY child Sound
        for sname, snd in cand_sounds.items():
            for ref in snd.findall(".//RTPC//ObjectRef"):
                gp = ref.get("Name", "")
                if gp not in allowed_gps:
                    report.errors.append(
                        f"[AM] CROSS-ENGINE/UNEXPECTED RTPC LEAK in {bc_name}/{sname}: "
                        f"references {gp!r}, allowed={sorted(allowed_gps)}"
                    )

        # Verify preserved startup/idle sounds match V4 identically on N2 <= 60.6%
        preserved_names = [
            f"e{i}_in_engine_body_idle",
            f"e{i}_in_compressor_whine_startup_idle",
            f"e{i}_in_compressor_whine_startup_idle_c1b",
        ]
        if f"e{i}_in_low_frequency_bed" in v4_sounds:
            preserved_names.append(f"e{i}_in_low_frequency_bed")

        for pname in preserved_names:
            if pname not in cand_sounds:
                report.errors.append(f"[AM] Missing preserved Long2x idle Sound {pname}")
                continue
            v4_s = v4_sounds[pname]
            c_s = cand_sounds[pname]
            if _get_sound_prop(v4_s, "Volume") != _get_sound_prop(c_s, "Volume"):
                report.errors.append(
                    f"[AM] {pname}: base Volume changed vs V4 "
                    f"({_get_sound_prop(v4_s, 'Volume')} -> {_get_sound_prop(c_s, 'Volume')})"
                )
            v4_wav = v4_s.findtext(".//AudioFileSource/AudioFile")
            c_wav = c_s.findtext(".//AudioFileSource/AudioFile")
            if v4_wav != c_wav:
                report.errors.append(f"[AM] {pname}: AudioFile changed ({v4_wav} -> {c_wav})")

            v4_rt_map = {(prop, gp): pts for prop, gp, pts in _get_sound_rtpcs(v4_s)}
            c_rt_map = {(prop, gp): pts for prop, gp, pts in _get_sound_rtpcs(c_s)}
            if set(v4_rt_map.keys()) != set(c_rt_map.keys()):
                report.errors.append(
                    f"[AM] {pname}: RTPC set changed vs V4 ({sorted(v4_rt_map)} -> {sorted(c_rt_map)})"
                )
                continue
            for key, v4_pts in v4_rt_map.items():
                c_pts = c_rt_map[key]
                knots = [x for x, _ in v4_pts if x <= 60.6] + [x for x, _ in c_pts if x <= 60.6]
                grid = np.unique(np.concatenate([dense_idle, np.asarray(knots, dtype=float)]))
                v4_y = _eval_curve(v4_pts, grid)
                c_y = _eval_curve(c_pts, grid)
                max_diff = float(np.max(np.abs(c_y - v4_y)))
                if max_diff > 1e-3:
                    worst_idx = int(np.argmax(np.abs(c_y - v4_y)))
                    report.errors.append(
                        f"[AM] {pname} {key} differs from V4 at N2={grid[worst_idx]:.4f}% "
                        f"(v4={v4_y[worst_idx]:.4f}, cand={c_y[worst_idx]:.4f}, diff={max_diff:.4f})"
                    )

        # Check legacy high-power sounds disposition
        rem_cnt = 0
        muted_cnt = 0
        active_legacy: List[str] = []
        for suf in LEGACY_HIGH_POWER_SUFFIXES:
            lname = f"e{i}_in_{suf}"
            if lname not in v4_sounds:
                continue
            if lname not in cand_sounds:
                rem_cnt += 1
            else:
                # Check if muted across N2=[0, 120]
                rts = _get_sound_rtpcs(cand_sounds[lname])
                vol_rts = [pts for prop, _, pts in rts if prop == "Volume"]
                if vol_rts:
                    g = np.linspace(0, 120, 241)
                    mx = max(float(np.max(_eval_curve(pts, g))) for pts in vol_rts)
                    if mx <= -100.0:
                        muted_cnt += 1
                    else:
                        active_legacy.append(f"{lname}(max={mx:.1f}dB)")
        legacy_status.append(f"E{i}: removed={rem_cnt}, muted={muted_cnt}, active={len(active_legacy)}")
        if active_legacy:
            report.warnings.append(
                f"[AM] {bc_name} still has {len(active_legacy)} active legacy high-power Sound(s): "
                + ", ".join(active_legacy[:5])
            )

        # Check new ACCEL-02 layers
        accel_sounds = {k: v for k, v in cand_sounds.items() if k.startswith(f"e{i}_in_accel_")}
        accel_counts[i] = len(accel_sounds)
        if not accel_sounds:
            report.errors.append(f"[AM] {bc_name}: no e{i}_in_accel_* layers found!")
        for aname, asnd in sorted(accel_sounds.items()):
            if _get_sound_prop(asnd, "IsLoopingEnabled") != "True":
                report.errors.append(f"[AM] {aname}: IsLoopingEnabled != 'True'")
            wav_name = asnd.findtext(".//AudioFileSource/AudioFile", "")
            if not wav_name or not (cand_dir / ORIG_REL / wav_name).is_file():
                report.errors.append(f"[AM] {aname}: AudioFile {wav_name!r} missing in candidate Originals/SFX")
            rts = _get_sound_rtpcs(asnd)
            n2_vol_curves = [
                pts for prop, gp, pts in rts if prop == "Volume" and gp == f"SIMVAR_TURB_ENG_N2_{i}"
            ]
            if not n2_vol_curves:
                report.errors.append(
                    f"[AM] {aname}: missing SIMVAR_TURB_ENG_N2_{i} Volume gate to mute layer at N2 <= 60.6%"
                )
            else:
                # Sum all N2 Volume curves at N2 <= 60.6% (independent of N1!)
                total_n2_vol = np.zeros_like(dense_idle)
                for pts in n2_vol_curves:
                    total_n2_vol += _eval_curve(pts, dense_idle)
                max_idle_db = float(np.max(total_n2_vol))
                if max_idle_db > -100.0:
                    worst_idx = int(np.argmax(total_n2_vol))
                    report.errors.append(
                        f"[AM] {aname}: NOT muted at N2={dense_idle[worst_idx]:.3f}% "
                        f"(N2 Volume={max_idle_db:.2f} dB, expected <= -100 dB)"
                    )

    if len(report.errors) == am_errs_before:
        report.info.append(
            f"[AM] Per-engine independence & Long2x N2<=60.6% preservation OK "
            f"(accel layers={accel_counts}; legacy high-power: {'; '.join(legacy_status)})"
        )

    # 4c. Candidate Originals/SFX WAV quality checks
    orig_dir = cand_dir / ORIG_REL
    if not orig_dir.is_dir():
        report.errors.append(f"[WAV] Missing candidate Originals/SFX directory: {orig_dir}")
        return

    accel_json_path = cand_dir / "ACCEL-02.json"
    expected_sha: Dict[str, str] = {}
    if accel_json_path.is_file():
        aj = json.loads(accel_json_path.read_text(encoding="utf-8"))
        expected_sha = {r["name"] + ".wav": r["sha256"] for r in aj.get("media", [])}

    wav_files = sorted(orig_dir.glob("*.wav"))
    if not wav_files:
        report.errors.append("[WAV] No WAV files found in candidate Originals/SFX")
        return

    wav_errs_before = len(report.errors)
    max_peak_db = -999.0
    max_wrap_ratio = 0.0
    for wf in wav_files:
        if expected_sha and wf.name not in expected_sha:
            report.warnings.append(f"[WAV] Untracked WAV in Originals/SFX not in ACCEL-02.json: {wf.name}")
        elif expected_sha:
            actual_sha = sha256_file(wf)
            if actual_sha != expected_sha[wf.name]:
                report.errors.append(
                    f"[WAV] {wf.name}: SHA256 mismatch vs ACCEL-02.json ({actual_sha} != {expected_sha[wf.name]})"
                )
        try:
            with wave.open(str(wf), "rb") as w:
                nch = w.getnchannels()
                sw = w.getsampwidth()
                sr = w.getframerate()
                nframes = w.getnframes()
                ct = w.getcomptype()
                raw = w.readframes(nframes)
        except Exception as exc:
            report.errors.append(f"[WAV] {wf.name}: failed to open WAV: {exc}")
            continue

        if (sr, nch, sw, ct) != (48000, 1, 2, "NONE") or nframes <= 0:
            report.errors.append(
                f"[WAV] {wf.name}: bad format sr={sr} ch={nch} sw={sw} ct={ct} nframes={nframes} "
                f"(expected 48000 Hz mono 16-bit PCM)"
            )
            continue

        y = np.frombuffer(raw, dtype="<i2").astype(np.float64) / 32768.0
        if not np.isfinite(y).all():
            report.errors.append(f"[WAV] {wf.name}: non-finite samples!")
            continue
        peak = float(np.max(np.abs(y)))
        if peak <= 0:
            report.errors.append(f"[WAV] {wf.name}: silent (peak=0)")
            continue
        peak_db = 20.0 * math.log10(peak)
        max_peak_db = max(max_peak_db, peak_db)
        if peak_db > -1.5:
            report.errors.append(f"[WAV] {wf.name}: peak {peak_db:.2f} dBFS exceeds -1.5 dBFS limit")

        step_std = float(np.std(np.diff(y)))
        wrap_jump = abs(float(y[0] - y[-1]))
        wrap_ratio = wrap_jump / max(step_std, 1e-12)
        max_wrap_ratio = max(max_wrap_ratio, wrap_ratio)
        if wrap_ratio > 7.0:
            report.errors.append(
                f"[WAV] {wf.name}: seamless periodic wrap failed (|y[0]-y[-1]|={wrap_jump:.6f}, "
                f"{wrap_ratio:.2f}x step_std > 7.0)"
            )

    if expected_sha:
        missing_wavs = set(expected_sha.keys()) - {w.name for w in wav_files}
        if missing_wavs:
            report.errors.append(f"[WAV] Missing WAVs listed in ACCEL-02.json: {sorted(missing_wavs)[:5]}")

    if len(report.errors) == wav_errs_before:
        report.info.append(
            f"[WAV] All {len(wav_files)} candidate WAVs OK: 48 kHz mono PCM16, finite, "
            f"max peak={max_peak_db:.2f} dBFS (<= -1.5), max wrap={max_wrap_ratio:.2f}x step_std"
        )


# ---------------------------------------------------------------------------
# 5. Deterministic Rebuild Test
# ---------------------------------------------------------------------------
def check_deterministic_rebuild(cand_dir: Path, mp3_path: Optional[Path], report: CheckReport) -> None:
    if mp3_path is None:
        mp3_path = find_ref_mp3()
    if mp3_path is None or not mp3_path.is_file():
        report.errors.append("[REBUILD] Reference MP3 not found; pass --mp3 <path>")
        return
    mp3_sha = sha256_file(mp3_path)
    if mp3_sha != REF_MP3_SHA256:
        report.errors.append(f"[REBUILD] Reference MP3 SHA256 mismatch: {mp3_sha} != {REF_MP3_SHA256}")
        return

    with tempfile.TemporaryDirectory(prefix="accel02_rebuild_check_") as td:
        tmp_out = Path(td) / "ACCEL-02-rebuild"
        res = subprocess.run(
            [sys.executable, "-B", str(ACCEL02_BUILD_PY), str(mp3_path), str(tmp_out)],
            capture_output=True,
            text=True,
            check=False,
            cwd=str(ROOT),
        )
        if res.returncode != 0:
            report.errors.append(
                f"[REBUILD] accel02_build.py failed (rc={res.returncode}): "
                f"{(res.stdout + res.stderr).strip()[-600:]}"
            )
            return

        compare_files = [
            "Stage/sound.xml",
            f"Stage/{PCK_NAME}",
            "ACCEL-02.json",
            AM_REL.as_posix(),
            GP_REL.as_posix(),
            "FlightSim.mediaid",
        ]
        mismatches = 0
        for rel in compare_files:
            c_fp = cand_dir / rel
            r_fp = tmp_out / rel
            if not c_fp.is_file() or not r_fp.is_file():
                report.errors.append(f"[REBUILD] Missing file during comparison: {rel}")
                mismatches += 1
                continue
            h_c = sha256_file(c_fp)
            h_r = sha256_file(r_fp)
            if h_c != h_r:
                report.errors.append(f"[REBUILD] Non-deterministic {rel}: cand={h_c} != rebuild={h_r}")
                mismatches += 1
        if mismatches == 0:
            report.info.append(
                f"[REBUILD] Deterministic rebuild PASS: identical SHA256 across all {len(compare_files)} "
                f"key artifacts (Stage/sound.xml={sha256_file(cand_dir / 'Stage/sound.xml')[:12]}..., "
                f"Stage/{PCK_NAME}={sha256_file(cand_dir / 'Stage' / PCK_NAME)[:12]}...)"
            )


def check_promoted_active(
    active_dir: Path, gpuv4_dir: Path, run_rebuild: bool, report: CheckReport
) -> None:
    """Verify promoted ACCEL-02 active project (Wwise03-R1B-Long2x), GPUV4 rollback, DEV source, and tooling."""
    # 1. GPU V4 rollback archive integrity
    gpuv4_expected = {
        "Stage/sound.xml": V4_HASHES["Stage/sound.xml"],
        f"Stage/{PCK_NAME}": V4_HASHES[f"Stage/{PCK_NAME}"],
    }
    gpuv4_ok = True
    for rel, exp in gpuv4_expected.items():
        fp = gpuv4_dir / rel
        if not fp.is_file():
            report.errors.append(f"[ROLLBACK] Missing GPUV4 rollback file: {fp}")
            gpuv4_ok = False
        else:
            act = sha256_file(fp)
            if act != exp:
                report.errors.append(f"[ROLLBACK] GPUV4 {rel} hash mismatch: {act} != {exp}")
                gpuv4_ok = False
    sj_gpuv4 = gpuv4_dir / "Stage.json"
    if not sj_gpuv4.is_file():
        report.errors.append(f"[ROLLBACK] Missing GPUV4 Stage.json: {sj_gpuv4}")
        gpuv4_ok = False
    else:
        sj = json.loads(sj_gpuv4.read_text(encoding="utf-8"))
        if sj.get("sound.xml") != V4_HASHES["Stage/sound.xml"] or sj.get(PCK_NAME) != V4_HASHES[f"Stage/{PCK_NAME}"]:
            report.errors.append(f"[ROLLBACK] GPUV4 Stage.json mismatch: {sj}")
            gpuv4_ok = False
    if gpuv4_ok:
        report.info.append(
            f"[ROLLBACK] GPUV4 rollback archive OK ({gpuv4_dir.name}: "
            f"sound.xml={V4_HASHES['Stage/sound.xml'][:12]}..., PCK={V4_HASHES[f'Stage/{PCK_NAME}'][:12]}...)"
        )

    # 2. Promoted active project hashes
    prom_ok = True
    for rel, exp in PROMOTED_ACCEL02_HASHES.items():
        fp = active_dir / rel
        if not fp.is_file():
            report.errors.append(f"[PROMOTED] Missing active file: {fp}")
            prom_ok = False
        else:
            act = sha256_file(fp)
            report.hashes[f"active/{rel}"] = act
            if act != exp:
                report.errors.append(f"[PROMOTED] Hash mismatch for {rel}: {act} != {exp}")
                prom_ok = False
    if prom_ok:
        report.info.append(f"[PROMOTED] All {len(PROMOTED_ACCEL02_HASHES)} promoted ACCEL-02 hashes verified in {active_dir.name}")

    # 3. Active DEV PackageSources/Audio matches ACCEL-02 & TU154M_2024_ext.xml untouched
    for fn, key in (("sound.xml", "Stage/sound.xml"), (PCK_NAME, f"Stage/{PCK_NAME}")):
        fp = DEV_AUDIO_DIR / fn
        if not fp.is_file():
            report.errors.append(f"[DEV] Missing DEV audio file: {fp}")
        else:
            act = sha256_file(fp)
            if act != PROMOTED_ACCEL02_HASHES[key]:
                report.errors.append(f"[DEV] DEV {fn} mismatch: {act} != {PROMOTED_ACCEL02_HASHES[key]}")
    if not DEV_EXT_XML.is_file():
        report.errors.append(f"[DEV] Missing TU154M_2024_ext.xml: {DEV_EXT_XML}")
    else:
        ext_sha = sha256_file(DEV_EXT_XML)
        if ext_sha != DEV_EXT_XML_SHA256:
            report.errors.append(f"[DEV] TU154M_2024_ext.xml modified: {ext_sha} != {DEV_EXT_XML_SHA256}")
        else:
            report.info.append(f"[DEV] DEV PackageSources/Audio matches ACCEL-02 & TU154M_2024_ext.xml intact ({ext_sha[:12]}...)")

    # 4. Exact 76 WAVs in active Originals/SFX (45 ACCEL-02 verified + 31 preserved V4)
    orig_dir = active_dir / ORIG_REL
    wavs = sorted(orig_dir.glob("*.wav"))
    if len(wavs) != 76:
        report.errors.append(f"[PROMOTED] Expected exact 76 WAVs in {orig_dir}, found {len(wavs)}")
    else:
        aj = json.loads((active_dir / "ACCEL-02.json").read_text(encoding="utf-8"))
        accel_map = {r["name"] + ".wav": r["sha256"] for r in aj.get("media", [])}
        wav_errs_before = len(report.errors)
        max_peak_db = -999.0
        max_wrap = 0.0
        for fname, exp_sha in sorted(accel_map.items()):
            wf = orig_dir / fname
            if not wf.is_file():
                report.errors.append(f"[WAV] Missing ACCEL-02 WAV in active Originals/SFX: {fname}")
                continue
            if sha256_file(wf) != exp_sha:
                report.errors.append(f"[WAV] {fname}: SHA256 mismatch vs ACCEL-02.json")
            with wave.open(str(wf), "rb") as w:
                sr, nch, sw, nframes, ct = w.getframerate(), w.getnchannels(), w.getsampwidth(), w.getnframes(), w.getcomptype()
                raw = w.readframes(nframes)
            if (sr, nch, sw, ct) != (48000, 1, 2, "NONE") or nframes <= 0:
                report.errors.append(f"[WAV] {fname}: bad format sr={sr} ch={nch} sw={sw} ct={ct}")
                continue
            y = np.frombuffer(raw, dtype="<i2").astype(np.float64) / 32768.0
            if not np.isfinite(y).all():
                report.errors.append(f"[WAV] {fname}: non-finite samples")
                continue
            peak_db = 20.0 * math.log10(max(float(np.max(np.abs(y))), 1e-12))
            max_peak_db = max(max_peak_db, peak_db)
            if peak_db > -1.5:
                report.errors.append(f"[WAV] {fname}: peak {peak_db:.2f} dBFS > -1.5 dBFS")
            wrap = abs(float(y[0] - y[-1])) / max(float(np.std(np.diff(y))), 1e-12)
            max_wrap = max(max_wrap, wrap)
            if wrap > 7.0:
                report.errors.append(f"[WAV] {fname}: wrap {wrap:.2f}x step_std > 7.0")
        if len(report.errors) == wav_errs_before:
            report.info.append(
                f"[WAV] Active Originals/SFX OK: exact 76 WAVs (31 preserved V4 + 45 ACCEL-02 verified, "
                f"max peak={max_peak_db:.2f} dBFS, max wrap={max_wrap:.2f}x step_std)"
            )

    # 5. sound.xml invariance vs GPUV4 rollback archive
    check_sound_xml(gpuv4_dir, active_dir, report)

    # 6. Binary PCK, SoundBank XML, FlightSim.mediaid, ID collisions, GP & AM per-engine isolation
    # Verify PCK & XML directly
    pck_path = active_dir / "Stage" / PCK_NAME
    meta_root = ET.parse(active_dir / META_REL).getroot()
    events = sorted(e.get("Name") for e in meta_root.findall(".//Events/Event"))
    gps = sorted(e.get("Name") for e in meta_root.findall(".//GameParameters/GameParameter"))
    media_files = meta_root.findall(".//Media/File")
    if len(events) != 19 or len(gps) != 17 or len(media_files) != 76 or meta_root.get("SoundBankVersion") != "145":
        report.errors.append(
            f"[BANK] Unexpected promoted SoundBank XML counts: ver={meta_root.get('SoundBankVersion')} "
            f"events={len(events)} gps={len(gps)} media={len(media_files)}"
        )
    else:
        data = pck_path.read_bytes()
        missing_fnv = [n for n in events + gps if struct.pack("<I", fnv1_32(n)) not in data]
        has_master = struct.pack("<I", fnv1_32("Master Audio Bus")) in data
        bkhd_pos = data.find(b"BKHD")
        bkhd_ver = struct.unpack("<II", data[bkhd_pos + 4 : bkhd_pos + 12])[1] if bkhd_pos != -1 else -1
        if data[:4] != b"AKPK" or bkhd_ver != 145 or missing_fnv or has_master:
            report.errors.append(
                f"[BANK] Promoted PCK check failed: magic={data[:4]!r} bkhd={bkhd_ver} "
                f"missing_fnv={missing_fnv[:5]} has_master={has_master}"
            )
        else:
            report.info.append(
                f"[BANK] Promoted PCK & XML OK: {len(data)} B, BKHD v145, 19 Events, 17 GPs, 76/200 Media, no Master Bus"
            )

    # ID collision audit
    blacklist: Set[str] = set()
    for fn in ("mediaIDs.txt", "structureIDs.txt"):
        blacklist.update((active_dir / fn).read_text(encoding="utf-8").split())
    am_root = ET.parse(active_dir / AM_REL).getroot()
    am_sids = [el.get("ShortID") for el in am_root.iter() if el.get("ShortID")]
    bank_mids = {mf.get("Id") for mf in media_files}
    if (bank_mids | set(am_sids)) & blacklist:
        report.errors.append("[IDS] Promoted project ID collision with mediaIDs.txt / structureIDs.txt")
    elif len(am_sids) != len(set(am_sids)):
        report.errors.append("[IDS] Duplicate ShortID in promoted Actor-Mixer WWU")
    else:
        report.info.append(
            f"[IDS] Promoted project zero collisions ({len(bank_mids)} MediaIDs, {len(am_sids)} AM ShortIDs)"
        )

    # GP ramping check
    gp_root = ET.parse(active_dir / GP_REL).getroot()
    gp_map = {g.get("Name"): g for g in gp_root.findall(".//GameParameter")}
    for i in (1, 2, 3):
        n2_props = {p.get("Name"): p.get("Value") for p in gp_map[f"SIMVAR_TURB_ENG_N2_{i}"].findall("./PropertyList/Property")}
        if n2_props.get("RTPCRamping", "0") not in ("0", ""):
            report.errors.append(f"[GP] SIMVAR_TURB_ENG_N2_{i} is ramped!")
        n1_props = {p.get("Name"): p.get("Value") for p in gp_map[f"SIMVAR_TURB_ENG_N1_{i}"].findall("./PropertyList/Property")}
        if int(n1_props.get("RTPCRamping", "0")) != 2 or float(n1_props.get("FilterTimeUp", "0")) <= 0 or float(n1_props.get("FilterTimeDown", "0")) <= 0:
            report.errors.append(f"[GP] SIMVAR_TURB_ENG_N1_{i} ramping invalid: {n1_props}")

    # Per-engine isolation & idle mute check
    dense_idle = np.unique(np.round(np.linspace(0.0, 60.6, 607), 4))
    for i in (1, 2, 3):
        bc = am_root.find(f".//BlendContainer[@Name='d30_e{i}_inside_continuous']")
        allowed = {f"SIMVAR_TURB_ENG_N1_{i}", f"SIMVAR_TURB_ENG_N2_{i}"}
        for snd in bc.findall("./ChildrenList/Sound"):
            for ref in snd.findall(".//RTPC//ObjectRef"):
                if ref.get("Name") not in allowed:
                    report.errors.append(f"[AM] Cross-engine RTPC leak in {snd.get('Name')}: {ref.get('Name')}")
            if snd.get("Name", "").startswith(f"e{i}_in_accel_"):
                n2_vols = [pts for prop, gp, pts in _get_sound_rtpcs(snd) if prop == "Volume" and gp == f"SIMVAR_TURB_ENG_N2_{i}"]
                if not n2_vols or float(np.max(sum(_eval_curve(pts, dense_idle) for pts in n2_vols))) > -100.0:
                    report.errors.append(f"[AM] {snd.get('Name')} not muted at N2 <= 60.6%")

    # 7. Tooling verification (wwise_current.py status/test/rebuild-test & wwise03_check.py --self-test)
    cmds = [
        ("wwise_current status", [sys.executable, "-B", str(WWISE_CURRENT_PY), "status"], "DEV source All"),
        ("wwise_current test", [sys.executable, "-B", str(WWISE_CURRENT_PY), "test"], "PASS All -> GPUV4"),
        (
            "wwise03_check self-test",
            [sys.executable, "-B", str(WWISE03_CHECK_PY), "--self-test", "--baseline", str(W2_BASELINE_XML)],
            "ALL PASS",
        ),
    ]
    if run_rebuild:
        cmds.append(
            (
                "wwise_current rebuild-test",
                [sys.executable, "-B", str(WWISE_CURRENT_PY), "rebuild-test"],
                PROMOTED_ACCEL02_HASHES[f"Stage/{PCK_NAME}"],
            )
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
def check_audition_outputs(
    audition_dir: Path, cand_dir: Path, report: CheckReport, check_full_cycle: bool = False
) -> None:
    aud_errs_before = len(report.errors)
    wav_list = list(AUDITION_WAVS)
    if check_full_cycle or (audition_dir / FULL_CYCLE_WAV).is_file():
        wav_list.append(FULL_CYCLE_WAV)
    for fn in wav_list:
        fp = audition_dir / fn
        if not fp.is_file():
            report.errors.append(f"[AUDITION] Missing WAV: {fp}")
            continue
        report.hashes[f"EngineAcousticV2/{fn}"] = sha256_file(fp)
        try:
            with wave.open(str(fp), "rb") as w:
                nch = w.getnchannels()
                sw = w.getsampwidth()
                sr = w.getframerate()
                nframes = w.getnframes()
                ct = w.getcomptype()
                raw = w.readframes(nframes)
        except Exception as exc:
            report.errors.append(f"[AUDITION] {fn}: failed to open WAV: {exc}")
            continue

        if (sr, nch, sw, ct) != (48000, 2, 2, "NONE") or nframes < 48000:
            report.errors.append(
                f"[AUDITION] {fn}: invalid format sr={sr} ch={nch} sw={sw} ct={ct} nframes={nframes} "
                f"(expected 48000 Hz stereo 16-bit PCM, >= 1s)"
            )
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
            report.errors.append(f"[AUDITION] {fn}: silent channel detected (rms L={rms_l:.2e}, R={rms_r:.2e})")
            continue
        peak_db = 20.0 * math.log10(peak)
        rms_db = 20.0 * math.log10(math.sqrt(0.5 * (rms_l ** 2 + rms_r ** 2)))
        dur_s = nframes / sr
        if peak >= 0.9999:
            report.errors.append(f"[AUDITION] {fn}: digital clipping detected (peak={peak_db:.2f} dBFS)")
        elif peak_db > -1.0:
            report.warnings.append(f"[AUDITION] {fn}: peak {peak_db:.2f} dBFS > -1.0 dBFS")
        report.info.append(
            f"[AUDITION] {fn} OK: {dur_s:.2f}s 48kHz stereo PCM16, RMS={rms_db:.2f} dBFS, "
            f"peak={peak_db:.2f} dBFS, sha256={report.hashes[f'EngineAcousticV2/{fn}'][:12]}..."
        )

    png_path = audition_dir / AUDITION_PNG
    if not png_path.is_file():
        report.errors.append(f"[AUDITION] Missing PNG: {png_path}")
    else:
        hdr = png_path.read_bytes()[:8]
        sz = png_path.stat().st_size
        if hdr != b"\x89PNG\r\n\x1a\n" or sz < 10240:
            report.errors.append(f"[AUDITION] {AUDITION_PNG}: invalid PNG header or too small ({sz} B)")
        else:
            report.hashes[f"EngineAcousticV2/{AUDITION_PNG}"] = sha256_file(png_path)
            report.info.append(
                f"[AUDITION] {AUDITION_PNG} OK ({sz} B, sha256={report.hashes[f'EngineAcousticV2/{AUDITION_PNG}'][:12]}...)"
            )

    # Repo hygiene: no raw MP3 files in EngineAcousticV2, candidate, V4, or SDK-Dev
    mp3_check_dirs = [
        audition_dir,
        cand_dir,
        DEFAULT_V4_DIR,
        ROOT / "Tu154M-v0.5.5-Full" / "SDK-Dev",
    ]
    stray_mp3s: List[str] = []
    for d in mp3_check_dirs:
        if d.is_dir():
            for mp in d.rglob("*.mp3"):
                stray_mp3s.append(str(mp))
    if stray_mp3s:
        report.errors.append(f"[HYGIENE] Raw MP3 file(s) found inside repo/outputs: {stray_mp3s[:5]}")
    elif len(report.errors) == aud_errs_before:
        report.info.append("[HYGIENE] Zero raw MP3 files inside EngineAcousticV2/candidate/V4/SDK-Dev")


def main() -> int:
    ap = argparse.ArgumentParser(description="Independent verifier for ACCEL-02")
    ap.add_argument("--v4-dir", type=Path, default=DEFAULT_V4_DIR, help="Path to unmodified V4 Wwise03-R1B-Long2x")
    ap.add_argument("--gpuv4-dir", type=Path, default=DEFAULT_GPUV4_ROLLBACK, help="Path to GPUV4 rollback archive")
    ap.add_argument("--candidate", type=Path, default=DEFAULT_CANDIDATE, help="Path to ACCEL-02 candidate directory")
    ap.add_argument("--audition-dir", type=Path, default=DEFAULT_AUDITION_DIR, help="Path to EngineAcousticV2 dir")
    ap.add_argument("--mp3", type=Path, default=None, help="Path to reference MP3 for --rebuild-test")
    ap.add_argument("--v4-only", action="store_true", help="Only run active repo / V4 safety checks")
    ap.add_argument("--promoted", action="store_true", help="Verify promoted ACCEL-02 in Wwise03-R1B-Long2x + DEV + GPUV4 rollback")
    ap.add_argument("--rebuild-test", action="store_true", help="Run deterministic rebuild check")
    ap.add_argument("--check-audition", action="store_true", help="Verify audition WAVs, PNG, and MP3 hygiene")
    ap.add_argument("--check-full-cycle", action="store_true", help="Require ACCEL-02-full-cycle.wav during --check-audition")
    ap.add_argument("--json-out", type=Path, default=None, help="Optional path to dump JSON summary")
    args = ap.parse_args()

    report = CheckReport()
    if args.promoted:
        check_promoted_active(args.v4_dir, args.gpuv4_dir, args.rebuild_test, report)
    else:
        check_v4_invariants(args.v4_dir, report)
        if not args.v4_only:
            if not args.candidate.is_dir():
                report.errors.append(f"Candidate directory does not exist: {args.candidate}")
            else:
                check_sound_xml(args.v4_dir, args.candidate, report)
                check_bank_and_project(args.v4_dir, args.candidate, report)
                check_actor_mixer_and_wavs(args.v4_dir, args.candidate, report)
                if args.rebuild_test:
                    check_deterministic_rebuild(args.candidate, args.mp3, report)

    if args.check_audition:
        check_audition_outputs(args.audition_dir, args.candidate, report, check_full_cycle=args.check_full_cycle)

    for line in report.info:
        print(f"[INFO] {line}")
    for line in report.warnings:
        print(f"[WARN] {line}")
    for line in report.errors:
        print(f"[FAIL] {line}")
    print(f"RESULT: {'PASS' if report.ok else 'FAIL'} (errors={len(report.errors)}, warnings={len(report.warnings)})")

    if args.json_out:
        args.json_out.write_text(
            json.dumps(
                {
                    "ok": report.ok,
                    "errors": report.errors,
                    "warnings": report.warnings,
                    "info": report.info,
                    "hashes": report.hashes,
                },
                indent=2,
            ),
            encoding="utf-8",
        )
    return 0 if report.ok else 1


if __name__ == "__main__":
    sys.exit(main())
