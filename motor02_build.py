"""MOTOR-02: taxi B and takeoff C, outside running engines only."""
import json
import shutil
import xml.etree.ElementTree as ET
import numpy as np
from scipy.io import wavfile

import motor02_preview as preview
from motor_build import b, d, db, current, window_check, attenuation

BASE = preview.PROJECT
PROJECT = d.ROOT/'Wwise03-MOTOR02'
ROAR = 'd30_e2_center_outside_exhaust_roar_high.wav'
# The preview was level matched to the original at each operating point.
LEVEL = {'taxi': .4, 'takeoff': -2.6}


def shape(role, idx, old, cone):
    # Only the high roar needs new PCM. The B takeoff notch is inaudible at idle.
    _, low, bvol, bpit = preview.modify('B','taxi',role,idx,np.zeros(8),cone)
    _, high, cvol, cpit = preview.modify('C','takeoff',role,idx,np.zeros(8),cone)
    target = low if role.startswith('compressor') and role.endswith(('low','mid','aux')) else high
    curves = []
    for key,gp,points in old:
        xp,yp = np.array(points).T
        axis = np.unique(np.r_[xp, np.arange(48,101,1.)])
        base = np.interp(axis,xp,yp)
        def smooth(a,b):
            t = np.clip((axis-a)/(b-a),0.,1.)
            return t*t*(3-2*t)
        fade = smooth(48,55)
        blend = smooth(65,98)
        if key=='Volume':
            trim = (1-blend)*bvol + blend*cvol
            # This layer is loud around 85% but already -23 dB by 100%.
            # Do not apply the full +16 dB to its midrange peak.
            if role=='compressor_whine_high':
                trim = cvol-16 + 16*smooth(87,100)
            elif role=='compressor_whine_takeoff':
                trim = cvol*smooth(78,98)
            if role in ('compressor_whine_mid','compressor_whine_high'):
                # Carry the front image across the low/mid-to-high crossover.
                trim += 2.9*smooth(71,79)*(1-smooth(81,88))
            value = base + fade*(trim + (1-blend)*LEVEL['taxi'] + blend*LEVEL['takeoff'])
            value = np.where(base<=-96,-96,np.maximum(value,-96))
        else:
            assert key=='Pitch'
            value = base + fade*((1-blend)*bpit+blend*cpit)
        assert np.min(np.diff(axis.astype('f'))) > 0
        curves.append((key,gp,list(zip(axis.tolist(),value.tolist()))))
    return list(target),curves


def author(dst):
    docs = [ET.parse(BASE/rel).getroot() for rel in (d.AM_REL,d.ATT_REL)]
    am,att = docs
    voices = json.loads((BASE/'MOTOR01.json').read_text())
    changed = {}
    new_id = '129001001'
    assert all(n.get('ShortID')!=new_id for root in docs for n in root.iter())
    extra = attenuation(att,lambda:new_id,11,50,(148,269,-27))
    for v in voices:
        if '_combustion_motor_' not in v['event']:
            continue
        role = v['name'].split('_outside_')[1]
        idx = int(v['event'][3])
        node, = am.findall(".//Sound[@Name='%s']"%v['name'])
        target,curves = shape(role,idx,v['curves'],v['cone'])
        if role=='exhaust_roar_high':
            db.set_attenuation_ref(node,extra)
        name = node.find("./ReferenceList/Reference[@Name='Attenuation']/ObjectRef").get('Name')
        assert changed.setdefault(name,target)==target
        v.update(cone=target,curves=curves)
        for obj,(key,gp,points) in zip(node.iter('RTPC'),curves,strict=True):
            assert obj.find('./PropertyList/Property').get('Value')==key
            assert obj.find('.//ObjectRef').get('Name')==gp
            seq = obj.find('.//PointList')
            seq.clear()
            for j,(x,y) in enumerate(points):
                pt = ET.SubElement(seq,'Point')
                ET.SubElement(pt,'XPos').text = f'{x:.12g}'
                ET.SubElement(pt,'YPos').text = f'{y:.12g}'
                ET.SubElement(pt,'Flags').text = '5' if j==0 else '37' if j==len(points)-1 else '0'
                if j<len(points)-1:
                    ET.SubElement(pt,'SegmentShape').text = 'Linear'
    for name,(inner,outer,dbmax) in changed.items():
        a = att.find(".//Attenuation[@Name='%s']"%name)
        db.set_property(a,'ConeInnerAngle','int32',str(int(inner)))
        db.set_property(a,'ConeOuterAngle','int32',str(int(outer)))
        a.find("./PropertyList/Property[@Name='ConeAttenuation']/ValueList/Value").text = str(dbmax)
    for rel,doc in zip((d.AM_REL,d.ATT_REL),docs):
        b.write_wwise_xml(dst/rel,doc)
    sr,x = wavfile.read(BASE/d.ORIG_REL/ROAR)
    y = preview.modify('C','takeoff','exhaust_roar_high',1,x/32768.,None)[0]
    assert sr==48000 and np.max(abs(y))<.98
    wavfile.write(dst/d.ORIG_REL/ROAR,sr,np.rint(y*32768).astype('<i2'))
    (dst/'MOTOR02.json').write_text(json.dumps(voices,indent=2))


