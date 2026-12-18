"""Build matched copies of MOTOR-07 B and audit the actual bank against DOOR-02."""
from pathlib import Path
import struct,sys,shutil
import xml.etree.ElementTree as ET
import gsh01_build as g
import motor07 as m
from gsh01_author import listing
from elec05 import AM, EV, ATT

tags=('motor07-first','motor07-repeat')
def build(tag):
    p=g.out/tag
    assert tag in tags and not p.exists()
    shutil.copytree(m.B,p,ignore=shutil.ignore_patterns('.cache*','*.validationcache','*.prof','*.wsettings','GeneratedPCK','GeneratedSoundBanks'))
    m.author(p)
    assert (p/ATT).read_bytes()==(m.D/'candidate'/ATT).read_bytes()
    b=g.b
    b.WWISE_PROJECT=p
    b.EXPECTED_EVENTS=[v.get('Name') for v in ET.parse(p/EV).iter('Event')]
    b.EXPECTED_GPS=[v.get('Name') for v in ET.parse(next((p/'Game Parameters').rglob(g.bank+'.wwu'))).iter('GameParameter')]+['ENV_DOPPLERCENTS']
    assert len(b.EXPECTED_EVENTS)==303 and len(b.EXPECTED_GPS)==44
    result=b.generate_bank_and_pck(305)
    print(tag,g.digest(result),flush=True)

def sections(p):
    data=p.read_bytes()
    pos=0
    table={}
    while pos<len(data):
        name,size=struct.unpack_from('<4sI',data,pos)
        assert name not in table
        table[name]=data[pos+8:pos+8+size]
        pos+=8+size
    assert pos==len(data)
    h=table.pop(b'HIRC')
    count,=struct.unpack_from('<I',h)
    objects={}
    i=4
    for _ in range(count):
        kind,n,uid=struct.unpack_from('<BII',h,i)
        objects[kind,uid]=h[i+5:i+5+n]
        i+=5+n
    assert len(objects)==count and i==len(h)
    return table,objects

def verify():
    def inputs(p):
        return {k:v for k,v in listing(p).items() if not k.startswith(('GeneratedSoundBanks','GeneratedPCK'))}
    raw=m.generate()
    assert raw==(m.D/'candidate'/ATT).read_bytes()
    orig=inputs(m.B)
    rel=Path('GeneratedSoundBanks/Windows')/(g.bank+'.bnk')
    a,x=sections(m.B/rel)
    changed={int(o.get('ShortID')) for k,o in m.profiles(ET.fromstring(raw)).items() if k in set(m.cones)|{0,3}}
    assert len(changed)==9
    pair=None
    for tag in tags:
        p=g.out/tag
        assert (p/ATT).read_bytes()==raw
        assert inputs(p)==orig|{str(ATT):g.digest(p/ATT)}
        bin=p/rel
        b,y=sections(bin)
        assert x.keys()==y.keys()
        diff={k for k in x if x[k]!=y[k]}
        print('Bank delta',[(k,len(b[k])) for k in b if a.get(k)!=b[k]],sorted(diff),flush=True)
        assert diff=={(14,i) for i in changed}
        assert a[b'DATA']==b[b'DATA'] and a[b'DIDX']==b[b'DIDX']
        sb=ET.parse(bin.with_suffix('.xml')).find('.//SoundBank')
        assert [len(sb.find(k)) for k in ('Media','Events','GameParameters')]==[305,303,44]
        assert [v.get('LibName') for v in sb.iter('Plugin')]==['Wwise Parametric EQ']
        assert sb.find(".//GameParameter[@Name='D30KU_GSH_MODE']") is not None
        panel=[v for v in sb.findall('./Events/Event') if v.get('Name').startswith('Play_D30KU_Tu154M_panel')]
        assert len(panel)==190 and all(float(v.get('MaxAttenuation'))==4 for v in panel)
        pck=p/'GeneratedPCK'/(g.bank+'.PC.PCK')
        assert bin.read_bytes() in pck.read_bytes()
        hashes=g.digest(pck),g.digest(bin)
        assert pair is None or pair==hashes
        pair=hashes
    print('PASS two builds',pair)
    return pck

if __name__=='__main__':
    assert __debug__ and sys.argv[1] in ('build','verify')
    if sys.argv[1]=='build':
        for t in tags:build(t)
    verify()
