"""PSY-01: independent Wwise variant and reversible, hash-locked DEV bank switch."""
from wwise03_build import b, project as A, guard, sha, validate, pck, root
import argparse, json, os, shutil, tempfile, wave
import xml.etree.ElementTree as ET
import numpy as np
from scipy import signal

B=root/'Wwise03-PSY'
audio=b.AUDIO_DIR
base={'sound.xml':'15649045504fd831316d90c945e03892bec0e2d99f304007949e129b63eb9770',
      pck:'233f99dae8bb08e69ed48ff624062e58e4f2afc3350be5708a5bb99d72122a9f'}
# N2 percent, additive dB. Original pitch, gates, spatial controls and high power stay intact.
offsets={
    'engine_body_idle':[(0,0),(18,0),(22,-2),(26,-3),(31,-1.5),(40,-1),(55,-1.3),(60,-1.3),(65,0),(120,0)],
    'compressor_whine_startup_idle':[(0,0),(18,0),(25,4),(32,3.5),(40,2.5),(50,1.4),(60,1),(65,0),(120,0)],
    'low_frequency_bed':[(0,0),(18,0),(25,-2),(32,-1),(45,0),(120,0)]}

def actor(proj):
    return next((proj/'Actor-Mixer Hierarchy').rglob('D30KU_Tu154M.wwu'))

def read(path):
    with wave.open(str(path)) as f:
        assert (f.getframerate(),f.getsampwidth(),f.getnchannels())==(48000,2,1)
        return np.frombuffer(f.readframes(f.getnframes()),'<i2').astype(float)/32768

def shape(path):
    # Broad bell filters for transients only. No added tones; keep active RMS matched.
    x=read(path)
    y=x.copy()
    bells=([(205,1,-2),(510,0.85,3)] if 'starter' in path.name
           else [(105,0.85,-2),(315,1.1,2),(750,0.8,2)])
    for hz,q,db in bells:
        w=2*np.pi*hz/48000
        a=np.sin(w)/(2*q)
        g=10**(db/40)
        c=-2*np.cos(w)
        y=signal.lfilter([1+a*g,c,1-a*g],[1+a/g,c,1-a/g],y)
    before=b._measure_wav(y,48000)
    gain=-18-before[1]
    y*=10**(gain/20)
    assert abs(y).max()<10**(-2/20)
    with wave.open(str(path),'wb') as f:
        f.setparams((1,2,48000,len(x),'NONE','NONE'))
        f.writeframes(np.rint(y*32768).astype('<i2').tobytes())
    after=b._measure_wav(read(path),48000)
    assert abs(after[1]+18)<0.01 and after[2]<=-2
    return dict(bells_hz_q_db=bells,trim_db=gain,after=after,sha_normalized=sha(path))

def retune(s,key):
    v=next(r for r in s.iter('RTPC') if r.find('.//Property').get('Value')=='Volume')
    assert v.find('.//ObjectRef').get('Name').startswith('SIMVAR_TURB_ENG_N2_')
    pts=v.find('.//PointList')
    x,y=zip(*[(float(p.findtext('XPos')),float(p.findtext('YPos'))) for p in pts])
    u,z=zip(*offsets[key])
    grid=sorted(set(x)|set(u))
    pts.clear()
    for j,n in enumerate(grid):
        value=max(-200,np.interp(n,x,y)+np.interp(n,u,z))
        p=ET.SubElement(pts,'Point')
        ET.SubElement(p,'XPos').text=f'{n:g}'
        ET.SubElement(p,'YPos').text=f'{value:.6g}'
        ET.SubElement(p,'Flags').text='5' if not j else '37' if j==len(grid)-1 else '0'
        if j<len(grid)-1: ET.SubElement(p,'SegmentShape').text='Linear'

