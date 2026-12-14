"""Build the accepted offline C1b as a separate Wwise project, switch DEV PCK only."""
import copy, json, shutil, tempfile, sys
from pathlib import Path
import numpy as np
from scipy.io import wavfile
from scipy import signal
from psy_idle import B2,p,key
import engine_c1 as c

C=p.root/'Wwise03-C1b'
old={'sound.xml':p.base['sound.xml'],p.pck:'256f1beea10c50f6f95264ef3f73bffd0fc74eff4fb889cfafbdf61c10025521'}
actor_hash='cf88bb94976a8c33e4fee15f22a905c1edd36e5691754c63dfc29baaab5410f8'

def build(dst):
    p.guard(B2/'Stage',old)
    assert p.sha(p.actor(B2))==actor_hash
    shutil.copytree(B2,dst,ignore=shutil.ignore_patterns('.cache*','*.prof','*.wsettings',
        '*.validationcache','GeneratedPCK','GeneratedSoundBanks','Stage','Stage.json'))
    tree=p.ET.parse(p.actor(dst))
    xml=p.ET.parse(B2/'Stage/sound.xml')
    eye=np.array(json.loads(c.research('GPU_V3_geometry.json'))['Flight_Engineer']['eye_m'])
    table=list(c.csv.DictReader(c.research('GPU_V3_transfer.csv').splitlines()))
    forbidden=set((dst/'structureIDs.txt').read_text().split())|set((dst/'mediaIDs.txt').read_text().split())
    alloc=p.b.IdAllocator(forbidden|{x.get('ShortID') for x in tree.iter()})
    alloc.next_short=104000001
    manifest=[]
    for row in json.loads((dst/'Normalization.json').read_text()):
        assert p.sha(dst/'Originals/SFX'/(row['name']+'.wav'))==row['sha_normalized']
    for i in range(1,4):
        ev=xml.find(f".//Sound[@WwiseEvent='e{i}_inside_continuous']")
        src=np.array([float(ev.get('Position'+axis)) for axis in 'XYZ'])
        fir=c.transfer(src,eye,table)[1]
        group=tree.find(f".//BlendContainer[@Name='d30_e{i}_inside_continuous']/ChildrenList")
        dry=group.find(f"./Sound[@Name='e{i}_in_{key}']")
        wet=copy.deepcopy(dry)
        wet.set('Name',dry.get('Name')+'_c1b')
        group.append(wet)
        for e in wet.iter():
            if 'ID' in e.attrib and e.tag!='ObjectRef':
                assert e.get('ID').startswith('{B1E'+str(i))
                e.set('ID',e.get('ID').replace('{B1E','{C1B'))
            if 'ShortID' in e.attrib: e.set('ShortID',alloc.alloc_short_id())
        name=f'd30_e{i}_inside_whine_c1b'
        for tag in ('AudioFileSource','ActiveSource'): wet.find('.//'+tag).set('Name',name)
        wet.find('.//AudioFile').text=name+'.wav'
        wav=dst/'Originals/SFX'/(name+'.wav')
        assert not wav.exists()
        x=p.read(wav.parent/dry.findtext('.//AudioFile'))
        # Map the post-pitch audition filter back to PCM frequencies at N2=60.
        # Circular zero-phase filtering keeps the loop length and phase aligned.
        speed=2**(450/1200)
        freq=np.fft.rfftfreq(len(x),1/c.rate)
        f,h=signal.freqz(fir,worN=65536,fs=c.rate)
        y=np.fft.irfft(np.fft.rfft(x)*np.interp(freq*speed,f,abs(h)),n=len(x))
        assert np.max(abs(y))<.95
        wavfile.write(wav,c.rate,np.rint(y*32768).astype('<i2'))
        assert abs(p.read(wav)-y).max()<1.6e-5
        manifest.append(dict(name=name,sha=p.sha(wav),frames=len(x),peak=max(abs(y))))
        # Complementary linear amplitudes sampled into dB RTPCs.
        base=copy.deepcopy(dry)
        ends=np.array([.001,.003,.006,.01])
        u=np.unique(np.r_[ends,np.linspace(0,1,49),1-ends])
        grid=np.unique(np.r_[0,50+6*u,62+3*u,120])
        mix=np.interp(grid,[50,56,62,65],[0,1,1,0])
        for obj,gain in [(dry,1-mix),(wet,mix)]:
            p.offsets[key]=list(zip(grid,20*np.log10(np.maximum(gain,1e-10))))
            p.retune(obj,key)
        for n in np.arange(0,120.01,.05):
            vals={f'SIMVAR_TURB_ENG_N2_{i}':n}
            def amp(o):return 10**(c.curve(o,'Volume',vals)/20)
            assert abs(amp(dry)+amp(wet)-amp(base))<.002,(n,amp(dry),amp(wet),amp(base))
            if n<=50 or n>=65: assert amp(wet)<1e-8
            if 56<=n<=62: assert amp(dry)<1e-8
        print('validated',name)
    (dst/'C1b.json').write_text(json.dumps(manifest,indent=2))
    p.b.write_wwise_xml(p.actor(dst),tree.getroot())
    meta=Path('GeneratedSoundBanks/Windows/D30KU_Tu154M.xml')
    orig=p.ET.parse(B2/meta)
    p.b.EXPECTED_EVENTS=[e.get('Name') for e in orig.findall('.//Events/Event')]
    p.b.EXPECTED_GPS=[e.get('Name') for e in orig.findall('.//GameParameters/GameParameter')]
    p.b.WWISE_PROJECT=dst
    out=p.b.generate_bank_and_pck(51)
    assert (dst/meta.with_suffix('.bnk')).read_bytes() in out.read_bytes()
    media=p.ET.parse(dst/meta).findall('.//Media/File')
    assert all(any(r['name']+'.wav' in str(m.findtext('ShortName')) for m in media) for r in manifest)
    stage=dst/'Stage'
    stage.mkdir()
    shutil.copyfile(B2/'Stage/sound.xml',stage/'sound.xml')
    shutil.copyfile(out,stage/p.pck)
    p.validate(stage)
    (dst/'Stage.json').write_text(json.dumps({**old,p.pck:p.sha(out)},indent=2))
    print(p.sha(out),out.stat().st_size)

if __name__=='__main__':
    if not __debug__: raise RuntimeError('Assertions required')
    action,=sys.argv[1:]
    if action=='build':
        if C.exists(): raise FileExistsError(C)
        with tempfile.TemporaryDirectory(dir=p.root) as td:
            dst=Path(td)/C.name
            build(dst)
            dst.rename(C)
    p.base,p.A,p.B=old,B2,C
    if action in ('test','build'):
        with tempfile.TemporaryDirectory() as td:
            folder=Path(td)/'test/Audio'
            shutil.copytree(B2/'Stage',folder)
            for label in ('B','A'):
                p.select(folder,label)
                assert p.current(folder)==label
            print('PASS B2 -> C1b -> B2')
    elif action in ('B2','C1b'):
        p.select(p.audio,{'B2':'A','C1b':'B'}[action])
    elif action!='status': raise ValueError(action)
    print('DEV source',{'A':'B2','B':'C1b','unknown':'other'}[p.current(p.audio)])
