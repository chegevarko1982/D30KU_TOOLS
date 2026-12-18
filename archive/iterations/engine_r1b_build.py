"""R1B: bake BI room B and approved E2 duct into a separate D1 derivative."""
import sys, tempfile, shutil
import engine_acoustic_v2 as v
from engine_acoustic_v2 import D,p,rate,np,signal,wavfile,json,Path,db
R=p.root/'Wwise03-R1B'
base={'sound.xml':p.base['sound.xml'],p.pck:'335e4c090583fcc2e33db1189773d6f71365715cabebba23a6cf11ed8f907d6d'}
actor_sha='839acec90f65ab899a85367994ce53a2c1edc32cfb7fc432b25c79e9fb4bba03'
seat='Flight_Engineer'

def room_filters():
    impulse=v.dest/'BI-tail-only.wav'
    assert p.sha(impulse)=='5b6c8f71d849548a895704df7d207ce6035b90a843de722065b894302eecc15c'
    sr,h=wavfile.read(impulse)
    assert sr==rate and abs(np.linalg.norm(h)-db(-25))<1e-6
    h=h.astype(float)
    h[0]+=1
    pars=[v.response(i,v.seats[seat]) for i in [1,2,3]]
    reference=pars[0][0]
    for i,(g,taps,delays) in enumerate(pars,1):
        for kind in ['air','structure']:
            gain=g[kind]-reference[kind]-reference['room']
            if kind=='air':gain+=g['duct']
            assert (i==2)==bool(np.any(g['duct']))
            # Zero-phase differential EQ and causal room impulse. Do not shift event times.
            x=np.zeros(4096)
            x[1024]=1
            shape=v.filt(x,gain)
            early=sum(a*v.shift(x,t) for t,a in taps)
            early=x+signal.sosfilt(signal.butter(1,1800,fs=rate,output='sos'),early)
            ir=signal.fftconvolve(signal.fftconvolve(early,shape),h)
            yield (i,kind),ir

def bake(x,ir,pitch,loop):
    if not loop:
        assert pitch==1
        return signal.fftconvolve(x,ir)[2048:]
    # Sample the complex response at actual playback frequency; wrap at loop seams.
    f=np.fft.rfftfreq(len(x))*pitch
    size=262144
    bins=np.fft.rfftfreq(size)
    response=np.fft.rfft(ir,size)*np.exp(2j*np.pi*bins*2048)
    gain=np.interp(f,bins,response,right=0)
    return np.fft.irfft(np.fft.rfft(x)*gain,n=len(x))

def process(dst):
    filters=dict(room_filters())
    index={}
    for s in v.tree.iter('Sound'):
        name=s.get('Name')
        if name.startswith('d30_apu'):continue
        i=next(i for i in (1,2,3) if f'e{i}_' in name)
        file=s.findtext('.//AudioFile')
        kind='air' if 'compressor' in name or name.endswith('starter') else 'structure'
        loop=name.startswith('e')
        n2=60.
        if loop and not name.endswith(('body_idle','low_frequency_bed','idle_c1b')):
            grid=np.arange(121.)
            n2=grid[np.argmax(v.curve(s,'Volume',{f'SIMVAR_TURB_ENG_N2_{i}':grid}))]
        pitch=2**(v.curve(s,'Pitch',{f'SIMVAR_TURB_ENG_N2_{i}':n2})/1200)
        if file in index:
            assert index[file]['kind']==kind and index[file]['engine']==i
            continue
        path=dst/'Originals/SFX'/file
        x=p.read(path)
        y=bake(x,filters[i,kind],pitch,loop)
        assert np.isfinite(y).all() and (not loop or len(x)==len(y))
        peak=float(np.max(abs(y)))
        assert peak<.97,(file,peak)
        if loop:assert abs(y[-1]-y[0])<max(.005,1.1*np.max(abs(np.diff(y))))
        record=dict(engine=i,kind=kind,loop=loop,reference_N2=float(n2),speed=float(pitch),
                    peak=peak,source=p.sha(path),frames=len(y))
        wavfile.write(path,rate,np.rint(y*32768).astype('<i2'))
        assert abs(p.read(path)-y).max()<1.6e-5
        record['result']=p.sha(path)
        index[file]=record
    assert len(index)==50
    for name in ['Normalization.json','C1b.json']:
        manifest=dst/name
        rows=json.loads(manifest.read_text())
        for row in rows:
            file=row['name']+'.wav'
            if file not in index:continue
            key='sha_normalized' if name=='Normalization.json' else 'sha'
            assert index[file]['source']==row[key]
            row['pre_r1b']=dict(row)
            row[key]=index[file]['result']
            row['r1b_peak']=index[file]['peak']
            if name=='C1b.json':row['peak']=row['r1b_peak']
        manifest.write_text(json.dumps(rows,indent=2))
    (dst/'R1B.json').write_text(json.dumps(index,indent=2))
    print('max peak',max(r['peak'] for r in index.values()))

