"""START-20 C: continuous starter until light-off, independent for each engine."""
import json
import re
import shutil
import struct
import xml.etree.ElementTree as ET

import numpy as np
from scipy.interpolate import PchipInterpolator
from scipy.io import wavfile

import cabin02_build as cabin
import door01_build as db
import door01_check as d
import window_check
import wwise02_build as b
import wwise_current as current

BASE = cabin.PROJECT
PROJECT = d.ROOT / "Wwise03-START20"
FS = 48000
LOOP = (859200,955200)  # 17.90 to 19.90 seconds, exclusive end
ENGINES = tuple(enumerate(("left","center","right"),1))


def xml_bytes():
    raw = (BASE/"Stage/sound.xml").read_bytes()
    for i,_ in ENGINES:
        pattern = (f'    <Sound WwiseData="true" WwiseEvent="Starter" EngineIndex="{i}" '
                   'Continuous="false" ViewPoint="Inside"[^>]*>.*?</Sound>\r?\n').encode()
        found, = re.findall(pattern,raw,re.S)
        raw = raw.replace(found,b"")
        node = ET.fromstring(found)
        anchor = f'    <Sound WwiseData="true" WwiseEvent="e{i}_inside_continuous"'.encode()
        assert raw.count(anchor)==1
        position = ET.fromstring(raw).find(f".//Sound[@WwiseEvent='e{i}_inside_continuous']")
        node.attrib.clear()
        node.attrib.update(WwiseData="true",WwiseEvent=f"eng{i}_starter_inside",
                           SimVar="GENERAL ENG STARTER",Units="Bool",Index=str(i),
                           Continuous="true",ViewPoint="Inside",FadeOutType="2",FadeOutTime="1.2")
        for axis in "XYZ":
            key = "Position"+axis
            node.set(key,position.get(key))
        node.insert(0,ET.Element("Range",LowerBound="0.5",UpperBound="1.5"))
        # Init.bnk is not shipped. Let MSFS fade the looping voice on light-off or abort.
        condition=ET.Element("Requires",SimVar="GENERAL ENG COMBUSTION",Units="Bool",Index=str(i))
        ET.SubElement(condition,"Range",LowerBound="-0.5",UpperBound="0.5")
        node.insert(1,condition)
        ET.indent(node,space="  ",level=2)
        raw = raw.replace(anchor,b"    "+ET.tostring(node).replace(b"\n",b"\r\n")+b"\r\n"+anchor)
    return raw


def angle(t):
    q = np.clip(t,0.,1.)
    return (q*q*(3-2*q))*np.pi/2


def audio(file):
    rate,x = wavfile.read(BASE/d.ORIG_REL/file)
    assert rate==FS and x.dtype==np.int16 and x.ndim==1
    x=x.astype(float)
    if file.endswith("_starter.wav"):
        n=round(.45*FS)
        a,z=LOOP
        theta=np.arange(n)/n*np.pi/2
        x=x[:z].copy()
        x[-n:]=x[-n:]*np.cos(theta)+x[a-n:a]*np.sin(theta)
    else:
        t=np.arange(len(x))/FS
        env=PchipInterpolator([0,.42,.8,1.15,1.5,2.,2.55],[-5.7,-5.4,-3.6,-2.35,-1.15,-.4,0.])
        x*=np.sin(angle(t/1.2))*10**(env(np.minimum(t,2.55))/20)
    assert np.max(abs(x))<32767
    return np.rint(x).astype("<i2")


def author(dst):
    am=ET.parse(BASE/d.AM_REL)
    pcm = am.find(".//ObjectRef[@Name='AIR02_PCM']")
    for i,side in ENGINES:
        for part in ("starter","ignition"):
            name=f"d30_e{i}_{side}_inside_{part}"
            s,=am.findall(f".//Sound[@Name='{name}']")
            source=s.find(".//AudioFileSource")
            file=source.findtext("AudioFile")
            assert file==name+".wav"
            wavfile.write(dst/d.ORIG_REL/file,FS,audio(file))
            s.find("./ReferenceList/Reference[@Name='Conversion']/ObjectRef").attrib.update(pcm.attrib)
            if part=="starter":
                db.set_property(s,"IsLoopingEnabled","bool","True")
                db.set_property(source,"OverrideWavLoop","bool","True")
                db.set_property(source,"LoopBegin","Real64","17.9")
                db.set_property(source,"LoopEnd","Real64","19.9")
    b.write_wwise_xml(dst/d.AM_REL,am.getroot())



