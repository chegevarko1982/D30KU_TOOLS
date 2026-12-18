#!/usr/bin/env python3
"""Standalone read-only validator for WWISE-02 (Full E1 Inside Suite).

Validates a candidate folder containing `sound.xml` and `D30KU_Tu154M.PC.PCK`
against the immutable APU20 baseline `e0e4cbaf...`, without modifying any source
project files or interacting with the simulator.

Usage:
  python wwise02_check.py --test-dir <path> [--baseline <path>]
  python wwise02_check.py --self-test [--baseline <path>]
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import struct
import sys
import tempfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

DEFAULT_BASELINE = (
    Path(__file__).resolve().parent
    / "Tu154M-v0.5.5-Full"
    / "SDK-Dev"
    / "SDKProject"
    / "Baseline"
    / "before_wwise01_e0e4cbaf.xml"
)
DEFAULT_BASELINE_SHA_PREFIX = "e0e4cbaf7d8a05e26bb3b88d59ebe71e6a656d50dd05ff0c5624eab2b0d7a6f4"
BANK_NAME = "D30KU_Tu154M"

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


def is_legacy_e1_inside(elem: ET.Element) -> bool:
    return elem.tag == "Sound" and elem.attrib.get("FileName", "").startswith("d30_e1_left_inside_")


def is_wwise02_target(sec_tag: str, elem: ET.Element) -> bool:
    if elem.tag != "Sound" or elem.attrib.get("WwiseData", "").lower() != "true":
        return False
    ev = elem.attrib.get("WwiseEvent", "")
    if sec_tag == "EngineSoundPresets":
        return (
            ev == "Starter"
            and elem.attrib.get("EngineIndex") == "1"
            and elem.attrib.get("ViewPoint") == "Inside"
        )
    if sec_tag == "EngineSoundTransitions":
        return ev in ("eng1_combustion_start_inside", "eng1_shutdown_inside")
    if sec_tag == "SimVarSounds":
        return ev == "e1_inside_continuous"
    return False


def inspect_pck(pck_path: Path, report: CheckReport) -> None:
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

    for name in EXPECTED_EVENTS + EXPECTED_GPS:
        hid = fnv1_32(name)
        if struct.pack("<I", hid) not in data:
            report.errors.append(f"PCK missing FNV-1 ID {hid} for {name}")
    master_id = fnv1_32("Master Audio Bus")
    if struct.pack("<I", master_id) in data:
        report.errors.append(f"PCK contains forbidden Master Audio Bus ID {master_id}")

    if not any("PCK" in e for e in report.errors):
        report.info.append(
            f"PCK OK: {pck_path.name} ({size} B, AKPK hdr={header_size}, "
            f"BKHD ver={bkhd_ver}, 4 Events + 4 RTPCs verified)"
        )


def validate_rtpcs(elem: ET.Element, required_rtpcs: Set[str], report: CheckReport, label: str) -> None:
    rtpcs = elem.findall("WwiseRTPC")
    seen: Set[str] = set()
    for r in rtpcs:
        lv = r.attrib.get("LocalVar")
        sv = r.attrib.get("SimVar")
        rname = r.attrib.get("RTPCName", "").strip()
        if not rname:
            report.errors.append(f"{label}: WwiseRTPC missing RTPCName")
        else:
            seen.add(rname)
        if lv and sv:
            report.errors.append(f"{label}: WwiseRTPC specifies both LocalVar and SimVar")
        elif lv:
            if "Units" in r.attrib or "Index" in r.attrib:
                report.errors.append(f"{label}: LocalVar='{lv}' must not specify Units or Index")
        elif sv:
            if "Units" not in r.attrib:
                report.errors.append(f"{label}: SimVar='{sv}' missing Units")
        else:
            report.errors.append(f"{label}: WwiseRTPC missing LocalVar and SimVar")
    missing = required_rtpcs - seen
    if missing:
        report.errors.append(f"{label}: missing required RTPC(s): {sorted(missing)}")


def validate_wwise02(
    test_dir: Path,
    baseline_xml: Path,
    baseline_sha_prefix: str = DEFAULT_BASELINE_SHA_PREFIX,
) -> CheckReport:
    report = CheckReport()
    cand_xml = test_dir / "sound.xml"

    if not baseline_xml.is_file():
        report.errors.append(f"Baseline XML not found: {baseline_xml}")
        return report
    base_sha = sha256_file(baseline_xml)
    if baseline_sha_prefix and not base_sha.lower().startswith(baseline_sha_prefix.lower()):
        report.errors.append(
            f"Baseline SHA256 mismatch: got {base_sha[:12]}..., expected {baseline_sha_prefix[:12]}..."
        )
        return report
    report.info.append(f"Baseline XML OK: {baseline_xml.name} ({base_sha[:12]}...)")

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

    # 2. PCK files
    pck_files = sorted(p for p in test_dir.iterdir() if p.is_file() and p.name.lower().endswith(".pck"))
    expected_pck = f"{BANK_NAME}.PC.PCK"
    matched = [p for p in pck_files if p.name == expected_pck]
    if len(matched) != 1:
        report.errors.append(f"Expected exact '{expected_pck}' in {test_dir}, found {[p.name for p in pck_files]}")
    else:
        inspect_pck(matched[0], report)
    extras = [p.name for p in pck_files if p.name != expected_pck]
    if extras:
        report.errors.append(f"Unexpected extra PCK files: {extras}")

    # 3. Ensure 0 legacy d30_e1_left_inside_* remain
    stray = [
        ch.attrib.get("FileName")
        for sec in cand_root
        for ch in sec
        if is_legacy_e1_inside(ch)
    ]
    if stray:
        report.errors.append(f"Legacy E1 Inside entries still present: {stray[:5]}")
    else:
        report.info.append("Legacy E1 Inside check OK: 0 remaining")

    # 4. Validate the 4 WWISE-02 targets
    found_targets: Dict[str, List[ET.Element]] = {
        "starter": [],
        "ignition": [],
        "shutdown": [],
        "continuous": [],
    }
    for sec in cand_root:
        for ch in sec:
            if not is_wwise02_target(sec.tag, ch):
                continue
            ev = ch.attrib.get("WwiseEvent", "")
            if sec.tag == "EngineSoundPresets" and ev == "Starter":
                found_targets["starter"].append(ch)
            elif sec.tag == "EngineSoundTransitions" and ev == "eng1_combustion_start_inside":
                found_targets["ignition"].append(ch)
            elif sec.tag == "EngineSoundTransitions" and ev == "eng1_shutdown_inside":
                found_targets["shutdown"].append(ch)
            elif sec.tag == "SimVarSounds" and ev == "e1_inside_continuous":
                found_targets["continuous"].append(ch)

    for key, lst in found_targets.items():
        if len(lst) != 1:
            report.errors.append(f"Expected exactly 1 WWISE-02 '{key}' entry, found {len(lst)}")

    if len(found_targets["starter"]) == 1:
        st = found_targets["starter"][0]
        if "FileName" in st.attrib or st.find("VolumeCurve") is not None:
            report.errors.append("starter: contains legacy FileName or VolumeCurve")
        if st.attrib.get("CustomSuffix") != "inside":
            report.errors.append(f"starter: expected CustomSuffix='inside', got {st.attrib.get('CustomSuffix')!r}")
        validate_rtpcs(st, {"D30KU_T154SND_ENG_MIX", "SIMVAR_TURB_ENG_N2_1"}, report, "starter")

    if len(found_targets["ignition"]) == 1:
        ig = found_targets["ignition"][0]
        if "FileName" in ig.attrib or ig.find("VolumeCurve") is not None:
            report.errors.append("ignition: contains legacy FileName or VolumeCurve")
        if ig.attrib.get("StateFrom") != "Start" or ig.attrib.get("StateTo") != "On":
            report.errors.append("ignition: expected StateFrom='Start' StateTo='On'")
        validate_rtpcs(ig, {"D30KU_T154SND_MASTER_CUT", "SIMVAR_TURB_ENG_N2_1"}, report, "ignition")

    if len(found_targets["shutdown"]) == 1:
        sh = found_targets["shutdown"][0]
        if "FileName" in sh.attrib or sh.find("VolumeCurve") is not None:
            report.errors.append("shutdown: contains legacy FileName or VolumeCurve")
        if sh.attrib.get("StateFrom") != "On" or sh.attrib.get("StateTo") != "Off":
            report.errors.append("shutdown: expected StateFrom='On' StateTo='Off'")
        validate_rtpcs(sh, {"D30KU_T154SND_MASTER_CUT"}, report, "shutdown")

    if len(found_targets["continuous"]) == 1:
        ct = found_targets["continuous"][0]
        if "FileName" in ct.attrib or ct.find("VolumeCurve") is not None or ct.find("PitchCurve") is not None:
            report.errors.append("continuous: contains legacy FileName, VolumeCurve or PitchCurve")
        if ct.attrib.get("LocalVar") != "T154SND_e1_int_G" or ct.attrib.get("ViewPoint") != "Inside":
            report.errors.append("continuous: expected LocalVar='T154SND_e1_int_G' ViewPoint='Inside'")
        rng = ct.find("Range")
        if rng is None or rng.attrib.get("LowerBound") != "0.0005":
            report.errors.append("continuous: missing <Range LowerBound='0.0005' .../>")
        req = ct.find("Requires")
        if req is None or req.attrib.get("SimVar") != "TURB ENG N2:1" or req.find("Range") is None:
            report.errors.append("continuous: missing <Requires SimVar='TURB ENG N2:1'> with <Range>")
        validate_rtpcs(
            ct,
            {"SIMVAR_TURB_ENG_N2_1", "D30KU_T154SND_E1_INT_G", "D30KU_T154SND_MASTER_CUT"},
            report,
            "continuous",
        )

    # 5. Strict invariance of all non-E1-Inside entries (1,886 entries)
    base_secs = [c for c in list(base_root) if c.tag != "WwisePackages"]
    cand_secs = [c for c in list(cand_root) if c.tag != "WwisePackages"]
    if len(base_secs) != len(cand_secs):
        report.errors.append(f"Section count changed: {len(base_secs)} vs {len(cand_secs)}")
        return report

    preserved = 0
    for bs, cs in zip(base_secs, cand_secs):
        if bs.tag != cs.tag or bs.attrib != cs.attrib:
            report.errors.append(f"Section mismatch: <{bs.tag}> vs <{cs.tag}>")
            continue
        b_other = [e for e in list(bs) if not is_legacy_e1_inside(e)]
        c_other = [e for e in list(cs) if not is_wwise02_target(cs.tag, e) and not is_legacy_e1_inside(e)]
        if len(b_other) != len(c_other):
            report.errors.append(
                f"Section <{bs.tag}> non-target count changed: base={len(b_other)}, cand={len(c_other)}"
            )
            continue
        for idx, (be, ce) in enumerate(zip(b_other, c_other)):
            if canonical_element(be) != canonical_element(ce):
                report.errors.append(
                    f"Unintended change in <{bs.tag}>[{idx}] (ev={be.attrib.get('WwiseEvent')}, fn={be.attrib.get('FileName','')})"
                )
                if len(report.errors) >= 15:
                    return report
            else:
                preserved += 1

    report.info.append(f"Invariance OK: {preserved} non-E1-Inside sound entries identical to baseline")
    return report


def _make_synthetic_valid_pck(path: Path, omit_event: Optional[str] = None, include_master: bool = False) -> None:
    lang_tbl = struct.pack("<I", 0)
    banks_tbl = struct.pack("<I", 1) + b"\x00" * 16
    streams_tbl = struct.pack("<I", 0)
    hdr_sz = 16 + len(lang_tbl) + len(banks_tbl) + len(streams_tbl)
    hdr = b"AKPK" + struct.pack("<IIIII", hdr_sz, 1, len(lang_tbl), len(banks_tbl), len(streams_tbl)) + lang_tbl + banks_tbl + streams_tbl
    ids = [fnv1_32(n) for n in (EXPECTED_EVENTS + EXPECTED_GPS) if n != omit_event]
    if include_master:
        ids.append(fnv1_32("Master Audio Bus"))
    body = b"BKHD" + struct.pack("<II", 12, 145) + b"\x00" * 8 + b"".join(struct.pack("<I", x) for x in ids)
    path.write_bytes(hdr + body)


def run_self_test(baseline_xml: Path) -> int:
    import wwise02_build

    print("=== wwise02_check.py SELF-TEST (temp directories only) ===")
    if not baseline_xml.is_file():
        raise FileNotFoundError(f"Real baseline not found: {baseline_xml}")
    base_sha = sha256_file(baseline_xml)
    if base_sha != DEFAULT_BASELINE_SHA_PREFIX:
        raise ValueError(f"Baseline SHA256 mismatch: {base_sha}")

    pilot_bytes = wwise02_build.build_wwise02_xml_bytes(baseline_xml)
    real_pck = Path(__file__).resolve().parent / "WwiseProject" / "GeneratedPCK" / f"{BANK_NAME}.PC.PCK"

    failures = 0
    with tempfile.TemporaryDirectory(prefix="wwise02_check_test_") as tmp:
        tp = Path(tmp)

        def run_case(name: str, expect_ok: bool, fn) -> None:
            nonlocal failures
            cd = tp / name
            cd.mkdir(parents=True, exist_ok=True)
            fn(cd)
            rep = validate_wwise02(cd, baseline_xml, DEFAULT_BASELINE_SHA_PREFIX)
            ok = rep.ok == expect_ok
            tag = "PASS" if ok else "FAIL"
            msg = (rep.info[-1] if rep.ok else rep.errors[0]) if (rep.info or rep.errors) else ""
            print(f"  [{tag}] {name:28s} (expect_ok={str(expect_ok):5s}, got={str(rep.ok):5s}) | {msg}")
            if not ok:
                failures += 1

        def write_pck(d: Path) -> None:
            if real_pck.is_file():
                (d / f"{BANK_NAME}.PC.PCK").write_bytes(real_pck.read_bytes())
            else:
                _make_synthetic_valid_pck(d / f"{BANK_NAME}.PC.PCK")

        def case_valid(d: Path) -> None:
            (d / "sound.xml").write_bytes(pilot_bytes)
            write_pck(d)

        def case_legacy_leftover(d: Path) -> None:
            r = ET.fromstring(pilot_bytes)
            svs = r.find("SimVarSounds")
            assert svs is not None
            ET.SubElement(svs, "Sound", {"WwiseData": "false", "FileName": "d30_e1_left_inside_extra"})
            ET.ElementTree(r).write(d / "sound.xml", encoding="utf-8", xml_declaration=True)
            write_pck(d)

        def case_mutated_e2(d: Path) -> None:
            r = ET.fromstring(pilot_bytes)
            for s in r.iter("Sound"):
                if s.attrib.get("EngineIndex") == "2" and s.attrib.get("ViewPoint") == "Inside":
                    s.attrib["FadeOutTime"] = "9.9"
                    break
            ET.ElementTree(r).write(d / "sound.xml", encoding="utf-8", xml_declaration=True)
            write_pck(d)

        def case_missing_event_pck(d: Path) -> None:
            (d / "sound.xml").write_bytes(pilot_bytes)
            _make_synthetic_valid_pck(d / f"{BANK_NAME}.PC.PCK", omit_event=EXPECTED_EVENTS[-1])

        def case_master_bus_pck(d: Path) -> None:
            (d / "sound.xml").write_bytes(pilot_bytes)
            _make_synthetic_valid_pck(d / f"{BANK_NAME}.PC.PCK", include_master=True)

        def case_bad_localvar_units(d: Path) -> None:
            r = ET.fromstring(pilot_bytes)
            svs = r.find("SimVarSounds")
            assert svs is not None
            for s in svs:
                if s.attrib.get("WwiseEvent") == "e1_inside_continuous":
                    s.find("WwiseRTPC[@LocalVar]").attrib["Units"] = "number"
                    break
            ET.ElementTree(r).write(d / "sound.xml", encoding="utf-8", xml_declaration=True)
            write_pck(d)

        def case_missing_gate(d: Path) -> None:
            r = ET.fromstring(pilot_bytes)
            svs = r.find("SimVarSounds")
            assert svs is not None
            for s in svs:
                if s.attrib.get("WwiseEvent") == "e1_inside_continuous":
                    s.remove(s.find("Requires"))
                    break
            ET.ElementTree(r).write(d / "sound.xml", encoding="utf-8", xml_declaration=True)
            write_pck(d)

        run_case("pos_valid_wwise02", True, case_valid)
        run_case("neg_legacy_e1_leftover", False, case_legacy_leftover)
        run_case("neg_mutated_e2_sound", False, case_mutated_e2)
        run_case("neg_missing_event_in_pck", False, case_missing_event_pck)
        run_case("neg_master_bus_in_pck", False, case_master_bus_pck)
        run_case("neg_bad_localvar_units", False, case_bad_localvar_units)
        run_case("neg_missing_gate", False, case_missing_gate)

    print(f"SELF-TEST RESULT: {'ALL PASS (7/7)' if failures == 0 else f'FAILURES={failures}'}")
    return 0 if failures == 0 else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--test-dir", type=Path, help="Folder containing sound.xml and D30KU_Tu154M.PC.PCK")
    ap.add_argument("--baseline", type=Path, default=DEFAULT_BASELINE, help="APU20 baseline sound.xml")
    ap.add_argument("--baseline-sha256", default=DEFAULT_BASELINE_SHA_PREFIX, help="Expected baseline SHA256 prefix")
    ap.add_argument("--self-test", action="store_true", help="Run self-tests in temp directory")
    args = ap.parse_args()

    if args.self_test:
        return run_self_test(args.baseline)
    if not args.test_dir:
        ap.error("Provide --test-dir <path> or --self-test")

    rep = validate_wwise02(args.test_dir, args.baseline, args.baseline_sha256)
    for line in rep.info:
        print(f"[INFO] {line}")
    for line in rep.warnings:
        print(f"[WARN] {line}")
    for line in rep.errors:
        print(f"[FAIL] {line}")
    print(f"RESULT: {'PASS' if rep.ok else 'FAIL'}")
    return 0 if rep.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
