"""MOTOR06 authoring, compiled media and event isolation."""
import json
import xml.etree.ElementTree as ET
from scipy.io import wavfile
import numpy as np
from motor06_build import BASE, PROJECT, MODEL, COUNT, PREFIX, d, cycle, FS, c2
from window_check import unpack

MODEL_SHA='61817677b476e6bab0e6b6876da8ab38aeea4c52d8c5131b0a0f3a6c31d1fb08'


def verify(dst):
    assert __debug__ and d.sha256_file(dst/MODEL)==MODEL_SHA
    assert cycle.patch((dst/MODEL).read_bytes())==(dst/MODEL).read_bytes()
    stage=dst/'Stage'
    assert {p.name:d.sha256_file(p) for p in stage.iterdir()}==json.loads((dst/'Stage.json').read_text())
    assert d.sha256_file(stage/d.PCK_NAME)==d.sha256_file(dst/'GeneratedPCK'/d.PCK_NAME)
    old,h=unpack(BASE/'Stage'/d.PCK_NAME)
    media,z=unpack(stage/d.PCK_NAME)
    assert len(media)==COUNT and old.keys()-media.keys()=={129000001,129000006}
    assert all(media[k]==old[k] for k in old.keys() & media.keys())
    allowed={(2,v) for v in (108000205,108000207,115000089,115000199,129000002,
             129000007,129000011,129000014,129000018,129000021)}
    allowed.update([(7,100000011),(4,1328582276),(4,3762986429),(4,3950530811)])
    assert {k for k in h if z.get(k)!=h[k]}==allowed and h.keys()<=z.keys() and len(z)-len(h)==22
    meta=ET.parse(dst/d.META_REL)
    ids={v.findtext('ShortName'):int(v.get('Id')) for v in meta.findall('.//Media/File')}
    events={v.get('Name'):v for v in meta.findall('.//Events/Event')}
    assert len(events)==69 and len(meta.findall('.//GameParameters/GameParameter'))==30
    am=ET.parse(dst/d.AM_REL)
    xml=ET.parse(stage/'sound.xml')
    def check(event,file,loop):
        obj=events[PREFIX+event]
        assert obj.get('DurationType')==('Infinite' if loop else 'OneShot')
        assert ids[file] in {int(v.get('Id')) for v in obj.iter('MediaRef')}
        fs,x=wavfile.read(dst/d.ORIG_REL/file)
        assert fs==FS and x.dtype==np.int16 and x.ndim==1 and 0<np.max(abs(x.astype(float)))<32500
        return len(x)
    for i in [1,2,3]:
        for role,event,voice,loop in [
            ('starter',f'motor_e{i}_outside_starter',f'motor_e{i}_outside_starter',c2.STARTER_LOOP),
            ('burn',f'eng{i}_combustion_start_outside',f'motor_e{i}_outside_ignition',None),
            ('body',f'eng{i}_combustion_motor_exhaust',f'm6_e{i}_body',c2.body_loop(i))]:
            file=f'm6_e{i}_{role}.wav'
            frames=check(event,file,bool(loop))
            snd,=am.findall(f".//Sound[@Name='{voice}']")
            assert snd.findtext('.//AudioFile')==file
            assert abs(float(snd.findtext("./PropertyList/Property[@Name='Volume']/ValueList/Value"))-c2.GAIN_COMPENSATION_DB)<.0001
            if loop:
                for key,expected in zip(('LoopBegin','LoopEnd'),loop):
                    val=snd.find(f".//AudioFileSource/PropertyList/Property[@Name='{key}']")
                    assert abs(float(val.get('Value'))*FS-expected)<1
                assert loop[1]==frames
            else:
                assert frames==34*FS
    for mode in ('start','stop'):
        for view in ('inside','outside'):
            name=f'm6_apu_{mode}_{view}'
            n=check(name,name+'.wav',False)
            assert abs(n/FS-(27 if mode=='start' else 11))<.01
            node,=xml.findall(f"./SimVarSounds/Sound[@WwiseEvent='{name}']")
            assert node.get('Continuous')=='false' and node.get('ViewPoint')==view.title()
            assert node.get('LocalVar')==getattr(cycle,mode.upper()+'_TRIG')
            assert node.find('WwiseRTPC').get('LocalVar')==getattr(cycle,mode.upper()+'_MIX')
    print('MOTOR06 PASS: 210 media, 197 retained, 9 C2 stems, 4 APU transitions, 69 events, 30 RTPCs')


if __name__=='__main__':
    verify(PROJECT)
