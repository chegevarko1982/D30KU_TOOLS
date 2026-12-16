"""SPACE-04 + ELEC-04. Offline Wwise source editing only."""

import copy
import os
import shutil
import sys
import xml.etree.ElementTree as ET

import numpy as np
from scipy.io import wavfile

import space04_media as m
from elec03_author import (
    AGE,
    AM,
    CUT,
    EV,
    GP,
    IDS,
    MODEL,
    PREFIX,
    PROJECT,
    SOUND,
    b,
    g,
)
from panel06_author import ATT, append, render, sha

SRC = m.OUT / "before"
DST = m.OUT / "candidate"
BASE = {
    GP: "39fdd63822b0564fa96126a550a443023ec1e8490a6d07964f25ccac4b95a8b0",
    AM: "0ea0d7c15c00bc2f991668325acf5332cb3c7a7b58ffbd87e896287927afd140",
    EV: "a721d61ec8e43227bb0dcc909e8e30c94f115fa7e22a86569c728e972de10afd",
    ATT: "148770cdd0c7b673aa407bb0c414bc6a98dc8c11a0d0cdfb7e8d03574ed9982e",
    IDS: "627a2fa0b6babf179dc86325f76647b401e0f00361a8e1807638f129c17852ce",
    SOUND: "987ba8a9d6dc72bb293544a41cb9fe5af4d8607bcb483c54f087cde99d7d45aa",
    MODEL: "1754a4cf1a183c986eeb56c2280a51530a79a79b8a94ad86e3f9b02c455a3ff5",
}


def backup():
    assert all(sha(PROJECT / f) == h for f, h in BASE.items())
    for f, h in BASE.items():
        p = SRC / f
        p.parent.mkdir(parents=True, exist_ok=True)
        if not p.exists():
            shutil.copy2(PROJECT / f, p)
        assert sha(p) == h


def curves(raw):
    root = ET.fromstring(raw)
    unit = root.find(".//WorkUnit").get("ID")
    mapping = {}
    items = []
    for i, (tag, (spread, points)) in enumerate(m.CURVES.items()):
        obj = copy.deepcopy(root.find(".//Attenuation[@Name='panel06_c']"))
        uid = 0xE810 + i
        obj.attrib.update(
            Name="e04_" + tag, ID=b.guid_seq(uid, 1), ShortID=str(147000010 + i)
        )
        obj.find("./PropertyList/Property[@Name='RadiusMax']").set(
            "Value", str(points[-1][0])
        )
        for j, (key, values) in enumerate(
            [("VolumeDry", points), ("Spread", [(0, spread), (points[-1][0], spread)])],
            2,
        ):
            c = obj.find(f".//Curve[@Name='{key}']")
            c.set("ID", b.guid_seq(uid, j))
            pl = c.find("PointList")
            pl.clear()
            for idx, (x, y) in enumerate(values):
                pt = ET.SubElement(pl, "Point")
                for field, val in [
                    ("XPos", x),
                    ("YPos", y),
                    ("Flags", 5 if idx == 0 else 37 if idx == len(values) - 1 else 0),
                    ("SegmentShape", "Linear"),
                ]:
                    ET.SubElement(pt, field).text = str(val)
        items.append(obj)
        mapping[tag] = {
            "Name": obj.get("Name"),
            "ID": obj.get("ID"),
            "WorkUnitID": unit,
        }
    return append(raw, items), mapping


def replace_node(raw, marker, tag, fn):
    assert raw.count(marker) == 1, marker
    i = raw.rindex(b"<" + tag + b" ", 0, raw.index(marker) + len(marker))
    end = b"</" + tag + b">"
    j = raw.index(end, i) + len(end)
    return raw[:i] + fn(ET.fromstring(raw[i:j])) + raw[j:]


def attach(obj, ref):
    for key, typ, val in [
        ("3DSpatialization", "int16", "2"),
        ("OverridePositioning", "bool", "True"),
    ]:
        if obj.find(f"./PropertyList/Property[@Name='{key}']") is None:
            ET.SubElement(
                obj.find("PropertyList"), "Property", Name=key, Type=typ, Value=val
            )
    rl = obj.find("ReferenceList")
    node = rl.find("Reference[@Name='Attenuation']/ObjectRef")
    if node is None:
        node = ET.SubElement(
            ET.SubElement(rl, "Reference", Name="Attenuation"), "ObjectRef"
        )
    node.attrib.update(ref)
    return render(obj, 6)


def locate(route, key):
    for axis, v in zip("XYZ", m.POS[m.info(key)[0]], strict=True):
        route.set("Position" + axis, str(v))
    ET.indent(route, space="  ", level=2)
    return ET.tostring(route, encoding="utf-8").replace(b"\n", b"\r\n")


