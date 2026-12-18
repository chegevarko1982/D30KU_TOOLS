"""Build WINDOW-01 A from the unchanged, accepted DOOR-01 project, never from DEV outputs."""
import argparse
import copy
import json
from pathlib import Path
import shutil
import xml.etree.ElementTree as ET

import numpy as np
import door01_build as db
import door01_check as d
import wwise02_build as b
from window01 import PORTS, LVARS, aperture

BASE = d.ACTIVE_DIR
PROJECT = d.ROOT / "Wwise03-WINDOW01"
SIDES = ("left", "right")
ATT = "d30ku_cockpit_window_5m"
MASTER = "D30KU_T154SND_MASTER_CUT"
TAS = "D30KU_WINDOW_TAS"
GPU = "D30KU_GPU_ACTIVE"
WORK = (d.AM_REL, d.ATT_REL, d.GP_REL, d.EV_REL)


def xml_bytes():
    raw = (BASE / "Stage/sound.xml").read_bytes()
    marker = b"  </SimVarSounds>"
    assert raw.count(marker) == 1
    bindings = {r.get("RTPCName"): r for r in ET.fromstring(raw).iter("WwiseRTPC")}
    events = []
    for side, pos, var in zip(SIDES, PORTS, LVARS):
        sound = ET.Element("Sound", WwiseData="true", WwiseEvent="window_" + side,
                           LocalVar=var, Continuous="true", ViewPoint="Inside",
                           PositionX=str(pos[0]), PositionY=str(pos[1]), PositionZ=str(pos[2]),
                           FadeOutType="1", FadeOutTime="0.08")
        ET.SubElement(sound, "Range", LowerBound="0.20", UpperBound="3.1")
        ET.SubElement(sound, "WwiseRTPC", LocalVar=var, RTPCName="D30KU_WINDOW_" + side.upper())
        ET.SubElement(sound, "WwiseRTPC", SimVar="AIRSPEED TRUE", Units="knots", RTPCName=TAS)
        ET.SubElement(sound, "WwiseRTPC", LocalVar=GPU, RTPCName=GPU)
        for key in ("SIMVAR_TURB_ENG_N2_1", "SIMVAR_TURB_ENG_N2_2", "SIMVAR_TURB_ENG_N2_3",
                    "D30KU_APU_RPM", "D30KU_GPU_IDLE_GAIN", "D30KU_GPU_RUN_GAIN",
                    "D30KU_GPU_LOAD", "D30KU_GPU_DIP", "D30KU_DEV_GPU_ATTEN_PCT", MASTER):
            ET.SubElement(sound, "WwiseRTPC", bindings[key].attrib)
        ET.indent(sound, space="  ", level=2)
        events.append(b"    " + ET.tostring(sound, encoding="utf-8") + b"\n")
    return raw.replace(marker, b"".join(events) + marker)


def parameters(doc):
    cl = doc.find(".//ChildrenList")
    for idx, (name, lo, hi, ramp) in enumerate((
        ("D30KU_WINDOW_LEFT", -1, 3, .075), ("D30KU_WINDOW_RIGHT", -1, 3, .075),
        (TAS, 0, 600, .2), (GPU, 0, 1, 0)
    )):
        gp = ET.SubElement(cl, "GameParameter", Name=name, ID=b.guid_seq(0xD000, idx+1))
        for key, value in (("InitialValue", 0), ("Min", lo), ("Max", hi)):
            db.set_property(gp, key, "Real64", str(value))
        if ramp:
            db.set_property(gp, "RTPCRamping", "int16", "2")
            for key in ("FilterTimeDown", "FilterTimeUp"):
                db.set_property(gp, key, "Real64", str(ramp))
    return {e.get("Name"): e.get("ID") for e in cl}


def attenuation(doc, alloc):
    cl = doc.find(".//ChildrenList")
    obj = copy.deepcopy(cl[0])
    obj.attrib.update(Name=ATT, ID=b.guid_seq(0xD001, 1), ShortID=alloc.alloc_short_id())
    db.set_property(obj, "RadiusMax", "Real64", "5")
    curves = obj.find("CurveUsageInfoList")
    # Calibrated for equal-power panning. Short falloff behind the flight deck.
    for index, (tag, flags, points) in enumerate((
        ("VolumeDry", "3", [(0, 0), (.35, 0), (.669, 0.), (1.444, -4.95),
                            (2., -10), (2.5, -19), (3.4, -35), (4.8, -75), (5, -200)]),
        ("LowPassFilter", "65537", [(0, 0), (1.5, 0), (2.5, 30), (5, 68)]),
        ("Spread", "1", [(0, 70), (.669, 43), (1.444, 55), (3, 65), (5, 80)])
    )):
        old = curves.find(tag+"Usage")
        new = db.make_curve_usage(tag+"Usage", tag, b.guid_seq(0xD001, index+2), flags, points)
        curves.insert(list(curves).index(old), new)
        curves.remove(old)
    cl.append(obj)
    return (ATT, obj.get("ID"), db.ATT_WU_ID)


def opening_curve():
    grid = np.r_[-1., .2, .2 + np.geomspace(.00001, .2, 36), np.linspace(.4125, 1, 48), 3.]
    return [(v, float(10*np.log10(max(1e-20, aperture(v))))) for v in grid]


