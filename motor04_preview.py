"""MOTOR-04 local audition of exterior high-power gain and intake distance."""
import json
from pathlib import Path
import numpy as np
from scipy.io import wavfile
from scipy.signal import resample_poly
from window_sources import SDK_AUDIO, _loop
from exterior_pass import ENGINES
from motor02_check import (ROOT, FS, ORIG_REL, ATT_REL, ET, read_voices, curve_points,
                           source_pcm, baked_loop, ENGINE_PHASE_OFFSET, gain)

BASE = ROOT/'Wwise03-MOTOR03'
OUT = ROOT/'.astra/motor04'
PROFILE = 'motor_attenuation_6'
LABELS = {'A':0.,'B':3.,'C':6.,'selected':5.}


def power_gain(label,n2):
    u = np.clip((np.asarray(n2)-82)/14,0,1)
    return LABELS[label]*u*u*(3-2*u)


T = [0,2,6,9,12,15,19,21]
Z = [-14,-14,22,22,42,42,-14,-14]


def curves():
    obj = ET.parse(BASE/ATT_REL).find(f".//Attenuation[@Name='{PROFILE}']")
    x,y = curve_points(obj.find(".//Curve[@Name='VolumeDry']"))
    assert x[1]==32 and 95 in x
    # Hermite curve from a flat near field to the existing tangent at 95 m.
    u = np.clip((x-50)/(95-50),0.,1.)
    end = y[x==95].item()
    slope = (y[x>95][0]-end)/(x[x>95][0]-95)
    far = end*u*u*(3-2*u) + slope*45*u*u*(u-1)
    target = np.where(x>=95,y,far)
    result = {}
    for label in LABELS:
        mix = 0 if label=="A" else .55
        new = y + mix*(target-y)
        assert np.all(np.diff(new)<=0) and np.array_equal(new[x>=95], y[x>=95])
        assert np.array_equal(new[x<=32],y[x<=32])
        result[label] = np.stack((x,new))
    return result


def render():
    voices = read_voices(BASE)
    law = curves()
    time = np.arange(FS*T[-1])/FS
    z = np.zeros_like(time)+Z[0]
    for a,b,start,stop in zip(T,T[1:],Z,Z[1:]):
        u = np.clip((time-a)/(b-a),0,1)
        z += (stop-start)*u*u*(3-2*u)
    result = {k:np.zeros((len(z),2)) for k in law}
    for idx,(lateral,station) in enumerate(ENGINES,1):
        radius = np.hypot(12-lateral,z-station)
        angle = np.degrees(np.arccos((z-station)/radius))
        # Camera points at the engine group throughout. No pitch shift from user camera motion.
        pan = np.sin(np.arctan2(12-lateral,z-station)-np.arctan2(12,z-ENGINES[:,1].mean()))
        stereo = np.sqrt(.5*np.stack((1-pan,1+pan),axis=1))
        for name,(engine,side,file,control,distance,cone,volume,pitch) in voices.items():
            if engine!=idx: continue
            vol = volume+np.interp(100,*control['Volume'])
            if vol < -85: continue
            rate = 2**((pitch+np.interp(100,*control['Pitch']))/1200)
            pcm = source_pcm(BASE/ORIG_REL/file)
            raw = baked_loop(pcm,time*FS,rate,ENGINE_PHASE_OFFSET[idx])
            off = angle if side=='intake' else 180-angle
            inner,outer,floor = cone
            weight = np.clip((2*off-inner)/(outer-inner),0,1)
            raw *= gain(vol)*(1-weight*(1-gain(floor)))
            if side=='intake':
                assert name.endswith(('_high','_takeoff')) and distance==32
            for k,xy in law.items():
                amp = gain(np.interp(radius,*xy)) if side=='intake' else np.minimum(1,distance/radius)
                result[k] += (amp*raw*gain(power_gain(k,100)))[:,None]*stereo
    return result


def main(selected_only=False):
    OUT.mkdir(exist_ok=True,parents=True)
    data = render()
    # A common illustrative wind bed; the video is a mix, not an isolated stem.
    sr,wind = wavfile.read(SDK_AUDIO/'t154_s_wind.wav')
    pcm = resample_poly(wind.astype(float)/32768,FS,sr)
    bed = _loop(pcm,np.arange(FS*T[-1]),1.,0.)
    bed *= data['A'][:2*FS].std()*gain(-6)/bed.std()
    for x in data.values():
        x += bed[:,None]
    scale = .8/max(np.max(abs(x)) for x in data.values())
    ramp = np.sin(np.linspace(0,np.pi/2,FS//4))**2
    pieces = []
    info = {}
    for k,x in data.items():
        x *= scale
        x[:len(ramp)] *= ramp[:,None]
        x[-len(ramp):] *= ramp[::-1,None]
        y = np.rint(x*32767).astype('<i2')
        if not selected_only or k=='selected':
            wavfile.write(OUT/f'power-{k}.wav',FS,y)
        if k != 'selected':
            pieces.extend([y,np.zeros((FS,2),dtype='<i2')])
        info[k] = [round(float(10*np.log10(np.mean(x[a*FS:b*FS]**2))),2)
                   for a,b in [(1,2),(6,9),(12,15),(19,20)]]
        print(k,info[k])
    assert all(power_gain(k,55)==0 for k in LABELS)
    if selected_only:
        wavfile.write(OUT/'power-before-after.wav',FS,np.vstack([pieces[0],pieces[1],y]))
        (OUT/'selected-levels.json').write_text(json.dumps(info,indent=2))
        return
    wavfile.write(OUT/'power-ABC.wav',FS,np.vstack(pieces[:-1]))
    (OUT/'power-levels.json').write_text(json.dumps(info,indent=2))


if __name__=='__main__':
    main()
