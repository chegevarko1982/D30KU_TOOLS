"""MOTOR-11: calibrate the three distant jets in an isolated MOTOR-10 project."""
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import xml.etree.ElementTree as ET

import numpy as np
from scipy.interpolate import PchipInterpolator

import gsh01_build as tools
from door01_check import AM_REL as AM, ATT_REL as ATT
from motor02_check import curve_points, property_value, ref

WORK = tools.root / ".astra/motor11"
BASE = tools.out / "motor10-first"
BNK = Path("GeneratedSoundBanks/Windows/D30KU_Tu154M.bnk")
PCK = Path("GeneratedPCK/D30KU_Tu154M.PC.PCK")
BASE_SHA = "d9901b0b502f09b4c9ed6c2037584a56397edad83c094179118030ee11f279b2"
TAGS = ("motor11-first", "motor11-repeat")
NAMES = [f"m09_e{i}_outside_distant_jet" for i in (1, 2, 3)]
PROFILE = "motor_attenuation_12"

# Absolute voice trims. No additional 10*log10(3/2): the comparison already
# sums all engines. Plateau at takeoff avoids a gain jump above 100% N2.
TRIM = {70: -37, 75: -31, 80: -24, 85: -17, 90: -10, 95: -4.5,
        100: -1.35, 105: -1.35, 120: -1.35}


def profile(tree, num):
    return tree.find(f".//Attenuation[@Name='motor_attenuation_{num}']")


def new_distance(tree):
    # Crossfade in power as the primary jet falls away. A simple gain on
    # MOTOR-09 would produce a second loudness peak between 90 and 235 m.
    dry = curve_points(profile(tree, 7).find(".//Curve[@Name='VolumeDry']"))
    r = np.unique(np.r_[0, 20, 20.1, 20.5, np.arange(21, 60), np.arange(60, 235, 5), 235])
    ref_db = np.interp(20, *dry)
    fraction = 1 - 10 ** ((np.interp(r, *dry) - ref_db) / 10)
    db = 10 * np.log10(np.maximum(fraction / fraction[-1], 1e-20))
    # Keep the new field bounded past the observation point. Fade out at
    # the existing profile radius. No change to other profiles or buses.
    tail = [(235, 0), (300, -.1), (500, -.55), (750, -3.7), (1000, -6.5),
            (1500, -10.3), (2000, -13.1), (3000, -17.5), (4000, -21.2),
            (6000, -28), (8000, -37), (10000, -51), (11500, -78), (12000, -200)]
    x, y = np.array(tail).T
    grid = np.unique(np.r_[x, np.geomspace(240, 11990, 90)])[1:]
    return np.r_[r, grid], np.r_[db, PchipInterpolator(x, y)(grid)]


def author(dst):
    assert tools.digest(BASE / PCK) == BASE_SHA
    am, att = (ET.parse(BASE / p) for p in (AM, ATT))
    far = profile(att, 12)
    linked = [s for s in am.iter("Sound")
              if s.find(f"./ReferenceList/Reference[@Name='Attenuation']/ObjectRef[@Name='{PROFILE}']") is not None]
    assert sorted(s.get("Name") for s in linked) == NAMES
    for i, name in enumerate(NAMES, 1):
        node = am.find(f".//Sound[@Name='{name}']")
        assert ref(node, "OutputBus").get("Name") == "combustion_outside"
        rt, = [c for c in node.iter("RTPC") if property_value(c, "PropertyName") == "Volume"]
        assert ref(rt, "ControlInput").get("Name") == f"SIMVAR_TURB_ENG_N2_{i}"
        knots = {float(p.findtext("XPos")): p for p in rt.iter("Point")}
        assert float(knots[100].findtext("YPos")) == -26
        for rpm, gain in TRIM.items():
            knots[rpm].find("YPos").text = str(gain)
    pl = far.find(".//Curve[@Name='VolumeDry']/PointList")
    pl.clear()
    r, db = new_distance(att)
    for i, (x, y) in enumerate(zip(r, db)):
        pt = ET.SubElement(pl, "Point")
        ET.SubElement(pt, "XPos").text = f"{x:.9g}"
        ET.SubElement(pt, "YPos").text = f"{y:.9g}"
        last = i == len(r) - 1
        ET.SubElement(pt, "Flags").text = "5" if i == 0 else "37" if last else "0"
        if not last:
            ET.SubElement(pt, "SegmentShape").text = "Linear"
    for path, tree in ((AM, am), (ATT, att)):
        file = dst / path
        file.parent.mkdir(parents=True, exist_ok=True)
        tree.write(file, encoding="utf-8", xml_declaration=True)


