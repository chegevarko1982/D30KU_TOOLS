"""MOTOR-06 audition. One external engine, abeam at 25 m, current APU at 100%."""
import json
from pathlib import Path
import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, sosfilt, sosfiltfilt, resample_poly
from motor02_check import baked_loop, ENGINE_PHASE_OFFSET, gain, source_pcm
from motor_start import FS, START, BURN, FADE, N2, SDK_AUDIO, ease
from motor_preview import read
from start_ext_preview import read as pcm
from window_sources import _loop

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / 'Wwise03-MOTOR05'
SFX = BASE / 'Originals/SFX'
OUT = ROOT / '.astra/motor06'
T = np.arange(58*FS)/FS
U = T-22
RPM = np.interp(T,[0,2,8,16,22,53,58],[0,0,5,14,21,52,52])
VOICES = json.loads((BASE/'MOTOR05.json').read_text())


def sample(x, time):
    return np.interp(time*FS,np.arange(len(x)),x,left=0,right=0)


def layer(x,lo,hi,window):
    y = sosfilt(butter(3,[lo,hi],fs=FS,btype='bandpass',output='sos'),x)
    return y / np.std(y[int(window[0]*FS):int(window[1]*FS)])


def idle(idx):
    y = np.zeros_like(T)
    for v in VOICES:
        if not v['event'].startswith(f'eng{idx}_combustion_motor_'):
            continue
        curves = {k:np.interp(RPM,*zip(*q)) for k,_,q in v['curves']}
        if curves['Volume'].max() <= -95:
            continue
        rate = 2**((curves['Pitch']+v['pitch'])/1200)
        wave = baked_loop(source_pcm(SFX/v['file']),np.cumsum(rate)-rate,1,ENGINE_PHASE_OFFSET[idx])
        inner,outer,floor = v['cone']
        direct = 1-np.clip((180-inner)/(outer-inner),0,1)*(1-gain(floor))
        y += wave*direct*gain(v['volume']+curves['Volume'])
    return y*ease(U/.08)


def softer_lead(signal, cutoff, time, duration):
    # Keep the low branch in phase. Restore the original once the starter settles.
    low = sosfiltfilt(butter(4, cutoff, fs=FS, output="sos"), signal)
    return signal - .91*(signal-low)*(1-ease((T-time)/duration))


