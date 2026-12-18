"""DOOR-02: nominal 10 dB across the cockpit door at ground idle."""
from pathlib import Path
import sys, shutil, json
import xml.etree.ElementTree as ET
import numpy as np
import cal03, panel07, elec05 as e, gsh01_build as g
from gsh01_build import digest,bank
root=g.root/'.astra/door02'
source=g.out/'panel07-first'
tags=('door02-first','door02-repeat')
trim=-4.92
def change():
    assert digest(source/e.ATT)=='a99495168e1e70a03989f3546378071ea56e5d2d09aa44c0bbae89b85e075975'
    data=(source/e.ATT).read_bytes()
    count=0
    for name,(start,end) in cal03.PROFILES.items():
        if '_closed_' not in name:continue
        pos=data.index(f'<Attenuation Name="{name}"'.encode())
        a=data.index(b'<Curve Name="VolumeDry"',pos)
        b=data.index(b'</Curve>',a)+len(b'</Curve>')
        curve=ET.fromstring(data[a:b])
        x,y=cal03.points(curve)
        knots=np.linspace(start,end,5)
        weights=trim*np.array([0,.15625,.5,.84375,1])
        assert all(np.min(abs(x-r))<1e-6 for r in knots)
        for pt,value in zip(curve.findall('./PointList/Point'),y+np.interp(x,knots,weights)):
            pt.find('YPos').text=str(float(value))
        grid=np.linspace(0,45,45001)
        assert np.allclose(np.interp(grid,*cal03.points(curve))-np.interp(grid,x,y),np.interp(grid,knots,weights),atol=1e-7)
        data=data[:a]+ET.tostring(curve,encoding='utf-8').replace(b'\n',b'\r\n')+data[b:]
        count+=1
    assert count==4
    ET.fromstring(data)
    return data

def build(tag):
    assert tag in tags
    p=g.out/tag
    assert not p.exists()
    panel07.verify(source)
    shutil.copytree(source,p,ignore=shutil.ignore_patterns('.cache*','*.validationcache','*.prof','*.wsettings','GeneratedPCK','GeneratedSoundBanks'))
    (p/e.ATT).write_bytes(change())
    b=g.b
    b.WWISE_PROJECT=p
    b.EXPECTED_EVENTS=[v.get('Name') for v in ET.parse(p/e.EV).iter('Event')]
    b.EXPECTED_GPS=[v.get('Name') for v in ET.parse(next((p/'Game Parameters').rglob(bank+'.wwu'))).iter('GameParameter')]+['ENV_DOPPLERCENTS']
    assert len(b.EXPECTED_EVENTS)==303 and len(b.EXPECTED_GPS)==44
    result=b.generate_bank_and_pck(305)
    print(tag,digest(result))

def verify():
    from gsh01_author import listing
    orig=listing(source)
    pair=None
    for tag in tags:
        p=g.out/tag
        assert (p/e.ATT).read_bytes()==change()
        files=listing(p)
        protected=lambda k:not k.startswith(('GeneratedSoundBanks','GeneratedPCK'))
        assert {k:h for k,h in files.items() if protected(k)}=={k:h for k,h in (orig|{str(e.ATT):digest(p/e.ATT)}).items() if protected(k)}
        binary=p/'GeneratedSoundBanks/Windows'/(bank+'.bnk')
        sb=ET.parse(binary.with_suffix('.xml')).find('.//SoundBank')
        assert [len(sb.find(k)) for k in ('Media','Events','GameParameters')]==[305,303,44]
        assert [v.get('LibName') for v in sb.iter('Plugin')]==['Wwise Parametric EQ']
        assert sb.find(".//GameParameter[@Name='D30KU_GSH_MODE']") is not None
        panel=[v for v in sb.findall('./Events/Event') if v.get('Name').startswith('Play_D30KU_Tu154M_panel')]
        assert len(panel)==190 and all(float(v.get('MaxAttenuation'))==4 for v in panel)
        pck=p/'GeneratedPCK'/(bank+'.PC.PCK')
        assert binary.read_bytes() in pck.read_bytes()
        hashes=digest(pck),digest(binary)
        assert pair is None or pair==hashes
        pair=hashes
    assert digest(pck)!=digest(source/'GeneratedPCK'/pck.name)
    print('PASS two builds',pair)
    return pck

if __name__=='__main__':
    assert __debug__
    if sys.argv[1]=='build':
        for t in tags:build(t)
    verify()
