#!/usr/bin/env python3
"""Stage, apply, restore, and self-test the WWISE-01 pilot (E1 Inside Starter)
in Tu154M-Audio-Dev PackageSources\\Audio without touching C:\\MSFS 2024 SDK,
Packages\\, or Community.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(r"F:\D30KU_TOOLS")
DEV_PROJECT = ROOT / "Tu154M-v0.5.5-Full" / "SDK-Dev" / "SDKProject"
DEFAULT_AUDIO_DIR = DEV_PROJECT / "PackageSources" / "Audio"
DEFAULT_BACKUP = DEV_PROJECT / "Baseline" / "before_wwise01_e0e4cbaf.xml"
DEFAULT_PCK = ROOT / "WwiseProject" / "GeneratedPCK" / "D30KU_Tu154M.PC.PCK"
DEFAULT_STAGE_DIR = ROOT / "WwiseProject" / "PilotStage"

BASELINE_SHA256 = "e0e4cbaf7d8a05e26bb3b88d59ebe71e6a656d50dd05ff0c5624eab2b0d7a6f4"
BANK_NAME = "D30KU_Tu154M"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def is_e1_inside_starter(elem: ET.Element) -> bool:
    return (
        elem.tag == "Sound"
        and elem.attrib.get("WwiseEvent") == "Starter"
        and elem.attrib.get("EngineIndex") == "1"
        and elem.attrib.get("ViewPoint") == "Inside"
    )


def build_pilot_xml_bytes(baseline_xml: Path) -> bytes:
    actual_sha = sha256_file(baseline_xml)
    if actual_sha.lower() != BASELINE_SHA256:
        raise ValueError(
            f"Baseline XML SHA256 mismatch: got {actual_sha}, expected {BASELINE_SHA256}"
        )

    tree = ET.parse(baseline_xml)
    root = tree.getroot()
    if root.tag != "SoundInfo":
        raise ValueError(f"Expected <SoundInfo>, got <{root.tag}>")
    if root.find("WwisePackages") is not None:
        raise ValueError("Baseline XML already contains <WwisePackages>")

    ww = ET.Element("WwisePackages")
    ET.SubElement(ww, "MainPackage", {"Name": BANK_NAME})
    root.insert(0, ww)

    esp = root.find("EngineSoundPresets")
    if esp is None:
        raise ValueError("Missing <EngineSoundPresets> in baseline XML")

    matches = [i for i, ch in enumerate(list(esp)) if is_e1_inside_starter(ch)]
    if len(matches) != 1:
        raise ValueError(f"Expected exactly 1 E1 Inside Starter, found {len(matches)}")

    idx = matches[0]
    pilot_sound = ET.Element(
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
    ET.SubElement(
        pilot_sound,
        "WwiseRTPC",
        {"LocalVar": "T154SND_eng_mix", "RTPCName": "D30KU_T154SND_ENG_MIX"},
    )
    ET.SubElement(
        pilot_sound,
        "WwiseRTPC",
        {
            "SimVar": "TURB ENG N2",
            "Units": "PERCENT",
            "Index": "1",
            "RTPCName": "SIMVAR_TURB_ENG_N2_1",
        },
    )
    esp[idx] = pilot_sound

    ET.indent(root, space="  ")
    with tempfile.NamedTemporaryFile(delete=False) as tf:
        tmp_name = Path(tf.name)
    try:
        ET.ElementTree(root).write(tmp_name, encoding="utf-8", xml_declaration=True)
        data = tmp_name.read_bytes()
    finally:
        if tmp_name.exists():
            tmp_name.unlink()

    # Re-parse check
    ET.fromstring(data)
    return data


def atomic_write_bump_mtime(target: Path, data: bytes) -> None:
    prev_sec = target.stat().st_mtime_ns // 1_000_000_000 if target.exists() else 0
    tmp = target.with_name(target.name + ".wwise01.tmp")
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


def cmd_stage(baseline_xml: Path, pck_src: Path, stage_dir: Path) -> None:
    if not pck_src.is_file():
        raise FileNotFoundError(f"Generated PCK not found: {pck_src}")
    xml_bytes = build_pilot_xml_bytes(baseline_xml)
    stage_dir.mkdir(parents=True, exist_ok=True)
    for old_pck in stage_dir.glob("*.pck"):
        old_pck.unlink()
    staged_xml = stage_dir / "sound.xml"
    staged_pck = stage_dir / f"{BANK_NAME}.PC.PCK"
    atomic_write_bump_mtime(staged_xml, xml_bytes)
    shutil.copyfile(pck_src, staged_pck)
    if sha256_file(staged_pck) != sha256_file(pck_src):
        raise RuntimeError("Staged PCK SHA256 mismatch")
    print(f"PASS: staged WWISE-01 pilot in {stage_dir}")
    print(f"  sound.xml SHA256={sha256_file(staged_xml)} ({staged_xml.stat().st_size} B)")
    print(f"  {staged_pck.name} SHA256={sha256_file(staged_pck)} ({staged_pck.stat().st_size} B)")


def cmd_apply(audio_dir: Path, backup_xml: Path, pck_src: Path) -> None:
    sound_xml = audio_dir / "sound.xml"
    if not sound_xml.is_file():
        raise FileNotFoundError(f"DEV sound.xml not found: {sound_xml}")
    if not pck_src.is_file():
        raise FileNotFoundError(f"Generated PCK not found: {pck_src}")
    if backup_xml.exists():
        raise ValueError(
            f"Backup already exists ({backup_xml}); run restore before applying again"
        )

    cur_sha = sha256_file(sound_xml)
    if cur_sha.lower() != BASELINE_SHA256:
        raise ValueError(
            f"Refusing apply: DEV sound.xml SHA256 {cur_sha} != expected APU20 baseline {BASELINE_SHA256}"
        )

    pck_dst = audio_dir / f"{BANK_NAME}.PC.PCK"
    if list(audio_dir.glob("*.pck")):
        raise ValueError(f"Unexpected existing .pck in {audio_dir}")

    pilot_bytes = build_pilot_xml_bytes(sound_xml)

    backup_xml.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(sound_xml, backup_xml)
    if sha256_file(backup_xml) != BASELINE_SHA256:
        backup_xml.unlink(missing_ok=True)
        raise RuntimeError("Backup verification failed; aborted without modifying DEV")

    shutil.copyfile(pck_src, pck_dst)
    if sha256_file(pck_dst) != sha256_file(pck_src):
        pck_dst.unlink(missing_ok=True)
        raise RuntimeError("Copied PCK SHA256 mismatch; aborted without modifying sound.xml")

    atomic_write_bump_mtime(sound_xml, pilot_bytes)
    print(f"PASS: WWISE-01 pilot applied to {audio_dir}")
    print(f"  backup={backup_xml} SHA256={sha256_file(backup_xml)}")
    print(f"  sound.xml SHA256={sha256_file(sound_xml)} ({sound_xml.stat().st_size} B)")
    print(f"  {pck_dst.name} SHA256={sha256_file(pck_dst)} ({pck_dst.stat().st_size} B)")


def cmd_restore(audio_dir: Path, backup_xml: Path) -> None:
    sound_xml = audio_dir / "sound.xml"
    if not backup_xml.is_file():
        raise FileNotFoundError(f"Backup not found: {backup_xml}")
    bak_sha = sha256_file(backup_xml)
    if bak_sha.lower() != BASELINE_SHA256:
        raise ValueError(
            f"Backup SHA256 mismatch: got {bak_sha}, expected {BASELINE_SHA256}"
        )
    ET.parse(backup_xml)

    pck_dst = audio_dir / f"{BANK_NAME}.PC.PCK"
    if pck_dst.is_file():
        pck_dst.unlink()
    remaining_pck = list(audio_dir.glob("*.pck"))
    if remaining_pck:
        raise RuntimeError(f"Unexpected .pck files remain after restore: {remaining_pck}")

    atomic_write_bump_mtime(sound_xml, backup_xml.read_bytes())
    restored_sha = sha256_file(sound_xml)
    if restored_sha != BASELINE_SHA256:
        raise RuntimeError(f"Restored sound.xml SHA256 mismatch: {restored_sha}")
    backup_xml.unlink()
    print(f"PASS: restored APU20 baseline in {audio_dir}")
    print(f"  sound.xml SHA256={restored_sha}")
    print("  0 .pck files remaining")


def cmd_self_test(baseline_xml: Path, pck_src: Path) -> int:
    import wwise_check

    print("=== wwise01_apply.py SELF-TEST (temp directories only) ===")
    if not baseline_xml.is_file():
        raise FileNotFoundError(f"Real baseline missing: {baseline_xml}")
    if sha256_file(baseline_xml) != BASELINE_SHA256:
        raise ValueError("Real baseline SHA256 mismatch")
    if not pck_src.is_file():
        raise FileNotFoundError(f"Real generated PCK missing: {pck_src}")

    with tempfile.TemporaryDirectory(prefix="wwise01_apply_test_") as tmp:
        t = Path(tmp)
        stage_dir = t / "stage"
        audio_dir = t / "PackageSources" / "Audio"
        audio_dir.mkdir(parents=True)
        backup_xml = t / "Baseline" / "before_wwise01_e0e4cbaf.xml"
        dev_xml = audio_dir / "sound.xml"
        shutil.copyfile(baseline_xml, dev_xml)

        # 1. Stage + validate
        cmd_stage(baseline_xml, pck_src, stage_dir)
        rep_stage = wwise_check.validate_pilot(
            stage_dir, baseline_xml, BASELINE_SHA256, BANK_NAME
        )
        assert rep_stage.ok, f"Stage validation failed: {rep_stage.errors}"

        # 2. Force old equal mtime to verify mtime bump guard on apply
        stamp = 1700000000
        os.utime(dev_xml, (stamp, stamp))
        cmd_apply(audio_dir, backup_xml, pck_src)
        assert int(dev_xml.stat().st_mtime) > stamp, "apply did not bump mtime"
        rep_apply = wwise_check.validate_pilot(
            audio_dir, backup_xml, BASELINE_SHA256, BANK_NAME
        )
        assert rep_apply.ok, f"Applied validation failed: {rep_apply.errors}"

        # 3. Double apply must refuse
        try:
            cmd_apply(audio_dir, backup_xml, pck_src)
            raise AssertionError("Expected double apply to fail")
        except ValueError:
            pass

        # 4. Restore + mtime bump + exact SHA256 & clean .pck check
        os.utime(dev_xml, (stamp, stamp))
        cmd_restore(audio_dir, backup_xml)
        assert int(dev_xml.stat().st_mtime) > stamp, "restore did not bump mtime"
        assert sha256_file(dev_xml) == BASELINE_SHA256
        assert not backup_xml.exists()
        assert list(audio_dir.glob("*.pck")) == []

    print("SELF-TEST RESULT: ALL PASS (stage, apply, wwise_check, double-apply guard, restore)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_stage = sub.add_parser("stage", help="Stage pilot sound.xml + PCK into PilotStage")
    p_stage.add_argument("--baseline", type=Path, default=DEFAULT_AUDIO_DIR / "sound.xml")
    p_stage.add_argument("--pck", type=Path, default=DEFAULT_PCK)
    p_stage.add_argument("--stage-dir", type=Path, default=DEFAULT_STAGE_DIR)

    p_apply = sub.add_parser("apply", help="Apply WWISE-01 pilot to DEV PackageSources\\Audio")
    p_apply.add_argument("--audio-dir", type=Path, default=DEFAULT_AUDIO_DIR)
    p_apply.add_argument("--backup", type=Path, default=DEFAULT_BACKUP)
    p_apply.add_argument("--pck", type=Path, default=DEFAULT_PCK)

    p_restore = sub.add_parser("restore", help="Restore APU20 baseline and remove pilot PCK")
    p_restore.add_argument("--audio-dir", type=Path, default=DEFAULT_AUDIO_DIR)
    p_restore.add_argument("--backup", type=Path, default=DEFAULT_BACKUP)

    p_test = sub.add_parser("self-test", help="Run full round-trip self-test in temp dirs")
    p_test.add_argument("--baseline", type=Path, default=DEFAULT_AUDIO_DIR / "sound.xml")
    p_test.add_argument("--pck", type=Path, default=DEFAULT_PCK)

    args = ap.parse_args()
    if args.cmd == "stage":
        cmd_stage(args.baseline, args.pck, args.stage_dir)
    elif args.cmd == "apply":
        cmd_apply(args.audio_dir, args.backup, args.pck)
    elif args.cmd == "restore":
        cmd_restore(args.audio_dir, args.backup)
    elif args.cmd == "self-test":
        return cmd_self_test(args.baseline, args.pck)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
