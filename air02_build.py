"""Build AIR-02 B from the approved AIR-01 C stereo loop, outside the live SDK."""
import argparse
import copy
import json
from pathlib import Path
import re
import shutil
import struct
import xml.etree.ElementTree as ET

import numpy as np
from scipy import signal
from scipy.io import wavfile

import door01_build as db
import door01_check as d
import mech_build
import window_build as w
import window_check
import wwise02_build as b
import wwise_current as current

BASE = d.ROOT / "Wwise03-MECH03"
SOURCE = BASE / "AIR-01-C/Stage"
PROJECT = d.ROOT / "Wwise03-AIR02"
EVENT = "air02_inside"
RATE = 48000
# A virtual distance reference forward of the cabin. Full spread preserves stereo.
ORIGIN = (0., .76, 21.5)
SEATS = [(-.49,.73,19.38), (-1.4,.76,13.), (-1.4,.76,-3.), (-1.4,.76,-11.5)]
BANDS = {"low": (0,-2,2,-2), "mid": (0,-3,3.5,-4), "high": (0,-5,-1,-7)}
TRIM = 30.0


def split():
    rate, pcm = wavfile.read(SOURCE / "d30_air_inside_c.wav")
    assert rate == RATE and pcm.shape == (473117,2) and pcm.dtype == np.int16
    x = pcm.astype(float) / 32768
    # Zero-phase complementary bands with periodic boundary conditions.
    def low(hz):
        sos = signal.butter(2, hz, fs=RATE, output="sos")
        return signal.sosfiltfilt(sos, np.tile(x,(3,1)), axis=0)[len(x):-len(x)]
    bass, body = low(160), low(700)
    for part in (bass, body-bass, x-body):
        scaled = part * 10**(TRIM/20)
        assert np.max(abs(scaled)) < .95
        yield np.rint(scaled*32768).astype("<i2")


def xml_bytes():
    raw = (SOURCE / "sound.xml").read_bytes()
    pattern = rb'    <Sound [^>]*FileName="d30_air_inside_c"[^>]*>.*?</Sound>'
    sound = ET.Element("Sound", WwiseData="true", WwiseEvent=EVENT, SimVar="AIRSPEED TRUE",
                       Units="knots", Index="0", Continuous="true", ViewPoint="Inside",
                       PositionX=str(ORIGIN[0]), PositionY=str(ORIGIN[1]), PositionZ=str(ORIGIN[2]),
                       FadeOutType="1", FadeOutTime="0.25")
    ET.SubElement(sound,"Range",LowerBound="40",UpperBound="2000")
    ET.SubElement(sound,"WwiseRTPC",SimVar="AIRSPEED TRUE",Units="knots",RTPCName=w.TAS)
    ET.SubElement(sound,"WwiseRTPC",LocalVar="T154SND_master_cut",RTPCName=w.MASTER)
    ET.indent(sound, space="  ", level=2)
    result, count = re.subn(pattern, b"    "+ET.tostring(sound), raw, flags=re.S)
    assert count == 1
    return result


def attenuation(doc, alloc, name, gains, prefix):
    cl = doc.find(".//ChildrenList")
    obj = copy.deepcopy(cl[0])
    obj.attrib.update(Name=name, ID=b.guid_seq(prefix,40), ShortID=alloc.alloc_short_id())
    db.set_property(obj,"RadiusMax","Real64","48")
    distance = np.linalg.norm(np.array(SEATS)-ORIGIN, axis=1)
    dry = [(0,gains[0]-max(gains))]
    dry.extend((r,g-max(gains)) for r,g in zip(distance,gains))
    dry.extend([(38,gains[-1]-max(gains)),(48,-200)])
    curves = obj.find("CurveUsageInfoList")
    for j,(tag,flags,pts) in enumerate([("VolumeDry","3",dry),("LowPassFilter","65537",[(0,0),(48,0)]),
                                         ("Spread","1",[(0,100),(48,100)])]):
        old = curves.find(tag+"Usage")
        new = db.make_curve_usage(tag+"Usage",tag,b.guid_seq(prefix,41+j),flags,pts)
        curves.insert(list(curves).index(old),new)
        curves.remove(old)
    cl.append(obj)
    return name,obj.get("ID"),db.ATT_WU_ID


def controls():
    # Preserve the linear-amplitude and playback-rate curves used by the legacy preview.
    speed = np.unique(np.r_[0,40,40+np.geomspace(.001,110,60),np.arange(150,451,10),600])
    vol = np.interp(speed,[40,150,300,450],[0,.35,.60,.75])
    pitch = np.interp(speed,[60,450],[.85,1.2])
    return [("Volume",w.TAS,list(zip(speed,20*np.log10(np.maximum(vol,1e-10))))),
            ("Pitch",w.TAS,list(zip(speed,1200*np.log2(pitch)))),
            ("Volume",w.MASTER,[(0.,0.),(1.,-200.)])]


