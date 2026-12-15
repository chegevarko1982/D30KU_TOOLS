"""Build an isolated panel candidate from WINDOW-01 and the local approved audio."""
import argparse
import hashlib
import copy
import json
import re
from pathlib import Path
import shutil
import xml.etree.ElementTree as ET

import numpy as np
from scipy.io import wavfile

import door01_check as d
import door01_build as db
import window_build as w
import window_check as check
import wwise02_build as b

BASE = w.PROJECT
LOCAL = d.ROOT / ".astra"
PROJECT = d.ROOT / "Wwise03-PANEL01"
FS = 48000


def approved():
    """Extract the approved PCM and verify that the slices reconstruct all three demos."""
    result = {}
    for family, preview, sha, samples in [
        ("toggle", "SWITCH-02/SWITCH-02-C", "5de5f7efaddd54a7b8580070ee127751133f3bdcf2b36be9a5ee9798cf1e27b0",
         [(f"toggle_{i+1}_{r+1}", 28800+32640*i+240000*r, 11520) for r in range(2) for i in range(6)]),
        ("rot", "SWITCH-01/SWITCH-01-B2", "d60a546436f5eb7134f7e85b055d7518e4d06dc3024e083b74d5667a149e1955",
         [(f"rot_{i+1}", round(t*FS), 9600) for i,t in enumerate((4.38,4.93,5.46,5.68))]),
        ("cap", "CAP-07/CAP-07-C", "5fefd74c98459a91782bb61a7301a24252cc24d7e4deac7b9a84ce05b14d8f62",
         [(f"cap_{side}_{part}", a, z-a) for side,lo,hi in [("open",22,34),("close",128,138)]
          for part,a,z in [("motion",lo*1600,hi*1600-960),("stop",hi*1600-960,hi*1600+9600)]])
    ]:
        path = LOCAL / "previews" / (preview+".wav")
        assert d.sha256_file(path) == sha
        fs, x = wavfile.read(path)
        assert fs == FS and x.dtype == np.int16
        if x.ndim == 2:
            x = x[:,0]
        rebuilt = np.zeros_like(x)
        for key, start, n in samples:
            y = x[start:start+n].copy()
            assert y.any() and abs(int(y[0])) < 64 and y[-1] == 0, (key,y[0],y[-1])
            result[key] = y
            rebuilt[start:start+n] = y
        if family == "rot":
            for i,t in zip((2,1,4,3), (5.90,6.12,6.89,7.17)):
                start = round(t*FS)
                rebuilt[start:start+9600] = result[f"rot_{i}"]
            assert np.array_equal(rebuilt[4*FS:8*FS], x[4*FS:8*FS])
        else:
            assert np.array_equal(rebuilt,x)
    assert len({x.tobytes() for x in result.values()}) == 20
    return result


def author(dst, samples):
    docs = {rel: ET.parse(dst/rel).getroot() for rel in w.WORK}
    am = docs[d.AM_REL].find(".//ActorMixer/ChildrenList")
    events = docs[d.EV_REL].find(".//ChildrenList")
    gps = {x.get("Name"):x.get("ID") for x in docs[d.GP_REL].iter("GameParameter")}
    busdoc = ET.parse(dst/"Master-Mixer Hierarchy/Default Work Unit.wwu")
    busname = "instrument_inside_generic"
    bus = (busname, busdoc.find(f".//Bus[@Name='{busname}']").get("ID"), busdoc.find(".//WorkUnit").get("ID"))
    ids = ET.parse(dst/"FlightSim.mediaid")
    sfx = ids.find(".//MediaIDs/Language[@Name='SFX']")
    forbidden = {x.get("ShortID") for root in docs.values() for x in root.iter()}
    forbidden.update(x.get("ID") for x in ids.iter("MediaID"))
    for name in ("mediaIDs.txt","structureIDs.txt"):
        forbidden.update((dst/name).read_text().split())
    alloc = b.IdAllocator(forbidden)
    alloc.next_short = 117000001
    short = alloc.alloc_short_id
    sounds = {}
    for i,(key,x) in enumerate(samples.items()):
        prefix = 0xE200+i
        name = "panel_"+key
        filename = name+".wav"
        sid = b.guid_seq(prefix,2)
        sounds[key] = b.make_sound_element(alloc,name,filename,b.guid_seq(prefix,1),short(),sid,
            0.,bus,False,[("Volume",w.MASTER,gps[w.MASTER],[(0.,0.),(1.,-200.)])],
            prefix,override_positioning=False)
        obj = ET.SubElement(ET.SubElement(sfx,"File",Name=filename),"WObject",ID=sid)
        ET.SubElement(obj,"MediaID",ID=short())
        wavfile.write(dst/d.ORIG_REL/filename, FS, x)

    def random_group(name, index, children, avoid):
        parent = ET.Element("RandomSequenceContainer",Name=name,ID=b.guid_seq(0xE300,index),ShortID=short())
        for prop, typ, val in [("RandomOrSequence","int16","1"),("NormalOrShuffle","int16","1"),
                               ("RandomAvoidRepeating","bool","True"),("RandomAvoidRepeatingCount","int32",str(avoid))]:
            db.set_property(parent,prop,typ,val)
        ET.SubElement(parent,"ChildrenList").extend(children)
        return parent

    profiles = [random_group(f"panel_profile_{i}",i,[sounds[f"toggle_{i}_{r}"] for r in (1,2)],1)
                for i in range(1,7)]
    roots = {"panel_toggle":random_group("panel_toggle",7,profiles,3),
             "panel_rot":random_group("panel_rot",8,[sounds[f"rot_{i}"] for i in range(1,5)],2)}
    roots.update({"panel_"+k:v for k,v in sounds.items() if k.startswith("cap_")})
    for i,(key,parent) in enumerate(roots.items()):
        am.append(parent)
        evt = copy.deepcopy(events.find("Event"))
        evt.attrib.update(Name="Play_D30KU_Tu154M_"+key,ID=b.guid_seq(0xE400+i,1))
        act = evt.find(".//Action")
        act.attrib.update(ID=b.guid_seq(0xE400+i,2),ShortID=short())
        db.set_property(act,"FadeTime","Real64","0")
        act.find(".//Reference[@Name='Target']/ObjectRef").attrib.update(Name=parent.get("Name"),ID=parent.get("ID"))
        events.append(evt)
    for rel in [d.AM_REL,d.EV_REL]:
        b.write_wwise_xml(dst/rel,docs[rel])
    ET.indent(ids,space="  ")
    ids.write(dst/"FlightSim.mediaid",encoding="utf-8",xml_declaration=True)
    b.EXPECTED_EVENTS = [x.get("Name") for x in events]
    b.EXPECTED_GPS = list(gps)


