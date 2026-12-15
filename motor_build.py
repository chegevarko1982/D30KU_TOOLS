"""MOTOR-01: isolated Wwise build for all three D-30KU engines."""
import copy
import json
from pathlib import Path
import shutil
import struct
import xml.etree.ElementTree as ET

import numpy as np
from scipy.io import wavfile

import door01_build as db
import door01_check as d
import motor_aux
import motor_start
import start20_build
import window_build as w
import window_check
import wwise02_build as b
import wwise_current as current
from window_sources import SDK_AUDIO, FS, _loop

BASE = start20_build.PROJECT
PROJECT = d.ROOT/'Wwise03-MOTOR01'
PREFIX = 'Play_D30KU_Tu154M_'
BUSES = Path('Master-Mixer Hierarchy/Default Work Unit.wwu')


def duplicate_map():
    """Only exactly identical mechanical effects can share one source."""
    meta = ET.parse(BASE/d.META_REL)
    files = {int(f.get('Id')): f.findtext('ShortName') for f in meta.findall('.//Media/File')}
    media,_ = window_check.unpack(BASE/'Stage'/d.PCK_NAME)
    canonical = {}
    mapping = {}
    for key in sorted(files):
        target = canonical.setdefault(media[key],key)
        if target!=key:
            a,z = files[key],files[target]
            assert a.startswith('mech_') and z.startswith('mech_')
            assert (BASE/d.ORIG_REL/a).read_bytes()==(BASE/d.ORIG_REL/z).read_bytes()
            mapping[a]=z
    assert len(mapping)==8
    return mapping


def merge_mech(am,sfx,rename):
    for sound in am.iter('Sound'):
        f=sound.find('.//AudioFile')
        if f is None or f.text not in rename:
            continue
        name=rename[f.text]
        before=sfx.find(f"File[@Name='{f.text}']")
        after=sfx.find(f"File[@Name='{name}']")
        ref=copy.deepcopy(before.find('WObject'))
        ref.find('MediaID').set('ID',after.find('WObject/MediaID').get('ID'))
        after.append(ref)
        sfx.remove(before)
        f.text=name
        for tag in ('AudioFileSource','ActiveSource'):
            sound.find('.//'+tag).set('Name',Path(name).stem)


def attenuation(doc,short,index,distance,cone):
    prefix=0xCD00+index
    cl=doc.find('.//ChildrenList')
    obj=copy.deepcopy(cl[0])
    obj.attrib.update(Name=f'motor_attenuation_{index}',ID=b.guid_seq(prefix,1),ShortID=short())
    radius=3000
    db.set_property(obj,'RadiusMax','Real64',str(radius))
    if cone is not None:
        inner,outer,dbmax=cone
        assert 0<=inner<=outer<=360 and -200<=dbmax<=0,cone
        for key,val in (('ConeUse','True'),('ConeAttenuation',str(dbmax))):
            prop=ET.SubElement(obj.find('PropertyList'),'Property',Name=key,Type='bool' if key=='ConeUse' else 'Real64')
            ET.SubElement(ET.SubElement(prop,'ValueList'),'Value').text=val
        for key,val in [('ConeInnerAngle',inner),('ConeOuterAngle',outer)]:
            db.set_property(obj,key,'int32',str(round(val)))
    points=[(0,0)]+[(r,float(20*np.log10(distance/r))) for r in sorted(set(
        np.geomspace(distance,2200,48).tolist()+[95.,150.,300.,600.])) if r>=distance]+[(radius,-200)]
    curves=obj.find('CurveUsageInfoList')
    for j,(tag,flags,pts) in enumerate((
        ('VolumeDry','3',points),('LowPassFilter','65537',[(0,0),(100,0),(750,18),(radius,65)]),
        ('Spread','1',[(0,75),(5,30),(25,12),(90,4),(radius,0)]))):
        old=curves.find(tag+'Usage')
        curves.insert(list(curves).index(old),db.make_curve_usage(tag+'Usage',tag,b.guid_seq(prefix,j+2),flags,pts))
        curves.remove(old)
    cl.append(obj)
    return obj.get('Name'),obj.get('ID'),db.ATT_WU_ID


