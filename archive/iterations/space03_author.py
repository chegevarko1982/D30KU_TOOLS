"""SPACE-03 C. Author two WWUs only; never build a bank or deploy."""

import os
import shutil
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
from scipy.io import wavfile

import door01_check as chk
import space03_preview as s

SRC = s.OUT / "before-C"
DST = s.OUT / "candidate-C"
AM, ATT = chk.AM_REL, chk.ATT_REL
FILES = (AM, ATT)
CONTEXT = (chk.GP_REL, chk.EV_REL, Path("Stage/sound.xml"))
BASE = (
    "eeb84ecf7734c50864e2e9adc66385b644374322843e42cd0af41844b15a5245",
    "c76e432497df1e710c79219b175770b3c055a05ca0bc831c0a8ba8ac02beaab5",
)


def mixer(raw):
    for engine in (1, 3):
        marker = f'<BlendContainer Name="d30_e{engine}_inside_continuous"'.encode()
        assert raw.count(marker) == 1
        i = raw.index(marker)
        j = raw.index(b"</PropertyList>", i)
        old = b'<Property Name="Volume" Type="Real64" Value="4"'
        assert raw[i:j].count(old) == 1
        raw = raw[:i] + raw[i:j].replace(old, old.replace(b'"4"', b'"10"')) + raw[j:]
    return raw


def author():
    assert tuple(chk.sha256_file(SRC / f) for f in FILES) == BASE
    for f in FILES + CONTEXT:
        (DST / f).parent.mkdir(exist_ok=True, parents=True)
        if f in CONTEXT:
            assert (SRC / f).read_bytes() == (s.P / f).read_bytes()
            shutil.copyfile(SRC / f, DST / f)
    old = s.d.DoorWwiseProject(SRC, s.P)
    target = s.tune(old, 6, 26)
    (DST / AM).write_bytes(mixer((SRC / AM).read_bytes()))
    tree = ET.parse(SRC / ATT)
    names = {l.attenuation_name for e in ("e1", "e3") for l in old.emitters[e].leaves}
    assert len(names) == 4
    for name in names:
        (node,) = tree.findall(f".//Attenuation[@Name='{name}']")
        a = target.attenuations[name]
        for tag, x, y in [
            ("VolumeDry", a.vol_xp, a.vol_yp - 6),
            ("Spread", a.spread_xp, a.spread_yp),
        ]:
            assert np.all(np.diff(x) > 0)
            assert (
                np.max(y) <= 0 if tag == "VolumeDry" else 0 <= min(y) <= max(y) <= 100
            )
            (points,) = node.findall(f".//Curve[@Name='{tag}']/PointList")
            assert all(
                p.findtext("SegmentShape") == "Linear" for p in list(points)[:-1]
            )
            del points[:]
            for i, (dist, val) in enumerate(zip(x, y, strict=True)):
                pt = ET.SubElement(points, "Point")
                ET.SubElement(pt, "XPos").text = str(float(dist))
                ET.SubElement(pt, "YPos").text = str(float(val))
                ET.SubElement(pt, "Flags").text = (
                    "5" if i == 0 else "37" if i == len(x) - 1 else "0"
                )
                if i < len(x) - 1:
                    ET.SubElement(pt, "SegmentShape").text = "Linear"
    ET.indent(tree, space="\t")
    tree.write(DST / ATT, encoding="utf-8", xml_declaration=True)
    return old, target


def verify(folder, old, target):
    actual = s.d.DoorWwiseProject(folder, s.P if folder != s.P else None)
    for k, e in actual.emitters.items():
        for lf, ref in zip(e.leaves, target.emitters[k].leaves, strict=True):
            offset = 6 if k in ("e1", "e3") else 0
            assert abs(lf.base_vol - ref.base_vol - offset) < 1e-10
            assert lf.attenuation_name == ref.attenuation_name
    axis = np.loadtxt(s.ROOT / ".astra/door-dip/C-levels.csv", delimiter=",")[:, 0]
    assert len(axis) == 141
    xyz = np.column_stack([np.zeros_like(axis), np.full_like(axis, s.d.Y_CABIN), axis])
    for k in ("e1", "e3"):
        dist = np.linalg.norm(xyz - actual.emitters[k].position, axis=1)
        assert dist.min() >= s.LIMIT
        for name in {l.attenuation_name for l in actual.emitters[k].leaves}:
            a = actual.attenuations[name]
            for key, delta in [("vol", 6), ("spread", 0), ("lpf", 0)]:
                fn = (
                    "eval_"
                    + {"vol": "vol_db", "spread": "spread_pct", "lpf": "lpf_pct"}[key]
                )
                for grid, base in [(dist, old), (np.linspace(0, 45, 45001), target)]:
                    np.testing.assert_allclose(
                        getattr(a, fn)(grid) + delta,
                        getattr(base.attenuations[name], fn)(grid),
                        atol=1e-9,
                        rtol=0,
                    )
    ref = s.OUT / "SPACE03-C.wav"
    assert (
        chk.sha256_file(ref)
        == "3daf2e3f757ab1b2ae3b08ce0c82b9b1a93853055cdec6278c7714b1baeb8cf3"
    )
    rate, pcm = wavfile.read(ref)
    audio = s.sweep(actual)
    result = np.rint(audio * (0.84 / np.max(abs(audio))) * 32767).astype("<i2")
    assert rate == s.FS and np.array_equal(result, pcm)
    print(
        "PASS 141 aisle points, 4 curves at 1 mm, all emitter gains, exact C PCM16",
        len(pcm),
    )


def main():
    if not __debug__:
        raise RuntimeError("Assertions required")
    old, target = author()
    verify(DST, old, target)
    if "--install" in sys.argv and (s.P / AM).read_bytes() == (SRC / AM).read_bytes():
        assert all(
            (s.P / f).read_bytes() == (SRC / f).read_bytes() for f in FILES + CONTEXT
        )
        done = []
        try:
            for f in FILES:
                temp = (s.P / f).with_suffix(".space03tmp")
                assert not temp.exists()
                shutil.copyfile(DST / f, temp)
                os.replace(temp, s.P / f)
                done.append(f)
            assert all((s.P / f).read_bytes() == (DST / f).read_bytes() for f in FILES)
            verify(s.P, old, target)
        except BaseException:
            for f in reversed(done):
                shutil.copy2(SRC / f, s.P / f)
            raise
    for f in FILES:
        print(
            f,
            chk.sha256_file(DST / f),
            "installed"
            if (s.P / f).read_bytes() == (DST / f).read_bytes()
            else "candidate",
        )


if __name__ == "__main__":
    main()
