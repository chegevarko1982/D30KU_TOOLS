"""MOTOR-01 acceptance checks on Stage, WWU and generated PCK."""
import argparse
from collections import defaultdict
import json
from pathlib import Path
import struct
import xml.etree.ElementTree as ET

import numpy as np
from scipy.io import wavfile

import motor_aux
import motor_cont
import motor_start
from motor_build import BASE, PROJECT, PREFIX, d, duplicate_map, current, window_check


def media_files(meta):
    return {f.findtext('ShortName'):int(f.get('Id')) for f in meta.findall('.//Media/File')}


def check_originals(data,objects,meta):
    before,old=window_check.unpack(BASE/'Stage'/d.PCK_NAME)
    ref=ET.parse(BASE/d.META_REL)
    names=media_files(ref)
    ids={names[a]:names[b] for a,b in duplicate_map().items()}
    assert before.keys()-data.keys()==ids.keys() and len(data)==200
    assert all(data.get(ids.get(k,k))==h for k,h in before.items())
    diff={k for k in old if old[k]!=objects.get(k)}
    diff.remove((7,100000011))  # Parent ActorMixer gained children.
    assert len(diff)==len(ids)
    for k in diff:
        assert k[0]==2 and any(old[k].replace(struct.pack('<I',a),struct.pack('<I',b))==objects[k] for a,b in ids.items())
    def refs(doc,media):
        return {e.get('Name'):sorted(media[int(r.get('Id'))] for r in e.iter('MediaRef'))
                for e in doc.findall('.//Events/Event')}
    assert refs(ref,before).items()<=refs(meta,data).items()


def check_packed_start(stage,meta):
    data=(stage/d.PCK_NAME).read_bytes()
    keys=media_files(meta)
    todo={keys[k]:k for k in (motor_start.START,motor_start.BURN)}
    ix=data.index(b'BKHD')
    ix+=8+struct.unpack_from('<I',data,ix+4)[0]
    end=ix+8+struct.unpack_from('<I',data,ix+4)[0]
    assert data[ix:ix+4]==b'DIDX' and data[end:end+4]==b'DATA'
    samples=motor_start.generate()
    for key,offset,size in struct.iter_unpack('<III',data[ix+8:end]):
        if key not in todo:
            continue
        file=todo.pop(key)
        wem=data[end+8+offset:end+8+offset+size]
        pos=12
        chunks={}
        while pos+8<=len(wem):
            length,=struct.unpack_from('<I',wem,pos+4)
            chunks[wem[pos:pos+4]]=wem[pos+8:pos+8+length]
            pos+=8+length+(length&1)
        assert struct.unpack_from('<HHI',chunks[b'fmt '])==(65534,1,48000)
        if file==motor_start.START:
            lo,hi=struct.unpack_from('<II',chunks[b'smpl'],44)
            assert (lo,hi+1)==tuple(round(48000*x) for x in motor_start.LOOP)
        pcm=np.frombuffer(chunks[b'data'],'<i2').astype(int)
        assert np.max(abs(pcm-samples[file]))<=1
    assert not todo


def triggers(doc):
    for sound in doc.iter('Sound'):
        if sound.get('WwiseData')!='true':
            continue
        ev=sound.get('WwiseEvent')
        if ev=='Combustion':
            ev=f"eng{sound.get('EngineIndex')}_combustion_{sound.get('CustomSuffix')}"
        elif ev=='NonCombustion':
            ev=f"eng{sound.get('EngineIndex')}_non_combustion"
        yield ev,sound


def verify(dst):
    assert __debug__
    stage=dst/'Stage'
    xml=ET.parse(stage/'sound.xml').getroot()
    motor_cont.check(xml)
    motor_aux.check(xml)
    assert not [s for s in xml.iter('Sound') if s.get('WwiseData')=='false'
                and (s.get('EngineIndex') or s.get('FileName','').startswith('d30_e'))]
    meta=ET.parse(dst/d.META_REL)
    events={e.get('Name'):e for e in meta.findall('.//Events/Event')}
    assert len(events)==66 and len(meta.findall('.//GameParameters/GameParameter'))==27
    data,objects=window_check.unpack(stage/d.PCK_NAME)
    check_originals(data,objects,meta)
    check_packed_start(stage,meta)
    voices=json.loads((dst/'MOTOR01.json').read_text())
    am=ET.parse(dst/d.AM_REL)
    snd={s.get('Name'):s for s in am.iter('Sound')}
    ids=media_files(meta)
    routes=defaultdict(set)
    assert len(voices)==50 and len(set(v['file'] for v in voices))==27
    params={e.get('Name') for e in meta.findall('.//GameParameters/GameParameter')}
    for v in voices:
        s=snd[v['name']]
        assert s.findtext('.//AudioFile')==v['file'] and ids[v['file']]==v['id']
        assert s.find("./ReferenceList/Reference[@Name='OutputBus']/ObjectRef").get('Name')==v['bus']
        assert (2,int(s.get('ShortID'))) in objects
        routes[v['event']].add(v['id'])
        for rtpc,(prop,gp,points) in zip(s.iter('RTPC'),v['curves'],strict=True):
            assert gp in params and rtpc.find('.//ObjectRef').get('Name')==gp
            values=np.array([(float(p.findtext('XPos')),float(p.findtext('YPos'))) for p in rtpc.iter('Point')])
            assert np.all(np.diff(values[:,0].astype(np.float32))>0)
            np.testing.assert_allclose(values,points,atol=1.e-6)
    assert len(routes)==24
    for event,keys in routes.items():
        node,=[s for ev,s in triggers(xml) if ev==event]
        mapped={r.get('RTPCName') for r in node.findall('WwiseRTPC')}
        assert all(gp in mapped for v in voices if v['event']==event for _,gp,_ in v['curves'])
        entry=events[PREFIX+event]
        assert keys=={int(r.get('Id')) for r in entry.iter('MediaRef')}
        assert (entry.get('DurationType')=='Infinite')==(node.get('Continuous')=='true'),event
    print('MOTOR-01 PASS: 50 voices, 24 new events, 200 media, all prior event media preserved')


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('project',type=Path,nargs='?',default=PROJECT)
    verify(parser.parse_args().project)