def binding(k):
    lp = m.loop(k)
    node = ET.Element(
        "Sound",
        WwiseData="true",
        WwiseEvent=m.name(k),
        LocalVar=m.var(k),
        Continuous=str(lp).lower(),
        ViewPoint="Inside",
    )
    if lp:
        node.attrib.update(FadeOutType="1", FadeOutTime="0.25")
        ET.SubElement(node, "Range", LowerBound="0.5", UpperBound="1.5")
    ET.SubElement(node, "WwiseRTPC", LocalVar="T154SND_master_cut", RTPCName=CUT)
    if k in m.REPLACE["inverters_LP"]:
        ET.SubElement(node, "WwiseRTPC", LocalVar=AGE, RTPCName=AGE)
    if k in ("v1", "v2"):
        gain = m.PREFIX + k.upper() + "_GAIN"
        ET.SubElement(node, "WwiseRTPC", LocalVar=gain, RTPCName=gain)
    return locate(node, k)


def generate(samples):
    from elec04_logic import patch

    assert all(sha(SRC / f) == h for f, h in BASE.items())
    raw = {f: (SRC / f).read_bytes() for f in BASE}
    raw[MODEL] = patch(raw[MODEL])
    raw[ATT], refs = curves(raw[ATT])
    am, ev, ids, gp = [ET.parse(SRC / f) for f in (AM, EV, IDS, GP)]
    params = []
    for i, side in enumerate(("V1", "V2")):
        par = copy.deepcopy(gp.find(f".//GameParameter[@Name='{AGE}']"))
        par.attrib.update(Name=m.PREFIX + side + "_GAIN", ID=b.guid_seq(0xE817, 1 + i))
        par.find(".//Property[@Name='Max']").set("Value", "1")
        params.append(par)
    raw[GP] = append(raw[GP], params)
    bus = am.find(
        ".//Sound[@Name='elec03_bat_click']//Reference[@Name='OutputBus']/ObjectRef"
    )
    alloc = b.IdAllocator(
        {n.get("ShortID") for tree in (am, ev) for n in tree.iter()}
        | {n.get("ID") for n in ids.iter("MediaID")}
        | set((PROJECT / "structureIDs.txt").read_text().split())
        | set((PROJECT / "mediaIDs.txt").read_text().split())
    )
    alloc.next_short = 147001000
    for key in m.OLD:
        n = m.name(key)
        raw[AM] = replace_node(
            raw[AM],
            f'<Sound Name="{n}"'.encode(),
            b"Sound",
            lambda obj, key=key: attach(obj, refs[m.info(key)[1]]),
        )
        raw[SOUND] = replace_node(
            raw[SOUND],
            f'WwiseEvent="{n}"'.encode(),
            b"Sound",
            lambda obj, key=key: locate(obj, key),
        )
    events = []
    sounds = []
    entries = []
    for i, k in enumerate(samples):
        n = m.name(k)
        uid = 0xE820 + i
        specs = [
            (
                "Volume",
                CUT,
                gp.find(f".//GameParameter[@Name='{CUT}']").get("ID"),
                [(0, 0), (1, -200)],
            )
        ]
        if k in m.REPLACE["inverters_LP"]:
            pts = [(0, -200)] + [
                (t, 60 * np.log10(np.sin(t * np.pi / 5.6)))
                for t in np.linspace(0.05, 2.8, 56)
            ]
            specs.append(
                (
                    "Volume",
                    AGE,
                    gp.find(f".//GameParameter[@Name='{AGE}']").get("ID"),
                    pts,
                )
            )
        if k in ("v1", "v2"):
            param = params[int(k[-1]) - 1]
            specs.append(
                (
                    "Volume",
                    param.get("Name"),
                    param.get("ID"),
                    [(0, -96)]
                    + [(j / 20, 20 * np.log10(j / 20)) for j in range(1, 21)],
                )
            )
        snd = b.make_sound_element(
            alloc,
            n,
            m.wav(k).name,
            b.guid_seq(uid, 1),
            alloc.alloc_short_id(),
            b.guid_seq(uid, 2),
            0,
            tuple(bus.get(a) for a in ("Name", "ID", "WorkUnitID")),
            m.loop(k),
            specs,
            uid,
        )
        if m.loop(k):
            g.limit(snd)
        sounds.append(attach(snd, refs[m.info(k)[1]]))
        entry = ET.Element("File", Name=m.wav(k).name)
        ET.SubElement(
            ET.SubElement(entry, "WObject", ID=b.guid_seq(uid, 2)),
            "MediaID",
            ID=alloc.alloc_short_id(),
        )
        ET.indent(entry, space="  ", level=4)
        entries.append(ET.tostring(entry, encoding="utf-8").replace(b"\n", b"\r\n"))
        event = copy.deepcopy(ev.find(f".//Event[@Name='{PREFIX}elec03_bat_click']"))
        event.attrib.update(Name=PREFIX + n, ID=b.guid_seq(uid, 3))
        event.find(".//Action").attrib.update(
            ID=b.guid_seq(uid, 4), ShortID=alloc.alloc_short_id()
        )
        event.find(".//Reference[@Name='Target']/ObjectRef").attrib.update(
            Name=n, ID=snd.get("ID")
        )
        if m.loop(k):
            event.find(".//Property[@Name='FadeTime']").set("Value", "0.12")
        events.append(event)
    raw[EV] = append(raw[EV], events)
    for f, marker, pad, items in [
        (
            AM,
            b"\t" * 5 + b"</ChildrenList>\r\n" + b"\t" * 4 + b"</ActorMixer>",
            b"\t" * 6,
            sounds,
        ),
        (IDS, b"      </Language>\r\n    </MediaIDs>", b" " * 8, entries),
    ]:
        assert raw[f].count(marker) == 1
        raw[f] = raw[f].replace(
            marker, b"".join(pad + item + b"\r\n" for item in items) + marker
        )
    for origin, keys in m.REPLACE.items():
        block = b"\r\n    ".join(binding(k) for k in keys)
        if origin == "inverters_LP":
            block += b"\r\n    " + b"\r\n    ".join(binding(k) for k in m.RELAY)
        raw[SOUND] = replace_node(
            raw[SOUND],
            f'LocalVar="T154SND_{origin}"'.encode(),
            b"Sound",
            lambda _, block=block: block,
        )
    return raw


