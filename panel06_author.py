"""PANEL-06 C. Offline candidate, verify, then explicit local source promotion."""

import copy
import csv
import hashlib
import math
import os
import shutil
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np

from panel03_author import PREFIX
from panel04_author import AM, EV, KEYS, MODEL, XML, P
from panel06_preview import OUT, PROFILES, camera_positions

ATT = Path("Attenuations/D30KU_Tu154M.wwu")
SRC, DST = OUT / "before-C", OUT / "candidate-C"
BASE = {
    AM: "a63edcafd4243bf8aa5c1366ff382338d5c505fa8fea45fafce67db0726b0eff",
    EV: "a8be93393efa00d1829c20a7c57dcc5475bf0f4726d466d83064c69510dbbc2e",
    ATT: "1baf490a8c61ce719114218536ccdd6165760f9915380471830d26d03f5df9cb",
    XML: "36d846ab464fef91ee51a14ab1a145ebf6ccde0cf42c74f3630f35d761aa577a",
    MODEL: "f9992e1f533b3eb8571842e34a5517bc9abec6b5d90a2035ead51503a19be489",
}
GROUPS = {"metal": "panel_toggle", "metal2": "panel05_metal2", "rot": "panel_rot"}
SLEEVE = "panel_sleeve_c"
NAME = "panel06_c"


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def guid(i):
    return "{B1E1F606-304B-4154-8001-" + f"{i:012X}" + "}"


def prepare():
    assert all(sha(P / f) == h for f, h in BASE.items())
    for f, h in BASE.items():
        dest = SRC / f
        dest.parent.mkdir(parents=True, exist_ok=True)
        if not dest.exists():
            shutil.copy2(P / f, dest)
        assert sha(dest) == h


def rows():
    assert sha(OUT / "map.csv").startswith("327bcc05048c")
    assert (
        sha(OUT / "PANEL06-C.wav")
        == "c76fd9d4f048e3a272589968a17ceb761b56d1d67f2f527891882bbb136e2838"
    )
    with (OUT / "map.csv").open(encoding="utf-8-sig") as file:
        result = [r for r in csv.DictReader(file) if r["family"] in GROUPS]
    assert len(result) == 164 and len({r["lvar"] for r in result}) == 156
    assert {r["lvar"] for r in result if r["lvar"] in KEYS} == set(KEYS)
    return result


def render(e, level=4):
    ET.indent(e, space="\t", level=level)
    return ET.tostring(e, encoding="utf-8").rstrip().replace(b"\n", b"\r\n")


def append(raw, items):
    marker = b"\t\t\t</ChildrenList>\r\n\t\t</WorkUnit>"
    assert raw.count(marker) == 1
    return raw.replace(
        marker, b"".join(b"\t" * 4 + render(e) + b"\r\n" for e in items) + marker
    )


def attenuation(raw):
    root = ET.fromstring(raw)
    obj = root.find(".//Attenuation[@Name='d30ku_cockpit_window_5m']")
    obj.attrib.update(Name=NAME, ID=guid(0), ShortID="146000000")
    obj.find("./PropertyList/Property[@Name='RadiusMax']").set("Value", "9")
    low = obj.find(".//LowPassFilterUsage/CurveUsageInfo")
    low.remove(low.find("Curve"))
    low.set("CurveToUse", "None")
    assert PROFILES["C"] == (0.25, 0.60)
    # Preserve C through 6 m, fade beyond the cockpit rather than cutting abruptly.
    dry = [(i / 5, -20 * math.log10(1 + max(0, i / 5 - 0.6) / 2.4)) for i in range(31)]
    dry.extend([(7, -24), (8, -48), (9, -200)])
    for i, (name, values) in enumerate(
        [("VolumeDry", dry), ("Spread", [(0, 40), (9, 40)])], 1
    ):
        curve = obj.find(f".//Curve[@Name='{name}']")
        curve.set("ID", guid(i))
        points = curve.find("PointList")
        points.clear()
        for j, (x, y) in enumerate(values):
            pt = ET.SubElement(points, "Point")
            for k, v in [
                ("XPos", x),
                ("YPos", round(y, 7)),
                ("Flags", 5 if j == 0 else 37 if j == len(values) - 1 else 0),
                ("SegmentShape", "Linear"),
            ]:
                ET.SubElement(pt, k).text = str(v)
    return append(raw, [obj]), root.find(".//WorkUnit").get("ID")


