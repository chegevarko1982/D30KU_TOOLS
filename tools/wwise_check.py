#!/usr/bin/env python3
"""Standalone read-only validator for MSFS 2024 WWISE-01 pilot (E1 Inside Starter).

Validates a candidate test folder containing `sound.xml` and `<MainPackage>.PC.PCK`
against the APU20 baseline `sound.xml` (`e0e4cbaf...`), without modifying any source
project files or interacting with the simulator.

Usage:
  python wwise_check.py --test-dir <path> [--baseline <path>] [--expected-bank D30KU_Tu154M]
  python wwise_check.py --self-test [--baseline <path>]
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
from typing import List, Optional, Tuple

DEFAULT_BASELINE = (
    Path(__file__).resolve().parents[1]
    / "Tu154M-v0.5.5-Full"
    / "SDK-Dev"
    / "SDKProject"
    / "PackageSources"
    / "Audio"
    / "sound.xml"
)
DEFAULT_BASELINE_SHA_PREFIX = "e0e4cbaf7d8a05e26bb3b88d59ebe71e6a656d50dd05ff0c5624eab2b0d7a6f4"
BANK_NAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9]*_[A-Za-z0-9_]+$")
SUFFIX_RE = re.compile(r"^[A-Za-z0-9_]+$")


@dataclass
class CheckReport:
    errors: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    info: List[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def is_e1_inside_starter(sec_tag: str, elem: ET.Element) -> bool:
    return (
        sec_tag == "EngineSoundPresets"
        and elem.tag == "Sound"
        and elem.attrib.get("WwiseEvent") == "Starter"
        and elem.attrib.get("EngineIndex") == "1"
        and elem.attrib.get("ViewPoint") == "Inside"
    )


def canonical_element(elem: ET.Element) -> Tuple:
    """Order-preserving structural signature for exact XML comparison."""
    text = (elem.text or "").strip()
    attrs = tuple(sorted(elem.attrib.items()))
    children = tuple(canonical_element(c) for c in list(elem))
    return (elem.tag, attrs, text, children)


def inspect_pck(pck_path: Path, report: CheckReport) -> None:
    if not pck_path.is_file():
        report.errors.append(f"PCK missing: {pck_path}")
        return
    data = pck_path.read_bytes()
    size = len(data)
    if size < 24:
        report.errors.append(f"PCK too small ({size} bytes < 24): {pck_path.name}")
        return
    if data[:4] != b"AKPK":
        report.errors.append(
            f"PCK invalid magic {data[:4]!r} (expected b'AKPK'): {pck_path.name}"
        )
        return
    header_size, endian_flag, lang_sz, banks_sz, streams_sz = struct.unpack(
        "<IIIII", data[4:24]
    )
    if endian_flag != 1:
        report.errors.append(
            f"PCK unexpected endian flag {endian_flag} (expected 1 for PC little-endian)"
        )
        return
    if header_size < 16 or (8 + header_size) > size:
        report.errors.append(
            f"PCK invalid header_size={header_size} for file size={size}"
        )
        return
    if banks_sz == 0:
        report.errors.append("PCK banks_table_size is 0 (no SoundBank entries declared)")
    bkhd_pos = data.find(b"BKHD")
    if bkhd_pos == -1 or bkhd_pos + 12 > size:
        report.errors.append("PCK does not contain an embedded SoundBank chunk (BKHD)")
    else:
        bkhd_len, bkhd_ver = struct.unpack("<II", data[bkhd_pos + 4 : bkhd_pos + 12])
        report.info.append(
            f"PCK OK: {pck_path.name} ({size} B, AKPK hdr={header_size}, "
            f"banks_tbl={banks_sz}, BKHD@0x{bkhd_pos:X} len={bkhd_len} ver={bkhd_ver})"
        )


def validate_pilot(
    test_dir: Path,
    baseline_xml: Path,
    baseline_sha_prefix: str = DEFAULT_BASELINE_SHA_PREFIX,
    expected_bank: Optional[str] = None,
) -> CheckReport:
    report = CheckReport()
    cand_xml = test_dir / "sound.xml"

    if not baseline_xml.is_file():
        report.errors.append(f"Baseline XML not found: {baseline_xml}")
        return report
    base_sha = sha256_file(baseline_xml)
    if baseline_sha_prefix and not base_sha.startswith(baseline_sha_prefix.lower()):
        report.errors.append(
            f"Baseline SHA256 mismatch: got {base_sha[:12]}..., "
            f"expected prefix {baseline_sha_prefix}"
        )
        return report
    report.info.append(f"Baseline XML OK: {baseline_xml.name} (SHA256 {base_sha[:12]}...)")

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
        report.errors.append(f"Candidate sound.xml parse error: {exc}")
        return report

    if cand_root.tag != "SoundInfo":
        report.errors.append(f"Candidate root tag is <{cand_root.tag}>, expected <SoundInfo>")
        return report

    # 1. Validate <WwisePackages> and <MainPackage>
    ww_pkgs = [c for c in list(cand_root) if c.tag == "WwisePackages"]
    if len(ww_pkgs) != 1:
        report.errors.append(
            f"Expected exactly 1 <WwisePackages> in <SoundInfo>, found {len(ww_pkgs)}"
        )
        bank_name = None
    else:
        mains = [c for c in list(ww_pkgs[0]) if c.tag == "MainPackage"]
        if len(mains) != 1:
            report.errors.append(
                f"Expected exactly 1 <MainPackage> in <WwisePackages>, found {len(mains)}"
            )
            bank_name = None
        else:
            bank_name = mains[0].attrib.get("Name", "").strip()
            if not bank_name or not BANK_NAME_RE.match(bank_name):
                report.errors.append(
                    f"Invalid MainPackage Name '{bank_name}' (expected <Company>_<Aircraft>)"
                )
            elif expected_bank and bank_name != expected_bank:
                report.errors.append(
                    f"MainPackage Name '{bank_name}' != expected '{expected_bank}'"
                )
            else:
                report.info.append(f"MainPackage Name OK: {bank_name}")

    # 2. Check PCK files in test_dir
    pck_files = sorted(
        p for p in test_dir.iterdir() if p.is_file() and p.name.lower().endswith(".pck")
    )
    if bank_name:
        expected_pck_name = f"{bank_name}.PC.PCK"
        matched = [p for p in pck_files if p.name.lower() == expected_pck_name.lower()]
        if len(matched) != 1:
            found_names = [p.name for p in pck_files]
            report.errors.append(
                f"Expected PCK '{expected_pck_name}' in {test_dir}, found: {found_names}"
            )
        else:
            if matched[0].name != expected_pck_name:
                report.warnings.append(
                    f"PCK case differs: '{matched[0].name}' vs '{expected_pck_name}'"
                )
            inspect_pck(matched[0], report)
        extras = [p.name for p in pck_files if p.name.lower() != expected_pck_name.lower()]
        if extras:
            report.errors.append(f"Unexpected extra PCK file(s) in test_dir: {extras}")

    # 3. Validate E1 Inside Starter uniqueness & Wwise contract
    esp_list = [c for c in list(cand_root) if c.tag == "EngineSoundPresets"]
    if len(esp_list) != 1:
        report.errors.append(
            f"Expected exactly 1 <EngineSoundPresets>, found {len(esp_list)}"
        )
    else:
        esp = esp_list[0]
        e1_inside = [s for s in list(esp) if is_e1_inside_starter("EngineSoundPresets", s)]
        if len(e1_inside) != 1:
            report.errors.append(
                f"Expected exactly 1 E1 Inside Starter, found {len(e1_inside)}"
            )
        else:
            target = e1_inside[0]
            if target.attrib.get("WwiseData", "").lower() != "true":
                report.errors.append(
                    f"E1 Inside Starter must have WwiseData='true' (got {target.attrib.get('WwiseData')!r})"
                )
            if "FileName" in target.attrib:
                report.errors.append(
                    "E1 Inside Starter still has legacy FileName attribute with WwiseData='true'"
                )
            if target.find("VolumeCurve") is not None:
                report.errors.append(
                    "E1 Inside Starter still has legacy <VolumeCurve> with WwiseData='true'"
                )
            suffix = target.attrib.get("CustomSuffix", "").strip()
            if not suffix or not SUFFIX_RE.match(suffix):
                report.errors.append(
                    f"E1 Inside Starter has missing/invalid CustomSuffix: {suffix!r}"
                )
            elif bank_name:
                report.info.append(
                    f"Expected Wwise Event: Play_{bank_name}_eng1_starter_{suffix}"
                )

            rtpcs = target.findall("WwiseRTPC")
            has_eng_mix = False
            for r in rtpcs:
                lv = r.attrib.get("LocalVar")
                sv = r.attrib.get("SimVar")
                rname = r.attrib.get("RTPCName", "").strip()
                if not rname:
                    report.errors.append("WwiseRTPC missing RTPCName")
                if lv and sv:
                    report.errors.append("WwiseRTPC cannot specify both LocalVar and SimVar")
                if lv:
                    if "Units" in r.attrib or "Index" in r.attrib:
                        report.errors.append(
                            f"WwiseRTPC LocalVar='{lv}' must not specify Units or Index"
                        )
                    if lv == "T154SND_eng_mix":
                        has_eng_mix = True
                elif sv:
                    if "Units" not in r.attrib:
                        report.errors.append(f"WwiseRTPC SimVar='{sv}' missing Units")
                else:
                    report.errors.append("WwiseRTPC missing both LocalVar and SimVar")
            if not has_eng_mix:
                report.errors.append(
                    "E1 Inside Starter missing <WwiseRTPC LocalVar='T154SND_eng_mix' .../>"
                )

        # Check for any duplicate E1 Starter keys (ViewPoint + CustomSuffix)
        e1_keys = []
        for s in list(esp):
            if (
                s.tag == "Sound"
                and s.attrib.get("WwiseEvent") == "Starter"
                and s.attrib.get("EngineIndex") == "1"
            ):
                key = (s.attrib.get("ViewPoint", ""), s.attrib.get("CustomSuffix", ""))
                if key in e1_keys:
                    report.errors.append(f"Duplicate E1 Starter entry: {key}")
                e1_keys.append(key)

    # 4. Strict invariance of all other sections and <Sound> entries vs baseline
    base_secs = [c for c in list(base_root) if c.tag != "WwisePackages"]
    cand_secs = [c for c in list(cand_root) if c.tag != "WwisePackages"]

    if len(base_secs) != len(cand_secs):
        report.errors.append(
            f"Top-level section count changed: baseline={len(base_secs)}, candidate={len(cand_secs)}"
        )
        return report

    preserved_count = 0
    for bs, cs in zip(base_secs, cand_secs):
        if bs.tag != cs.tag or bs.attrib != cs.attrib:
            report.errors.append(
                f"Section mismatch: baseline <{bs.tag} {bs.attrib}> vs candidate <{cs.tag} {cs.attrib}>"
            )
            continue
        b_children = [e for e in list(bs) if not is_e1_inside_starter(bs.tag, e)]
        c_children = [e for e in list(cs) if not is_e1_inside_starter(cs.tag, e)]
        if len(b_children) != len(c_children):
            report.errors.append(
                f"Section <{bs.tag}> non-target sound count changed: "
                f"baseline={len(b_children)}, candidate={len(c_children)}"
            )
            continue
        for idx, (be, ce) in enumerate(zip(b_children, c_children)):
            if canonical_element(be) != canonical_element(ce):
                ev = be.attrib.get("WwiseEvent", be.tag)
                fn = be.attrib.get("FileName", "")
                report.errors.append(
                    f"Unintended change in <{bs.tag}>[{idx}] (ev={ev}, fn={fn})"
                )
                if len(report.errors) >= 15:
                    report.errors.append("...more invariance diffs truncated")
                    return report
            else:
                preserved_count += 1

    report.info.append(
        f"Invariance OK: {preserved_count} non-target sound entries identical to baseline"
    )
    return report


def _make_minimal_pck(path: Path, valid_magic: bool = True, include_bkhd: bool = True) -> None:
    """Create a synthetic AKPK file in a temp directory for self-testing."""
    magic = b"AKPK" if valid_magic else b"NOPE"
    lang_tbl = struct.pack("<I", 0)
    banks_tbl = struct.pack("<I", 1) + b"\x00" * 16
    streams_tbl = struct.pack("<I", 0)
    header_size = 16 + len(lang_tbl) + len(banks_tbl) + len(streams_tbl)
    hdr = (
        magic
        + struct.pack("<IIIII", header_size, 1, len(lang_tbl), len(banks_tbl), len(streams_tbl))
        + lang_tbl
        + banks_tbl
        + streams_tbl
    )
    payload = b"BKHD" + struct.pack("<II", 12, 145) + b"\x00" * 8 if include_bkhd else b"\x00" * 16
    path.write_bytes(hdr + payload)


def _apply_valid_pilot(base_root: ET.Element, bank_name: str = "D30KU_Tu154M") -> ET.Element:
    root = copy.deepcopy(base_root)
    ww = ET.Element("WwisePackages")
    ET.SubElement(ww, "MainPackage", {"Name": bank_name})
    root.insert(0, ww)
    esp = root.find("EngineSoundPresets")
    assert esp is not None
    for i, s in enumerate(list(esp)):
        if is_e1_inside_starter("EngineSoundPresets", s):
            ns = ET.Element(
                "Sound",
                {
                    "WwiseData": "true",
                    "WwiseEvent": "Starter",
                    "EngineIndex": "1",
                    "ViewPoint": "Inside",
                    "Continuous": "false",
                    "FadeOutType": "2",
                    "FadeOutTime": "0.7",
                    "CustomSuffix": "inside",
                },
            )
            ET.SubElement(
                ns,
                "WwiseRTPC",
                {"LocalVar": "T154SND_eng_mix", "RTPCName": "D30KU_T154SND_ENG_MIX"},
            )
            ET.SubElement(
                ns,
                "WwiseRTPC",
                {
                    "SimVar": "TURB ENG N2",
                    "Units": "PERCENT",
                    "Index": "1",
                    "RTPCName": "SIMVAR_TURB_ENG_N2_1",
                },
            )
            esp[i] = ns
            break
    return root


def _make_synthetic_baseline(path: Path) -> None:
    xml_text = """<?xml version='1.0' encoding='utf-8'?>