def check(folder):
    samples = m.media()
    data = generate(samples)
    if folder == PROJECT and (folder/ATT).read_bytes() != data[ATT]:
        from cal01_d import generate as approved_d
        data[ATT] = approved_d(data[ATT])
    assert all((folder / f).read_bytes() == v for f, v in data.items())
    gp, am, ev, att, ids, sound, model = [ET.parse(folder / f) for f in BASE]
    for attr in ("ID", "ShortID"):

        def values(base, attr=attr):
            return [
                v.get(attr)
                for f in (AM, EV, ATT, IDS, GP)
                for v in ET.parse(base / f).iter()
                if v.get(attr)
                and v.tag not in ("WorkUnit", "ObjectRef", "ActiveSource", "WObject")
            ]

        old, new = values(SRC), values(folder)
        assert len(new) - len(old) == len(set(new) - set(old)) and set(old) <= set(
            new
        ), attr
    id_list = [v.get("ID") for v in ids.iter("MediaID")]
    old_ids = [v.get("ID") for v in ET.parse(SRC / IDS).iter("MediaID")]
    added = set(id_list) - set(old_ids)
    assert (
        len(added) == len(samples) and [v for v in id_list if v not in added] == old_ids
    )
    assert all(id_list.count(v) == 1 for v in added)
    assert len(id_list) == len(list(ET.parse(SRC / IDS).iter("MediaID"))) + len(samples)
    events = set()
    for e in ev.iter("Event"):
        h = 2166136261
        for c in e.get("Name").lower().encode("ascii"):
            h = (h * 16777619 & 0xFFFFFFFF) ^ c
        assert h not in events
        events.add(h)
    code = model.findtext(".//Component[@ID='D30KU_ELEC04']//UPDATE_CODE")
    assert model.find(".//Component[@ID='D30KU_PANEL06']") is not None
    for signal in ("inverters_LP", "cockpit_fan_LP"):
        assert not sound.findall(f".//Sound[@LocalVar='T154SND_{signal}']")
    for tag, (spread, points) in m.CURVES.items():
        (curve,) = att.findall(f".//Attenuation[@Name='e04_{tag}']")
        assert [
            (float(p.findtext("XPos")), float(p.findtext("YPos")))
            for p in curve.findall(".//Curve[@Name='VolumeDry']//Point")
        ] == points
        assert [
            float(p.text) for p in curve.findall(".//Curve[@Name='Spread']//YPos")
        ] == [spread] * 2
    pcm = {}
    for k in [*samples, *m.OLD]:
        n = m.name(k)
        (route,) = sound.findall(f".//Sound[@WwiseEvent='{n}']")
        var = route.get("LocalVar")
        assert len(sound.findall(f".//Sound[@LocalVar='{var}']")) == (
            3 if var == m.PREFIX + "LOW" else 1
        )
        assert route.get("ViewPoint") == "Inside" and route.get("WwiseData") == "true"
        assert (
            route.find(f"WwiseRTPC[@RTPCName='{CUT}']").get("LocalVar")
            == "T154SND_master_cut"
        )
        pos, curve = m.info(k)
        assert (
            tuple(float(route.get("Position" + axis)) for axis in "XYZ") == m.POS[pos]
        )
        (obj,) = am.findall(f".//Sound[@Name='{n}']")
        (target,) = ev.findall(
            f".//Event[@Name='{PREFIX + n}']//Reference[@Name='Target']/ObjectRef"
        )
        assert target.get("ID") == obj.get("ID")
        assert obj.find(".//Reference[@Name='Attenuation']/ObjectRef").get(
            "ID"
        ) == att.find(f".//Attenuation[@Name='e04_{curve}']").get("ID")
        assert (
            obj.find("./PropertyList/Property[@Name='3DSpatialization']").get("Value")
            == "2"
        )
        assert obj.find(f".//ObjectRef[@Name='{CUT}']") is not None
        if k not in samples:
            continue
        assert var == m.var(k) and route.get("Continuous") == str(m.loop(k)).lower()
        if var.startswith(m.PREFIX):
            assert f"(>L:{var}," in code
        if k in m.REPLACE["inverters_LP"]:
            assert route.find(f"WwiseRTPC[@RTPCName='{AGE}']") is not None
            assert obj.find(f".//ObjectRef[@Name='{AGE}']") is not None
            assert len(obj.findall(".//Point")) == (80 if k in ("v1", "v2") else 59)
            if k in ("v1", "v2"):
                gain = m.PREFIX + k.upper() + "_GAIN"
                assert f"(>L:{gain}," in code
                assert (
                    route.find(f"WwiseRTPC[@RTPCName='{gain}']").get("LocalVar") == gain
                )
                assert obj.find(f".//ObjectRef[@Name='{gain}']").get("ID") == gp.find(
                    f".//GameParameter[@Name='{gain}']"
                ).get("ID")
        assert obj.find(".//Property[@Name='IsLoopingEnabled']").get("Value") == str(
            m.loop(k)
        )
        assert obj.findtext(".//AudioFile") == m.wav(k).name
        src = obj.find(".//AudioFileSource").get("ID")
        assert src == ids.find(f".//File[@Name='{m.wav(k).name}']/WObject").get("ID")
        fs, x = wavfile.read(folder / m.wav(k))
        assert (
            fs == m.FS
            and x.dtype == np.int16
            and np.array_equal(x, np.rint(samples[k] * 32768))
        )
        pcm[k] = x.astype(float)
    original = wavfile.read(PROJECT / m.ORIG / "elec03_inverters_lp.wav")[1]
    assert max(abs(pcm["low"] + pcm["v1"] + pcm["v2"] - original)) <= 1
    print(
        folder,
        "PASS",
        len(samples),
        "new WAV;",
        len(m.OLD),
        "existing; max reconstruction error <=1 LSB",
    )
    for f in BASE:
        print(f, sha(folder / f)[:12])


