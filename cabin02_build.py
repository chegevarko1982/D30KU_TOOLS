"""CABIN-02 B. Isolate cabin distance curves from startup and other effects."""
import copy
import json
import shutil
import xml.etree.ElementTree as ET

import numpy as np
import door01_build as db
import door01_check as d
import window02_build as win
import window_check
import wwise02_build as b
import wwise_current as current

BASE = win.PROJECT
PROJECT = d.ROOT / "Wwise03-CABIN02"
ROOTS = [f"d30_e{i}_inside_continuous" for i in (1,2,3)] + ["d30_apu_run_inside_rpm"]
# Wwise distance attenuation is nonpositive. Offset exactly once on each parent.
OFFSET = 4.


def shape(obj, name):
    body = "_body_" in name
    door = 30.8 if "eng13" in name else 35.3 if "eng2" in name else 36.6
    x = np.array([0,door-27,door-21,door-14,door-8,door-4,door,door+1.1])
    trim = [2,2,1.3,.5,0,0,0,0] if body else [4,4,2.4,.4,-1,-1.5,-1.5,0]
    lpf = [0,0,4,10,16,19,19,0] if body else [0,0,23,39,47,51,51,0]
    for tag,values in (("VolumeDry",trim),("LowPassFilter",lpf)):
        curve = obj.find(f".//Curve[@Name='{tag}']")
        points = curve.find("PointList")
        xp,yp = np.array([(float(p.findtext("XPos")),float(p.findtext("YPos"))) for p in points]).T
        xx = np.unique(np.r_[xp,x])
        old = np.interp(xx,xp,yp)
        delta = np.interp(xx,x,values)
        new = old + delta - OFFSET if tag=="VolumeDry" else np.maximum(old,delta)
        assert np.all(new <= (0 if tag=="VolumeDry" else 100))
        assert np.min(np.diff(xx))>1.e-5
        points.clear()
        for i,(r,y) in enumerate(zip(xx,new)):
            p = ET.SubElement(points,"Point")
            ET.SubElement(p,"XPos").text = f"{r:.10g}"
            ET.SubElement(p,"YPos").text = f"{y:.10g}"
            ET.SubElement(p,"Flags").text = "5" if i==0 else "37" if i==len(xx)-1 else "0"
            if i<len(xx)-1:
                ET.SubElement(p,"SegmentShape").text = "Linear"


def author():
    att,am = (ET.parse(BASE/rel) for rel in (d.ATT_REL,d.AM_REL))
    cl = att.find(".//ChildrenList")
    refs = {}
    allowed = set()
    for name in ROOTS:
        root, = am.findall(f".//BlendContainer[@Name='{name}']")
        assert root.find("./PropertyList/Property[@Name='Volume']") is None
        db.set_property(root,"Volume","Real64","4")
        allowed.add(int(root.get("ShortID")))
        for obj in root.iter():
            ref = obj.find("./ReferenceList/Reference[@Name='Attenuation']/ObjectRef")
            if ref is None:
                continue
            old = ref.get("Name")
            assert old.startswith(("d30ku_inside_eng","d30ku_inside_apu"))
            allowed.add(int(obj.get("ShortID")))
            if old not in refs:
                original, = cl.findall(f"./Attenuation[@Name='{old}']")
                allowed.add(int(original.get("ShortID")))
                clone = copy.deepcopy(original)
                idx = len(refs)+1
                for j,item in enumerate(v for v in clone.iter() if v.get("ID")):
                    item.set("ID",b.guid_seq(0xCB02,idx*10+j))
                clone.attrib.update(Name="cab02_"+old,ShortID=str(126020000+idx))
                allowed.add(int(clone.get("ShortID")))
                shape(clone,old)
                cl.append(clone)
                refs[old] = clone
            ref.attrib.update(Name=refs[old].get("Name"),ID=refs[old].get("ID"))
    assert len(refs)==10
    return {d.AM_REL:am,d.ATT_REL:att},allowed


def verify(dst):
    docs,allowed = author()
    for rel,tree in docs.items():
        actual = ET.parse(dst/rel)
        for t in (tree,actual):
            ET.indent(t,space="\t")
        assert ET.tostring(tree.getroot())==ET.tostring(actual.getroot())
    old,before = window_check.unpack(BASE/"Stage"/d.PCK_NAME)
    media,after = window_check.unpack(dst/"Stage"/d.PCK_NAME)
    assert media==old and len(media)==181
    changed = {k for k in before.keys()|after.keys() if before.get(k)!=after.get(k)}
    assert all(i in allowed and kind in (2,9,14) for kind,i in changed), sorted(changed)
    assert {i for kind,i in changed if kind==14 and i>=126020001}==set(range(126020001,126020011))
    current.p.guard(dst/"Stage",{k:v for k,v in current.expected("WINDOW02" if "WINDOW02" in current.projects else "All").items() if k!=d.PCK_NAME})
    print("CABIN-02 B PASS",len(changed),"HIRC changes, 181 media identical")


def build():
    if not __debug__ or PROJECT.exists():
        raise ValueError("A fresh CABIN-02 directory and assertions are required")
    current.p.guard(BASE/"Stage",current.expected("WINDOW02" if "WINDOW02" in current.projects else "All"))
    win.verify(BASE)
    docs,_ = author()
    shutil.copytree(BASE,PROJECT,ignore=shutil.ignore_patterns(".cache*","*.prof","*.wsettings","*.validationcache",
        "GeneratedPCK","GeneratedSoundBanks","Stage","Stage.json","*.akd"))
    for rel,tree in docs.items():
        ET.indent(tree,space="\t")
        tree.write(PROJECT/rel,encoding="utf-8",xml_declaration=True)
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
