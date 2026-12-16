"""Close exterior audition with only APU and engine start. Shared peak trim."""
import numpy as np
from scipy.io import wavfile
from scipy.signal import resample_poly
from motor_start import FS, START, BURN, FADE, N2, SDK_AUDIO, ease
from apu06_build import BASE, apu


def read(path):
    sr, x = wavfile.read(path)
    assert x.dtype == np.int16
    x = x.astype(float).reshape(len(x), -1).mean(1)/32768
    return resample_poly(x, FS, sr) if sr != FS else x


def render():
    out = apu.d.ROOT/'.astra/apu06'
    out.mkdir(exist_ok=True, parents=True)
    sfx = BASE/'Originals/SFX'
    t = np.arange(22*FS)/FS - 10
    # 100% APU, eng_mix=1, master_cut=0. Assumed combustion at 15% N2.
    bed = np.resize(read(SDK_AUDIO/(apu.OUTSIDE+'.wav')), len(t))*.6017539167
    starter = read(sfx/START)
    roll = np.concatenate([starter[10*FS:], starter[int(16.5*FS):]])
    roll = np.pad(roll, (0,len(t)-len(roll)))*np.cos(np.pi/2*np.clip(t/FADE,0,1))
    burn = np.pad(read(sfx/BURN)[:12*FS], (10*FS,0))
    rpm = np.interp(t,[0,4,8,12],[15,26,36,43])
    burn *= 10**(np.interp(rpm,*zip(*N2))/20)
    takes = {}
    for key,level,spin,fire in [('A',1,0,0),('APU',apu.GAIN,0,0),
                                ('B',apu.GAIN,6,5),('C',apu.GAIN,9,8)]:
        x = bed*level + roll*10**(spin/20) + burn*10**(fire*(1-ease((rpm-23)/17))/20)
        takes[key] = x*ease((t+10)/.12)*ease((12-t)/.35)
    scale = 29000/max(np.max(abs(x)) for x in takes.values())
    for key,x in takes.items():
        path = out/f'Start-{key}.wav'
        wavfile.write(path,FS,np.rint(x*scale).astype('<i2'))
        sr,pcm = wavfile.read(path)
        assert sr==FS and len(pcm)==22*FS and 0<np.max(abs(pcm))<=29000
        print(key, [round(20*np.log10(np.std(pcm[i*FS:j*FS])/32768),1) for i,j in [(2,9),(11,13),(19,21)]])


if __name__ == '__main__':
    render()