def author(dst):
    docs = {rel: ET.parse(dst/rel).getroot() for rel in w.WORK}
    am = docs[d.AM_REL].find(".//ActorMixer/ChildrenList")
    events = docs[d.EV_REL].find(".//ChildrenList")
    gps = {x.get("Name"):x.get("ID") for x in docs[d.GP_REL].iter("GameParameter")}
    busdoc = ET.parse(dst/"Master-Mixer Hierarchy/Default Work Unit.wwu")
    busname = "winds_inside_generic"
    bus = (busname,busdoc.find(f".//Bus[@Name='{busname}']").get("ID"),busdoc.find(".//WorkUnit").get("ID"))
    ids = ET.parse(dst/"FlightSim.mediaid")
    sfx = ids.find(".//MediaIDs/Language[@Name='SFX']")
    forbidden = {x.get("ShortID") for doc in docs.values() for x in doc.iter()}
    forbidden.update(x.get("ID") for x in ids.iter("MediaID"))
    for file in ("mediaIDs.txt","structureIDs.txt"):
        forbidden.update((dst/file).read_text().split())
    alloc = b.IdAllocator(forbidden)
    alloc.next_short = 119000001
    short = alloc.alloc_short_id
    guid = lambda n: b.guid_seq(0xE600,n)
    parent = ET.SubElement(am,"BlendContainer",Name=EVENT,ID=guid(1),ShortID=short())
    db.set_virtual_voice(parent)
    children = ET.SubElement(parent,"ChildrenList")
    conversions = ET.parse(dst/"Conversion Settings/Factory Conversion Settings.wwu")
    pcm_ref = copy.deepcopy(conversions.find(".//Conversion[@Name='PCM As Input']"))
    settings = dst/"Conversion Settings/Default Work Unit.wwu"
    conversions = ET.parse(settings)
    pcm_ref.attrib.update(Name="AIR02_PCM", ID=guid(70))
    pcm_ref.find(".//ConversionPlugin").set("ID",guid(71))
    for prop in ("RemoveDCOffset","UseDither"):
        item = ET.SubElement(pcm_ref.find("PropertyList"),"Property",Name=prop,Type="bool")
        ET.SubElement(ET.SubElement(item,"ValueList"),"Value").text = "False"
    conversions.find(".//ChildrenList").append(pcm_ref)
    b.write_wwise_xml(settings,conversions.getroot())
    for i,((key,gains),pcm) in enumerate(zip(BANDS.items(),split(),strict=True)):
        prefix = 0xE610+i
        name = "air02_"+key
        filename = name+".wav"
        wavfile.write(dst/d.ORIG_REL/filename,RATE,pcm)
        sid = b.guid_seq(prefix,2)
        snd = b.make_sound_element(alloc,name,filename,b.guid_seq(prefix,1),short(),sid,
                                   max(gains)-TRIM,bus,True,[],prefix)
        snd.find(".//Reference[@Name='Conversion']/ObjectRef").attrib.update(
            Name=pcm_ref.get("Name"), ID=pcm_ref.get("ID"), WorkUnitID=conversions.find(".//WorkUnit").get("ID"))
        db.set_attenuation_ref(snd,attenuation(docs[d.ATT_REL],alloc,name,gains,prefix))
        db.set_virtual_voice(snd)
        children.append(snd)
        obj = ET.SubElement(ET.SubElement(sfx,"File",Name=filename),"WObject",ID=sid)
        ET.SubElement(obj,"MediaID",ID=short())
    ol = ET.SubElement(ET.SubElement(parent,"ObjectLists"),"ObjectList",Name="RTPC")
    for j,(prop,gp,points) in enumerate(controls()):
        rtpc = b.make_rtpc_element(guid(10+j*2),short(),prop,gp,gps[gp],guid(11+j*2),points)
        ET.SubElement(ET.SubElement(ol,"Reference"),"Local").append(rtpc)
    event = copy.deepcopy(events.find("Event"))
    event.attrib.update(Name="Play_D30KU_Tu154M_"+EVENT,ID=guid(2))
    act = event.find(".//Action")
    act.attrib.update(ID=guid(3),ShortID=short())
    db.set_property(act,"FadeTime","Real64","0.12")
    act.find(".//Reference[@Name='Target']/ObjectRef").attrib.update(Name=EVENT,ID=parent.get("ID"))
    events.append(event)
    for rel in (d.AM_REL,d.ATT_REL,d.EV_REL):
        b.write_wwise_xml(dst/rel,docs[rel])
    ET.indent(ids,space="  ")
    ids.write(dst/"FlightSim.mediaid",encoding="utf-8",xml_declaration=True)
    b.EXPECTED_EVENTS = [x.get("Name") for x in events]
    b.EXPECTED_GPS = list(gps)