def xml_bytes():
    raw = (BASE/"Stage/sound.xml").read_bytes()
    # Preserve the pulse semantics and the master cut. The aggregate cap
    # pulse cannot disambiguate direction, so retain its legacy binding.
    for var, name, original in [("metal", "toggle", "toggle_latching"),
                                ("rot", "rot", "rotary_selector")]:
        ctrl = "T154SND_clk_" + var
        pattern = rb'<Sound [^>]*LocalVar="' + ctrl.encode() + rb'"[^>]*>.*?</Sound>'
        match, = re.finditer(pattern, raw, re.S)
        node = ET.fromstring(match.group())
        assert node.attrib.pop("FileName") == "d30_cockpit_" + original
        assert node.get("Continuous") == "false" and node.get("ViewPoint") == "Inside"
        assert len(node) == 1 and node[0].get("LocalVar") == "T154SND_master_cut"
        node.attrib.update(WwiseData="true", WwiseEvent="panel_"+name)
        node.remove(node[0])
        ET.SubElement(node, "WwiseRTPC", LocalVar="T154SND_master_cut", RTPCName=w.MASTER)
        ET.indent(node, space="  ", level=2)
        raw = raw[:match.start()] + ET.tostring(node, encoding="utf-8") + raw[match.end():]
    return raw


def verify(dst):
    check.guard(BASE)
    fingerprint = hashlib.sha256(json.dumps(w.manifest(dst)["files"],sort_keys=True).encode()).hexdigest()
    assert fingerprint == "6838a07f3671e777e46a93ba76e38eb448029d134229cb47d322b85d72ab8454"
    stage = dst/"Stage"
    assert (stage/"sound.xml").read_bytes() == xml_bytes()
    media, objects = check.unpack(stage/d.PCK_NAME)
    old, before = check.unpack(BASE/"Stage"/d.PCK_NAME)
    assert len(media) == 164 and old.items() <= media.items()
    assert {k for k,v in before.items() if objects.get(k)!=v} == {(7,100000011)}
    meta = ET.parse(dst/d.META_REL)
    events = meta.findall(".//Events/Event")
    assert len(events) == 27 and len(meta.findall(".//GameParameters/GameParameter")) == 22
    files = {int(x.get("Id")): x.findtext("ShortName") for x in meta.findall(".//Media/File")}
    assert files.keys() == media.keys()
    groups = {}
    for event in events:
        if not event.get("Name").startswith("Play_D30KU_Tu154M_panel_"):
            continue
        assert event.get("DurationType") == "OneShot"
        key = event.get("Name").split("_panel_")[1]
        groups[key] = {files[int(x.get("Id"))] for x in event.iter("MediaRef")}
    assert set(groups) == {"toggle","rot","cap_open_motion","cap_open_stop","cap_close_motion","cap_close_stop"}
    for key, names in groups.items():
        assert len(names) == {"toggle":12,"rot":4}.get(key,1)
        assert all(n.startswith("panel_"+key) for n in names)
    # Wwise bank version 145. Check avoidance count and child list in each
    # compiled random container, including the two takes of each profile.
    assert meta.getroot().get("SoundBankVersion") == "145"
    groups_bin = sorted((int.from_bytes(v[59:61],"little"),int.from_bytes(v[65:69],"little"))
                        for (kind,_),v in objects.items() if kind == 5)
    assert groups_bin == [(1,2)]*6 + [(2,4),(3,6)]
    print("PASS PANEL-01: 164 media, 27 events, 22 parameters, 8 random containers")


def build(dst):
    dst = dst.resolve()
    if not __debug__ or dst.exists() or not (dst == PROJECT or dst.is_relative_to(LOCAL.resolve())):
        raise ValueError("Choose a fresh PANEL-01 or .astra directory with assertions enabled")
    check.guard(BASE)
    samples = approved()
    shutil.copytree(BASE,dst,ignore=shutil.ignore_patterns(
        ".cache*","*.prof","*.wsettings","*.validationcache","GeneratedPCK","GeneratedSoundBanks",
        "Stage","Stage.json","*.akd","WINDOW-01.json"))
    author(dst,samples)
    b.WWISE_PROJECT = dst
    pck = b.generate_bank_and_pck(164)
    stage = dst/"Stage"
    stage.mkdir()
    shutil.copyfile(pck,stage/d.PCK_NAME)
    (stage/"sound.xml").write_bytes(xml_bytes())
    hashes = {p.name:d.sha256_file(p) for p in sorted(stage.iterdir())}
    (dst/"Stage.json").write_text(json.dumps(hashes,indent=2))
    verify(dst)
    print(hashes)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("out",type=Path)
    build(parser.parse_args().out)