def build(dst):
    guard(A/'Stage',base)
    shutil.copytree(A,dst,ignore=shutil.ignore_patterns('.cache*','*.prof','*.wsettings',
        '*.validationcache','GeneratedPCK','GeneratedSoundBanks','Stage','Stage.json'))
    bankmeta=ET.parse(A/'GeneratedSoundBanks/Windows/D30KU_Tu154M.xml')
    b.EXPECTED_EVENTS=[e.get('Name') for e in bankmeta.findall('.//Events/Event')]
    b.EXPECTED_GPS=[e.get('Name') for e in bankmeta.findall('.//GameParameters/GameParameter')]
    tree=ET.parse(actor(dst))
    changed=[]
    for s in tree.iter('Sound'):
        for k in offsets:
            if s.get('Name').endswith('_in_'+k):
                retune(s,k)
                changed.append(s.get('Name'))
    assert len(changed)==8
    b.write_wwise_xml(actor(dst),tree.getroot())
    manifest=dst/'Normalization.json'
    records=json.loads(manifest.read_text())
    for r in records:
        f=dst/'Originals/SFX'/(r['name']+'.wav')
        assert sha(f)==r['sha_normalized']
        if r['name'].endswith(('_starter','_ignition')):
            r['pre_eq']=dict(r)
            r.update(shape(f))
    assert sum('pre_eq' in r for r in records)==6
    manifest.write_text(json.dumps(records,indent=2))
    b.WWISE_PROJECT=dst
    out=b.generate_bank_and_pck(48)
    stage=dst/'Stage'
    stage.mkdir()
    shutil.copyfile(A/'Stage/sound.xml',stage/'sound.xml')
    shutil.copyfile(out,stage/pck)
    assert sha(out)!=base[pck]
    assert (dst/'GeneratedSoundBanks/Windows/D30KU_Tu154M.bnk').read_bytes() in out.read_bytes()
    validate(stage)
    (dst/'Stage.json').write_text(json.dumps({'sound.xml':base['sound.xml'],pck:sha(out)},indent=2))
    print('B',sha(out),out.stat().st_size)

def hashes():
    alt=json.loads((B/'Stage.json').read_text())
    assert set(alt)==set(base) and alt['sound.xml']==base['sound.xml'] and alt[pck]!=base[pck]
    return {'A':base,'B':alt}

def current(folder):
    for label,known in hashes().items():
        if all((folder/n).is_file() and sha(folder/n)==h for n,h in known.items()): return label
    return 'unknown'

def select(folder,label):
    known=hashes()
    was=current(folder)
    if was=='unknown': raise ValueError('Unrecognized XML/PCK. No changes.')
    guard(folder,known[was])
    if was==label: return
    src=({'A':A,'B':B}[label])/'Stage'
    guard(src,known[label])
    with tempfile.TemporaryDirectory(dir=folder.parent.parent) as tmp:
        tmp=type(folder)(tmp)
        shutil.copyfile(src/pck,tmp/pck)
        shutil.copyfile(folder/pck,tmp/'original')
        guard(folder,known[was])
        assert sha(tmp/pck)==known[label][pck] and sha(tmp/'original')==known[was][pck]
        os.replace(tmp/pck,folder/pck)
        try: guard(folder,known[label])
        except BaseException:
            os.replace(tmp/'original',folder/pck)
            raise

def test():
    for label,proj in [('A',A),('B',B)]:
        guard(proj/'Stage',hashes()[label])
        validate(proj/'Stage')
        for r in json.loads((proj/'Normalization.json').read_text()):
            assert sha(proj/'Originals/SFX'/(r['name']+'.wav'))==r['sha_normalized']
    with tempfile.TemporaryDirectory() as td:
        from pathlib import Path
        folder=Path(td)/'test/Audio'
        shutil.copytree(A/'Stage',folder)
        for label in 'BBA':
            select(folder,label)
            assert current(folder)==label
        (folder/pck).write_bytes(b'test')
        try: select(folder,'B')
        except ValueError: pass
        else: raise AssertionError('unsafe overwrite')
        assert (folder/pck).read_bytes()==b'test'
    print('PASS A -> B -> B -> A, unknown bank rejected')

if __name__=='__main__':
    if not __debug__: raise RuntimeError('Assertions required')
    parser=argparse.ArgumentParser()
    parser.add_argument('action',choices=['build','A','B','test','status'])
    action=parser.parse_args().action
    if action=='build':
        if B.exists(): raise FileExistsError(B)
        with tempfile.TemporaryDirectory(dir=root) as td:
            dst=type(B)(td)/B.name
            build(dst)
            dst.rename(B)
    if action in ('test','build'): test()
    if action in ('A','B'): select(audio,action)
    print('DEV source:',current(audio))