def verify(dst):
    stage=dst/"Stage"
    assert (stage/"sound.xml").read_bytes()==xml_bytes()
    xml=ET.parse(stage/"sound.xml")
    meta=ET.parse(dst/d.META_REL)
    assert len(meta.findall(".//Events/Event"))==42 and len(meta.findall(".//GameParameters/GameParameter"))==23
    am=ET.parse(dst/d.AM_REL)
    expected={}
    sounds=set()
    for i,side in ENGINES:
        event=f"eng{i}_starter_inside"
        node,=xml.findall(f"./SimVarSounds/Sound[@WwiseEvent='{event}']")
        assert node.get("SimVar")=="GENERAL ENG STARTER" and node.get("Index")==str(i)
        assert node.get("Continuous")=="true" and node.get("FadeOutTime")=="1.2"
        req=node.find("Requires")
        assert req.get("SimVar")=="GENERAL ENG COMBUSTION" and req.get("Index")==str(i)
        assert not xml.findall(".//Sound[@WwiseEvent='Starter'][@ViewPoint='Inside']")
        def matches(el, value):
            bounds=el.find("Range")
            return float(bounds.get("LowerBound"))<=value<=float(bounds.get("UpperBound"))
        for starter,combustion in [(0,0),(1,0),(1,1),(0,1)]:
            active=matches(node,starter) and matches(req,combustion)
            assert active==bool(starter and not combustion)
        ev=meta.find(f".//Events/Event[@Name='Play_D30KU_Tu154M_{event}']")
        assert ev.get("DurationType")=="Infinite"
        for part in ("starter","ignition"):
            name=f"d30_e{i}_{side}_inside_{part}"
            sound=am.find(f".//Sound[@Name='{name}']")
            sounds.add((2,int(sound.get("ShortID"))))
            file=name+".wav"
            media,=[v for v in meta.findall(".//Media/File") if v.findtext("ShortName")==file]
            expected[int(media.get("Id"))]=file
    old,before=window_check.unpack(BASE/"Stage"/d.PCK_NAME)
    new,after=window_check.unpack(stage/d.PCK_NAME)
    assert len(new)==181 and old.keys()==new.keys() and before.keys()==after.keys()
    assert {k for k in old if old[k]!=new[k]}==expected.keys()
    assert {k for k in before if before[k]!=after[k]}==sounds
    data=(stage/d.PCK_NAME).read_bytes()
    ix=data.index(b"BKHD")
    ix+=8+struct.unpack_from("<I",data,ix+4)[0]
    end=ix+8+struct.unpack_from("<I",data,ix+4)[0]
    assert data[ix:ix+4]==b"DIDX" and data[end:end+4]==b"DATA"
    for key,offset,size in struct.iter_unpack("<III",data[ix+8:end]):
        if key not in expected:
            continue
        file=expected.pop(key)
        wem=data[end+8+offset:end+8+offset+size]
        pos=12
        chunks={}
        while pos+8<=len(wem):
            length,=struct.unpack_from("<I",wem,pos+4)
            chunks[wem[pos:pos+4]]=wem[pos+8:pos+8+length]
            pos+=8+length+(length&1)
        assert struct.unpack_from("<HHI",chunks[b"fmt "])==(65534,1,FS)
        if file.endswith("_starter.wav"):
            lo,hi=struct.unpack_from("<II",chunks[b"smpl"],44)
            assert (lo,hi+1)==LOOP
        pcm=audio(file)
        assert np.array_equal(wavfile.read(dst/d.ORIG_REL/file)[1],pcm)
        assert np.max(abs(np.frombuffer(chunks[b"data"],"<i2").astype(int)-pcm))<=1
    assert not expected
    current.p.guard(stage,current.BODY)
    print("START-20 C PASS: 3 loops, 3 ignition voices, 175 media unchanged, 42 events, 23 parameters")


def build():
    if not __debug__ or PROJECT.exists():
        raise ValueError("Choose a fresh START-20 project")
    current.p.guard(BASE/"Stage",current.expected("CABIN02" if "CABIN02" in current.projects else "All"))
    cabin.verify(BASE)
    raw=xml_bytes()
    shutil.copytree(BASE,PROJECT,ignore=shutil.ignore_patterns(".cache*","*.prof","*.wsettings","*.validationcache",
        "GeneratedPCK","GeneratedSoundBanks","Stage","Stage.json","*.akd"))
    author(PROJECT)
    meta=ET.parse(BASE/d.META_REL)
    b.EXPECTED_EVENTS=[e.get("Name") for e in meta.findall(".//Events/Event")]
    b.EXPECTED_GPS=[e.get("Name") for e in meta.findall(".//GameParameters/GameParameter")]
    b.WWISE_PROJECT=PROJECT
    pck=b.generate_bank_and_pck(181)
    stage=PROJECT/"Stage"
    shutil.copytree(BASE/"Stage",stage,ignore=shutil.ignore_patterns(d.PCK_NAME,"sound.xml"))
    shutil.copyfile(pck,stage/d.PCK_NAME)
    (stage/"sound.xml").write_bytes(raw)
    hashes={p.name:d.sha256_file(p) for p in sorted(stage.iterdir())}
    (PROJECT/"Stage.json").write_text(json.dumps(hashes,indent=2))
    print(hashes[d.PCK_NAME],hashes["sound.xml"])
    verify(PROJECT)


if __name__=="__main__":
    build()