def author(dst):
    import window_media
    from leaf_bus import MIXER, MixerBuses, WINDS, set_output_bus

    wind_bus = MixerBuses(ET.parse(dst / MIXER).getroot()).route(WINDS)
    docs = {rel: ET.parse(dst/rel).getroot() for rel in WORK}
    forbidden = {x.get("ShortID") for root in docs.values() for x in root.iter()}
    for txt in ("mediaIDs.txt", "structureIDs.txt"):
        forbidden.update((dst/txt).read_text().split())
    alloc = b.IdAllocator(forbidden)
    alloc.next_short = 115000001
    gps = parameters(docs[d.GP_REL])
    att = attenuation(docs[d.ATT_REL], alloc)
    events = docs[d.EV_REL].find(".//ChildrenList")
    mixer = docs[d.AM_REL].find(".//ActorMixer/ChildrenList")
    template = events.find("Event[@Name='Play_D30KU_Tu154M_e1_inside_continuous']")
    groups = window_media.author(dst, alloc, gps)
    for idx, (side, children) in enumerate(zip(SIDES, groups, strict=True)):
        prefix = 0xD002 + idx
        name = "window_" + side
        gp = "D30KU_" + name.upper()
        parent = ET.SubElement(mixer, "BlendContainer", Name="d30ku_"+name,
                               ID=b.guid_seq(prefix, 1), ShortID=alloc.alloc_short_id())
        db.set_property(parent, "3DSpatialization", "int16", "2")
        db.set_property(parent, "OverridePositioning", "bool", "True")
        db.set_virtual_voice(parent)
        db.set_attenuation_ref(parent, att)
        set_output_bus(parent, wind_bus)
        ET.SubElement(parent, "ChildrenList").extend(children)
        ol = ET.SubElement(ET.SubElement(parent, "ObjectLists"), "ObjectList", Name="RTPC")
        for j, (prop, control, pts) in enumerate((
            ("Volume", gp, opening_curve()),
            ("Volume", MASTER, [(0., 0.), (1., -200.)]),
            ("Highpass", gp, [(-1., 34.), (.2, 34.), (.4, 22.), (.7, 9.), (1., 0.), (3., 0.)])
        )):
            rtpc = b.make_rtpc_element(b.guid_seq(prefix, 10+j*2), alloc.alloc_short_id(),
                                       "Pitch" if prop == "Highpass" else prop, control, gps[control],
                                       b.guid_seq(prefix, 11+j*2), pts)
            rtpc.find("PropertyList/Property").set("Value", prop)
            ET.SubElement(ET.SubElement(ol, "Reference"), "Local").append(rtpc)
        event = copy.deepcopy(template)
        event.attrib.update(Name="Play_D30KU_Tu154M_"+name, ID=b.guid_seq(prefix, 2))
        act = event.find(".//Action")
        act.attrib.update(ID=b.guid_seq(prefix, 3), ShortID=alloc.alloc_short_id())
        db.set_property(act, "FadeTime", "Real64", "0.06")
        act.find(".//Reference[@Name='Target']/ObjectRef").attrib.update(Name=parent.get("Name"), ID=parent.get("ID"))
        events.append(event)
    for rel, root in docs.items():
        b.write_wwise_xml(dst/rel, root)
    b.EXPECTED_EVENTS = [e.get("Name") for e in events]
    b.EXPECTED_GPS = list(gps)
    assert len(b.EXPECTED_EVENTS) == 21 and len(gps) == 22


def manifest(dst):
    files = [*WORK, d.META_REL, Path("FlightSim.mediaid"), Path("Stage.json")]
    files.extend(p.relative_to(dst) for p in sorted((dst / d.ORIG_REL).glob("*.wav")))
    return {"variant": "WINDOW-01 A", "baseline_pck": d.FILTER_PCK_SHA,
            "files": {p.as_posix(): d.sha256_file(dst/p) for p in files}}


def build(dst):
    dst = dst.resolve()
    if dst.exists() or not (dst == PROJECT or dst.is_relative_to((d.ROOT / ".astra").resolve())):
        raise ValueError("Choose a fresh local candidate directory")
    for rel, sha in d.PROMOTED_DOOR01_HASHES.items():
        if not rel.startswith("GeneratedPCK/"):
            assert d.sha256_file(BASE / rel) == sha, rel
    shutil.copytree(BASE, dst, ignore=shutil.ignore_patterns(
        ".cache*", "*.prof", "*.wsettings", "*.validationcache", "GeneratedPCK", "GeneratedSoundBanks",
        "Stage", "Stage.json", "*.akd"))
    author(dst)
    count = len(list((dst / d.ORIG_REL).glob("*.wav")))
    assert 76 < count <= 200
    b.WWISE_PROJECT = dst
    pck = b.generate_bank_and_pck(count)
    stage = dst / "Stage"
    stage.mkdir()
    shutil.copyfile(pck, stage / d.PCK_NAME)
    (stage / "sound.xml").write_bytes(xml_bytes())
    hashes = {p.name: d.sha256_file(p) for p in sorted(stage.iterdir())}
    (dst / "Stage.json").write_text(json.dumps(hashes, indent=2), encoding="utf-8")
    (dst / "WINDOW-01.json").write_text(json.dumps(manifest(dst), indent=2), encoding="utf-8")
    print(count, hashes)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("out", type=Path)
    build(ap.parse_args().out)
