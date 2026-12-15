"""ACCEL-01. Offline passenger-seat sound model, independent of the live bank.

The control variable is the observed moving line in Hz, NOT an N2 reading.
Each node has a stationary cabin spectrum and a pitch-following line spectrum.
Only spectral statistics are used. No original phase or audio snippets in loops.
"""
import argparse
import csv
import hashlib
import json
import subprocess
from pathlib import Path

import numpy as np
from scipy import signal
from scipy.interpolate import PchipInterpolator
from scipy.io import wavfile
from scipy.ndimage import gaussian_filter1d, median_filter

ROOT = Path(__file__).resolve().parent
OUT = ROOT / 'EngineAcousticV2'
REF = 'fd06535ad1b1a5891ee3200ed56c2c8cbc3dede2d485aab754d5c6951524ecb4'
FS = 48000
BASE = 1550.
LENGTH = 8 * FS
# 250 ms measurements of the most continuous line and its 2x and 3x partners.
# 35.5–36.25 s: interpolate across simultaneous sweeps, no engine ID implied.
LINE = [859,861,867,875,884,894,905,914,925,936,947,958,971,982,995,1008,
        1021,1034,1047,1061,1075,1089,1103,1118,1134,1150,1171,1192,1215,
        1242,1273,1299,1332,1366,1409,1453,1502,1534,1559,1573,1575,1568,
        1556,1540,1523,1503,1482,1461,1440,1421,1393,1360,1337,1333,1354,
        1400,1467,1550,1620,1668,1727,1775,1825,1873,1922,1966,2014,2055,
        2092,2132,2167,2191,2213,2234,2251,2262,2275,2282,2289,2294,2299,
        2302,2306,2308,2310]
TRACK = PchipInterpolator(np.r_[0, 22+np.arange(len(LINE))/4, 44,46,50,54,58,62],
                          [859,*LINE,2315,2317,2320,2315,2318,2307])
# Avoid conflating simultaneous sweeps. Use the best-defined branch for
# calibration, including the 1534 Hz ridge during the second acceleration.
NODES = np.array([859,925,995,1075,1150,1242,1332,1453,1575,1727,1922,
                  2092,2213,2275,2315])


def decode(path):
    if hashlib.sha256(path.read_bytes()).hexdigest() != REF:
        raise ValueError('Expected the right-side passenger reference fd06535a')
    raw = subprocess.check_output(['ffmpeg','-v','error','-i',str(path),'-vn',
                                   '-t','60','-ar',str(FS),'-ac','2','-f','f32le','-'])
    return np.frombuffer(raw,'<f4').reshape(-1,2).astype(float)