def mixer(raw, unit):
    for name in [*GROUPS.values(), SLEEVE]:
        marker = f'<RandomSequenceContainer Name="{name}"'.encode()
        assert raw.count(marker) == 1
        i = raw.index(marker)
        j = raw.index(b"<ChildrenList>", i)
        group = ET.fromstring(raw[i:j] + b"</RandomSequenceContainer>")
        props = group.find("PropertyList")
        for key, kind, val in [
            ("3DSpatialization", "int16", "2"),
            ("OverridePositioning", "bool", "True"),
        ]:
            ET.SubElement(props, "Property", Name=key, Type=kind, Value=val)
        ref = ET.SubElement(
            ET.SubElement(group, "ReferenceList"), "Reference", Name="Attenuation"
        )
        ET.SubElement(ref, "ObjectRef", Name=NAME, ID=guid(0), WorkUnitID=unit)
        raw = (
            raw[:i] + render(group, 6).split(b"</RandomSequenceContainer>")[0] + raw[j:]
        )
    return raw


def routes(data):
    from panel06_rpn import fallback, output

    for family, name in GROUPS.items():
        # Common cockpit source for unresolved pulses, between crew stations.
        yield name, name, fallback(family), (0, 0.75, 19.1)
    first = True
    for i, r in enumerate(data):
        target = SLEEVE if r["lvar"] in KEYS else GROUPS[r["family"]]
        event = f"panel06_{r['family']}_{i:03}"
        if target == SLEEVE and first:
            first = False
            event = SLEEVE
        yield (
            event,
            target,
            output(r),
            (-float(r["x_m"]), float(r["y_m"]), float(r["z_m"])),
        )


def bindings(ev, xml, data):
    tree = ET.fromstring(ev)
    sounds = ET.fromstring(xml)
    extra = []
    blocks = {k: [] for k in [*GROUPS.values(), SLEEVE]}
    for i, (name, target, var, xyz) in enumerate(routes(data)):
        if name != target:
            e = copy.deepcopy(tree.find(f".//Event[@Name='{PREFIX + target}']"))
            e.attrib.update(Name=PREFIX + name, ID=guid(1000 + i * 2))
            e.find(".//Action").attrib.update(
                ID=guid(1001 + i * 2), ShortID=str(146000100 + i)
            )
            extra.append(e)
        node = copy.deepcopy(sounds.find(f".//Sound[@WwiseEvent='{target}']"))
        node.attrib.update(WwiseEvent=name, LocalVar=var)
        for axis, v in zip("XYZ", xyz, strict=True):
            node.set("Position" + axis, str(v))
        node.tail = None
        ET.indent(node, space="  ", level=2)
        blocks[target].append(
            ET.tostring(node, encoding="utf-8").replace(b"\n", b"\r\n")
        )
    for target, items in blocks.items():
        marker = f'<Sound WwiseData="true" WwiseEvent="{target}"'.encode()
        assert xml.count(marker) == 1
        i = xml.index(marker)
        j = xml.index(b"</Sound>", i) + len(b"</Sound>")
        xml = xml[:i] + b"\r\n    ".join(items) + xml[j:]
    assert len(extra) == 163
    return append(ev, extra), xml


def generate():
    from panel06_rpn import patch_model

    data = rows()
    assert all(sha(SRC / f) == h for f, h in BASE.items())
    blobs = {f: (SRC / f).read_bytes() for f in BASE}
    blobs[ATT], unit = attenuation(blobs[ATT])
    blobs[AM] = mixer(blobs[AM], unit)
    blobs[EV], blobs[XML] = bindings(blobs[EV], blobs[XML], data)
    blobs[MODEL] = patch_model(blobs[MODEL], data)
    return blobs


