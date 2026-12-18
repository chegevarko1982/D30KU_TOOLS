"""EXT-01 local audition. All angles below are full cone angles in degrees."""
import argparse
import copy
import hashlib
import json
import subprocess
from pathlib import Path
import xml.etree.ElementTree as ET

import numpy as np
from scipy import signal
from scipy.io import wavfile

from window_sources import SDK_AUDIO, FS, ENGINE_PHASE_OFFSET, _loop, _xml_curve

ROOT = Path(__file__).resolve().parents[1]
XML = ROOT / 'Wwise03-PANEL01/Stage/sound.xml'  # Immutable pre-EXT-02 baseline
# Inside, outside, outside level. Distinct overlap for each physical source.
CONES = {
    'B': dict(whine=(146,260,8000), roar=(158,270,8200),
              bed=(164,290,8400), rasp=(146,252,7800)),
    'C': dict(whine=(118,268,7600), roar=(158,293,7800),
              bed=(170,312,8200), rasp=(151,272,7600)),
}
# Only high-power rear layers change balance in C.
TRIM = dict(whine=0., roar=1.5, bed=-5., rasp=-6.)
# engines.cfg (lateral, longitudinal offsets in ft, converted to metres)
ENGINES = np.array([(-9.9,-44.698), (0.,-59.698), (9.9,-44.698)])*.3048
D, V, SOUND, T0, SECONDS = 95., 55., 343., 9., 23


def db(x):
    return 10*np.log10(np.maximum(x, 1e-16))


def gain(v):
    return 10**(np.asarray(v)/20.)


def family(node):
    name = node.get('FileName')
    return next(k for k in TRIM if k in name)


def layers(root):
    return [s for s in root.iter('Sound') if s.get('ViewPoint')=='Outside'
            and s.get('Continuous')=='true' and s.get('WwiseEvent')=='Combustion']


def candidate(xml, mode):
    doc = copy.deepcopy(xml)
    sounds = layers(doc)
    assert len(sounds)==29
    if mode=='A':
        return doc
    for s in sounds:
        key = family(s)
        a,b,v = CONES[mode][key]
        if mode=='C' and s.get('FileName').endswith(('whine_takeoff','whine_high')):
            a,b,v = 99,306,7200
        s.attrib.update(InsideConeAngle=str(a), OutsideConeAngle=str(b), OutsideConeVolume=str(v))
        trim = TRIM[key]
        if s.get('FileName').endswith('compressor_whine_high'):
            trim = 6.
        if mode=='C' and trim:
            curve = s.find('VolumeCurve')
            points = list(curve)
            values = {float(p.get('SimValue')) for p in points}
            levels = [(n2, _xml_curve(s,'VolumeCurve',n2,0.) *
                       gain(trim*np.interp(n2,[86.,100.] if key=='whine' else [72.,96.],[0.,1.])))
                      for n2 in sorted(values | {72.,80.,88.,96.})]
            curve[:] = [ET.Element('Point',SimValue=f'{n:g}',Output=f'{v:.6f}') for n,v in levels]
    return doc


def cone(node, angle, law):
    # Estimate the unpublished interpolation with two limiting cases.
    off = np.abs(angle-float(node.get('ConeHeading')))
    lo,hi = [float(node.get(k))/2 for k in ('InsideConeAngle','OutsideConeAngle')]
    frac = np.clip((off-lo)/(hi-lo),0.,1.)
    floor = (float(node.get('OutsideConeVolume'))-10000)/100.
    if law=='db':
        return gain(floor*frac)
    return 1.-frac*(1.-gain(floor))


def volume(s,n2):
    return _xml_curve(s,'VolumeCurve',n2,100.)/100.


def read(node):
    fs,pcm = wavfile.read(SDK_AUDIO/(node.get('FileName')+'.wav'))
    assert fs==FS and pcm.dtype==np.int16 and pcm.ndim==1
    return pcm.astype(float)/32768.


