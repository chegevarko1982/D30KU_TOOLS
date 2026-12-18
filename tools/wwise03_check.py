#!/usr/bin/env python3
"""Standalone read-only validator for WWISE-03 (E1 unchanged + E2/E3 Inside + APU Inside).

Validates a candidate stage folder containing `sound.xml` and `D30KU_Tu154M.PC.PCK`
against the WWISE-02 baseline `sound.xml` (`b72f3081...`), without modifying any
source project files or interacting with the simulator.

Usage:
  python wwise03_check.py --baseline <W2_sound.xml> --test-dir <stage_dir>
  python wwise03_check.py --self-test [--baseline <W2_sound.xml>]
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import re
import struct
import sys
import tempfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

DEFAULT_BASELINE = (
    Path(__file__).resolve().parents[1]
    / "Tu154M-v0.5.5-Full"
    / "SDK-Dev"
    / "SDKProject"
    / "PackageSources"
    / "Audio"
    / "sound.xml"
)
DEFAULT_W2_SHA256 = "b72f3081f42b78933ac2272973d6678bd03fb8a2b0cf2b60cbfbcb3b66b6f14b"
BANK_NAME = "D30KU_Tu154M"
EVENT_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]+$")

ENGINE_EVENTS = [
    f"Play_{BANK_NAME}_eng{i}_starter_inside" for i in (1, 2, 3)
] + [
    f"Play_{BANK_NAME}_eng{i}_combustion_start_inside" for i in (1, 2, 3)
] + [
    f"Play_{BANK_NAME}_eng{i}_shutdown_inside" for i in (1, 2, 3)
] + [
    f"Play_{BANK_NAME}_e{i}_inside_continuous" for i in (1, 2, 3)
]

ENGINE_GPS = [
    "D30KU_T154SND_ENG_MIX",
    "D30KU_T154SND_MASTER_CUT",
    "SIMVAR_TURB_ENG_N2_1",
    "SIMVAR_TURB_ENG_N2_2",
    "SIMVAR_TURB_ENG_N2_3",
    "D30KU_T154SND_E1_INT_G",
    "D30KU_T154SND_E2_INT_G",
    "D30KU_T154SND_E3_INT_G",
]

APU_RPM_LVAR = "T154X_sim_custom_gauges_eng_apu_rpm_new"
APU_GATE_LVAR = "T154SND_apu_int_LP"
LEGACY_FORBIDDEN_PREFIXES = (
    "d30_e1_left_inside_",
    "d30_e2_center_inside_",
    "d30_e3_right_inside_",
)
LEGACY_APU_INSIDE_FN = "d30_apu_run_inside_rpm"


@dataclass
class CheckReport:
    errors: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    info: List[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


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


def canonical_element(elem: ET.Element) -> Tuple:
    text = (elem.text or "").strip()
    attrs = tuple(sorted(elem.attrib.items()))
    children = tuple(canonical_element(c) for c in list(elem))
    return (elem.tag, attrs, text, children)


def is_legacy_w3_replaced(elem: ET.Element) -> bool:
    if elem.tag != "Sound":
        return False
    fn = elem.attrib.get("FileName", "")
    return fn.startswith(("d30_e2_center_inside_", "d30_e3_right_inside_")) or fn == LEGACY_APU_INSIDE_FN


def is_legacy_any_forbidden(elem: ET.Element) -> bool:
    if elem.tag != "Sound":
        return False
    fn = elem.attrib.get("FileName", "")
    return fn.startswith(LEGACY_FORBIDDEN_PREFIXES) or fn == LEGACY_APU_INSIDE_FN


GPU_V4_EVENTS = [
    f"Play_{BANK_NAME}_gpu_v4_inside",
    f"Play_{BANK_NAME}_gpu_v4_ramp_up_inside",
    f"Play_{BANK_NAME}_gpu_v4_ramp_down_inside",
    f"Play_{BANK_NAME}_gpu_v4_outside",
    f"Play_{BANK_NAME}_gpu_v4_ramp_up_outside",
    f"Play_{BANK_NAME}_gpu_v4_ramp_down_outside",
]
GPU_V4_GPS = [
    "D30KU_GPU_IDLE_GAIN",
    "D30KU_GPU_RUN_GAIN",
    "D30KU_GPU_LOAD",
    "D30KU_GPU_DIP",
    "D30KU_DEV_GPU_ATTEN_PCT",
]
GPU_V4_XML_EVENTS = {
    "gpu_v4_inside": ("Inside", "gpu_v4_inside"),
    "gpu_v4_ramp_up_inside": ("Inside", "gpu_v4_ramp_up_inside"),
    "gpu_v4_ramp_down_inside": ("Inside", "gpu_v4_ramp_down_inside"),
    "gpu_v4_outside": ("Outside", "gpu_v4_outside"),
    "gpu_v4_ramp_up_outside": ("Outside", "gpu_v4_ramp_up_outside"),
    "gpu_v4_ramp_down_outside": ("Outside", "gpu_v4_ramp_down_outside"),
}
ACCEL02_GPS = [
    "SIMVAR_TURB_ENG_N1_1",
    "SIMVAR_TURB_ENG_N1_2",
    "SIMVAR_TURB_ENG_N1_3",
]
DOOR01_GP = "D30KU_COCKPIT_DOOR"
DOOR01_LVAR = "T154_anim_cockpit_door"


def is_accel02_n1_rtpc(elem: ET.Element, eng_idx: int) -> bool:
    return (
        elem.tag == "WwiseRTPC"
        and elem.attrib
        == {
            "SimVar": "TURB ENG N1",
            "Units": "PERCENT",
            "Index": str(eng_idx),
            "RTPCName": f"SIMVAR_TURB_ENG_N1_{eng_idx}",
        }
        and not (elem.text or "").strip()
        and len(list(elem)) == 0
    )


def is_door01_rtpc(elem: ET.Element) -> bool:
    return (
        elem.tag == "WwiseRTPC"
        and elem.attrib == {"LocalVar": DOOR01_LVAR, "RTPCName": DOOR01_GP}
        and not (elem.text or "").strip()
        and len(list(elem)) == 0
    )


def is_legacy_gpu_entry(elem: ET.Element) -> bool:
    if elem.tag != "Sound" or elem.attrib.get("WwiseData", "").lower() != "false":
        return False
    return "gpu" in elem.attrib.get("FileName", "").lower()


def classify_wwise_entry(sec_tag: str, elem: ET.Element) -> Optional[str]:
    if elem.tag != "Sound" or elem.attrib.get("WwiseData", "").lower() != "true":
        return None
    ev = elem.attrib.get("WwiseEvent", "")
    ei = elem.attrib.get("EngineIndex", "")
    vp = elem.attrib.get("ViewPoint", "")
    if sec_tag == "EngineSoundPresets" and ev == "Starter" and vp == "Inside" and ei in ("1", "2", "3"):
        return f"e{ei}_starter"
    if sec_tag == "EngineSoundTransitions" and vp == "Inside":
        for i in (1, 2, 3):
            if ev == f"eng{i}_combustion_start_inside":
                return f"e{i}_ignition"
            if ev == f"eng{i}_shutdown_inside":
                return f"e{i}_shutdown"
    if sec_tag == "SimVarSounds" and vp == "Inside":
        for i in (1, 2, 3):
            if ev == f"e{i}_inside_continuous":
                return f"e{i}_continuous"
        if elem.attrib.get("LocalVar") == APU_GATE_LVAR:
            return "apu_inside"
    if sec_tag == "SimVarSounds" and ev in GPU_V4_XML_EVENTS:
        exp_vp, key = GPU_V4_XML_EVENTS[ev]
        if vp == exp_vp:
            return key
    return "unknown_wwise"


def validate_rtpcs(
    elem: ET.Element, required_rtpcs: Set[str], report: CheckReport, label: str
) -> Dict[str, str]:
    """Validate WwiseRTPC children and return mapping {var_name: RTPCName}."""
    rtpcs = elem.findall("WwiseRTPC")
    seen_names: Set[str] = set()
    var_to_rtpc: Dict[str, str] = {}
    for r in rtpcs:
        lv = r.attrib.get("LocalVar")
        sv = r.attrib.get("SimVar")
        rname = r.attrib.get("RTPCName", "").strip()
        if not rname:
            report.errors.append(f"{label}: WwiseRTPC missing RTPCName")
        else:
            seen_names.add(rname)
        if lv and sv:
            report.errors.append(f"{label}: WwiseRTPC specifies both LocalVar and SimVar")
        elif lv:
            if "Units" in r.attrib or "Index" in r.attrib:
                report.errors.append(f"{label}: LocalVar='{lv}' must not specify Units or Index")
            if rname:
                var_to_rtpc[lv] = rname
        elif sv:
            if "Units" not in r.attrib:
                report.errors.append(f"{label}: SimVar='{sv}' missing Units")
            if rname:
                var_to_rtpc[sv] = rname
        else:
            report.errors.append(f"{label}: WwiseRTPC missing LocalVar and SimVar")
    missing = required_rtpcs - seen_names
    if missing:
        report.errors.append(f"{label}: missing required RTPC(s): {sorted(missing)}")
    return var_to_rtpc


def inspect_pck(
    pck_path: Path,
    expected_events: List[str],
    expected_gps: List[str],
    report: CheckReport,
) -> None:
    if not pck_path.is_file():
        report.errors.append(f"PCK missing: {pck_path}")
        return
    data = pck_path.read_bytes()
    size = len(data)
    if size < 24:
        report.errors.append(f"PCK too small ({size} B < 24): {pck_path.name}")
        return
    if data[:4] != b"AKPK":
        report.errors.append(f"PCK invalid magic {data[:4]!r}: {pck_path.name}")
        return
    header_size, endian_flag, lang_sz, banks_sz, streams_sz = struct.unpack("<IIIII", data[4:24])
    if endian_flag != 1:
        report.errors.append(f"PCK unexpected endian flag {endian_flag} (expected 1)")
        return
    if header_size < 16 or (8 + header_size) > size:
        report.errors.append(f"PCK invalid header_size={header_size} for size={size}")
        return
    if banks_sz == 0:
        report.errors.append("PCK banks_table_size is 0")
        return

    bkhd_pos = data.find(b"BKHD")
    if bkhd_pos == -1 or bkhd_pos + 12 > size:
        report.errors.append("PCK missing BKHD SoundBank chunk")
        return
    bkhd_len, bkhd_ver = struct.unpack("<II", data[bkhd_pos + 4 : bkhd_pos + 12])
    if bkhd_ver != 145:
        report.errors.append(f"PCK BKHD version {bkhd_ver} != expected 145 (Wwise 2022.1.13)")

    if len(expected_events) not in (13, 19):
        report.errors.append(f"Internal error: expected 13 or 19 events, got {len(expected_events)}")

    for name in expected_events + expected_gps:
        hid = fnv1_32(name)
        if struct.pack("<I", hid) not in data:
            report.errors.append(f"PCK missing FNV-1 ID {hid} for {name}")
    master_id = fnv1_32("Master Audio Bus")
    if struct.pack("<I", master_id) in data:
        report.errors.append(f"PCK contains forbidden Master Audio Bus ID {master_id}")

    if not any("PCK" in e for e in report.errors):
        report.info.append(
            f"PCK OK: {pck_path.name} ({size} B, AKPK hdr={header_size}, "
            f"BKHD ver={bkhd_ver}, {len(expected_events)} Events + {len(expected_gps)} RTPCs verified)"
        )


def validate_wwise03(
    test_dir: Path,
    baseline_xml: Path,
    baseline_sha_prefix: str = DEFAULT_W2_SHA256,
) -> CheckReport:
    report = CheckReport()
    cand_xml = test_dir / "sound.xml"

    if not baseline_xml.is_file():
        report.errors.append(f"Baseline W2 XML not found: {baseline_xml}")
        return report
    base_sha = sha256_file(baseline_xml)
    if baseline_sha_prefix and not base_sha.lower().startswith(baseline_sha_prefix.lower()):
        report.errors.append(
            f"Baseline W2 SHA256 mismatch: got {base_sha[:12]}..., expected {baseline_sha_prefix[:12]}..."
        )
        return report
    report.info.append(f"Baseline W2 XML OK: {baseline_xml.name} ({base_sha[:12]}...)")

    if not cand_xml.is_file():
        report.errors.append(f"Candidate sound.xml not found in {test_dir}")
        return report

    try:
        base_root = ET.parse(baseline_xml).getroot()
    except ET.ParseError as exc:
        report.errors.append(f"Baseline XML parse error: {exc}")
        return report
    try:
        cand_root = ET.parse(cand_xml).getroot()
    except ET.ParseError as exc:
        report.errors.append(f"Candidate XML parse error: {exc}")
        return report

    if cand_root.tag != "SoundInfo":
        report.errors.append(f"Candidate root tag is <{cand_root.tag}>, expected <SoundInfo>")
        return report

    # 1. WwisePackages
    ww_pkgs = [c for c in list(cand_root) if c.tag == "WwisePackages"]
    if len(ww_pkgs) != 1:
        report.errors.append(f"Expected 1 <WwisePackages>, found {len(ww_pkgs)}")
    else:
        mains = [c for c in list(ww_pkgs[0]) if c.tag == "MainPackage"]
        if len(mains) != 1 or mains[0].attrib.get("Name") != BANK_NAME:
            report.errors.append(f"Expected <MainPackage Name='{BANK_NAME}'/>")
        else:
            report.info.append(f"MainPackage OK: {BANK_NAME}")

    # 2. Ensure 0 legacy E1/E2/E3 Inside or APU Inside entries remain
    stray = [
        ch.attrib.get("FileName")
        for sec in cand_root
        for ch in sec
        if is_legacy_any_forbidden(ch)
    ]
    if stray:
        report.errors.append(f"Legacy E1/E2/E3/APU Inside entries still present: {stray[:5]}")
    else:
        report.info.append("Legacy Inside cleanup OK: 0 remaining (E1/E2/E3/APU Inside)")

    # 3. Collect and classify all WwiseData="true" entries (13 for W3, or 19 with GPU V4)
    has_gpu_v4 = any(
        ch.tag == "Sound" and ch.attrib.get("WwiseData", "").lower() == "true" and ch.attrib.get("WwiseEvent", "") in GPU_V4_XML_EVENTS
        for sec in cand_root
        for ch in sec
    )
    expected_keys = [
        f"e{i}_{kind}"
        for i in (1, 2, 3)
        for kind in ("starter", "ignition", "shutdown", "continuous")
    ] + ["apu_inside"] + (list(GPU_V4_XML_EVENTS.keys()) if has_gpu_v4 else [])
    found: Dict[str, List[ET.Element]] = {k: [] for k in expected_keys}
    unknown_wwise: List[str] = []

    for sec in cand_root:
        for ch in sec:
            key = classify_wwise_entry(sec.tag, ch)
            if key is None:
                continue
            if key == "unknown_wwise":
                unknown_wwise.append(f"<{sec.tag}> ev={ch.attrib.get('WwiseEvent')!r} vp={ch.attrib.get('ViewPoint')!r}")
            else:
                found[key].append(ch)

    if unknown_wwise:
        report.errors.append(f"Unexpected extra WwiseData='true' entries: {unknown_wwise[:5]}")
    for k in expected_keys:
        if len(found[k]) != 1:
            report.errors.append(f"Expected exactly 1 WWISE-03 '{k}' entry, found {len(found[k])}")

    # Detect optional ACCEL-02 N1 RTPCs on e{1,2,3}_inside_continuous
    has_accel02 = any(
        any(r.attrib.get("SimVar") == "TURB ENG N1" or r.attrib.get("RTPCName", "").startswith("SIMVAR_TURB_ENG_N1_")
            for r in found[f"e{i}_continuous"][0].findall("WwiseRTPC"))
        for i in (1, 2, 3)
        if len(found[f"e{i}_continuous"]) == 1
    )
    if has_accel02:
        for i in (1, 2, 3):
            if len(found[f"e{i}_continuous"]) == 1:
                ct = found[f"e{i}_continuous"][0]
                n1_matches = [r for r in ct.findall("WwiseRTPC") if is_accel02_n1_rtpc(r, i)]
                n1_any = [
                    r for r in ct.findall("WwiseRTPC")
                    if r.attrib.get("SimVar") == "TURB ENG N1"
                    or r.attrib.get("RTPCName", "").startswith("SIMVAR_TURB_ENG_N1_")
                ]
                if len(n1_matches) != 1 or len(n1_any) != 1:
                    report.errors.append(
                        f"e{i}_continuous: ACCEL-02 requires exact 1 <WwiseRTPC SimVar='TURB ENG N1' "
                        f"Units='PERCENT' Index='{i}' RTPCName='SIMVAR_TURB_ENG_N1_{i}'/>"
                    )

    # Detect optional DOOR-01 cockpit door RTPC on inside Wwise events
    inside_keys = [
        f"e{i}_{kind}" for i in (1, 2, 3) for kind in ("starter", "ignition", "shutdown", "continuous")
    ] + ["apu_inside"] + (["gpu_v4_inside", "gpu_v4_ramp_up_inside", "gpu_v4_ramp_down_inside"] if has_gpu_v4 else [])
    has_door01 = any(
        any(r.attrib.get("LocalVar") == DOOR01_LVAR or r.attrib.get("RTPCName") == DOOR01_GP
            for r in found[k][0].findall("WwiseRTPC"))
        for k in inside_keys
        if len(found[k]) == 1
    )
    if has_door01:
        for k in inside_keys:
            if len(found[k]) == 1:
                el = found[k][0]
                d_matches = [r for r in el.findall("WwiseRTPC") if is_door01_rtpc(r)]
                d_any = [
                    r for r in el.findall("WwiseRTPC")
                    if r.attrib.get("LocalVar") == DOOR01_LVAR or r.attrib.get("RTPCName") == DOOR01_GP
                ]
                if len(d_matches) != 1 or len(d_any) != 1:
                    report.errors.append(
                        f"{k}: DOOR-01 requires exact 1 <WwiseRTPC LocalVar='{DOOR01_LVAR}' RTPCName='{DOOR01_GP}'/>"
                    )
        if has_gpu_v4:
            for gk in ("gpu_v4_outside", "gpu_v4_ramp_up_outside", "gpu_v4_ramp_down_outside"):
                if len(found[gk]) == 1:
                    if any(r.attrib.get("RTPCName") == DOOR01_GP for r in found[gk][0].findall("WwiseRTPC")):
                        report.errors.append(f"{gk}: outside GPU event must NOT carry {DOOR01_GP}")

    # 4. Validate E2 and E3 Inside by exact analogy with E1 (E1 itself is checked by baseline invariance)
    for i in (2, 3):
        if len(found[f"e{i}_starter"]) == 1:
            st = found[f"e{i}_starter"][0]
            if "FileName" in st.attrib or st.find("VolumeCurve") is not None:
                report.errors.append(f"e{i}_starter: contains legacy FileName or VolumeCurve")
            if st.attrib.get("CustomSuffix") != "inside":
                report.errors.append(f"e{i}_starter: expected CustomSuffix='inside', got {st.attrib.get('CustomSuffix')!r}")
            validate_rtpcs(st, {"D30KU_T154SND_ENG_MIX", f"SIMVAR_TURB_ENG_N2_{i}"}, report, f"e{i}_starter")

        if len(found[f"e{i}_ignition"]) == 1:
            ig = found[f"e{i}_ignition"][0]
            if "FileName" in ig.attrib or ig.find("VolumeCurve") is not None:
                report.errors.append(f"e{i}_ignition: contains legacy FileName or VolumeCurve")
            if ig.attrib.get("StateFrom") != "Start" or ig.attrib.get("StateTo") != "On":
                report.errors.append(f"e{i}_ignition: expected StateFrom='Start' StateTo='On'")
            if ig.attrib.get("EngineIndex") != str(i):
                report.errors.append(f"e{i}_ignition: expected EngineIndex='{i}'")
            validate_rtpcs(ig, {"D30KU_T154SND_MASTER_CUT", f"SIMVAR_TURB_ENG_N2_{i}"}, report, f"e{i}_ignition")

        if len(found[f"e{i}_shutdown"]) == 1:
            sh = found[f"e{i}_shutdown"][0]
            if "FileName" in sh.attrib or sh.find("VolumeCurve") is not None:
                report.errors.append(f"e{i}_shutdown: contains legacy FileName or VolumeCurve")
            if sh.attrib.get("StateFrom") != "On" or sh.attrib.get("StateTo") != "Off":
                report.errors.append(f"e{i}_shutdown: expected StateFrom='On' StateTo='Off'")
            if sh.attrib.get("EngineIndex") != str(i):
                report.errors.append(f"e{i}_shutdown: expected EngineIndex='{i}'")
            validate_rtpcs(sh, {"D30KU_T154SND_MASTER_CUT"}, report, f"e{i}_shutdown")

        if len(found[f"e{i}_continuous"]) == 1:
            ct = found[f"e{i}_continuous"][0]
            if "FileName" in ct.attrib or ct.find("VolumeCurve") is not None or ct.find("PitchCurve") is not None:
                report.errors.append(f"e{i}_continuous: contains legacy FileName, VolumeCurve or PitchCurve")
            if ct.attrib.get("LocalVar") != f"T154SND_e{i}_int_G" or ct.attrib.get("ViewPoint") != "Inside":
                report.errors.append(f"e{i}_continuous: expected LocalVar='T154SND_e{i}_int_G' ViewPoint='Inside'")
            rng = ct.find("Range")
            if rng is None or rng.attrib.get("LowerBound") != "0.0005":
                report.errors.append(f"e{i}_continuous: missing <Range LowerBound='0.0005' .../>")
            req = ct.find("Requires")
            if req is None or req.attrib.get("SimVar") != f"TURB ENG N2:{i}" or req.find("Range") is None:
                report.errors.append(f"e{i}_continuous: missing <Requires SimVar='TURB ENG N2:{i}'> with <Range>")
            req_rtpcs = {f"SIMVAR_TURB_ENG_N2_{i}", f"D30KU_T154SND_E{i}_INT_G", "D30KU_T154SND_MASTER_CUT"}
            if has_accel02:
                req_rtpcs.add(f"SIMVAR_TURB_ENG_N1_{i}")
            validate_rtpcs(
                ct,
                req_rtpcs,
                report,
                f"e{i}_continuous",
            )

    # 5. Validate APU Inside (single event with RPM RTPC)
    apu_event_full: Optional[str] = None
    apu_rpm_rtpc: Optional[str] = None
    if len(found["apu_inside"]) == 1:
        apu = found["apu_inside"][0]
        apu_ev = apu.attrib.get("WwiseEvent", "").strip()
        if not apu_ev or apu_ev == "custom_misc_sound_03" or not EVENT_RE.match(apu_ev):
            report.errors.append(f"apu_inside: invalid/legacy WwiseEvent={apu_ev!r}")
        else:
            apu_event_full = f"Play_{BANK_NAME}_{apu_ev}"
        if "FileName" in apu.attrib or apu.find("VolumeCurve") is not None or apu.find("PitchCurve") is not None:
            report.errors.append("apu_inside: contains legacy FileName, VolumeCurve or PitchCurve")
        if apu.attrib.get("Continuous", "").lower() != "true":
            report.errors.append("apu_inside: expected Continuous='true'")
        rng = apu.find("Range")
        if rng is None or rng.attrib.get("LowerBound") != "0.5" or rng.attrib.get("UpperBound") != "1.5":
            report.errors.append("apu_inside: expected <Range LowerBound='0.5' UpperBound='1.5'/>")
        var_map = validate_rtpcs(apu, set(), report, "apu_inside")
        if APU_RPM_LVAR not in var_map:
            report.errors.append(f"apu_inside: missing <WwiseRTPC LocalVar='{APU_RPM_LVAR}' RTPCName='...'/>")
        else:
            apu_rpm_rtpc = var_map[APU_RPM_LVAR]
            report.info.append(f"APU Inside OK: event={apu_event_full}, RPM RTPC={apu_rpm_rtpc}")

    # 5b. Validate optional 3D coordinates on GPU V4 Inside (SPACE-02)
    if has_gpu_v4:
        for gk in ("gpu_v4_inside", "gpu_v4_ramp_up_inside", "gpu_v4_ramp_down_inside"):
            if len(found[gk]) == 1:
                el = found[gk][0]
                pos_keys = [k for k in ("PositionX", "PositionY", "PositionZ") if k in el.attrib]
                if pos_keys and len(pos_keys) != 3:
                    report.errors.append(f"{gk}: partial 3D coordinates {pos_keys} (expected all 3 PositionX/Y/Z)")
                elif len(pos_keys) == 3:
                    for pk in pos_keys:
                        try:
                            val = float(el.attrib[pk])
                            if not (-100.0 <= val <= 100.0):
                                report.errors.append(f"{gk}: out-of-range {pk}={val}")
                        except ValueError:
                            report.errors.append(f"{gk}: non-numeric {pk}={el.attrib[pk]!r}")

    # 6. Validate PCK (13/19 events + all RTPCs + BKHD 145 + no Master Audio Bus)
    pck_files = sorted(p for p in test_dir.iterdir() if p.is_file() and p.name.lower().endswith(".pck"))
    expected_pck = f"{BANK_NAME}.PC.PCK"
    matched = [p for p in pck_files if p.name == expected_pck]
    if len(matched) != 1:
        report.errors.append(f"Expected exact '{expected_pck}' in {test_dir}, found {[p.name for p in pck_files]}")
    elif apu_event_full and apu_rpm_rtpc:
        inspect_pck(
            matched[0],
            ENGINE_EVENTS + [apu_event_full] + (GPU_V4_EVENTS if has_gpu_v4 else []),
            ENGINE_GPS + [apu_rpm_rtpc] + (GPU_V4_GPS if has_gpu_v4 else []) + (ACCEL02_GPS if has_accel02 else []) + ([DOOR01_GP] if has_door01 else []),
            report,
        )
    extras = [p.name for p in pck_files if p.name != expected_pck]
    if extras:
        report.errors.append(f"Unexpected extra PCK files: {extras}")

    # 7. Strict invariance vs WWISE-02 baseline (E1 Inside + APU Outside + all other non-target entries)
    base_secs = [c for c in list(base_root) if c.tag != "WwisePackages"]
    cand_secs = [c for c in list(cand_root) if c.tag != "WwisePackages"]
    if len(base_secs) != len(cand_secs):
        report.errors.append(f"Section count changed: {len(base_secs)} vs {len(cand_secs)}")
        return report

    new_w3_keys = {
        f"e{i}_{kind}"
        for i in (2, 3)
        for kind in ("starter", "ignition", "shutdown", "continuous")
    } | {"apu_inside"} | (set(GPU_V4_XML_EVENTS.keys()) if has_gpu_v4 else set())

    preserved = 0
    e1_preserved = 0
    for bs, cs in zip(base_secs, cand_secs):
        if bs.tag != cs.tag or bs.attrib != cs.attrib:
            report.errors.append(f"Section mismatch: <{bs.tag}> vs <{cs.tag}>")
            continue
        b_keep = [e for e in list(bs) if not is_legacy_w3_replaced(e) and not (has_gpu_v4 and is_legacy_gpu_entry(e))]
        c_keep = [
            e
            for e in list(cs)
            if not is_legacy_w3_replaced(e)
            and not (has_gpu_v4 and is_legacy_gpu_entry(e))
            and classify_wwise_entry(cs.tag, e) not in new_w3_keys
        ]
        if len(b_keep) != len(c_keep):
            report.errors.append(
                f"Section <{bs.tag}> invariant count changed: base={len(b_keep)}, cand={len(c_keep)}"
            )
            continue
        for idx, (be, ce) in enumerate(zip(b_keep, c_keep)):
            ce_cmp = ce
            bk = classify_wwise_entry(bs.tag, be)
            if (has_accel02 and bk == "e1_continuous") or (has_door01 and bk in ("e1_starter", "e1_ignition", "e1_shutdown", "e1_continuous")):
                ce_cmp = copy.deepcopy(ce)
                ok_strip = True
                if has_accel02 and bk == "e1_continuous":
                    removed_n1 = 0
                    for child in list(ce_cmp):
                        if is_accel02_n1_rtpc(child, 1):
                            ce_cmp.remove(child)
                            removed_n1 += 1
                    if removed_n1 != 1:
                        ok_strip = False
                if has_door01 and bk in ("e1_starter", "e1_ignition", "e1_shutdown", "e1_continuous"):
                    removed_d = 0
                    for child in list(ce_cmp):
                        if is_door01_rtpc(child):
                            ce_cmp.remove(child)
                            removed_d += 1
                    if removed_d != 1:
                        ok_strip = False
                if not ok_strip:
                    ce_cmp = ce
            if canonical_element(be) != canonical_element(ce_cmp):
                report.errors.append(
                    f"Unintended change vs W2 in <{bs.tag}>[{idx}] "
                    f"(ev={be.attrib.get('WwiseEvent')}, fn={be.attrib.get('FileName', '')})"
                )
                if len(report.errors) >= 15:
                    return report
            else:
                preserved += 1
                k = classify_wwise_entry(bs.tag, be)
                if k and k.startswith("e1_"):
                    e1_preserved += 1

    if e1_preserved != 4:
        report.errors.append(f"Expected 4 unchanged E1 Inside Wwise entries vs W2, verified {e1_preserved}")
    else:
        report.info.append(
            f"Invariance vs W2 OK: {preserved} entries identical (incl. 4 E1 Inside Wwise + APU Outside)"
        )
    return report


def _make_synthetic_w3_xml(w2_root: ET.Element, apu_ev: str = "apu_inside_continuous", apu_rtpc: str = "D30KU_APU_RPM") -> ET.Element:
    root = copy.deepcopy(w2_root)
    for sec in list(root):
        if sec.tag == "WwisePackages":
            continue
        new_children: List[ET.Element] = []
        inserted: Set[str] = set()
        for ch in list(sec):
            if not is_legacy_w3_replaced(ch):
                new_children.append(ch)
                continue
            fn = ch.attrib.get("FileName", "")
            for i, pref in ((2, "d30_e2_center_inside_"), (3, "d30_e3_right_inside_")):
                if not fn.startswith(pref):
                    continue
                if sec.tag == "EngineSoundPresets" and f"e{i}_st" not in inserted:
                    el = ET.Element("Sound", {
                        "WwiseData": "true", "WwiseEvent": "Starter", "EngineIndex": str(i),
                        "Continuous": "false", "ViewPoint": "Inside", "FadeOutType": "2",
                        "FadeOutTime": "0.7", "CustomSuffix": "inside",
                    })
                    ET.SubElement(el, "WwiseRTPC", {"LocalVar": "T154SND_eng_mix", "RTPCName": "D30KU_T154SND_ENG_MIX"})
                    ET.SubElement(el, "WwiseRTPC", {"SimVar": "TURB ENG N2", "Units": "PERCENT", "Index": str(i), "RTPCName": f"SIMVAR_TURB_ENG_N2_{i}"})
                    new_children.append(el)
                    inserted.add(f"e{i}_st")
                elif sec.tag == "EngineSoundTransitions" and fn.endswith("_ignition") and f"e{i}_ig" not in inserted:
                    el = ET.Element("Sound", {
                        "WwiseData": "true", "WwiseEvent": f"eng{i}_combustion_start_inside",
                        "StateFrom": "Start", "StateTo": "On", "EngineIndex": str(i),
                        "Continuous": "false", "ViewPoint": "Inside", "FadeOutType": "2", "FadeOutTime": "1.2",
                    })
                    ET.SubElement(el, "WwiseRTPC", {"LocalVar": "T154SND_master_cut", "RTPCName": "D30KU_T154SND_MASTER_CUT"})
                    ET.SubElement(el, "WwiseRTPC", {"SimVar": "TURB ENG N2", "Units": "PERCENT", "Index": str(i), "RTPCName": f"SIMVAR_TURB_ENG_N2_{i}"})
                    new_children.append(el)
                    inserted.add(f"e{i}_ig")
                elif sec.tag == "EngineSoundTransitions" and fn.endswith("_shutdown") and f"e{i}_sh" not in inserted:
                    el = ET.Element("Sound", {
                        "WwiseData": "true", "WwiseEvent": f"eng{i}_shutdown_inside",
                        "StateFrom": "On", "StateTo": "Off", "EngineIndex": str(i),
                        "Continuous": "false", "ViewPoint": "Inside", "FadeOutType": "2", "FadeOutTime": "0.7",
                    })
                    ET.SubElement(el, "WwiseRTPC", {"LocalVar": "T154SND_master_cut", "RTPCName": "D30KU_T154SND_MASTER_CUT"})
                    new_children.append(el)
                    inserted.add(f"e{i}_sh")
                elif sec.tag == "SimVarSounds" and f"e{i}_ct" not in inserted:
                    px = "0.0" if i == 2 else "3.0"
                    el = ET.Element("Sound", {
                        "WwiseData": "true", "WwiseEvent": f"e{i}_inside_continuous",
                        "LocalVar": f"T154SND_e{i}_int_G", "Continuous": "true", "ViewPoint": "Inside",
                        "PositionX": px, "PositionY": "0.5", "PositionZ": "-13.6",
                        "FadeOutType": "1", "FadeOutTime": "0.5",
                    })
                    ET.SubElement(el, "Range", {"LowerBound": "0.0005", "UpperBound": "10"})
                    req = ET.SubElement(el, "Requires", {"SimVar": f"TURB ENG N2:{i}", "Units": "percent"})
                    ET.SubElement(req, "Range", {"LowerBound": "10", "UpperBound": "120"})
                    ET.SubElement(el, "WwiseRTPC", {"SimVar": "TURB ENG N2", "Units": "PERCENT", "Index": str(i), "RTPCName": f"SIMVAR_TURB_ENG_N2_{i}"})
                    ET.SubElement(el, "WwiseRTPC", {"LocalVar": f"T154SND_e{i}_int_G", "RTPCName": f"D30KU_T154SND_E{i}_INT_G"})
                    ET.SubElement(el, "WwiseRTPC", {"LocalVar": "T154SND_master_cut", "RTPCName": "D30KU_T154SND_MASTER_CUT"})
                    new_children.append(el)
                    inserted.add(f"e{i}_ct")
            if fn == LEGACY_APU_INSIDE_FN and "apu" not in inserted:
                el = ET.Element("Sound", {
                    "WwiseData": "true", "WwiseEvent": apu_ev,
                    "LocalVar": APU_GATE_LVAR, "Continuous": "true", "ViewPoint": "Inside",
                    "PositionX": "0", "PositionY": "0", "PositionZ": "-13.65",
                    "FadeOutType": "1", "FadeOutTime": "0.5",
                })
                ET.SubElement(el, "Range", {"LowerBound": "0.5", "UpperBound": "1.5"})
                ET.SubElement(el, "WwiseRTPC", {"LocalVar": APU_RPM_LVAR, "RTPCName": apu_rtpc})
                new_children.append(el)
                inserted.add("apu")
        sec[:] = new_children
    return root


def _make_synthetic_pck(
    path: Path,
    apu_ev: str = "apu_inside_continuous",
    apu_rtpc: str = "D30KU_APU_RPM",
    omit_name: Optional[str] = None,
    include_master: bool = False,
    extra_names: Optional[List[str]] = None,
) -> None:
    lang_tbl = struct.pack("<I", 0)
    banks_tbl = struct.pack("<I", 1) + b"\x00" * 16
    streams_tbl = struct.pack("<I", 0)
    hdr_sz = 16 + len(lang_tbl) + len(banks_tbl) + len(streams_tbl)
    hdr = b"AKPK" + struct.pack("<IIIII", hdr_sz, 1, len(lang_tbl), len(banks_tbl), len(streams_tbl)) + lang_tbl + banks_tbl + streams_tbl
    all_names = ENGINE_EVENTS + [f"Play_{BANK_NAME}_{apu_ev}"] + ENGINE_GPS + [apu_rtpc] + (extra_names or [])
    ids = [fnv1_32(n) for n in all_names if n != omit_name]
    if include_master:
        ids.append(fnv1_32("Master Audio Bus"))
    body = b"BKHD" + struct.pack("<II", 12, 145) + b"\x00" * 8 + b"".join(struct.pack("<I", x) for x in ids)
    path.write_bytes(hdr + body)


def run_self_test(baseline_xml: Path) -> int:
    print("=== wwise03_check.py SELF-TEST (temp directories only) ===")
    if not baseline_xml.is_file():
        raise FileNotFoundError(f"W2 baseline not found: {baseline_xml}")
    base_sha = sha256_file(baseline_xml)
    if base_sha != DEFAULT_W2_SHA256:
        raise ValueError(f"W2 baseline SHA256 mismatch: {base_sha} != {DEFAULT_W2_SHA256}")
    w2_root = ET.parse(baseline_xml).getroot()
    w3_root = _make_synthetic_w3_xml(w2_root)

    failures = 0
    with tempfile.TemporaryDirectory(prefix="wwise03_check_test_") as tmp:
        tp = Path(tmp)

        def run_case(name: str, expect_ok: bool, fn) -> None:
            nonlocal failures
            cd = tp / name
            cd.mkdir(parents=True, exist_ok=True)
            fn(cd)
            rep = validate_wwise03(cd, baseline_xml, DEFAULT_W2_SHA256)
            ok = rep.ok == expect_ok
            tag = "PASS" if ok else "FAIL"
            msg = (rep.info[-1] if rep.ok else rep.errors[0]) if (rep.info or rep.errors) else ""
            print(f"  [{tag}] {name:28s} (expect_ok={str(expect_ok):5s}, got={str(rep.ok):5s}) | {msg}")
            if not ok:
                failures += 1

        def write_xml(d: Path, r: ET.Element) -> None:
            ET.ElementTree(r).write(d / "sound.xml", encoding="utf-8", xml_declaration=True)

        def case_valid(d: Path) -> None:
            write_xml(d, w3_root)
            _make_synthetic_pck(d / f"{BANK_NAME}.PC.PCK")

        def case_mutated_e1(d: Path) -> None:
            r = copy.deepcopy(w3_root)
            for s in r.iter("Sound"):
                if s.attrib.get("WwiseEvent") == "e1_inside_continuous":
                    s.attrib["FadeOutTime"] = "0.9"
                    break
            write_xml(d, r)
            _make_synthetic_pck(d / f"{BANK_NAME}.PC.PCK")

        def case_legacy_e2_leftover(d: Path) -> None:
            r = copy.deepcopy(w3_root)
            ET.SubElement(r.find("SimVarSounds"), "Sound", {"WwiseData": "false", "FileName": "d30_e2_center_inside_extra"})
            write_xml(d, r)
            _make_synthetic_pck(d / f"{BANK_NAME}.PC.PCK")

        def case_mutated_apu_outside(d: Path) -> None:
            r = copy.deepcopy(w3_root)
            for s in r.iter("Sound"):
                if s.attrib.get("FileName") == "d30_apu_run_outside_rpm":
                    s.attrib["FadeOutTime"] = "1.5"
                    break
            write_xml(d, r)
            _make_synthetic_pck(d / f"{BANK_NAME}.PC.PCK")

        def case_apu_missing_rpm_rtpc(d: Path) -> None:
            r = copy.deepcopy(w3_root)
            for s in r.iter("Sound"):
                if s.attrib.get("LocalVar") == APU_GATE_LVAR:
                    s.remove(s.find("WwiseRTPC"))
                    break
            write_xml(d, r)
            _make_synthetic_pck(d / f"{BANK_NAME}.PC.PCK")

        def case_missing_event_pck(d: Path) -> None:
            write_xml(d, w3_root)
            _make_synthetic_pck(d / f"{BANK_NAME}.PC.PCK", omit_name=f"Play_{BANK_NAME}_apu_inside_continuous")

        def case_master_bus_pck(d: Path) -> None:
            write_xml(d, w3_root)
            _make_synthetic_pck(d / f"{BANK_NAME}.PC.PCK", include_master=True)

        def case_bad_localvar_units(d: Path) -> None:
            r = copy.deepcopy(w3_root)
            for s in r.iter("Sound"):
                if s.attrib.get("WwiseEvent") == "e3_inside_continuous":
                    s.find("WwiseRTPC[@LocalVar]").attrib["Units"] = "number"
                    break
            write_xml(d, r)
            _make_synthetic_pck(d / f"{BANK_NAME}.PC.PCK")

        def case_dup_e2_starter(d: Path) -> None:
            r = copy.deepcopy(w3_root)
            esp = r.find("EngineSoundPresets")
            e2 = [s for s in list(esp) if s.attrib.get("EngineIndex") == "2" and s.attrib.get("ViewPoint") == "Inside"][0]
            esp.append(copy.deepcopy(e2))
            write_xml(d, r)
            _make_synthetic_pck(d / f"{BANK_NAME}.PC.PCK")

        def case_valid_accel02(d: Path) -> None:
            r = copy.deepcopy(w3_root)
            for s in r.iter("Sound"):
                for i in (1, 2, 3):
                    if s.attrib.get("WwiseEvent") == f"e{i}_inside_continuous":
                        ET.SubElement(s, "WwiseRTPC", {
                            "SimVar": "TURB ENG N1", "Units": "PERCENT",
                            "Index": str(i), "RTPCName": f"SIMVAR_TURB_ENG_N1_{i}",
                        })
            write_xml(d, r)
            _make_synthetic_pck(d / f"{BANK_NAME}.PC.PCK", extra_names=ACCEL02_GPS)

        def case_accel02_wrong_n1_idx(d: Path) -> None:
            r = copy.deepcopy(w3_root)
            for s in r.iter("Sound"):
                for i in (1, 2, 3):
                    if s.attrib.get("WwiseEvent") == f"e{i}_inside_continuous":
                        ET.SubElement(s, "WwiseRTPC", {
                            "SimVar": "TURB ENG N1", "Units": "PERCENT",
                            "Index": "2" if i == 1 else str(i), "RTPCName": f"SIMVAR_TURB_ENG_N1_{i}",
                        })
            write_xml(d, r)
            _make_synthetic_pck(d / f"{BANK_NAME}.PC.PCK", extra_names=ACCEL02_GPS)

        def case_valid_door01(d: Path) -> None:
            r = copy.deepcopy(w3_root)
            for s in r.iter("Sound"):
                if s.attrib.get("WwiseData", "").lower() == "true" and s.attrib.get("ViewPoint") == "Inside":
                    ET.SubElement(s, "WwiseRTPC", {"LocalVar": DOOR01_LVAR, "RTPCName": DOOR01_GP})
            write_xml(d, r)
            _make_synthetic_pck(d / f"{BANK_NAME}.PC.PCK", extra_names=[DOOR01_GP])

        def case_door01_partial(d: Path) -> None:
            r = copy.deepcopy(w3_root)
            for s in r.iter("Sound"):
                if s.attrib.get("WwiseEvent") == "e1_inside_continuous":
                    ET.SubElement(s, "WwiseRTPC", {"LocalVar": DOOR01_LVAR, "RTPCName": DOOR01_GP})
            write_xml(d, r)
            _make_synthetic_pck(d / f"{BANK_NAME}.PC.PCK", extra_names=[DOOR01_GP])

        run_case("pos_valid_wwise03", True, case_valid)
        run_case("pos_valid_accel02", True, case_valid_accel02)
        run_case("pos_valid_door01", True, case_valid_door01)
        run_case("neg_mutated_e1", False, case_mutated_e1)
        run_case("neg_accel02_wrong_n1_idx", False, case_accel02_wrong_n1_idx)
        run_case("neg_door01_partial", False, case_door01_partial)
        run_case("neg_legacy_e2_leftover", False, case_legacy_e2_leftover)
        run_case("neg_mutated_apu_outside", False, case_mutated_apu_outside)
        run_case("neg_apu_missing_rpm_rtpc", False, case_apu_missing_rpm_rtpc)
        run_case("neg_missing_event_pck", False, case_missing_event_pck)
        run_case("neg_master_bus_pck", False, case_master_bus_pck)
        run_case("neg_bad_localvar_units", False, case_bad_localvar_units)
        run_case("neg_dup_e2_starter", False, case_dup_e2_starter)

    print(f"SELF-TEST RESULT: {'ALL PASS (13/13)' if failures == 0 else f'FAILURES={failures}'}")
    return 0 if failures == 0 else 1


def main() -> int:
    ap = argparse.ArgumentParser(description="Read-only WWISE-03 PCK + sound.xml validator against WWISE-02 baseline")
    ap.add_argument("--baseline", type=Path, default=DEFAULT_BASELINE, help="Path to WWISE-02 baseline sound.xml")
    ap.add_argument("--test-dir", type=Path, help="Stage folder containing candidate sound.xml and D30KU_Tu154M.PC.PCK")
    ap.add_argument("--baseline-sha256", default=DEFAULT_W2_SHA256, help="Expected W2 baseline SHA256 (empty to skip)")
    ap.add_argument("--self-test", action="store_true", help="Run positive/negative checks in temp directories")
    args = ap.parse_args()

    if args.self_test:
        return run_self_test(args.baseline)
    if not args.test_dir:
        ap.error("Provide --test-dir <path> or --self-test")

    rep = validate_wwise03(args.test_dir, args.baseline, args.baseline_sha256)
    for line in rep.info:
        print(f"[INFO] {line}")
    for line in rep.warnings:
        print(f"[WARN] {line}")
    for line in rep.errors:
        print(f"[FAIL] {line}")
    print(f"RESULT: {'PASS' if rep.ok else 'FAIL'}")
    return 0 if rep.ok else 1


if __name__ == "__main__":
    sys.exit(main())
