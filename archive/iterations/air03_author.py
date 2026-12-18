"""AIR-03 B. Add only three child volume curves to the accepted ELEC-03 mixer."""

import hashlib
import os
import shutil
import sys
import xml.etree.ElementTree as ET

import numpy as np
from scipy.io import wavfile

import air03_preview as demo
import door01_check as d
import wwise02_build as b

AM = demo.PROJECT / d.AM_REL
BACKUP = demo.OUT / "before-B" / d.AM_REL
CANDIDATE = demo.OUT / "candidate-B" / d.AM_REL
BASE = "68693803aa7ae26b67089f7d0ce9316ae230a6820e03a0daf0aafea69a5c3d69"
REF = "f7231ad6bf2f9813abe4928f27a45770b59decd4e4d44d6b420ea4c5971118ef"
B = np.array(
    [
        [1.8, 1.45, 1.05, 0.75, 0.25, 0, -0.2, -0.6, -0.9, -1.15, -1.4],
        [-1.4, -1.15, -0.85, -0.6, -0.2, 0, 0.15, 0.4, 0.6, 0.75, 0.85],
        [-3.6, -3, -2.3, -1.7, -0.6, 0, 0.45, 1.25, 1.85, 2.25, 2.45],
    ]
)
TAS = "D30KU_WINDOW_TAS"


def patch(raw):
    assert hashlib.sha256(raw).hexdigest() == BASE
    root = ET.fromstring(raw)
    parent = root.find(".//BlendContainer[@Name='air02_inside']")
    refs = parent.findall(f"./ObjectLists//ObjectRef[@Name='{TAS}']")
    assert (
        len(refs) == 2
        and refs[0].attrib == refs[1].attrib
        and refs[0].get("WorkUnitID") == b.GP_WU_ID
    )
    for i, name in enumerate(demo.ref.BANDS):
        obj = parent.find(f"ChildrenList/Sound[@Name='{name}']")
        assert obj.find("ObjectLists") is None
        lists = ET.Element("ObjectLists")
        obj.insert(list(obj).index(obj.find("ActiveSourceList")), lists)
        rtpcs = ET.SubElement(lists, "ObjectList", Name="RTPC")
        local = ET.SubElement(ET.SubElement(rtpcs, "Reference"), "Local")
        local.append(
            b.make_rtpc_element(
                b.guid_seq(0xD790, 2 * i + 1),
                str(140000001 + i),
                "Volume",
                TAS,
                refs[0].get("ID"),
                b.guid_seq(0xD790, 2 * i + 2),
                list(zip(demo.K, B[i], strict=True)),
            )
        )
    ET.indent(root, space="\t")
    return ET.tostring(root, encoding="utf-8", xml_declaration=True).replace(
        b"\n", b"\r\n"
    )


def verify(raw):
    root = ET.fromstring(raw)
    parent = root.find(".//BlendContainer[@Name='air02_inside']")
    curves = []
    for name in demo.ref.BANDS:
        obj = parent.find(f"ChildrenList/Sound[@Name='{name}']")
        (rtpc,) = obj.findall(".//RTPC")
        assert demo.ref.reference(rtpc, "ControlInput").get("Name") == TAS
        assert demo.ref._prop_text(rtpc, "PropertyName") == "Volume"
        k, y = demo.ref.curve_points(rtpc.findall(".//PointList/Point"), name)
        assert np.array_equal(k, demo.K)
        curves.append(y)
        obj.remove(obj.find("ObjectLists"))
    ET.indent(root, space="\t")
    assert (
        ET.tostring(root, encoding="utf-8", xml_declaration=True).replace(
            b"\n", b"\r\n"
        )
        == BACKUP.read_bytes()
    )
    curves = np.array(curves)
    assert np.array_equal(curves, B)
    ref = demo.OUT / "AIR03-B.wav"
    assert d.sha256_file(ref) == REF
    fs, pcm = wavfile.read(ref)
    mixes = demo.render(
        {"A": np.zeros_like(B), "B": curves, "C": demo.proposal("hydrogen-medium")},
        verify_only=True,
    )
    assert fs == demo.FS and np.array_equal(
        np.rint(mixes[1] * 32767).astype("<i2"), pcm
    )
    print(
        "PASS 33 points, original mixer byte-exact without delta, B PCM16 exact",
        len(pcm),
    )


def main():
    if not __debug__:
        raise RuntimeError("Assertions required")
    if not BACKUP.exists():
        assert d.sha256_file(AM) == BASE
        BACKUP.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(AM, BACKUP)
    before = BACKUP.read_bytes()
    after = patch(before)
    from panel03_author import prior_bytes
    assert prior_bytes(d.AM_REL) in (before, after)
    for path in [
        demo.PROJECT / "structureIDs.txt",
        demo.PROJECT / "mediaIDs.txt",
        demo.PROJECT / "FlightSim.mediaid",
        demo.PROJECT / d.EV_REL,
        BACKUP,
    ]:
        data = path.read_bytes()
        assert b"{B1E1D790-" not in data and all(
            str(140000001 + i).encode() not in data for i in range(3)
        )
    CANDIDATE.parent.mkdir(parents=True, exist_ok=True)
    CANDIDATE.write_bytes(after)
    verify(CANDIDATE.read_bytes())
    if "--install" in sys.argv and AM.read_bytes() == before:
        temp = AM.with_suffix(".air03tmp")
        with temp.open("xb") as f:
            f.write(after)
        assert temp.read_bytes() == after and AM.read_bytes() == before
        os.replace(temp, AM)
    if prior_bytes(d.AM_REL) == after:
        print("INSTALLED", d.sha256_file(AM))
    else:
        print("Candidate only")


if __name__ == "__main__":
    main()