def sweep(nodes, powers, n2, law):
    # Fixed radius, uncorrelated source power. Isolates direction from range and Doppler.
    angle=np.arange(181.)
    power=np.zeros_like(angle)
    for s in nodes:
        amp=volume(s,n2)*float(s.get('FullScaleDistance'))/D
        power+=powers[s.get('FileName')]*(amp*cone(s,angle,law))**2
    return db(power)


def trajectory(index):
    side,z=ENGINES[index-1]
    # Time measured at the observer. Solve the propagation delay for emission time.
    t=np.arange(round(SECONDS*FS))/FS-T0+D/SOUND
    d=D+side
    te=t-D/SOUND
    for _ in range(7):
        x=-V*te-(z-ENGINES[0,1])
        te=t-np.hypot(d,x)/SOUND
    x=-V*te-(z-ENGINES[0,1])
    r=np.hypot(d,x)
    assert np.max(abs(te+r/SOUND-t))<1e-5
    return (te+T0)*FS,r,np.degrees(np.arccos(x/r)),x/r


def render(configs, n2, orbit=False):
    duration=12 if orbit else SECONDS
    result={name:np.zeros((duration*FS,2)) for name in configs}
    for idx in (1,2,3):
        if orbit:
            clock=np.arange(duration*FS,dtype=float)
            # Listener turns towards the engines, loiters at broadside for 2 s.
            bearing=np.deg2rad(np.interp(clock/FS,[0,1,5,7,11,12],[0,0,90,90,180,180]))
            side,z=ENGINES[idx-1]-ENGINES.mean(axis=0)
            dx=35*np.sin(bearing)-side
            dz=35*np.cos(bearing)-z
            r=np.hypot(dx,dz)
            angle=np.degrees(np.arccos(np.clip(dz/r,-1,1)))
            pan=(dz*np.sin(bearing)-dx*np.cos(bearing))/r
        else:
            clock,r,angle,pan=trajectory(idx)
        # Keep some far-ear signal. Positive x is to the listener's right.
        lr=np.sqrt(.5*np.stack([1-.85*pan,1+.85*pan],axis=1))
        for k,src in enumerate(configs['A']):
            if int(src.get('EngineIndex'))!=idx or not volume(src,n2):
                continue
            pcm=read(src)
            rate=_xml_curve(src,'PitchCurve',n2,1.)
            y=_loop(pcm,clock,rate,ENGINE_PHASE_OFFSET[idx])
            y*=np.minimum(1.,float(src.get('FullScaleDistance'))/r)
            # Use identical interpolation on A/B/C to avoid exaggerating the baseline dip.
            for name,nodes in configs.items():
                s=nodes[k]
                track=y*volume(s,n2)*cone(s,angle,'amp')
                result[name]+=track[:,None]*lr
    ramp=np.sin(np.linspace(0,np.pi/2,FS//2))**2
    for track in result.values():
        track[:len(ramp)]*=ramp[:,None]
        track[-len(ramp):]*=ramp[::-1,None]
    return result


def metrics(x):
    rows=[]
    for i in range(SECONDS*4-1):
        segment=x[i*FS//4:(i+2)*FS//4]
        p=np.mean(abs(np.fft.rfft(segment*np.hanning(len(segment))[:,None],axis=0))**2,axis=1)
        rows.append([i/4+.25,db(np.mean(segment**2)),db(p[20:125].sum()/p.sum()),
                     db(p[900:1500].sum()/p.sum()),1800+2*np.argmax(p[900:1500]),
                     db(np.mean(segment[:,1]**2)/np.mean(segment[:,0]**2))])
    return np.array(rows)


def compare_reference(out, report):
    # Private recording, only a level-matched local listening excerpt.
    path, = (ROOT/'Исходники'/'Референсы').rglob('*наблюдателя*.mp3')
    sha=hashlib.sha256(path.read_bytes()).hexdigest()
    assert sha=='6c3df12fdd6179f5165e16607f87ee0e101e0a622a78add4c863722ef773536b'
    start=25.25
    pcm=subprocess.check_output(['ffmpeg','-v','error','-i',path,'-ss',str(start),
        '-t',str(SECONDS),'-ar',str(FS),'-ac','2','-f','f32le','-'])
    ref=np.frombuffer(pcm,'<f4').reshape(-1,2).astype(float)
    assert ref.shape==(FS*SECONDS,2)
    m=metrics(ref)
    mask=(m[:,0]>=6.5)&(m[:,0]<=13.5)
    ratio=m[:,3]-m[:,2]
    errors={}
    for mode in 'ABC':
        rows=np.loadtxt(out/f'{mode}.csv',delimiter=',')
        errors[mode]=round(float(np.mean(abs((rows[:,3]-rows[:,2]-ratio)[mask]))),3)
    _,c=wavfile.read(out/'EXT-01-C.wav')
    scale=min(gain(-2.)/np.max(abs(ref)),np.sqrt(np.mean((c/32768.)**2)/np.mean(ref**2)))
    ref*=scale
    ramp=np.sin(np.linspace(0,np.pi/2,FS//4))**2
    ref[:len(ramp)]*=ramp[:,None]
    ref[-len(ramp):]*=ramp[::-1,None]
    wavfile.write(out/'EXT-01-reference.wav',FS,np.rint(ref*32767).astype('<i2'))
    report.update(reference=sha, reference_start=start, spectral_balance_mae_db=errors)
    print('1.8-3 kHz vs 40-250 Hz, 6.5-13.5s, mean absolute error (dB)',errors)


def main(out):
    if not __debug__ or not out.resolve().is_relative_to((ROOT/'.astra').resolve()):
        raise ValueError('Use a new preview folder under .astra')
    raw=ET.parse(XML).getroot()
    docs={m:candidate(raw,m) for m in 'ABC'}
    configs={m:layers(doc) for m,doc in docs.items()}
    powers={s.get('FileName'):np.mean(read(s)**2) for s in configs['A']}
    out.mkdir(parents=True,exist_ok=False)
    report=dict(xml_sha256=hashlib.sha256(XML.read_bytes()).hexdigest(),
                speed_ms=V,offset_m=D,abeam_s=T0,n2_pct=100,seconds=SECONDS)
    for name in 'BC':
        patch=ET.Element('ExteriorPreview',variant=name)
        patch.extend(copy.deepcopy(configs[name]))
        ET.indent(patch)
        ET.ElementTree(patch).write(out/f'{name}-layers.xml',encoding='utf-8')
    cols={'degrees':np.arange(181)}
    for n2 in (55,80,95,100):
        for law in ('amp','db'):
            for m,nodes in configs.items():
                v=sweep(nodes,powers,n2,law)
                cols[f'{m}_{n2}_{law}']=v
                if n2 in (55,100):
                    print(n2,law,m,'0,60,90,120,180',v[[0,60,90,120,180]].round(1))
    np.savetxt(out/'sweep.csv',np.column_stack(list(cols.values())),delimiter=',',header=','.join(cols),fmt='%.3f')
    tracks=render(configs,100.)
    orbit=render(configs,55.,True)
    orbit_gain=gain(-2.)/max(np.max(abs(t)) for t in orbit.values())
    wavfile.write(out/'EXT-01-orbit-ABC.wav',FS,np.rint(
        np.concatenate(list(orbit.values()))*orbit_gain*32767).astype('<i2'))
    scale=gain(-2.)/max(np.max(abs(t)) for t in tracks.values())
    for name,x in tracks.items():
        path=out/f'EXT-01-{name}.wav'
        wavfile.write(path,FS,np.rint(x*scale*32767).astype('<i2'))
        m=metrics(x*scale)
        np.savetxt(out/f'{name}.csv',m,delimiter=',',header='sec,rms_dbfs,40_250_rel,1800_3000_rel,peak_hz,R_minus_L_db',fmt='%.3f')
        print(name,m[[23,29,35,41,47],1:].round(1))
        report[name]=hashlib.sha256(path.read_bytes()).hexdigest()
    compare_reference(out, report)
    (out/'measurements.json').write_text(json.dumps(report,indent=2))


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('out',type=Path)
    main(parser.parse_args().out)