def sustained_core(idx):
    # Keep the original attack. Crossfade a stable portion of the same recording
    # onto itself to avoid repeating the ignition or playing the source ending.
    raw = read('56076-011')
    rate = .78+(idx-1)*.006
    cursor = U*rate
    start, end, overlap = 4., 13., 1.4
    period = end-start-overlap
    pos = np.where(cursor<end, cursor, start+overlap+(cursor-end)%period)
    fade = ease((pos-end+overlap)/overlap)*np.pi/2
    loop = sample(raw,pos)*np.cos(fade)+sample(raw,pos-period)*np.sin(fade)
    z = layer(loop,48,330,(22.3,25))
    # Compensate slow source drift without flattening the first light-off.
    rms = z.reshape(-1,FS//2).std(axis=1)
    smoothed = np.convolve(np.pad(rms,(3,3),mode='edge'),np.ones(7)/7,mode='valid')
    comp = np.interp(T,np.arange(len(rms))*.5+.25,1/np.maximum(smoothed,.45))
    body = z*(1+(comp-1)*ease((U-2)/4))
    db = -5.5*ease((U-1.3)/5.8)-3*ease((RPM-42)/10)
    return body*ease(U/.32)*gain(db)


def render(idx, revision=False, dry=False):
    shift = (idx-1)*.006
    # Deliberately keep timing and baseline MSFS gates fixed across variants.
    apu = _loop(pcm(SDK_AUDIO/'d30_apu_run_outside_rpm.wav'),T*FS,1,0)*.4260091486
    starter = pcm(SFX/START)
    pos = np.where(U<0,T-2,16.5+U%3.5)
    roll = sample(starter,pos)*np.cos(np.clip(U/FADE,0,1)*np.pi/2)
    roll[U>=FADE] = 0
    fire = sample(pcm(SFX/BURN),U)*gain(np.interp(RPM,*zip(*N2)))
    bed = apu + idle(idx)
    # Independent layers for the air start, light-off and N2-driven spool.
    air = layer(sample(read('46383-374'),(T-2)*(.51+shift)),420,6200,(11,18))
    air *= ease((T-2)/.4)*(1-ease((U+1.6)/2.8))
    catch = layer(sample(read('46383-383'),U*(.88+shift)),180,2300,(22.2,24))
    catch *= ease(U/.19)*(1-ease((U-1.6)/4.3))
    core = layer(sample(read('56076-011'),U*(.78+shift)),48,330,(22.3,25))
    core *= ease(U/.32)*(1-ease((U-1.3)/5.8))
    speed = np.interp(RPM,[0,8,21,33,45,52],[.19,.31,.49,.67,.85,.96])+shift
    spool = _loop(read('compressor_whine_low_aux'),np.cumsum(speed),1,ENGINE_PHASE_OFFSET[idx])
    spool = layer(spool,370,5800,(25,37))*ease((RPM-6)/18)*(1-ease((RPM-32)/18))
    if revision:
        roll = softer_lead(roll, 1450, 6.5, 5)
        # Suppress the brief coincident rasp in both starter tracks near 4.2 s.
        roll *= 1-.40*(ease((T-3.75)/.44)-ease((T-4.45)/.53))
        # Band-limited resampling for the slowed starter recording.
        rate = 510+6*(idx-1)
        raw = resample_poly(read('46383-374')[:13*FS],1000,rate)
        air = layer(np.pad(raw,(2*FS,len(T)-2*FS-len(raw))),420,6200,(11,18))
        air = softer_lead(air, 2600, 8, 5)
        air *= ease((T-4.65)/1.9)
        air *= ease((T-2)/.4)*(1-ease((U+1.6)/2.8))
    if dry:
        bed -= apu
    takes={'A':bed+roll+fire}
    for label,boost,air_db,catch_db,core_db,spool_db in (
            ('B',4,-23,-22,-21,-25),('C',6,-20,-19,-17,-22)):
        takes[label] = (bed+roll*gain(boost)+fire*gain(boost*(1-ease((RPM-23)/19)))
                        +air*gain(air_db)+catch*gain(catch_db)+core*gain(core_db)+spool*gain(spool_db))
    if revision:
        takes['C'] += (sustained_core(idx)-core)*gain(-17)
    fade = ease(T/.15)*ease((58-T)/.3)
    for y in takes.values():
        y *= fade
        assert np.isfinite(y).all()
        if not revision:
            assert np.array_equal(y[T>=53],takes['A'][T>=53])
    return takes


def main():
    OUT.mkdir(exist_ok=True,parents=True)
    takes=render(1)
    variants=[render(i) for i in (2,3)]
    scale=.85/max(np.max(abs(y)) for v in [takes,*variants] for y in v.values())
    def save(name,items):
        path=OUT/(name+'.wav')
        x=np.concatenate([np.r_[y,np.zeros(FS)] for y in items])[:-FS]
        wavfile.write(path,FS,np.rint(x*scale*32767).astype('<i2'))
        sr,raw=wavfile.read(path)
        assert sr==FS and len(raw)==len(x) and np.max(abs(raw))<30000
    for label,y in takes.items():
        save(label,[y])
        print(label,[round(float(20*np.log10(np.std(y[a*FS:b*FS]*scale))),1)
                     for a,b in [(0,2),(8,18),(20,22),(22,24),(26,32),(39,45),(53,57)]])
        if label!='A':
            save(label+'-123',[v[label][14*FS:29*FS] for v in [takes,*variants]])
    save('ABC',[y[10*FS:30*FS] for y in takes.values()])
    print('Common trim',scale)


def revised():
    scale = .5985275480864563
    old = pcm(OUT/'C.wav')
    def save(name, y):
        assert np.isfinite(y).all() and np.max(abs(y))<.96
        wavfile.write(OUT/(name+'.wav'),FS,np.rint(y*32768).astype('<i2'))
    for i in (1,2,3):
        y = render(i,revision=True)['C']*scale
        save(f'C2-E{i}',y)
        if i==1:
            new = y
    gap = np.zeros(FS)
    save('C-C2',np.concatenate([x for k in (old,new) for x in
         (k[:12*FS]*ease((12-T[:12*FS])/.2),gap,
          k[20*FS:46*FS]*ease(T[:26*FS]/.2)*ease((26-T[:26*FS])/.2),gap)]))
    dry = render(1,revision=True,dry=True)['C']*scale
    save('C2-no-APU',dry)
    for k in (old,new):
        low=sosfilt(butter(3,[48,330],fs=FS,btype='bandpass',output='sos'),k)
        print('peak, body RMS',round(float(20*np.log10(abs(k).max())),2),
              [round(float(20*np.log10(np.std(low[a*FS:b*FS]))),1)
               for a,b in [(22,24),(26,30),(30,38),(40,44),(53,57)]])


if __name__=='__main__':
    import sys
    revised() if '--c2' in sys.argv else main()