def analyze(audio):
    # Simultaneous fixed-Hz and order spectra. The latter dechirps the sweep
    # before estimating narrow lines, including weak sidebands at takeoff.
    n = 12288
    hz = np.fft.rfftfreq(n,1/FS)
    window = np.hanning(n)[:,None]
    scale = 2/(n*(window**2).sum())
    centers = np.arange(10,58,.04)
    drive = TRACK(centers)
    spectra = []
    for tc in centers:
        j = int(round(tc*FS))
        segment = audio[j-n//2:j+n//2]
        # Local time warp for order analysis only. Oversample the time range
        # to include both endpoints at the lowest measured speed.
        u = np.arange(-n,n)/FS
        pos = np.cumsum(TRACK(tc+u)/BASE)
        ix = np.interp(np.arange(-n//2,n//2),pos-pos[n],u*FS)
        warped = np.array([np.interp(ix,u*FS,ch) for ch in audio[j-n:j+n].T]).T
        pair = np.stack((segment,warped))
        z = np.fft.rfft(pair*window,axis=1)
        # Store L/R power and real cross-power. Discard absolute phase.
        power = np.stack((abs(z[:,:,0])**2,abs(z[:,:,1])**2,
                          (z[:,:,0]*z[:,:,1].conj()).real),axis=-1)*scale
        spectra.append(power[:,:4200].astype('f'))
    spectra = np.asarray(spectra)
    hz = hz[:spectra.shape[2]]
    for i,fc in enumerate(NODES):
        width = 16 if fc>2250 else 31
        use = abs(drive-fc)<width
        if i==0:
            use = centers<21
        elif i==len(NODES)-1:
            use = centers>=43
        else:
            use &= (centers>=22)&(centers<=32 if fc<=1575 else centers>=36.7)
        assert use.sum()>=5
        fixed,order = spectra[use].mean(axis=0).astype(float)
        # The cabin and structural rumble stay in Hz. Remove tonal peaks
        # above the low band before adding the moving components back.
        floor = median_filter(fixed[:,:2],size=(31,1))
        limit = np.where(hz[:,None]<500,1.,np.minimum(1.,1.6*floor/(fixed[:,:2]+1e-22)))
        fixed[:,:2] *= limit
        fixed[:,2] *= np.sqrt(limit.prod(axis=1))
        fixed[hz>=250] = gaussian_filter1d(fixed[hz>=250],1.05,axis=0)
        # 31 and 35 are empirical frequency ratios, not engine telemetry.
        # Keep energy close to order lines, rejecting unrelated speech,
        # other trajectories and diffuse broadband noise.
        local = median_filter(order[:,:2],size=(27,1))
        ratio = order[:,:2].sum(1)/(local.sum(1)+1e-20)
        mask = np.clip((ratio-2)/4,0,1)*np.exp(-.5*((hz+25)%50-25)**2/10**2)
        mask *= (hz<10600)&(hz>20)
        mask *= np.where(hz<500,np.clip((ratio-7)/9,0,1),1)
        order *= mask[:,None]
        # Relative trim of broad spectral regions after loop interpolation.
        # Preserve the brief run-up resonance but avoid emphasizing it twice.
        trim = np.interp(fc,[859,1075,1332,1575,1727,1922,2092,2315],
                         [1.1,.5,0,0,-.7,-2,-.5,0])
        order[hz>1200] *= 10**(trim/10)
        yield hz, fixed, order


def periodic(hz, power, rng, moving):
    # A periodic FFT realization avoids splice clicks at any playback speed.
    f = np.fft.rfftfreq(LENGTH,1/FS)
    left,right,cross = [np.interp(f,hz,v,right=0)*f[1]/hz[1] for v in power.T]
    rho = np.clip(cross/np.sqrt(left*right+1e-40),-1,1)
    a,b = np.exp(2j*np.pi*rng.random((2,len(f))))
    z = np.stack((a*np.sqrt(left),(a*rho+b*np.sqrt(1-rho*rho))*np.sqrt(right)),axis=1)
    if moving:
        # Redistribute narrow-line energy into a stable core and shoulders.
        # Use the same core phase at every node to avoid crossfade nulls.
        for k in range(1,212):
            j = round(k*50/f[1])
            band = z[j-170:j+171]
            energy = (abs(band)**2).sum(0)
            strength = .86 if k in (1,31,35,37,62,93,124) else .56
            band *= np.sqrt(1-strength)
            phase = np.exp(2j*np.pi*((k*0.61803398875)**2 % 1))
            z[j] = phase*np.sqrt(energy*strength)
    z[f<20] = 0
    return np.fft.irfft(z*LENGTH/np.sqrt(2),n=LENGTH,axis=0)


def bank(audio):
    rng = np.random.default_rng(154031)
    for hz,body,whine in analyze(audio):
        yield periodic(hz,body,rng,False),periodic(hz,whine,rng,True)


def render(layers, line):
    pos = np.interp(line,NODES,np.arange(len(NODES)))
    phase = np.cumsum(line/BASE)
    body = np.zeros((len(line),2))
    whine = np.zeros_like(body)
    for i,(bed,tone) in enumerate(layers):
        idx = np.flatnonzero(abs(pos-i)<1)
        if not len(idx):
            continue
        weight = (.5+.5*np.cos(np.pi*(pos[idx]-i)))[:,None]
        body[idx] += bed[idx%LENGTH]*np.sqrt(weight)
        p = phase[idx]%LENGTH
        j = p.astype(int)
        # Four-point periodic interpolation at fractional sample positions.
        a,b,c,d = [tone[(j+k)%LENGTH] for k in (-1,0,1,2)]
        x = (p-j)[:,None]
        y = b+.5*x*(c-a+x*(2*a-5*b+4*c-d+x*(3*(b-c)+d-a)))
        whine[idx] += y*weight
    return body,whine


def fade_edges(y):
    t = np.arange(len(y))/FS
    fade = np.sin(np.minimum(1,np.minimum(t,t[-1]-t)/.18)*np.pi/2)**2
    return y*fade[:,None]


def save(name,y):
    y = fade_edges(y)
    gain = min(.77/np.max(abs(y)),.081/np.sqrt(np.mean(y*y)))
    pcm = np.rint(y*gain*32768).astype('<i2')
    path = OUT/f'ACCEL-01-{name}.wav'
    wavfile.write(path,FS,pcm)
    sr,check = wavfile.read(path)
    assert sr==FS and np.array_equal(check,pcm) and np.isfinite(y).all()
    print(name,len(y)/FS,'s, peak dBFS',round(20*np.log10(abs(pcm).max()/32768),2))


def export(layers,folder):
    # Optional staging for a later RTPC calibration. Stereo perspective of
    # the whole recording, so do not simply duplicate this on three engines.
    folder.mkdir(parents=True,exist_ok=True)
    data = dict(rate=FS,carrier_Hz=BASE,source_SHA256=REF,nodes=[])
    for fc,pair in zip(NODES,layers):
        node = dict(Hz=int(fc),pitch_cents=1200*np.log2(fc/BASE))
        for kind,samples in zip(('body','tone'),pair):
            gain = .78/abs(samples).max()
            name = f'passenger_{fc}_{kind}.wav'
            wavfile.write(folder/name,FS,np.rint(samples*gain*32768).astype('<i2'))
            sr,y = wavfile.read(folder/name)
            assert sr==FS and np.max(abs(y.astype(float)/32768/gain-samples))<1.6e-5/gain
            node[kind] = dict(file=name,restore_dB=-20*np.log10(gain))
        data['nodes'].append(node)
    (folder/'nodes.json').write_text(json.dumps(data,indent=2),encoding='utf-8')


def audition(ref,model,path):
    # Private A/B only. Match integrated loudness before applying a common
    # peak ceiling. Original excerpts stay outside the source tree.
    import re
    if path.resolve().is_relative_to(ROOT):
        raise ValueError('Keep the original recording out of the repository')
    clips = []
    for x in (ref,model):
        x = fade_edges(x)
        proc = subprocess.run(['ffmpeg','-hide_banner','-nostats','-f','f32le',
                               '-ar',str(FS),'-ac','2','-i','-','-af','ebur128',
                               '-f','null','-'],input=x.astype('<f4').tobytes(),
                              capture_output=True,check=True)
        loudness = float(re.findall(rb'I:\s+(-?[0-9.]+) LUFS',proc.stderr)[-1])
        clips.append(x*10**((-22-loudness)/20))
    y = np.concatenate([clips[0],np.zeros((FS,2)),clips[1]])
    y *= min(1.,.75/abs(y).max())
    wavfile.write(path,FS,np.rint(y*32768).astype('<i2'))


def measure(y):
    f,p = signal.welch(y,FS,nperseg=FS//2,axis=0)
    p = p.mean(1)
    def peak(a,b):
        return f[np.argmax(p*(f>=a)*(f<=b))]
    def band(a,b):
        return 10*np.log10(p[(f>=a)&(f<b)].sum()/p.sum())
    return [peak(800,2400),peak(4200,4900),band(20,250),band(250,1500),
            band(1500,5000),band(5000,11000)]


def compare(original,model):
    with (OUT/'ACCEL-01-metrics.csv').open('w',newline='') as stream:
        w = csv.writer(stream)
        w.writerow(['source','start_s','end_s','peak800_2400_Hz','peak4200_4900_Hz',
                    '20_250_dB','250_1500_dB','1500_5000_dB','5000_11000_dB'])
        for start,end in [(18,22),(24,28),(31,33),(34,36),(37,40),(44,50)]:
            for name,y in [('ref',original),('model',model)]:
                v = measure(y[(start-18)*FS:(end-18)*FS])
                w.writerow([name,start,end,*np.round(v,2)])
                print(start,name,np.round(v,1))


def overlap(layers,t,whine):
    # Recording-only demonstration. The second branch enters independently
    # then disappears into the rising line. Do not bake a second engine into
    # a single-engine sound or trigger it on the direct acceleration.
    region = (t>=34)&(t<36.7)
    u = t[region]
    pitch = PchipInterpolator([34,34.65,35.25,35.75,36,36.25,36.7],
                              [1430,1510,1534,1535,1553,1586,1656])(u)
    blend = np.interp(u,[34,34.55,35.15,35.8,36.2,36.7],[0,0,.62,.94,.6,0])
    mix = np.sin(np.pi*.5*blend[:,None])
    secondary = render(layers,pitch)[1]
    whine[region] = np.sqrt(1-mix**2)*whine[region]+mix*secondary


def plot(ref,model):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.ticker import MultipleLocator
    fig,axes = plt.subplots(2,1,figsize=(13,6.6),sharex=True)
    fig.patch.set_facecolor('#101928')
    fig.subplots_adjust(left=.085,right=.97,top=.835,bottom=.15,hspace=.33)
    fig.text(.085,.935,'Ту-154М    /    Разгон Д-30КУ у правого борта',
             fontsize=18,color='white',weight='bold')
    fig.text(.085,.885,'Кресло напротив двигателя № 3     •     Одинаковая шкала времени и спектрального уровня',
             fontsize=11,color='#c4d7e5')
    for ax,y,title in zip(axes,[ref,model],['Запись пассажира','ACCEL-01   /   синтез по траектории записи']):
        f,t,z = signal.stft(y.mean(axis=1)/np.sqrt(np.mean(y*y)),FS,
                            nperseg=6144,noverlap=6144-960)
        sel = (f>=500)&(f<=5000)
        ax.imshow(20*np.log10(abs(z[sel])+1e-10),aspect='auto',origin='lower',
                  extent=[18,50,.5,5],cmap='inferno',vmin=-56,vmax=-22)
        ax.set_title(title,loc='left',color='white',fontsize=12)
        ax.xaxis.set_major_locator(MultipleLocator(2))
        ax.set_ylabel('кГц',rotation=0,labelpad=20,color='#bed4e5')
        ax.tick_params(colors='#bed4e5',length=0,pad=7)
        for spine in ax.spines.values():
            spine.set_visible(False)
        for sec in (22,32,35.25,43):
            ax.axvline(sec,color='white',lw=.8,ls='--',alpha=.5)
    axes[-1].set_xlabel('Время исходной записи, с',color='#bed4e5',labelpad=9)
    fig.savefig(OUT/'ACCEL-01.png',dpi=130)
    plt.close(fig)


def main(path,stems=None,ab=None):
    audio = decode(path)
    layers = list(bank(audio))
    for pair in layers:
        for loop in pair:
            # Inspect the wrap relative to normal sample-to-sample movement.
            assert abs(loop[0]-loop[-1]).max()<6*np.std(np.diff(loop,axis=0))
    if stems:
        export(layers,stems)
    ref = audio[18*FS:50*FS]
    line = TRACK(18+np.arange(len(ref))/FS)
    body,whine = render(layers,line)
    overlap(layers,18+np.arange(len(line))/FS,whine)
    model = body+whine
    save('reference-path',model)
    if ab:
        audition(ref,model,ab)
    compare(ref,model)
    plot(ref,model)
    # Audition a single thrust increase. Extra dynamics are a listening
    # hypothesis because the recording does not give absolute SPL.
    t = np.arange(20*FS)/FS
    straight = PchipInterpolator([0,3,5,8,11,13,15,17,20],
                                  [859,859,979,1310,1840,2190,2315,2317,2319])(t)
    gain = 10**(np.interp(straight,[859,1400,2000,2315],[-8,-5,-2,0])/20)
    save('direct',sum(render(layers,straight))*gain[:,None])


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mp3',type=Path)
    parser.add_argument('--stems',type=Path,help='Export stereo loop pairs and node gains')
    parser.add_argument('--ab',type=Path,help='Private A/B WAV path outside the repository')
    args = parser.parse_args()
    main(args.mp3,args.stems,args.ab)