def candidate():
    backup()
    samples = m.media()
    for f, v in generate(samples).items():
        (DST / f).parent.mkdir(exist_ok=True, parents=True)
        (DST / f).write_bytes(v)
    (DST / m.ORIG).mkdir(exist_ok=True, parents=True)
    for k, x in samples.items():
        assert not (PROJECT / m.wav(k)).exists()
        wavfile.write(DST / m.wav(k), m.FS, np.rint(x * 32768).astype("<i2"))
    check(DST)


def promote():
    check(DST)
    files = [m.wav(k) for k in m.media()] + list(BASE)
    assert all(sha(PROJECT / f) == h for f, h in BASE.items())
    assert all(not (PROJECT / f).exists() for f in files if f not in BASE)
    changed = []
    try:
        for f in files:
            dest = PROJECT / f
            tmp = dest.with_name(dest.name + ".space04.tmp")
            assert not tmp.exists()
            shutil.copy2(DST / f, tmp)
            assert sha(tmp) == sha(DST / f)
            if f in BASE:
                assert sha(dest) == BASE[f]
                os.replace(tmp, dest)
            else:
                os.rename(tmp, dest)
            changed.append(f)
        check(PROJECT)
    except BaseException:
        for f in reversed(changed):
            if sha(PROJECT / f) == sha(DST / f):
                if f in BASE:
                    shutil.copy2(SRC / f, PROJECT / f)
                else:
                    recovery = m.OUT / "interrupted" / f
                    recovery.parent.mkdir(parents=True, exist_ok=True)
                    os.rename(PROJECT / f, recovery)
        raise


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions")
    if sys.argv[1:] == ["candidate"]:
        candidate()
    elif sys.argv[1:] == ["promote"]:
        promote()
    elif sys.argv[1:] == ["verify"]:
        check(PROJECT)
    else:
        raise SystemExit("candidate | promote | verify")