def check(folder):
    blobs = generate()
    assert all((folder / f).read_bytes() == v for f, v in blobs.items())
    am, ev, att, sound, model = [ET.parse(folder / f) for f in BASE]
    expected = list(routes(rows()))
    events = {e.get("Name"): e for e in ev.iter("Event")}
    bindings_by_var = {
        e.get("LocalVar"): e
        for e in sound.iter("Sound")
        if e.get("LocalVar", "").startswith("D30KU_PANEL06_")
    }
    assert len(bindings_by_var) == len(expected) == 167
    assert len(events) == len(list(ev.iter("Event")))
    assert len({name for name, _, _, _ in expected}) == 167
    event_ids = set()
    for name in events:
        value = 2166136261
        for byte in name.lower().encode("ascii"):
            value = (value * 16777619 & 0xFFFFFFFF) ^ byte
        assert value not in event_ids
        event_ids.add(value)
    assert (
        len(sound.findall(".//Sound"))
        == len(ET.parse(SRC / XML).findall(".//Sound")) + 163
    )
    assert len(events) == len(ET.parse(SRC / EV).findall(".//Event")) + 163
    for tree in (am, ev, att):
        for key in ("ID", "ShortID"):
            ids = [
                e.get(key)
                for e in tree.iter()
                if e.get(key)
                and e.tag
                not in (
                    "ObjectRef",
                    "WorkUnit",
                    "ActiveSource",
                    "MediaID",
                    "PlaylistItem",
                    "AudioFileSourceRef",
                )
            ]
            new = [
                i
                for i in ids
                if i.startswith("{B1E1F606-")
                or (key == "ShortID" and 146000000 <= int(i) < 146001000)
            ]
            assert len(set(new)) == len(new)
    assert not any(
        e.get("LocalVar") in {"T154SND_clk_" + f for f in GROUPS}
        for e in sound.iter("Sound")
    )
    assert all(b"D30KU_PANEL04" not in blobs[f] for f in (XML, MODEL))
    for group in [*GROUPS.values(), SLEEVE]:
        query = f".//RandomSequenceContainer[@Name='{group}']"
        container = am.find(query)
        assert (
            container.find("./PropertyList/Property[@Name='OverridePositioning']").get(
                "Value"
            )
            == "True"
        )
        assert (
            container.find("./PropertyList/Property[@Name='3DSpatialization']").get(
                "Value"
            )
            == "2"
        )
        assert container.find(
            "./ReferenceList/Reference[@Name='Attenuation']/ObjectRef"
        ).get("ID") == guid(0)
        assert ET.tostring(container.find("ChildrenList")) == ET.tostring(
            ET.parse(SRC / AM).find(query + "/ChildrenList")
        )
    positions = []
    for name, target, var, xyz in expected:
        assert (
            model.findtext(".//Component[@ID='D30KU_PANEL06']//UPDATE_CODE").count(
                f"(>L:{var},"
            )
            == 1
        )
        node = bindings_by_var[var]
        assert (
            node.get("WwiseEvent") == name
            and node.get("ViewPoint") == "Inside"
            and node.get("Continuous") == "false"
        )
        assert len(sound.findall(f".//Sound[@LocalVar='{var}']")) == 1
        assert node.find("WwiseRTPC").get("LocalVar") == "T154SND_master_cut"
        assert tuple(float(node.get("Position" + k)) for k in "XYZ") == xyz
        positions.append([-xyz[0], xyz[1], xyz[2]])
        (ref,) = events[PREFIX + name].findall(".//Reference[@Name='Target']/ObjectRef")
        assert ref.get("Name") == target and ref.get("ID") == am.find(
            f".//RandomSequenceContainer[@Name='{target}']"
        ).get("ID")
    curve = att.find(f".//Attenuation[@Name='{NAME}']")
    assert curve.get("ID") == guid(0)
    points = curve.findall(".//Curve[@Name='VolumeDry']//Point")
    x, y = np.array(
        [(float(p.findtext("XPos")), float(p.findtext("YPos"))) for p in points]
    ).T
    assert all(p.findtext("SegmentShape") == "Linear" for p in points)
    assert np.all(np.diff(x) > 0) and np.all(np.diff(y) <= 0) and y[-1] == -200
    assert [float(p.text) for p in curve.findall(".//Curve[@Name='Spread']//YPos")] == [
        40,
        40,
    ]
    dist = np.arange(6001) / 1000
    err = np.max(
        abs(np.interp(dist, x, y) + 20 * np.log10(1 + np.maximum(0, dist - 0.6) / 2.4))
    )
    assert err < 0.00755
    distances = np.array(
        [np.linalg.norm(positions - eye, axis=1) for eye in camera_positions().values()]
    )
    assert distances.min() > 0.05 and distances.max() < 6
    print(
        folder,
        "167 routes; distance range",
        distances.min(),
        distances.max(),
        "max error dB",
        err,
    )
    for f in BASE:
        print(f, sha(folder / f)[:12])


def promote():
    check(DST)
    assert all(sha(P / f) == h for f, h in BASE.items())
    changed = []
    try:
        for f, h in BASE.items():
            assert sha(P / f) == h
            tmp = (P / f).with_suffix(".panel06.tmp")
            assert not tmp.exists()
            shutil.copy2(DST / f, tmp)
            os.replace(tmp, P / f)
            changed.append(f)
        check(P)
    except BaseException:
        for f in reversed(changed):
            if sha(P / f) == sha(DST / f):
                shutil.copy2(SRC / f, P / f)
        raise


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run with assertions enabled")
    if sys.argv[1:] == ["candidate"]:
        prepare()
        for f, blob in generate().items():
            (DST / f).parent.mkdir(exist_ok=True, parents=True)
            (DST / f).write_bytes(blob)
        check(DST)
    elif sys.argv[1:] == ["promote"]:
        promote()
    elif sys.argv[1:] == ["verify"]:
        check(P)
    else:
        raise SystemExit("candidate | promote | verify")