def build(dst):
    p.guard(D/'Stage',base)
    assert p.sha(p.actor(D))==actor_sha
    shutil.copytree(D,dst,ignore=shutil.ignore_patterns('.cache*','*.prof','*.wsettings',
        '*.validationcache','GeneratedPCK','GeneratedSoundBanks','Stage','Stage.json'))
    process(dst)
    meta=Path('GeneratedSoundBanks/Windows/D30KU_Tu154M.xml')
    xml=p.ET.parse(D/meta)
    p.b.EXPECTED_EVENTS=[e.get('Name') for e in xml.findall('.//Events/Event')]
    p.b.EXPECTED_GPS=[e.get('Name') for e in xml.findall('.//GameParameters/GameParameter')]
    p.b.WWISE_PROJECT=dst
    out=p.b.generate_bank_and_pck(51)
    assert (dst/meta.with_suffix('.bnk')).read_bytes() in out.read_bytes()
    stage=dst/'Stage'
    stage.mkdir()
    shutil.copyfile(D/'Stage/sound.xml',stage/'sound.xml')
    shutil.copyfile(out,stage/p.pck)
    p.validate(stage)
    (dst/'Stage.json').write_text(json.dumps({**base,p.pck:p.sha(out)},indent=2))
    print(p.sha(out),out.stat().st_size)

def check(dst):
    assert p.sha(p.actor(dst))==p.sha(p.actor(D))==actor_sha
    records=json.loads((dst/'R1B.json').read_text())
    assert len(records)==50
    for src in (D/'Originals/SFX').glob('*.wav'):
        path=dst/'Originals/SFX'/src.name
        if src.name.startswith('d30_apu'):
            assert p.sha(src)==p.sha(path)
            continue
        rec=records[src.name]
        assert p.sha(src)==rec['source'] and p.sha(path)==rec['result']!=rec['source']
    print('PASS 50 engine WAV, unchanged APU, Actor-Mixer and XML')
    p.guard(dst/'Stage',json.loads((dst/'Stage.json').read_text()))

if __name__=='__main__':
    if not __debug__:raise RuntimeError('Assertions required')
    action,=sys.argv[1:]
    if action=='build':
        if R.exists():raise FileExistsError(R)
        with tempfile.TemporaryDirectory(dir=p.root) as td:
            dst=Path(td)/R.name
            build(dst)
            check(dst)
            dst.rename(R)
    p.base,p.A,p.B=base,D,R
    if action in ('test','build'):
        if action=='test':check(R)
        with tempfile.TemporaryDirectory() as td:
            tmp=Path(td)/'test/Audio'
            shutil.copytree(D/'Stage',tmp)
            for label in ('B','A'):
                p.select(tmp,label)
                assert p.current(tmp)==label
            print('PASS D1 -> R1B -> D1')
    elif action in ('D1','R1B'):
        check(R)
        p.select(p.audio,{'D1':'A','R1B':'B'}[action])
    elif action!='status':raise ValueError(action)
    print('DEV source',{'A':'D1','B':'R1B','unknown':'other'}[p.current(p.audio)])
