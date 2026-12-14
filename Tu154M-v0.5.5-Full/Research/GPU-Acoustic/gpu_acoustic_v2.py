import numpy as np, scipy.signal as s, soundfile as sf, csv, pathlib
from scipy.fft import rfftfreq
P=pathlib.Path('/mnt/data'); rng=np.random.default_rng(154); n=512
src=P/'615556__alex36917__electric-generator-ground-power-unit-gpu.wav'
fs=sf.info(src).samplerate
f=np.geomspace(15, fs/2, 1000)[None,:]
def u(a,b): return rng.uniform(a,b,(n,1))
def db(p): return 10*np.log10(np.maximum(p,1e-14))
def mass(m): return np.maximum(2,20*np.log10(m*f)-47)
def bump(fc,w): return np.exp(-0.5*(np.log2(f/fc)/w)**2)
def rise(fc): return (f/fc)**2/(1+(f/fc)**2)
# Phenomenological transmission loss (not a measured structural transfer function).
m_skin=2780*u(.0012,.0023); m_trim=u(1.5,4); gap=u(.04,.09)
mam=343/(2*np.pi)*np.sqrt(1.21/gap*(1/m_skin+1/m_trim))
skin=np.maximum(2,mass(m_skin)+u(5,12)*rise(550)-u(2,6)*bump(mam,.55))
m_outer=1180*u(.008,.018); m_inner=1180*.003; wgap=u(.012,.035)
wmam=343/(2*np.pi)*np.sqrt(1.21/wgap*(1/m_outer+1/m_inner))
window=np.maximum(2,mass(m_outer+m_inner)+u(2,6)*rise(750)-u(5,12)*bump(wmam,.55)-u(1,5)*bump(u(1800,4500),.55))
# Effective flank path, not open holes; uncertainty includes transmission via frames/floor.
flank=np.maximum(2,mass(u(2,5))+u(1,5)*rise(700))
w_win=u(.15,.40); w_flank=u(.03,.12); w_skin=1-w_win-w_flank
T=w_skin*10**(-skin/10)+w_win*10**(-window/10)+w_flank*10**(-flank/10)
# Equivalent interior diffuse field correction, uncertain; no invented narrow room modes.
T*=10**((u(0,5)/(1+(f/350)**2)-u(0,3)*rise(1200))/10)
# Ground correction: same reflecting ground hypothesis in reference recording and target.
# Direct and reflected powers with partially coherent cross term; distances sampled independently.
z=u(.9,1.5); zr=u(1.2,1.8); rho=u(.8,.98); coh=u(.45,.8)
def ground(d,h):
 r=np.sqrt(d*d+(h-z)**2); rr=np.sqrt(d*d+(h+z)**2)
 return (1/r**2+(rho/rr)**2+2*coh*rho/(r*rr)*np.cos(2*np.pi*f*(rr-r)/343)),r,rr
pref,rr0,rr1=ground(u(1.8,2.2),zr)
pt,r0,r1=ground(u(6.1,7.7),u(3.7,4.7))
# Average powers separately, avoiding inversion of a narrow cancellation in the reference.
ground_ratio=pt.mean(0)/pref.mean(0)
free_ratio=(1/r0**2).mean(0)/(1/rr0**2).mean(0)
ground_delta=db(ground_ratio/free_ratio)
med=np.median(db(T),axis=0); lo,hi=np.percentile(db(T),[10,90],axis=0)
# nominal magnitude combines robust band transfer and ground/distance correction
nom=med+db(ground_ratio); freq=f[0]
old=np.genfromtxt(P/'GPU_acoustic_transfer.csv',delimiter=',',names=True)
anchors=old['frequency_Hz'];
def at(y,ff):return np.interp(np.log(ff),np.log(freq),y)
with open(P/'GPU_acoustic_v2_transfer.csv','w') as o:
 w=csv.writer(o); w.writerow(['frequency_Hz','cabin_median_dB','cabin_p10_dB','cabin_p90_dB','ground_relative_to_freefield_dB','total_v2_dB','total_v1_dB']);
 for i,x in enumerate(anchors): w.writerow([x,*[round(float(at(y,x)),2) for y in (med,lo,hi,ground_delta,nom)],old['nominal_dB'][i]])
print('dist nominal',np.median(r0), 'ground paths',np.median(r1-r0),np.median(rr1-rr0),'free',db(free_ratio))
print((P/'GPU_acoustic_v2_transfer.csv').read_text())
# Minimum-phase filter from magnitude response, with a low frequency rolloff below 15 Hz.
# FIR construction via real cepstrum, preserving original pitch and timing.
N=32768; ff=rfftfreq(N,1/fs); gain=10**(at(nom,np.maximum(ff,15))/20); gain*=np.sqrt((ff**4)/(ff**4+12**4)); gain[0]=1e-8
cep=np.fft.irfft(np.log(np.maximum(gain,1e-8)),N); cc=np.zeros(N);cc[0]=cep[0];cc[1:N//2]=2*cep[1:N//2];cc[N//2]=cep[N//2];h=np.fft.irfft(np.exp(np.fft.rfft(cc)),N)[:8192];h[-1024:]*=np.linspace(1,0,1024)
# Use identical stereo narrowing to V1 to isolate frequency/ground change.
def proc(x):
 m=x.mean(axis=1,keepdims=True); x=m+.22*(x-m); return s.oaconvolve(x,h[:,None],axes=0)[:len(x)]
with sf.SoundFile(src) as inp:
 inp.seek(99*fs); x=inp.read(27*fs,dtype='float64'); y=proc(x)[fs:]; x=x[fs:]
fade=np.linspace(0,1,int(.12*fs)); y[:len(fade)]*=fade[:,None]; y[-len(fade):]*=fade[::-1,None]
sf.write(P/'GPU_Cockpit_V2_preview.wav',y,fs,subtype='PCM_24')
v1,_=sf.read(P/'GPU_nominal_preview.wav'); rms=lambda a: np.sqrt(np.mean(a*a)); print('attenuation v2',20*np.log10(rms(y)/rms(x)),'v1',20*np.log10(rms(v1)/rms(x)))
# compare equal loudness for timbre only, same excerpt
z=[]
for a in (v1,y):
 a=a[2*fs:14*fs].copy(); a*=10**(-23/20)/rms(a); a[:len(fade)]*=fade[:,None];a[-len(fade):]*=fade[::-1,None]; z.append(a)
sf.write(P/'GPU_V1_V2_timbre_AB.wav',np.concatenate([z[0],np.zeros((fs,2)),z[1]]),fs,subtype='PCM_24')
# Stream full recording with FIR state, no normalization.
with sf.SoundFile(src) as inp, sf.SoundFile(P/'GPU_Cockpit_V2_full.wav','w',samplerate=fs,channels=2,subtype='PCM_24') as out:
 tail=np.zeros((len(h)-1,2));
 for x in inp.blocks(blocksize=fs*10,dtype='float64'):
  m=x.mean(axis=1,keepdims=True); x=m+.22*(x-m); y=s.oaconvolve(np.concatenate([tail,x]),h[:,None],axes=0); out.write(y[len(tail):len(tail)+len(x)]);tail=np.concatenate([tail,x])[-len(tail):]
