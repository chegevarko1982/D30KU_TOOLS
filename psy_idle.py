"""Build and switch PSY-01 B/B2 independently of an open Wwise session."""
import sys, tempfile, shutil, json
from pathlib import Path
import psy01 as p

B2=p.root/'Wwise03-PSY-Idle'
B=p.B
key='compressor_whine_startup_idle'
def build(dst):
    p.guard(B/'Stage',p.hashes()['B'])
    shutil.copytree(B,dst,ignore=shutil.ignore_patterns('.cache*','*.prof','*.wsettings','*.validationcache','GeneratedPCK','GeneratedSoundBanks','Stage','Stage.json'))
    tree=p.ET.parse(p.actor(dst))
    p.offsets[key]=[(0,0),(48,0),(52,-1.5),(56,-4),(62,-4),(65,-2),(68,0),(120,0)]
    for i in '123':
        s=tree.find(f".//Sound[@Name='e{i}_in_{key}']")
        p.retune(s,key)
    p.b.write_wwise_xml(p.actor(dst),tree.getroot())
    meta=Path('GeneratedSoundBanks/Windows/D30KU_Tu154M.xml')
    xml=p.ET.parse(B/meta)
    p.b.EXPECTED_EVENTS=[e.get('Name') for e in xml.findall('.//Events/Event')]
    p.b.EXPECTED_GPS=[e.get('Name') for e in xml.findall('.//GameParameters/GameParameter')]
    p.b.WWISE_PROJECT=dst
    out=p.b.generate_bank_and_pck(48)
    stage=dst/'Stage'
    stage.mkdir()
    shutil.copyfile(B/'Stage/sound.xml',stage/'sound.xml')
    shutil.copyfile(out,stage/p.pck)
    p.validate(stage)
    bank=(dst/meta.with_suffix('.bnk')).read_bytes()
    assert bank in out.read_bytes() and p.sha(out)!=p.hashes()['B'][p.pck]
    def data(blob):
        pos=0
        while pos<len(blob):
            size=int.from_bytes(blob[pos+4:pos+8],'little')
            if blob[pos:pos+4]==b'DATA':return blob[pos+8:pos+8+size]
            pos+=8+size
        raise ValueError('Missing media')
    assert data(bank)==data((B/meta.with_suffix('.bnk')).read_bytes())
    (dst/'Stage.json').write_text(json.dumps({**p.base,p.pck:p.sha(out)},indent=2))
    print(p.sha(out))

if __name__=='__main__':
    if not __debug__:raise RuntimeError('Assertions required')
    action,=sys.argv[1:]
    if action=='build':
        if B2.exists():raise FileExistsError(B2)
        with tempfile.TemporaryDirectory(dir=p.root) as td:
            dst=Path(td)/B2.name
            build(dst)
            dst.rename(B2)
    # Reuse the guarded two-bank switch with B as the local baseline.
    p.base=p.hashes()['B']
    p.A,p.B=B,B2
    if action=='build':
        with tempfile.TemporaryDirectory() as td:
            temp=Path(td)/'test/Audio'
            shutil.copytree(B/'Stage',temp)
            for label in ('B','A'):
                p.select(temp,label)
                assert p.current(temp)==label
            print('PASS B -> B2 -> B')
    elif action in ('B2','B'):
        p.select(p.audio,{'B':'A','B2':'B'}[action])
    elif action!='status':raise ValueError(action)
    print('DEV source',{'A':'B','B':'B2','unknown':'other'}[p.current(p.audio)])
