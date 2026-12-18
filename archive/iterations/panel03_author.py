"""PANEL-03 G: use approved button takes and preserve the original event triggers."""

import copy
import os
import shutil
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
from scipy.io import wavfile

import wwise02_build as b
from panel03_web import FS, OUT, TIMES, WEB, d

P = d.ROOT / "Wwise03-DOOR02"
ROOT = OUT / "accepted-G"
SRC = ROOT / "before"
DST = ROOT / "candidate"
AM, EV, XML, IDS = (
    d.AM_REL,
    d.EV_REL,
    Path("Stage/sound.xml"),
    Path("FlightSim.mediaid"),
)
FILES = [AM, EV, XML, IDS]
NAME = "panel_small_g"
NEW = [d.ORIG_REL / f"{NAME}_{i}.wav" for i in range(1, 5)]
PREFIX = "Play_D30KU_Tu154M_"


def takes():
    path = WEB / "PANEL03-G.wav"
    assert (
        d.sha256_file(path)
        == "76ae075f504e3cbac772c21bab32e92b03bc15f1ae830c1a5c260d2f90cb204a"
    )
    r, x = wavfile.read(path)
    assert r == FS
    clips = [x[round(t * r) : round(t * r) + 4320] for t in TIMES]
    assert len({c.tobytes() for c in clips}) == 4 and np.array_equal(clips[0], clips[4])
    return clips[:4]


def add_group(src_dir, dst, name, new, samples, first_id, prefix):
    for f in FILES + new:
        (dst / f).parent.mkdir(exist_ok=True, parents=True)
    am, ev, ids = [ET.parse(src_dir / f) for f in (AM, EV, IDS)]
    group = copy.deepcopy(am.find(".//RandomSequenceContainer[@Name='panel_rot']"))
    event = copy.deepcopy(ev.find(f".//Event[@Name='{PREFIX}panel_rot']"))
    used = {n.get("ShortID") for tree in (am, ev) for n in tree.iter()} | {
        n.get("ID") for n in ids.iter("MediaID")
    }
    for f in ["mediaIDs.txt", "structureIDs.txt"]:
        used.update((P / f).read_text().split())
    alloc = b.IdAllocator(used)
    alloc.next_short = first_id
    remap = {}
    existing = {n.get("ID") for tree in (am, ev, ids) for n in tree.iter()}
    for tree in (group, event):
        for obj in tree.iter():
            if obj.tag == "ObjectRef":
                continue
            if obj.get("ShortID"):
                obj.set("ShortID", alloc.alloc_short_id())
            if obj.get("ID"):
                guid = remap.setdefault(
                    obj.get("ID"), b.guid_seq(prefix, len(remap) + 1)
                )
                assert guid not in existing
                obj.set("ID", guid)
    group.set("Name", name)
    # Larger shuffles need distinct sound, source, RTPC and curve IDs per take.
    children = group.find("ChildrenList")
    while len(children) < len(new):
        snd = copy.deepcopy(children[0])
        ids_for_take = {}
        for obj in snd.iter():
            if obj.tag == "ObjectRef":
                continue
            if obj.get("ShortID"):
                obj.set("ShortID", alloc.alloc_short_id())
            if obj.get("ID"):
                guid = ids_for_take.setdefault(
                    obj.get("ID"),
                    b.guid_seq(prefix, 100 * len(children) + len(ids_for_take) + 1),
                )
                assert guid not in existing
                obj.set("ID", guid)
        children.append(snd)
    event.set("Name", PREFIX + name)
    event.find(".//Reference[@Name='Target']/ObjectRef").attrib.update(
        Name=name, ID=group.get("ID")
    )
    lang = ids.find(".//MediaIDs/Language[@Name='SFX']")
    for snd, f, x in zip(group.find("ChildrenList"), new, samples, strict=True):
        src = snd.find(".//AudioFileSource")
        for n in (src, snd, snd.find(".//ActiveSource")):
            n.set("Name", f.stem)
        src.find("AudioFile").text = f.name
        item = ET.SubElement(lang, "File", Name=f.name)
        ET.SubElement(
            ET.SubElement(item, "WObject", ID=src.get("ID")),
            "MediaID",
            ID=alloc.alloc_short_id(),
        )
        wavfile.write(dst / f, FS, x)
    am.find(".//ActorMixer/ChildrenList").append(group)
    ev.find(".//ChildrenList").append(event)
    for f, tree in [(AM, am), (EV, ev)]:
        b.write_wwise_xml(dst / f, tree.getroot())
    ET.indent(ids, space="  ")
    ids.write(dst / IDS, encoding="utf-8", xml_declaration=True)


