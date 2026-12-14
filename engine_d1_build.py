"""D1, private Wwise copy for overlapping cold start layers. Never modifies C1b."""
import sys,json,shutil,tempfile
from pathlib import Path
from engine_start_d1 import C,p,adjust,ignition,render,trajectory,rate
from scipy.io import wavfile
import numpy as np
import os

D=C.parent/'Wwise03-D1'
base={'sound.xml':p.base['sound.xml'],p.pck:'cd65a358bbefde36606652c0aeda2f98e0a5b5e3f4588617d409eeddc8cace16'}

def build(dst):
    p.guard(C/'Stage',base)
    assert p.sha(p.actor(C))=='06528eebe487c20caa1e72c2db03098bbf4dbe501dfb0188da401881752121d2'
    shutil.copytree(C,dst,ignore=shutil.ignore_patterns('.cache*','*.prof','*.wsettings',
        '*.validationcache','GeneratedPCK','GeneratedSoundBanks','Stage','Stage.json'))
    tree=p.ET.parse(p.actor(dst))
    manifest=dst/'Normalization.json'
    rows=json.loads(manifest.read_text())
    folder=dst/'Originals/SFX'
    for row in rows:
        path=folder/(row['name']+'.wav')
        assert p.sha(path)==row['sha_normalized']
        if not row['name'].endswith('_ignition'):continue
        y=ignition(p.read(path),p.read(folder/path.name.replace('_ignition','_starter')))
        # Preserve the overlap levels. Do not normalize the edited clip again.
        tmp=path.with_suffix('.tmp')
        wavfile.write(tmp,rate,np.rint(y*32768).astype('<i2'))
        tmp.replace(path)
        row['pre_d1']=dict(row)
        row.update(sha_normalized=p.sha(path),d1_seconds=len(y)/rate,d1_peak=float(abs(y).max()))
    assert sum('pre_d1' in x for x in rows)==3
    for s in tree.iter('Sound'):adjust(s)
    manifest.write_text(json.dumps(rows,indent=2))
    p.b.write_wwise_xml(p.actor(dst),tree.getroot())
    meta=Path('GeneratedSoundBanks/Windows/D30KU_Tu154M.xml')
    xml=p.ET.parse(C/meta)
    p.b.EXPECTED_EVENTS=[e.get('Name') for e in xml.findall('.//Events/Event')]
    p.b.EXPECTED_GPS=[e.get('Name') for e in xml.findall('.//GameParameters/GameParameter')]
    p.b.WWISE_PROJECT=dst
    out=p.b.generate_bank_and_pck(51)
    assert (dst/meta.with_suffix('.bnk')).read_bytes() in out.read_bytes()
    stage=dst/'Stage'
    stage.mkdir()
    shutil.copyfile(C/'Stage/sound.xml',stage/'sound.xml')
    shutil.copyfile(out,stage/p.pck)
    p.validate(stage)
    (dst/'Stage.json').write_text(json.dumps({**base,p.pck:p.sha(out)},indent=2))
    print(p.sha(out),out.stat().st_size)

def check(dst):
    trace=trajectory(Path(os.environ['BB_THREAD_STORAGE'])/'ENG02C-165937.csv')
    x=render(C,trace,True)
    y=render(dst,trace)
    print('peak render error',abs(x-y).max())
    assert abs(x-y).max()<.00003
    diff=[f.name for f in (C/'Originals/SFX').glob('*.wav') if p.sha(f)!=p.sha(dst/'Originals/SFX'/f.name)]
    assert len(diff)==3 and all(n.endswith('_ignition.wav') for n in diff)
    orig=p.ET.parse(p.actor(C))
    for s in orig.iter('Sound'):adjust(s)
    assert p.ET.canonicalize(p.ET.tostring(orig.getroot()),strip_text=True)==p.ET.canonicalize(from_file=p.actor(dst),strip_text=True)
    print('PASS: D1 preview, 3 ignition WAV and idle curves only')

if __name__=='__main__':
    if not __debug__:raise RuntimeError('Assertions required')
    action,=sys.argv[1:]
    if action=='build':
        if D.exists():raise FileExistsError(D)
        with tempfile.TemporaryDirectory(dir=p.root) as td:
            dst=Path(td)/D.name
            build(dst)
            check(dst)
            dst.rename(D)
    p.base,p.A,p.B=base,C,D
    if action in ('test','build'):
        if action=='test':check(D)
        with tempfile.TemporaryDirectory() as td:
            tmp=Path(td)/'test/Audio'
            shutil.copytree(C/'Stage',tmp)
            for label in ('B','A'):
                p.select(tmp,label)
                assert p.current(tmp)==label
            print('PASS C1b -> D1 -> C1b')
    elif action in ('D1','C1b'):p.select(p.audio,{'C1b':'A','D1':'B'}[action])
    elif action!='status':raise ValueError(action)
    print('DEV source',{'A':'C1b','B':'D1','unknown':'other'}[p.current(p.audio)])