<SoundInfo Version="1.0">
  <EngineSoundPresets>
    <Sound WwiseData="false" WwiseEvent="Starter" FileName="d30_e1_left_inside_starter" EngineIndex="1" Continuous="false" ViewPoint="Inside" FadeOutType="2" FadeOutTime="0.7" FullScaleDistance="10" CustomSuffix="d30_e1_left_inside_starter">
      <VolumeCurve LocalVar="T154SND_eng_mix"><Point SimValue="0" Output="0" /><Point SimValue="1" Output="56" /></VolumeCurve>
    </Sound>
    <Sound WwiseData="false" WwiseEvent="Starter" FileName="d30_e1_left_outside_starter" EngineIndex="1" Continuous="false" ViewPoint="Outside" FadeOutType="2" FadeOutTime="0.7" FullScaleDistance="60" CustomSuffix="d30_e1_left_outside_starter">
      <VolumeCurve LocalVar="T154SND_eng_mix"><Point SimValue="0" Output="0" /><Point SimValue="1" Output="68" /></VolumeCurve>
    </Sound>
    <Sound WwiseData="false" WwiseEvent="Starter" FileName="d30_e2_center_inside_starter" EngineIndex="2" Continuous="false" ViewPoint="Inside" FadeOutType="2" FadeOutTime="0.7" FullScaleDistance="10" CustomSuffix="d30_e2_center_inside_starter">
      <VolumeCurve LocalVar="T154SND_eng_mix"><Point SimValue="0" Output="0" /><Point SimValue="1" Output="56" /></VolumeCurve>
    </Sound>
  </EngineSoundPresets>
