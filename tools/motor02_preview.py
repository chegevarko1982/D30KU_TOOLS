"""MOTOR-02 local-only listening model. No Wwise or SDK writes."""
import hashlib
import json
from pathlib import Path
import numpy as np
from scipy import signal
from scipy.io import wavfile
from exterior_pass import ENGINES, ENGINE_PHASE_OFFSET, FS, SOUND, gain
from exterior_check import baked_loop
from door01_demo import measure_lufs

ROOT = Path(__file__).resolve().parents[1]
PROJECT = ROOT/'Wwise03-APU03'
OUT = ROOT/'.astra/motor02'
# N2 %, lateral distance m, speed m/s, abeam time s, duration s
SCENES = {'takeoff': (100,95,55,9,23), 'taxi': (55,32,11,10,22)}


def geometry(engine, scene):
    _,distance,speed,center,duration = SCENES[scene]
    lateral,z = ENGINES[engine-1]
    arrival = np.arange(duration*FS)/FS-center+distance/SOUND
    emission = arrival-distance/SOUND
    for _ in range(8):
        x = -speed*emission-(z-ENGINES[0,1])
        emission = arrival-np.hypot(distance+lateral,x)/SOUND
    x = -speed*emission-(z-ENGINES[0,1])
    r = np.hypot(distance+lateral,x)
    assert np.max(abs(emission+r/SOUND-arrival)) < 1e-5
    pan = x/r
    stereo = np.sqrt(.5*np.stack((1-.85*pan,1+.85*pan),axis=1))
    return (emission+center)*FS, r, np.degrees(np.arccos(pan)), stereo


