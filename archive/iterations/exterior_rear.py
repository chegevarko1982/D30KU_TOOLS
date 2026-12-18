"""EXT-02: add a rear-facing, high-power body layer to the exact EXT-01 C pass."""
from pathlib import Path
import argparse
import hashlib
import json

import numpy as np
from scipy import signal
from scipy.io import wavfile

import exterior_pass as ext

FS = ext.FS
BASE = ext.ROOT / '.astra/previews/EXT-01-pass'
C_SHA = '87bd8d21e36a64711e3f91ec0eab0b7216a4b72a9d16932889e8245692e1fa11'


def rms(x):
    return np.sqrt(np.mean(x*x))


def band_loop(x, low, high):
    # Filter a circular extension. The loop reader crossfades the last 20 ms.
    sos = signal.butter(4, [low,high], fs=FS, btype='bandpass', output='sos')
    pad = FS//2
    y = signal.sosfiltfilt(sos,np.pad(x,pad,mode='wrap'))[pad:-pad]
    return y/rms(y)


def bodies(nodes, idx):
    sources = {s.get('FileName').split('_roar_')[-1]: ext.read(s) for s in nodes
               if int(s.get('EngineIndex'))==idx and '_roar_' in s.get('FileName')}
    mid = band_loop(sources['mid'],116,315)
    # Use the actual turbine exhaust texture, shifted upward so its broad
    # low-frequency maximum arrives near 100 Hz after recession Doppler.
    rumble = band_loop(signal.resample_poly(sources['high'], 10, 17),86,175)
    time = np.arange(12*FS,dtype=float)
    m = ext._loop(mid,time,1.,(.29+.27*idx)*FS)
    r = ext._loop(rumble,time,1.,(.57+.41*idx)*FS)
    for name,blend in [('D',.32),('E',.81)]:
        y = m*np.sqrt(1.-blend)+r*np.sqrt(blend)
        y = y * (.155/rms(y))
        assert np.max(abs(y)) < 1.
        yield name, np.rint(y*32767).astype('<i2')


def generate(out):
    if not out.resolve().is_relative_to((ext.ROOT/'.astra').resolve()) or not __debug__:
        raise ValueError('Use a new preview folder under .astra')
    path=BASE/'EXT-01-C.wav'
    assert hashlib.sha256(path.read_bytes()).hexdigest()==C_SHA
    fs,original=wavfile.read(path)
    assert fs==FS and original.shape==(23*FS,2)
    root=ext.ET.parse(ext.XML).getroot()
    assert hashlib.sha256(ext.XML.read_bytes()).hexdigest()==json.loads((BASE/'measurements.json').read_text())['xml_sha256']
    configs={k:ext.layers(ext.candidate(root,k)) for k in 'AC'}
    c=ext.render(configs,100.)['C']
    scale=np.vdot(original.astype(float),c)/np.vdot(c,c)
    assert np.max(abs(c*scale-original))<.51
    tracks={k:original.astype(float).copy() for k in 'CDE'}
    out.mkdir(parents=True,exist_ok=False)
    report={}
    for idx in (1,2,3):
        clock,dist,angle,pan=ext.trajectory(idx)
        lr=np.sqrt(.5*np.stack([1-.85*pan,1+.85*pan],axis=1))
        for name,pcm in bodies(configs['C'],idx):
            wavfile.write(out/f'{name}-e{idx}-body.wav',FS,pcm)
            # Zero at and ahead of the beam. These angles have no effect on
            # cockpit, window paths or forward whine in this offline model.
            cone=ext.ET.Element('Sound',ConeHeading='180',InsideConeAngle='112',
                                OutsideConeAngle='176',OutsideConeVolume='0')
            amount,reach=(.42,74.) if name=='D' else (.425,119.)
            gain=np.minimum(1.,reach/dist)*np.where(angle>92.,ext.cone(cone,angle,'amp'),0.)*amount
            x=ext._loop(pcm/32768.,clock,1.,ext.ENGINE_PHASE_OFFSET[idx])

            addition=x*gain
            if name=='E':
                # Offline rear-sector EQ on the existing roar only. Preserve the
                # original phase by separating the lows with a zero-phase filter.
                src, = [s for s in configs['C'] if int(s.get('EngineIndex'))==idx
                        and s.get('FileName').endswith('exhaust_roar_high')]
                low=signal.sosfiltfilt(signal.butter(5,93,fs=FS,output='sos'),ext.read(src))
                low=ext._loop(low,clock,1.,ext.ENGINE_PHASE_OFFSET[idx])
                depth=np.interp(angle,[92,113,138,159,180],[0,.62,.60,.30,.27])
                addition-=low*depth*ext.volume(src,100.)*ext.cone(src,angle,'amp')*50./dist
            addition[-FS//2:]*=np.cos(np.linspace(0,np.pi/2,FS//2))**2
            tracks[name]+=(addition*scale)[:,None]*lr
    for name,y in tracks.items():
        peak=np.max(abs(y))/32768
        print(name,round(float(20*np.log10(peak)),2))
        assert peak<.98 and np.isfinite(y).all()
        pcm=np.rint(y).astype('<i2')
        assert np.array_equal(pcm[:9*FS],original[:9*FS])
        p=out/f'EXT-02-{name}.wav'
        wavfile.write(p,FS,pcm)
        report[name]=hashlib.sha256(p.read_bytes()).hexdigest()
    # Equal playback gain, same six seconds of the receding pass.
    excerpts=[]
    for y in tracks.values():
        part=y[10*FS:16*FS].copy()
        fade=np.sin(np.linspace(0,np.pi/2,FS//12))**2
        part[:len(fade)]*=fade[:,None]
        part[-len(fade):]*=fade[::-1,None]
        excerpts.append(part)
    wavfile.write(out/'EXT-02-rear-CDE.wav',FS,np.rint(np.vstack(excerpts)).astype('<i2'))
    (out/'measurements.json').write_text(json.dumps(report,indent=2))


if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('out',type=Path)
    generate(ap.parse_args().out)