</SoundInfo>
"""
    path.write_text(xml_text, encoding="utf-8")


def run_self_test(baseline_xml: Path) -> int:
    print("=== wwise_check.py SELF-TEST (temp directories only) ===")
    failures = 0
    with tempfile.TemporaryDirectory(prefix="wwise_check_test_") as tmp:
        tmp_path = Path(tmp)
        if baseline_xml.is_file():
            base_path = baseline_xml
            base_sha_pref = DEFAULT_BASELINE_SHA_PREFIX
            print(f"Using real baseline (read-only): {base_path}")
        else:
            base_path = tmp_path / "synthetic_base.xml"
            _make_synthetic_baseline(base_path)
            base_sha_pref = sha256_file(base_path)[:8]
            print(f"Using synthetic baseline: {base_path}")

        base_root = ET.parse(base_path).getroot()

        def run_case(name: str, expect_ok: bool, setup_fn) -> None:
            nonlocal failures
            case_dir = tmp_path / name
            case_dir.mkdir(parents=True, exist_ok=True)
            sha_pref = setup_fn(case_dir)
            rep = validate_pilot(
                case_dir,
                base_path,
                baseline_sha_prefix=sha_pref if sha_pref is not None else base_sha_pref,
                expected_bank="D30KU_Tu154M",
            )
            passed = rep.ok == expect_ok
            status = "PASS" if passed else "FAIL"
            detail = (rep.info[-1] if rep.ok else rep.errors[0]) if (rep.info or rep.errors) else ""
            print(f"  [{status}] {name:28s} (expect_ok={str(expect_ok):5s}, got={str(rep.ok):5s}) | {detail}")
            if not passed:
                failures += 1

        # 1. Positive: valid WWISE-01 pilot
        def case_valid(d: Path):
            ET.ElementTree(_apply_valid_pilot(base_root)).write(d / "sound.xml", encoding="utf-8", xml_declaration=True)
            _make_minimal_pck(d / "D30KU_Tu154M.PC.PCK")

        # 2. Negative: PCK filename mismatch
        def case_bank_mismatch(d: Path):
            ET.ElementTree(_apply_valid_pilot(base_root)).write(d / "sound.xml", encoding="utf-8", xml_declaration=True)
            _make_minimal_pck(d / "Wrong_Bank.PC.PCK")

        # 3. Negative: duplicate E1 Inside Starter
        def case_dup_e1(d: Path):
            r = _apply_valid_pilot(base_root)
            esp = r.find("EngineSoundPresets")
            e1 = [s for s in list(esp) if is_e1_inside_starter("EngineSoundPresets", s)][0]
            esp.append(copy.deepcopy(e1))
            ET.ElementTree(r).write(d / "sound.xml", encoding="utf-8", xml_declaration=True)
            _make_minimal_pck(d / "D30KU_Tu154M.PC.PCK")

        # 4. Negative: unintended edit to another event (E2 Inside Starter)
        def case_mutated_other(d: Path):
            r = _apply_valid_pilot(base_root)
            esp = r.find("EngineSoundPresets")
            for s in list(esp):
                if s.attrib.get("EngineIndex") == "2" and s.attrib.get("ViewPoint") == "Inside":
                    s.attrib["FadeOutTime"] = "0.9"
                    break
            ET.ElementTree(r).write(d / "sound.xml", encoding="utf-8", xml_declaration=True)
            _make_minimal_pck(d / "D30KU_Tu154M.PC.PCK")

        # 5. Negative: bad PCK magic
        def case_bad_pck(d: Path):
            ET.ElementTree(_apply_valid_pilot(base_root)).write(d / "sound.xml", encoding="utf-8", xml_declaration=True)
            _make_minimal_pck(d / "D30KU_Tu154M.PC.PCK", valid_magic=False)

        # 6. Negative: legacy VolumeCurve + Units on LocalVar RTPC
        def case_bad_wwise_attrs(d: Path):
            r = _apply_valid_pilot(base_root)
            esp = r.find("EngineSoundPresets")
            e1 = [s for s in list(esp) if is_e1_inside_starter("EngineSoundPresets", s)][0]
            e1.attrib["FileName"] = "d30_e1_left_inside_starter"
            e1.find("WwiseRTPC").attrib["Units"] = "number"
            ET.ElementTree(r).write(d / "sound.xml", encoding="utf-8", xml_declaration=True)
            _make_minimal_pck(d / "D30KU_Tu154M.PC.PCK")

        # 7. Negative: baseline SHA256 mismatch
        def case_bad_base_sha(d: Path):
            case_valid(d)
            return "deadbeef"

        run_case("pos_valid_pilot", True, case_valid)
        run_case("neg_bank_mismatch", False, case_bank_mismatch)
        run_case("neg_duplicate_e1", False, case_dup_e1)
        run_case("neg_mutated_other_event", False, case_mutated_other)
        run_case("neg_corrupt_pck_magic", False, case_bad_pck)
        run_case("neg_bad_wwise_contract", False, case_bad_wwise_attrs)
        run_case("neg_baseline_sha_mismatch", False, case_bad_base_sha)

    print(f"SELF-TEST RESULT: {'ALL PASS (7/7)' if failures == 0 else f'FAILURES={failures}'}")
    return 0 if failures == 0 else 1


def main() -> int:
    ap = argparse.ArgumentParser(description="Read-only WWISE-01 PCK + sound.xml validator")
    ap.add_argument("--test-dir", type=Path, help="Folder containing candidate sound.xml and <Bank>.PC.PCK")
    ap.add_argument("--baseline", type=Path, default=DEFAULT_BASELINE, help="Baseline APU20 sound.xml path")
    ap.add_argument("--baseline-sha256", default=DEFAULT_BASELINE_SHA_PREFIX, help="Expected baseline SHA256 prefix (empty to skip)")
    ap.add_argument("--expected-bank", default=None, help="Optional expected MainPackage Name (e.g. D30KU_Tu154M)")
    ap.add_argument("--self-test", action="store_true", help="Run positive and negative checks on temporary files")
    args = ap.parse_args()

    if args.self_test:
        return run_self_test(args.baseline)

    if not args.test_dir:
        ap.error("Provide --test-dir <path> or --self-test")

    rep = validate_pilot(args.test_dir, args.baseline, args.baseline_sha256, args.expected_bank)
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