def levels(x):
    rms = lambda y: 10*np.log10(np.maximum(np.mean(y*y,axis=(1,2)),1e-20))
    blocks = lambda y: y.reshape(-1,FS//2,2)
    bands = [rms(blocks(x))]
    for lo,hi in [(80,250),(250,2000),(2000,6000)]:
        filt = signal.butter(4,(lo,hi),btype='bandpass',fs=FS,output='sos')
        bands.append(rms(blocks(signal.sosfilt(filt,x,axis=0))))
    return np.stack(bands,axis=1)


def report(scene,label,x):
    n2,d,s,c,duration = SCENES[scene]
    m = levels(x)
    seconds = (np.arange(len(m))+.5)/2-c
    def zone(offset):
        ix = abs(seconds-offset*d/s) <= .51
        return np.round(10*np.log10(np.mean(10**(m[ix]/10),axis=0)),1).tolist()
    zones = [zone(k) for k in (-1,0,1)]
    print(scene,label,'front/side/rear RMS, bass, mid, HF',zones,flush=True)
    return dict(zones=zones,lufs=measure_lufs(x),peak=float(np.max(abs(x))),half_seconds=m.round(2).tolist())


def modify(label,scene,role,idx,pcm,cone):
    if label == 'A':
        return pcm,cone,0.,0.
    # B: wider overlap and more compressor detail. C: stronger timbre separation.
    c = label=='C'
    takeoff = scene=='takeoff'
    i = idx-1
    trim = detune = 0.
    if role.startswith('compressor'):
        cone = (116,258,-34) if takeoff else (129,276,-27)
        detune = ((-3,1,6) if takeoff else (-6,2,8))[i] * (1 if c else .5)
        trim = (-.6,.25,.4)[i]
        if role.endswith('takeoff'):
            trim += 5.2 if c else 2.
            if not c:
                # Reduce the strongest narrow line without shifting its neighbours.
                f = np.fft.rfftfreq(len(pcm),1/FS)
                notch = -4.*np.exp(-.5*((f-2314.)/24.)**2)
                pcm = np.fft.irfft(np.fft.rfft(pcm)*gain(notch),n=len(pcm))
        elif role.endswith('high'):
            trim += 16 if c else 13
        elif role.endswith('aux'):
            trim += (6 if c else 4) + (1.3,-1.2,.25)[i]
        elif not takeoff:
            trim -= 1.4 if c else .5
    elif role=='exhaust_roar_high':
        # Periodic EQ keeps the original join and makes room for the midrange.
        f = np.fft.rfftfreq(len(pcm),1/FS)
        eq = np.interp(f,[0,35,65,125,240,480,1050,2000,4500,10000],
                       [-14,-9,-5,0,1,4,5,3,0,-1])
        pcm = np.fft.irfft(np.fft.rfft(pcm)*gain(eq*(1 if c else .6)),n=len(pcm))
        cone = (148,269,-27)
    elif role=='exhaust_body_d':
        cone = (118,204,-100)
        trim = 2 if c else 1
    elif role=='exhaust_turbulent_rasp':
        cone = (156,247,-28)
        trim = (5 if c else 2) if takeoff else (-1 if c else 0)
    elif role=='exhaust_broadband_bed':
        trim = -1 if takeoff else -2
    return pcm,cone,trim,detune


def render(scene,labels):
    voices = [v for v in json.loads((PROJECT/'MOTOR01.json').read_text())
              if '_combustion_motor_' in v['event']]
    assert len(voices)==32 and len({v['file'] for v in voices})==16
    n2,_,_,center,duration = SCENES[scene]
    result = {k:np.zeros((duration*FS,2)) for k in labels}
    for idx in (1,2,3):
        clock,r,angle,stereo = geometry(idx,scene)
        for v in voices:
            if not v['event'].startswith(f'eng{idx}_'):
                continue
            params = {name:np.interp(n2,*zip(*pts)) for name,_,pts in v['curves']}
            volume = v['volume']+params['Volume']
            if volume < -85:
                continue
            sr,raw = wavfile.read(PROJECT/'Originals/SFX'/v['file'])
            assert sr==FS and raw.dtype==np.int16 and raw.ndim==1
            pcm = raw.astype(float)/32768
            role = v['name'].split('_outside_')[1]
            off = angle if v['event'].endswith('intake') else 180-angle
            distance = np.minimum(1,v['distance']/r)
            for label in labels:
                sample,(inner,outer,floor),trim,detune = modify(label,scene,role,idx,pcm,v['cone'])
                rate = 2**((params['Pitch']+v['pitch']+detune)/1200)
                data = baked_loop(sample,clock,rate,ENGINE_PHASE_OFFSET[idx])
                frac = np.clip((2*off-inner)/(outer-inner),0,1)
                # Same amplitude interpolation as the approved EXT-02 audition.
                direct = 1-frac*(1-gain(floor))
                result[label] += stereo*(data*distance*direct*gain(volume+trim))[:,None]
    fade = np.sin(np.linspace(0,np.pi/2,FS//2))**2
    for x in result.values():
        x[:len(fade)] *= fade[:,None]
        x[-len(fade):] *= fade[::-1,None]
    return result


def build(scene):
    result = render(scene,'ABC')
    # Match integrated loudness before applying one common peak guard.
    lufs = {k:measure_lufs(x) for k,x in result.items()}
    for k,x in result.items():
        x *= gain(-20-lufs[k])
    peak = max(np.max(abs(x)) for x in result.values())
    guard = min(1.,.79/peak)
    stats = {}
    files = []
    for k,x in result.items():
        x *= guard
        assert np.isfinite(x).all()
        dest = OUT/f'{scene}-{k}.wav'
        wavfile.write(dest,FS,np.rint(x*32767).astype('<i2'))
        sr,pcm = wavfile.read(dest)
        assert sr==FS and pcm.shape==x.shape
        stats[k] = report(scene,k,pcm/32768.)
        stats[k].update(sha256=hashlib.sha256(dest.read_bytes()).hexdigest(),source_lufs=lufs[k])
        files.append(pcm)
    assert np.ptp([row['lufs'] for row in stats.values()]) < .25
    silence = np.zeros((FS,2),dtype='<i2')
    wavfile.write(OUT/f'{scene}-ABC.wav',FS,np.vstack([files[0],silence,files[1],silence,files[2]]))
    (OUT/f'{scene}.json').write_text(json.dumps(stats,indent=2))


if __name__ == '__main__':
    OUT.mkdir(exist_ok=True,parents=True)
    for scene in SCENES:
        build(scene)