def packed_pcm(dst):
    """Read the three stereo PCM payloads by Media ID, without decoding other sounds."""
    meta = ET.parse(dst/d.META_REL)
    ids = {int(f.get("Id")): f.findtext("ShortName") for f in meta.findall(".//Media/File")
           if f.findtext("ShortName").startswith("air02_")}
    data = (dst/"Stage"/d.PCK_NAME).read_bytes()
    start = data.index(b"BKHD")
    index = start + 8 + struct.unpack_from("<I",data,start+4)[0]
    end = index + 8 + struct.unpack_from("<I",data,index+4)[0]
    assert data[index:index+4]==b"DIDX" and data[end:end+4]==b"DATA"
    result = {}
    for key, offset, size in struct.iter_unpack("<III",data[index+8:end]):
        if key not in ids:
            continue
        base = end+8+offset
        wem = data[base:base+size]
        assert wem[:4]==b"RIFF" and struct.unpack_from("<HHI",wem,20)==(65534,2,RATE)
        assert struct.unpack_from("<H",wem,34)[0]==16
        pos = 12
        while wem[pos:pos+4] != b"data":
            length, = struct.unpack_from("<I",wem,pos+4)
            pos += 8 + length + (length & 1)
        count, = struct.unpack_from("<I",wem,pos+4)
        assert count==473117*4 and pos+8+count<=len(wem)
        result[ids[key]] = np.frombuffer(wem,"<i2",count=count//2,offset=pos+8).reshape(-1,2)
    assert len(result)==3
    return result


def verify(dst):
    stage = dst/"Stage"
    assert (stage/"sound.xml").read_bytes() == xml_bytes()
    media, objects = window_check.unpack(stage/d.PCK_NAME)
    old, before = window_check.unpack(SOURCE/d.PCK_NAME)
    assert len(media) == 181 and old.items() <= media.items()
    changed = {k for k,v in before.items() if objects.get(k)!=v}
    assert changed <= {(7,100000011)}, changed
    meta = ET.parse(dst/d.META_REL)
    events = meta.findall(".//Events/Event")
    assert len(events)==42 and len(meta.findall(".//GameParameters/GameParameter"))==23
    ev = next(e for e in events if e.get("Name")=="Play_D30KU_Tu154M_"+EVENT)
    assert ev.get("DurationType")=="Infinite"
    assert {int(x.get("Id")) for x in ev.iter("MediaRef")} == media.keys()-old.keys()
    packed = packed_pcm(dst)
    for key, expected in zip(BANDS,split(),strict=True):
        name = "air02_"+key+".wav"
        assert np.array_equal(wavfile.read(dst/d.ORIG_REL/name)[1],expected)
        assert np.max(abs(packed[name].astype(int)-expected)) <= 1
    print("AIR-02 B PASS",len(media),"media",len(events),"events",len(objects),"HIRC")


def build(dst):
    dst = dst.resolve()
    if not __debug__ or dst.exists() or not (dst==PROJECT or dst.is_relative_to((d.ROOT/".astra").resolve())):
        raise ValueError("Choose a fresh local project directory")
    current.p.guard(SOURCE,current.expected("AIR01" if "AIR01" in current.projects else "All"))
    mech_build.verify(BASE)
    shutil.copytree(BASE,dst,ignore=shutil.ignore_patterns(".cache*","*.prof","*.wsettings","*.validationcache",
        "GeneratedPCK","GeneratedSoundBanks","Stage","Stage.json","*.akd","AIR-01-C"))
    author(dst)
    b.WWISE_PROJECT = dst
    pck = b.generate_bank_and_pck(181)
    stage = dst/"Stage"
    stage.mkdir()
    for name in current.BODY:
        shutil.copyfile(SOURCE/name,stage/name)
    shutil.copyfile(pck,stage/d.PCK_NAME)
    (stage/"sound.xml").write_bytes(xml_bytes())
    hashes = {p.name:d.sha256_file(p) for p in sorted(stage.iterdir())}
    (dst/"Stage.json").write_text(json.dumps(hashes,indent=2))
    print(hashes[d.PCK_NAME], hashes["sound.xml"])
    verify(dst)


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("out",type=Path)
    build(parser.parse_args().out)
