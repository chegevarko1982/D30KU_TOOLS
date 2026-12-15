"""Rebuild the approved DOOR-01 +3 dB transmitted-path variant in a new directory."""
import argparse
import copy
import json
import shutil
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np

import door01_build as original
import wwise02_build as b


BASE = original.ROOT / "Long2x-Rollback/Wwise03-R1B-Long2x-DOOR01"
PCK = original.PCK_NAME
BACKUP_SHA = "58ec28ebc16eddc981a71a0d1537d3df56206ca2f035175f2bc2e6bd00b83db2"
TRIM = 3.0
# Distances in metres, not listener Z. Use a smooth transition around the
# partition. The GPU is below and to the side of the door, facing the other way.
RANGES = {"eng13": (30.80, 31.92), "eng2": (35.30, 36.38),
          "apu": (36.60, 37.69), "gpu": (4.45, 5.85)}
FILTER = {"eng13_air": 53, "eng2_air": 53, "apu": 55, "gpu": 54}


def set_points(att, name, curve, values):
    points = att.find(f".//Attenuation[@Name='{name}']//Curve[@Name='{curve}']/PointList")
    templates = list(points)
    points.clear()
    for i, (x, y) in enumerate(values):
        point = copy.deepcopy(templates[0 if i == 0 else -1 if i == len(values)-1 else 1])
        point.find("XPos").text = f"{x:.10g}"
        point.find("YPos").text = f"{y:.10g}"
        points.append(point)


def patch_closed_filter(dst, meta):
    """Interpolate to the auditioned LPF on the far side of the partition."""
    att = ET.parse(dst / original.ATT_REL).getroot()
    specs = {s["name"]: s for s in meta["sharesets"]}
    for group, target in FILTER.items():
        name = f"d30ku_inside_{group}_closed_45m"
        start, end = RANGES[group.split("_")[0]]
        old = specs[name]["lpf"]
        initial = original.eval_curve(old, start)
        values = [[x, y] for x, y in old if x < start]
        for u in np.linspace(0, 1, 9):
            x = start + (end - start) * u
            y = initial + (target - initial) * u**2 * (3 - 2*u)
            values.append([round(float(x), 6), round(float(y), 6)])
        values.append([original.RADIUS_MAX, target])
        specs[name]["lpf"] = values
        set_points(att, name, "LowPassFilter", values)
    b.write_wwise_xml(dst / original.ATT_REL, att)
    meta["architecture"] += " / closed-door LPF"
    meta["closed_lpf_targets"] = FILTER


def patch_open_paths(dst, meta):
    # Keep VolumeDry <= 0 even for the near-field GPU. Compensate the branch
    # trim on the source side. The original door RTPC, LPF and Spread stay intact.
    am = ET.parse(BASE / original.AM_REL).getroot()
    names = [f"d30_e{i}_inside_continuous_open" for i in (1, 2, 3)]
    names += ["d30_apu_run_inside_rpm_open", "d30_gpu_v4_inside_open"]
    for name in names:
        props = am.find(f".//*[@Name='{name}']/PropertyList")
        assert props is not None, name
        volume = props.find("./Property[@Name='Volume']")
        if volume is None:
            volume = ET.SubElement(props, "Property", Name="Volume", Type="Real64")
            value = ET.SubElement(ET.SubElement(volume, "ValueList"), "Value")
            value.text = "0"
        else:
            value = volume.find("./ValueList/Value")
        value.text = f"{float(value.text) + TRIM:g}"
    b.write_wwise_xml(dst / original.AM_REL, am)

    att = ET.parse(BASE / original.ATT_REL).getroot()
    changes = {}
    for spec in meta["sharesets"]:
        name = spec["name"]
        if not name.endswith("_open_45m"):
            continue
        group = name.split("_")[2]
        start, end = RANGES[group]
        old = spec["volume_dry"]
        knots = sorted({x for x, _ in old} | set(np.linspace(start, end, 9).round(6).tolist()))
        volume = []
        for x in knots:
            u = min(1.0, max(0.0, (x - start) / (end - start)))
            extra = TRIM * u**2 * (3 - 2*u)
            level = original.eval_curve(old, x) + extra - TRIM
            assert level <= 1e-8
            volume.append([x, round(level, 7)])
        spec["volume_dry"] = volume
        changes[name] = volume
        set_points(att, name, "VolumeDry", volume)
    assert len(changes) == 6
    b.write_wwise_xml(dst / original.ATT_REL, att)
    meta["open_branch_trim_db"] = TRIM
    meta["path_transition_m"] = RANGES
    meta["architecture"] += " / +3 dB transmitted path"
    curves = {s["name"]: s["volume_dry"] for s in meta["sharesets"]}
    for key, checks in meta["bulkhead_math"].items():
        group = key.lower().replace("e13", "eng13").replace("e2", "eng2")
        emitter = "E1" if group.startswith("eng13") else "E2" if group.startswith("eng2") else key
        prefix = f"d30ku_inside_{group}_"
        for seat, pos in (("fe", original.FE_POS), ("fwd_cabin", original.FWD_CABIN_POS),
                          ("rear_cabin", original.REAR_CABIN_POS)):
            dist = original.dist3(pos, original.EMITTERS[emitter])
            delta = TRIM + original.eval_curve(curves[prefix+"open_45m"], dist)
            delta -= original.eval_curve(curves[prefix+"closed_45m"], dist)
            field = seat + "_open_minus_closed_db"
            target = checks[field] + (TRIM if (seat == "fe") != (key == "GPU") else 0)
            assert abs(delta - target) < 0.0001, (key, seat, delta, target)
            checks[field] = round(delta, 4)


