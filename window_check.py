"""Verify WINDOW-01 authoring, compiled media and events against DOOR-01."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import xml.etree.ElementTree as ET

import numpy as np
import door01_check as d
import window_build as build


def guard(project):
    """Pin the approved WWUs, metadata and source media independently of DEV."""
    manifest = project / "WINDOW-01.json"
    if d.sha256_file(manifest) != "b2a74dbf2b8b18191fdc3999b4f0a5e28b9b3c11abd5077afc517701db62271f":
        raise ValueError("Unexpected WINDOW-01 A manifest")
    if build.manifest(project) != json.loads(manifest.read_text(encoding="utf-8")):
        raise ValueError("WINDOW-01 A input hashes differ from the approved build")


def unpack(path):
    data = path.read_bytes()
    assert data[:4] == b"AKPK"
    index = data.index(b"BKHD")
    chunks = {}
    for tag in (b"BKHD", b"DIDX", b"DATA", b"HIRC"):
        assert data[index:index+4] == tag
        length, = struct.unpack_from("<I", data, index+4)
        chunks[tag] = memoryview(data)[index+8:index+8+length]
        index += 8 + length
    media = {}
    for key, offset, length in struct.iter_unpack("<III", chunks[b"DIDX"]):
        payload = chunks[b"DATA"][offset:offset+length]
        assert len(payload) == length and key not in media
        media[key] = hashlib.sha256(payload).hexdigest()
    hirc = chunks[b"HIRC"]
    count, = struct.unpack_from("<I", hirc)
    index, objects = 4, {}
    for _ in range(count):
        kind, length, key = struct.unpack_from("<BII", hirc, index)
        objects[kind, key] = bytes(hirc[index:index+5+length])
        index += 5 + length
    assert index == len(hirc) and len(objects) == count
    return media, objects


def check(project):
    if not __debug__:
        raise RuntimeError("Assertions required")
    base = build.BASE
    stage = project / "Stage"
    if project.resolve() == build.PROJECT:
        guard(project)
    assert (stage/"sound.xml").read_bytes() == build.xml_bytes()
    for name, digest in json.loads((project/"Stage.json").read_text()).items():
        assert d.sha256_file(stage/name) == digest
    assert d.sha256_file(stage/d.PCK_NAME) == d.sha256_file(project/"GeneratedPCK"/d.PCK_NAME)
    meta = ET.parse(project/d.META_REL)
    assert len(meta.findall(".//GameParameters/GameParameter")) == 22
    assert len(meta.findall(".//Events/Event")) == 21
    media, objects = unpack(stage/d.PCK_NAME)
    old_media, old_objects = unpack(base/"Stage"/d.PCK_NAME)
    assert len(media) == 144 and len(old_media) == 76 and old_media.items() <= media.items()
    files = {int(e.get("Id")): e.findtext("ShortName") for e in meta.findall(".//Media/File")}
    assert files.keys() == media.keys() and set(files.values()) == {p.name for p in (project/d.ORIG_REL).glob("*.wav")}
    for key in old_media:
        assert d.sha256_file(project/d.ORIG_REL/files[key]) == d.sha256_file(base/d.ORIG_REL/files[key])
    # Only the root Actor-Mixer gains two child references.
    assert {k for k, obj in old_objects.items() if objects.get(k) != obj} == {(7, 100000011)}
    assert len(objects[7, 100000011]) == len(old_objects[7, 100000011]) + 8
    for rel, count in zip(build.WORK, [2, 1, 4, 2]):
        root = ET.parse(project/rel).getroot()
        cl = root.find(".//ActorMixer/ChildrenList" if rel == d.AM_REL else ".//ChildrenList")
        del cl[-count:]
        assert d.canonical_element(root) == d.canonical_element(ET.parse(base/rel).getroot()), rel
    xml = ET.parse(stage/"sound.xml")
    am = ET.parse(project/d.AM_REL)
    for side in build.SIDES:
        event = "window_" + side
        name = "Play_D30KU_Tu154M_" + event
        ev = meta.find(f".//Events/Event[@Name='{name}']")
        assert float(ev.get("MaxAttenuation")) == 5 and (4, d.fnv1_32(name)) in objects
        ctrl = xml.find(f".//Sound[@WwiseEvent='{event}']")
        group = am.find(f".//BlendContainer[@Name='d30ku_{event}']")
        assert len(group.findall("./ChildrenList/Sound")) == 34
        bindings = {r.get("RTPCName") for r in ctrl.findall("WwiseRTPC")}
        refs = {r.get("Name") for r in group.findall(".//Reference[@Name='ControlInput']/ObjectRef")}
        assert refs == bindings, refs ^ bindings
        gp = "D30KU_" + event.upper()
        curves = {(prop, key): pts for prop, key, pts in d.get_direct_rtpcs(group)}
        grid = np.linspace(-1, 3, 4001)
        gain = 10 ** (np.interp(grid, *zip(*curves["Volume", gp])) / 20)
        assert np.max(np.abs(gain - np.sqrt(build.aperture(grid)))) < .008
        assert curves["Volume", build.MASTER][-1] == (1., -200.)
        assert curves["Highpass", gp][-1][1] == 0
    print(f"PASS WINDOW-01 A: {len(media)} media, {len(objects)} HIRC objects, original 76 payloads and all old sound objects intact")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", nargs="?", type=Path, default=build.PROJECT)
    check(parser.parse_args().project)