def prepare_audio(dst,file,generated,loop):
    dest=dst/d.ORIG_REL/file
    if file in generated:
        wavfile.write(dest,FS,generated[file])
    elif loop and file.startswith('d30_e') and not file.endswith('_body_d.wav'):
        sr,x=wavfile.read(SDK_AUDIO/file)
        assert sr==FS and x.ndim==1 and x.dtype==np.int16
        y=_loop(x.astype(float),np.arange(len(x)-round(.020*FS)),1.,0.)
        wavfile.write(dest,sr,np.rint(y).astype('<i2'))
    else:
        shutil.copyfile(SDK_AUDIO/file,dest)


def author(dst,rename):
    import motor_cont
    docs={rel:ET.parse(dst/rel).getroot() for rel in w.WORK}
    am=docs[d.AM_REL].find('.//ActorMixer/ChildrenList')
    events=docs[d.EV_REL].find('.//ChildrenList')
    gp=docs[d.GP_REL].find('.//ChildrenList')
    for i,(name,values) in enumerate({**motor_aux.PARAMS,**motor_cont.PARAMS}.items()):
        param=ET.SubElement(gp,'GameParameter',Name=name,ID=b.guid_seq(0xCC00,i+1))
        for key,value in zip(('Min','Max','InitialValue'),values,strict=True):
            db.set_property(param,key,'Real64',str(value))
    gps={x.get('Name'):x.get('ID') for x in docs[d.GP_REL].iter('GameParameter')}
    ids=ET.parse(dst/'FlightSim.mediaid')
    sfx=ids.find(".//MediaIDs/Language[@Name='SFX']")
    merge_mech(am,sfx,rename)
    busdoc=ET.parse(dst/BUSES)
    forbidden={x.get('ShortID') for doc in docs.values() for x in doc.iter()}
    forbidden.update(x.get('ID') for x in ids.iter('MediaID'))
    for filename in ('mediaIDs.txt','structureIDs.txt'):
        forbidden.update((dst/filename).read_text().split())
    alloc=b.IdAllocator(forbidden)
    alloc.next_short=129000001
    short=alloc.alloc_short_id
    pcm=am.find(".//ObjectRef[@Name='AIR02_PCM']")
    generated=motor_start.generate()
    voices=[]
    atts={}
    actions={}
    files={}
    def add(event,name,filename,bus,loop,volume,curves,distance=None,cone=None,pitch=0):
        i=len(voices)
        prefix=0xCE00+i
        sid=b.guid_seq(prefix,2)
        assert Path(filename).name==filename and not any(e['name']==name for e in voices)
        if filename not in files:
            assert not (dst/d.ORIG_REL/filename).exists()
            prepare_audio(dst,filename,generated,loop)
            files[filename]=(ET.SubElement(sfx,'File',Name=filename),short())
        file,media_id=files[filename]
        ET.SubElement(ET.SubElement(file,'WObject',ID=sid),'MediaID',ID=media_id)
        routing=(bus,busdoc.find(f".//Bus[@Name='{bus}']").get('ID'),busdoc.find('.//WorkUnit').get('ID'))
        specs=[(prop,key,gps[key],points) for prop,key,points in curves]
        snd=b.make_sound_element(alloc,name,filename,b.guid_seq(prefix,1),short(),sid,
                                 volume,routing,loop,specs,prefix,override_positioning=distance is not None)
        # Small N2 steps near silence must remain distinct in the serialized RTPC.
        for curve,(_,_,pts) in zip(snd.iter('RTPC'),curves,strict=True):
            for point,(xp,yp) in zip(curve.iter('Point'),pts,strict=True):
                point.find('XPos').text=f'{xp:.10g}'
                point.find('YPos').text=f'{yp:.10g}'
        if pitch:
            prop=ET.SubElement(snd.find('PropertyList'),'Property',Name='Pitch',Type='int32')
            ET.SubElement(ET.SubElement(prop,'ValueList'),'Value').text=str(round(pitch))
        if distance is not None:
            key=(distance,tuple(cone) if cone else None)
            if key not in atts:
                atts[key]=attenuation(docs[d.ATT_REL],short,len(atts),*key)
            db.set_attenuation_ref(snd,atts[key])
        if loop:
            db.set_virtual_voice(snd)
        if filename in generated:
            snd.find("./ReferenceList/Reference[@Name='Conversion']/ObjectRef").attrib.update(pcm.attrib)
        if filename==motor_start.START:
            af=snd.find('.//AudioFileSource')
            db.set_property(af,'OverrideWavLoop','bool','True')
            for k,v in zip(('LoopBegin','LoopEnd'),motor_start.LOOP):
                db.set_property(af,k,'Real64',str(v))
        am.append(snd)
        if event not in actions:
            assert events.find(f"Event[@Name='{PREFIX+event}']") is None
            evt=ET.SubElement(events,'Event',Name=PREFIX+event,ID=b.guid_seq(prefix,40))
            actions[event]=ET.SubElement(evt,'ChildrenList')
        act=copy.deepcopy(events.find('Event/ChildrenList/Action'))
        act.attrib.update(ID=b.guid_seq(prefix,41),ShortID=short())
        db.set_property(act,'FadeTime','Real64','0.045' if loop else '0')
        act.find(".//Reference[@Name='Target']/ObjectRef").attrib.update(Name=name,ID=snd.get('ID'))
        actions[event].append(act)
        voices.append(dict(event=event,name=name,file=filename,id=int(media_id),volume=volume,
                           bus=bus,loop=loop,curves=curves,distance=distance,cone=cone,pitch=pitch))
    root=ET.parse(BASE/'Stage/sound.xml').getroot()
    for module in (motor_start,motor_aux,motor_cont):
        module.author(root,add)
    assert len(voices)==50 and len(files)<=27,(len(voices),len(files))
    for rel in w.WORK:
        b.write_wwise_xml(dst/rel,docs[rel])
    ET.indent(ids,space='  ')
    ids.write(dst/'FlightSim.mediaid',encoding='utf-8',xml_declaration=True)
    b.EXPECTED_EVENTS=[e.get('Name') for e in events]
    b.EXPECTED_GPS=list(gps)
    ET.indent(root,space='  ')
    (dst/'MOTOR01.json').write_text(json.dumps(voices,indent=2,default=lambda x:x.item()))
    return ET.tostring(root,encoding='utf-8',xml_declaration=True).replace(b'\n',b'\r\n')+b'\r\n',173+len(files)