def author():
    assert [d.sha256_file(SRC / f)[:12] for f in FILES] == [
        "24308c61d9c9",
        "22a8b348fd32",
        "583b82b4e108",
        "097870bbfc7e",
    ]
    add_group(SRC, DST, NAME, NEW, takes(), 141000001, 0xD7A0)
    raw = (SRC / XML).read_bytes()

    def bounds(marker):
        assert raw.count(marker) == 1
        i = raw.index(marker)
        return raw.rindex(b"<Sound ", 0, i), raw.index(b"</Sound>", i) + 8

    i, j = bounds(b'LocalVar="T154SND_btn_small"')
    k, l = bounds(b'WwiseEvent="panel_rot"')
    binding = (
        raw[k:l]
        .replace(b"panel_rot", NAME.encode())
        .replace(b"T154SND_clk_rot", b"T154SND_btn_small")
    )
    (DST / XML).write_bytes(raw[:i] + binding + raw[j:])


def verify(folder):
    am, ev, xml, ids = [ET.parse(folder / f) for f in FILES]
    (route,) = xml.findall(".//Sound[@LocalVar='T154SND_btn_small']")
    assert (
        route.get("WwiseEvent") == NAME
        and route.get("Continuous") == "false"
        and route.get("ViewPoint") == "Inside"
    )
    assert route.find("WwiseRTPC").get("LocalVar") == "T154SND_master_cut"
    (target,) = ev.findall(
        f".//Event[@Name='{PREFIX + NAME}']//Reference[@Name='Target']/ObjectRef"
    )
    (group,) = am.findall(f".//RandomSequenceContainer[@Name='{NAME}']")
    assert target.get("ID") == group.get("ID")
    assert (
        group.find(".//Property[@Name='RandomAvoidRepeatingCount']").get("Value") == "2"
    )
    for snd, f, x in zip(group.find("ChildrenList"), NEW, takes(), strict=True):
        (obj,) = ids.findall(f".//File[@Name='{f.name}']/WObject")
        assert (
            obj.get("ID")
            == snd.find(".//ActiveSource").get("ID")
            == snd.find(".//AudioFileSource").get("ID")
        )
        assert (
            snd.findtext(".//AudioFile") == f.name
            and snd.find(".//ObjectRef[@Name='D30KU_T154SND_MASTER_CUT']") is not None
        )
        r, y = wavfile.read(folder / f)
        assert r == FS and np.array_equal(y, x)
    for tree, f, tag in [
        (am, AM, "ActorMixer/ChildrenList"),
        (ev, EV, "ChildrenList"),
        (ids, IDS, "MediaIDs/Language[@Name='SFX']"),
    ]:
        parent = tree.find(".//" + tag)
        del parent[-(4 if f == IDS else 1) :]
        assert ET.canonicalize(
            ET.tostring(tree.getroot()), strip_text=True
        ) == ET.canonicalize(from_file=SRC / f, strip_text=True)
    print(
        "PASS 4 distinct G takes, exact PCM, one trigger, master cut, prior objects unchanged"
    )


def prior_bytes(rel):
    """Keep earlier stages' strict checks against the pinned pre-G snapshot."""
    import hashlib

    from panel04_author import before_c

    data = before_c(rel)
    if rel not in FILES or NAME.encode() not in data:
        return data
    hashes = [
        "acdb4e1a54432fce0e63cb626cc86fb8b24a8361396d50c794a91deb9a0a31f9",
        "744518fc4cc9fe75902026e97f8bdf8f9f1f6097d96ff94694a464bb74fe8ca6",
        "8a970225924635cc7806533d0f1839634f2183865e95b58aeb0775a3bbd0115d",
        "4b5c10db1fb41a40b6f08c5b11c5dc398d217c0f53ba29c7599b36172314c89d",
    ]
    assert hashlib.sha256(data).hexdigest() == hashes[FILES.index(rel)]
    return (SRC / rel).read_bytes()


def main():
    if not __debug__:
        raise RuntimeError("Assertions required")
    author()
    verify(DST)
    if "--install" in sys.argv and not (P / NEW[0]).exists():
        assert all((P / f).read_bytes() == (SRC / f).read_bytes() for f in FILES)
        assert all(not (P / f).exists() for f in NEW)
        done = []
        try:
            for f in NEW + FILES:
                tmp = (P / f).with_suffix(".panel03tmp")
                assert not tmp.exists()
                shutil.copyfile(DST / f, tmp)
                os.replace(tmp, P / f)
                done.append(f)
            verify(P)
            assert all((P / f).read_bytes() == (DST / f).read_bytes() for f in done)
        except BaseException:
            for f in reversed(done):
                if f in FILES:
                    shutil.copy2(SRC / f, P / f)
                elif (P / f).read_bytes() == (DST / f).read_bytes():
                    (P / f).unlink()
            raise
    if (P / NEW[0]).exists():
        for f in FILES + NEW:
            from panel04_author import before_c

            assert before_c(f) == (DST / f).read_bytes()
            print(f, d.sha256_file(P / f)[:12])


if __name__ == "__main__":
    main()
