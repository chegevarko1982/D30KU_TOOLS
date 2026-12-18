"""MOTOR-10. Preserve approved C and remove only the extra generic bus stage."""
from motor09_build import AM,EV,ATT,orig,rel,pack,g,sections,ET,digest,struct,Counter,sys,shutil,subprocess
from pathlib import Path
from collections import defaultdict
d=g.root/'.astra/motor10'
parent=g.out/'motor09-first'
tags=('motor10-first','motor10-repeat')
busfile='Master-Mixer Hierarchy/Default Work Unit.wwu'
source_hash='ee207285c6a58955e443d90724f78b4b4db9be4065f78e96fc955cd711953859'

def plan():
    assert digest(parent/pack)==source_hash and digest(parent/AM)=='400b21489ceb0c082c34b2c128818eb34bbe2a6a026308842731c289969c48dc'
    ev=ET.parse(parent/EV)
    routes=defaultdict(list)
    for event in ev.iter('Event'):
        for ref in event.findall(".//Reference[@Name='Target']/ObjectRef"):
            routes[ref.get('ID')].append(event.get('Name'))
    tree=ET.parse(parent/AM)
    buses=ET.parse(parent/busfile)
    changes={}
    for s in tree.iter('Sound'):
        uses=routes[s.get('ID')]
        if not any('_combustion_motor_' in v for v in uses):continue
        assert len(uses)==1
        ref=s.find("./ReferenceList/Reference[@Name='OutputBus']/ObjectRef")
        before=ref.get('Name')
        after='jetwhine_outside' if uses[0].endswith('motor_intake') else 'combustion_outside'
        assert before==after+'_generic'
        bus=buses.find(f".//Bus[@Name='{before}']/../..")
        assert bus.get('Name')==after and ref.get('WorkUnitID')==buses.find('.//WorkUnit').get('ID')
        ref.attrib.update(Name=after,ID=bus.get('ID'))
        changes[2,int(s.get('ShortID'))]=(before,after)
    assert Counter(v[1] for v in changes.values())=={'jetwhine_outside':36,'combustion_outside':37}
    return tree,changes

def build(tag):
    tree,changes=plan()
    d.mkdir(exist_ok=True)
    p=g.out/tag
    assert tag in tags and not p.exists()
    shutil.copytree(parent,p,ignore=shutil.ignore_patterns('.cache*','*.validationcache','*.prof','*.wsettings','GeneratedPCK','GeneratedSoundBanks'))
    tree.write(p/AM,encoding='utf-8',xml_declaration=True)
    b=g.b
    b.WWISE_PROJECT=p
    sb=ET.parse(parent/rel.with_suffix('.xml'))
    b.EXPECTED_EVENTS=[v.get('Name') for v in sb.iter('Event')]
    b.EXPECTED_GPS=[v.get('Name') for v in sb.iter('GameParameter')]
    run=subprocess.run
    def audit(cmd,*args,**kwargs):
        result=run(cmd,*args,**kwargs)
        if 'generate-soundbank' in cmd:
            (d/f'{tag}.log').write_text(result.stdout+'\n'+result.stderr,encoding='utf8')
        return result
    subprocess.run=audit
    try:
        print(tag,digest(b.generate_bank_and_pck(308)),flush=True)
    finally:
        subprocess.run=run

def verify():
    tree,changes=plan()
    key=lambda n:struct.pack('<I',g.b.fnv1_32(n))
    a,x=sections(parent/rel)
    hashes=set()
    for tag in tags:
        p=g.out/tag
        assert (p/AM).read_bytes().replace(b'\r\n',b'\n')==ET.tostring(tree.getroot(),encoding='utf-8',xml_declaration=True)
        for f in [ATT,EV,busfile]:assert digest(parent/f)==digest(p/f)
        b,y=sections(p/rel)
        assert a.keys()==b.keys() and all(a[k]==b[k] for k in a if k!=b'BKHD')
        assert x.keys()==y.keys()
        diff={k for k in x if x[k]!=y[k]}
        assert diff==set(changes),Counter(k[0] for k in diff)
        for k,(before,after) in changes.items():
            assert x[k].count(key(before))==1 and x[k].replace(key(before),key(after))==y[k],k
        sb=ET.parse(p/rel.with_suffix('.xml')).find('.//SoundBank')
        assert [len(sb.find(k)) for k in ('Media','Events','GameParameters')]==[308,303,45]
        assert [float(v.get('MaxAttenuation')) for v in sb.iter('Event') if v.get('Name').endswith('combustion_motor_exhaust')]==[12000]*3
        assert (p/rel).read_bytes() in (p/pack).read_bytes()
        hashes.add((digest(p/pack),digest(p/rel)))
    assert len(hashes)==1 and next(iter(hashes))[0]=="d9901b0b502f09b4c9ed6c2037584a56397edad83c094179118030ee11f279b2"
    print('PASS 73 output bus substitutions only, two matching builds',hashes,flush=True)
    return p/pack
if __name__=='__main__':
    assert __debug__ and sys.argv[1:] in (['build'],['verify'])
    if sys.argv[1]=='build':
        for t in tags:build(t)
    verify()
