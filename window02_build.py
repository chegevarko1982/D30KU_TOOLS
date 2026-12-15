"""Build the quiet window wind layer, preserving all other AIR-02 media and objects."""
import json
import math
import shutil
import xml.etree.ElementTree as ET

import air02_build as air
import door01_check as d
import window_check
import wwise02_build as b
import wwise_current as current

BASE = air.PROJECT
PROJECT = d.ROOT / "Wwise03-WINDOW02"


def author(root):
    ids = set()
    for side in ("left", "right"):
        sound, = root.findall(f".//Sound[@Name='win01_{side}_wind']")
        ids.add((2, int(sound.get("ShortID"))))
        rtpc, = [r for r in sound.iter("RTPC") if r.find(".//ObjectRef[@Name='D30KU_WINDOW_TAS']") is not None]
        assert rtpc.find("./PropertyList/Property[@Name='PropertyName']").get("Value") == "Volume"
        points = rtpc.find(".//PointList")
        original = [(float(p.findtext("XPos")), float(p.findtext("YPos"))) for p in points]
        speeds = [0, 3, 3.01, 3.02, 3.05] + [3+i/10 for i in range(1,51)]
        values = [(0,-200), (3,-200)]
        for speed in speeds[2:]:
            t = (speed-3)/5
            values.append((speed, 32*math.log10(speed/12) + 20*math.log10(t*t*(3-2*t)) - 30))
        values.extend((x, y-30) for x,y in original if x>8)
        flags = points[0].findtext("Flags"), points[-1].findtext("Flags")
        points.clear()
        for i,(x,y) in enumerate(values):
            point = ET.SubElement(points,"Point")
            ET.SubElement(point,"XPos").text = str(x)
            ET.SubElement(point,"YPos").text = f"{y:.7f}"
            ET.SubElement(point,"Flags").text = flags[0] if not i else flags[1] if i==len(values)-1 else "0"
            ET.SubElement(point,"SegmentShape").text = "Linear"
    return ids


def verify(dst):
    root = ET.parse(BASE/d.AM_REL)
    ids = author(root)
    actual = ET.parse(dst/d.AM_REL)
    for tree in (root,actual):
        ET.indent(tree, space="\t")
    assert ET.tostring(root.getroot()) == ET.tostring(actual.getroot())
    old, before = window_check.unpack(BASE/"Stage"/d.PCK_NAME)
    media, after = window_check.unpack(dst/"Stage"/d.PCK_NAME)
    assert media == old and len(media)==181 and before.keys()==after.keys()
    changed = {k for k in before if before[k]!=after[k]}
    assert changed==ids,changed
    current.p.guard(dst/"Stage",{k:v for k,v in current.expected("AIR02" if "AIR02" in current.projects else "All").items() if k!=d.PCK_NAME})
    print("WINDOW-02 PASS, changed HIRC",sorted(changed), "media unchanged",len(media))


def build():
    if not __debug__ or PROJECT.exists():
        raise ValueError("A fresh WINDOW-02 directory and assertions are required")
    current.p.guard(BASE/"Stage",current.expected("AIR02" if "AIR02" in current.projects else "All"))
    air.verify(BASE)
    shutil.copytree(BASE,PROJECT,ignore=shutil.ignore_patterns(".cache*","*.prof","*.wsettings","*.validationcache",
        "GeneratedPCK","GeneratedSoundBanks","Stage","Stage.json","*.akd"))
    path = PROJECT/d.AM_REL
    tree = ET.parse(path)
    author(tree)
    ET.indent(tree, space="\t")
    tree.write(path, encoding="utf-8",xml_declaration=True)
    meta = ET.parse(BASE/d.META_REL)
    b.EXPECTED_EVENTS = [e.get("Name") for e in meta.findall(".//Events/Event")]
    b.EXPECTED_GPS = [e.get("Name") for e in meta.findall(".//GameParameters/GameParameter")]
    b.WWISE_PROJECT = PROJECT
    pck = b.generate_bank_and_pck(181)
    stage = PROJECT/"Stage"
    shutil.copytree(BASE/"Stage",stage,ignore=shutil.ignore_patterns(d.PCK_NAME))
    shutil.copyfile(pck,stage/d.PCK_NAME)
    hashes = {p.name:d.sha256_file(p) for p in sorted(stage.iterdir())}
    (PROJECT/"Stage.json").write_text(json.dumps(hashes,indent=2))
    print(hashes[d.PCK_NAME])
    verify(PROJECT)


if __name__=="__main__":
    build()