def verify(dst):
    assert __debug__
    stage = dst/'Stage'
    old,a = window_check.unpack(BASE/'Stage'/d.PCK_NAME)
    new,z = window_check.unpack(stage/d.PCK_NAME)
    assert old.keys()==new.keys() and len(old)==200
    assert (BASE/'Stage/sound.xml').read_bytes()==(stage/'sound.xml').read_bytes()
    voices = json.loads((dst/'MOTOR02.json').read_text())
    changed = [v for v in voices if '_combustion_motor_' in v['event']]
    assert len(changed)==32
    assert {k for k in old if old[k]!=new[k]}=={v['id'] for v in changed if v['file']==ROAR}
    am = ET.parse(dst/d.AM_REL)
    att = ET.parse(dst/d.ATT_REL)
    allowed = {(2,int(am.find(".//Sound[@Name='%s']"%v['name']).get('ShortID'))) for v in changed}
    added = (14,129001001)
    assert z.keys()-a.keys()=={added} and not a.keys()-z.keys(),z.keys()-a.keys()
    diff = {k for k in a if a[k]!=z[k]}
    cones = {(14,int(att.find(".//Attenuation[@Name='motor_attenuation_%s']"%i).get('ShortID'))) for i in [5,6,9,10]}
    assert diff==allowed|cones,(diff-allowed-cones,allowed-diff)
    assert len(ET.parse(dst/d.META_REL).findall('.//Events/Event'))==66
    for v in changed:
        node = am.find(".//Sound[@Name='%s']"%v['name'])
        for rtpc,(key,gp,pts) in zip(node.iter('RTPC'),v['curves'],strict=True):
            axis=np.array([(float(p.findtext('XPos')),float(p.findtext('YPos'))) for p in rtpc.iter('Point')])
            np.testing.assert_allclose(axis,pts,atol=1.e-7)
            assert np.min(np.diff(axis[:,0].astype('f')))>0
    print('MOTOR-02 PASS: 32 exterior voices, 1 EQ media, 200 total, XML and all other HIRC preserved')


def build():
    if not __debug__ or PROJECT.exists():
        raise ValueError('Fresh MOTOR02 project required')
    current.p.guard(BASE/'Stage',current.expected('APU03' if 'APU03' in current.projects else 'All'))
    shutil.copytree(BASE,PROJECT,ignore=shutil.ignore_patterns('.cache*','*.prof','*.wsettings',
        '*.validationcache','GeneratedPCK','GeneratedSoundBanks','Stage.json','*.akd'))
    author(PROJECT)
    meta = ET.parse(BASE/d.META_REL)
    b.EXPECTED_EVENTS = [x.get('Name') for x in meta.findall('.//Events/Event')]
    b.EXPECTED_GPS = [x.get('Name') for x in meta.findall('.//GameParameters/GameParameter')]
    b.WWISE_PROJECT = PROJECT
    stage = PROJECT/'Stage'
    shutil.copyfile(b.generate_bank_and_pck(200),stage/d.PCK_NAME)
    hashes = {p.name:d.sha256_file(p) for p in sorted(stage.iterdir())}
    (PROJECT/'Stage.json').write_text(json.dumps(hashes,indent=2))
    verify(PROJECT)


if __name__ == '__main__':
    build()