def build(dst, filtered=False):
    if dst.exists() or dst.resolve().is_relative_to(original.ACTIVE.resolve()):
        raise ValueError("Choose a new directory outside the active Wwise project")
    meta = json.loads((BASE / "DOOR-01.json").read_text(encoding="utf-8"))
    assert original.sha256_file(BASE / "Stage" / PCK) == BACKUP_SHA
    for name, sha in meta["file_hashes"].items():
        src = BASE / name if (BASE / name).is_file() else original.ACTIVE / name
        assert original.sha256_file(src) == sha, name
    shutil.copytree(original.ACTIVE, dst, ignore=shutil.ignore_patterns(
        ".cache*", "*.prof", "*.wsettings", "*.validationcache", "GeneratedPCK", "GeneratedSoundBanks",
        "Stage", "Stage.json"))
    shutil.copytree(BASE / "Stage", dst / "Stage")
    patch_open_paths(dst, meta)
    if filtered:
        patch_closed_filter(dst, meta)
    xml = ET.parse(BASE / original.META_REL)
    b.EXPECTED_EVENTS = [e.get("Name") for e in xml.findall(".//Events/Event")]
    b.EXPECTED_GPS = [e.get("Name") for e in xml.findall(".//GameParameters/GameParameter")]
    b.WWISE_PROJECT = dst
    bank = b.generate_bank_and_pck(76)
    old, new = (BASE / "Stage" / PCK).read_bytes(), bank.read_bytes()
    def media(data):
        i = data.index(b"DATA", data.index(b"DIDX"))
        size = int.from_bytes(data[i+4:i+8], "little")
        assert size > 10_000_000
        return data[i+8:i+8+size]
    assert new != old and media(old) == media(new)
    shutil.copyfile(bank, dst / "Stage" / PCK)
    for name in meta["file_hashes"]:
        meta["file_hashes"][name] = original.sha256_file(dst / name)
    meta["stage_hashes"][PCK] = original.sha256_file(bank)
    assert original.sha256_file(dst / "Stage/sound.xml") == meta["stage_hashes"]["sound.xml"]
    for name, obj in (("Stage.json", meta["stage_hashes"]), ("DOOR-01.json", meta)):
        (dst / name).write_text(json.dumps(obj, indent=2), encoding="utf-8")
    print(meta["stage_hashes"], meta["file_hashes"])
    for name in ("Stage.json", "DOOR-01.json"):
        print(name, original.sha256_file(dst / name))


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--filter", action="store_true", help="Include the approved closed-door LPF")
    args = parser.parse_args()
    build(args.out.resolve(), args.filter)