def build(dst):
    dst=dst.resolve()
    if not __debug__ or dst.exists() or not (dst==PROJECT or dst.is_relative_to(d.ROOT/'.astra')):
        raise ValueError('Choose a fresh local MOTOR-01 project')
    current.p.guard(BASE/'Stage',current.expected('START20' if 'START20' in current.projects else 'All'))
    start20_build.verify(BASE)
    rename=duplicate_map()
    shutil.copytree(BASE,dst,ignore=shutil.ignore_patterns('.cache*','*.prof','*.wsettings','*.validationcache',
        'GeneratedPCK','GeneratedSoundBanks','Stage','Stage.json','*.akd',*rename))
    xml,count=author(dst,rename)
    print('Building',count,'media',len(b.EXPECTED_EVENTS),'events',len(b.EXPECTED_GPS),'GP')
    b.WWISE_PROJECT=dst
    pck=b.generate_bank_and_pck(count)
    stage=dst/'Stage'
    stage.mkdir()
    for file in current.BODY:
        shutil.copyfile(BASE/'Stage'/file,stage/file)
    shutil.copyfile(pck,stage/d.PCK_NAME)
    (stage/'sound.xml').write_bytes(xml)
    hashes={p.name:d.sha256_file(p) for p in sorted(stage.iterdir())}
    (dst/'Stage.json').write_text(json.dumps(hashes,indent=2))
    print(hashes[d.PCK_NAME],hashes['sound.xml'])


if __name__=='__main__':
    build(PROJECT)