def bank(path):
    data = path.read_bytes()
    chunks = {}
    pos = 0
    while pos < len(data):
        kind, size = struct.unpack_from("<4sI", data, pos)
        chunks[kind] = data[pos+8:pos+8+size]
        pos += size + 8
    assert pos == len(data)
    hirc = chunks.pop(b"HIRC")
    objects = {}
    pos = 4
    while pos < len(hirc):
        typ, size, ident = struct.unpack_from("<BII", hirc, pos)
        objects[typ, ident] = hirc[pos+5:pos+5+size]
        pos += size + 5
    assert pos == len(hirc) and len(objects) == struct.unpack_from("<I", hirc)[0]
    return chunks, objects


def build(tag):
    p = tools.out / tag
    assert tag in TAGS and not p.exists()
    shutil.copytree(BASE, p, ignore=shutil.ignore_patterns(
        ".cache*", "*.validationcache", "*.prof", "*.wsettings", "GeneratedPCK", "GeneratedSoundBanks"))
    for rel in (AM, ATT):
        shutil.copy2(WORK / "candidate" / rel, p / rel)
    b = tools.b
    b.WWISE_PROJECT = p
    meta = ET.parse((BASE / BNK).with_suffix(".xml"))
    b.EXPECTED_EVENTS = [v.get("Name") for v in meta.iter("Event")]
    b.EXPECTED_GPS = [v.get("Name") for v in meta.iter("GameParameter")]
    run = subprocess.run

    def audit(cmd, *args, **kwargs):
        result = run(cmd, *args, **kwargs)
        if "generate-soundbank" in cmd:
            (WORK / f"{tag}.log").write_text(result.stdout + "\n" + result.stderr, encoding="utf8")
        return result

    subprocess.run = audit
    try:
        print(tag, tools.digest(b.generate_bank_and_pck(308)), flush=True)
    finally:
        subprocess.run = run


def verify():
    assert tools.digest(BASE / PCK) == BASE_SHA
    chunks, old = bank(BASE / BNK)
    hashes = set()
    for tag in TAGS:
        p = tools.out / tag
        for rel in (AM, ATT):
            assert tools.digest(p / rel) == tools.digest(WORK / "candidate" / rel)
        new_chunks, new = bank(p / BNK)
        assert chunks.keys() == new_chunks.keys()
        assert all(chunks[k] == new_chunks[k] for k in chunks if k != b"BKHD")
        assert old.keys() == new.keys()
        expected = {(14, 159090000)} | {(2, 159090000 + i*100) for i in (1, 2, 3)}
        assert {k for k in old if old[k] != new[k]} == expected
        # Bank version 145. VolumeDry is the first table on the cone profile.
        data = new[14, 159090000]
        scale, n = struct.unpack_from("<BH", data, 46)
        x, y = curve_points(profile(ET.parse(p / ATT), 12).find(".//Curve[@Name='VolumeDry']"))
        assert scale == 2 and n == len(x)
        actual = np.array([struct.unpack_from("<ff", data, 49+i*12) for i in range(n)])
        assert np.allclose(x, actual[:, 0]) and np.allclose(10**(y/20), actual[:, 1]+1, atol=2e-7)
        for i in (1, 2, 3):
            voice = new[2, 159090000 + i*100]
            for rpm, db in TRIM.items():
                knot = struct.pack("<f", rpm)
                assert any(abs(struct.unpack_from("<f", voice, j+4)[0] - (10**(db/20)-1)) < 2e-6
                           for j in range(len(voice)-7) if voice[j:j+4] == knot), (rpm, db)
        assert (p / BNK).read_bytes() in (p / PCK).read_bytes()
        hashes.add((tools.digest(p / PCK), tools.digest(p / BNK)))
    assert len(hashes) == 1
    print("PASS identical builds, three voices and one attenuation only", hashes)
    return p / PCK


if __name__ == "__main__":
    assert __debug__ and sys.argv[1:] in (["author"], ["build"], ["verify"])
    if sys.argv[1] == "author":
        author(WORK / "candidate")
    else:
        if sys.argv[1] == "build":
            for tag in TAGS:
                build(tag)
        verify()
