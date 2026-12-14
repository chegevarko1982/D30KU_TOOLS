"""GPU Acoustic V3: geometry-bounded estimate, not measured Tu-154M acoustics.
Inputs: original Freesound WAV and V2 transfer CSV, same directory.
Geometry from Tu154M-fs glTF POSITION accessor bounds and cameras.cfg.
"""
from pathlib import Path
import numpy as np
import scipy.signal as sig
import soundfile as sf
import csv, json
P=Path(__file__).resolve().parent
rng=np.random.default_rng(15403)
N=4096
# glTF model datum, metres, +Y up, +Z forward; +X port (inferred from cameras.cfg).
# GPU main mesh 287 bounds transformed by root and group translations.
gpu_min=np.array([-3.6537930965,-3.8381347656,16.9276534818])
gpu_max=np.array([.2238010019,-2.1142430305,21.5210533297])
gpu_center=(gpu_min+gpu_max)/2
# static pose only; animation for nose gear deflection not decoded.
# Camera eye point from cfg (longitudinal, lateral, vertical in feet).
cap=np.array([1.610*.3048,2.400*.3048,63.592*.3048])
# InitialXyz offsets in metres, lateral positive starboard, Y up, Z forward.
positions={'Captain':cap,'First_Officer':cap+[-.981,0,0], 'Flight_Engineer':cap+[-.478,.028,-1.194]}
occ_min=np.array([-1.4104403257,-.4395285249,17.5542511591]);occ_max=np.array([1.4104403257,1.5777170658,20.6536552557])
# Proxy ground: bracket static CG height and lower GPU extent. Source centre location uncertain.
ground_y=rng.uniform(-4.15,-3.80,(N,1)); source=rng.uniform(gpu_min,gpu_max,(N,3))
# Assumed original mic source-to-mic direct distance 2 m (uncertainty ±0.2 m).
rref=rng.uniform(1.8,2.2,(N,1)); hmic=rng.uniform(1.2,1.8,(N,1)); hs=source[:,1:2]-ground_y
horizontal_ref=np.sqrt(np.maximum(rref**2-(hmic-hs)**2,.05))
rho=rng.uniform(.8,.98,(N,1)); coherence=rng.uniform(.45,.8,(N,1)); c=343.
f=np.geomspace(15,22050,1000); ff=f[None,:]
def power(d,hr):
    rd=np.sqrt(d*d+(hr-hs)**2); ri=np.sqrt(d*d+(hr+hs)**2)
    pp=1/rd**2+(rho/ri)**2+2*coherence*rho/(rd*ri)*np.cos(2*np.pi*ff*(ri-rd)/c)
    return pp,rd,ri
pref,rdref,riref=power(horizontal_ref,hmic)
# Retain the previous structural hypothesis; do NOT infer insulation from mesh.
a=np.genfromtxt(P/'GPU_acoustic_v2_transfer.csv',delimiter=',',names=True)
interp=lambda x,y,q: np.interp(np.log(np.maximum(q,x[0])),np.log(x),y)
struct=interp(a['frequency_Hz'],a['cabin_median_dB'],f)
# use a robust ratio of ensemble mean powers rather than invert narrow reference comb notches.
results={}; metrics={}; transfer={}
for name,eye in positions.items():
    d=np.linalg.norm(source[:,[0,2]]-eye[[0,2]],axis=1)[:,None]
    h=eye[1]-ground_y
    p,rd,ri=power(d,h)
    ratio=p.mean(axis=0)/pref.mean(axis=0)
    free=(1/rd**2).mean()/(1/rdref**2).mean()
    correction=10*np.log10(ratio/free)
    total=struct+10*np.log10(ratio)
    transfer[name]=total
    metrics[name]={'eye_m':eye.tolist(),'center_distance_m':float(np.linalg.norm(eye-gpu_center)),'distance_p10_p50_p90_m':np.percentile(rd,[10,50,90]).tolist(),'freefield_dB':float(10*np.log10(free)),'path_difference_m_median':float(np.median(ri-rd)),'first_cancellation_hz_median':float(np.median(c/(2*(ri-rd))))}
    results[name]=(correction,total)
with (P/'GPU_V3_transfer.csv').open('w',newline='') as o:
    w=csv.writer(o); w.writerow(['frequency_Hz','V2_structural_dB']+[k+'_'+v for k in positions for v in ('ground_correction_dB','total_dB')]);
    for hz in a['frequency_Hz']:
        w.writerow([hz,round(float(interp(f,struct,hz)),2)]+[round(float(interp(f,y,hz)),2) for k in positions for y in results[k]])
# Minimum-phase FIR, preserve frequency/pitch and timing. Same stereo width as V2.
src=P/'615556__alex36917__electric-generator-ground-power-unit-gpu.wav'; fs=sf.info(src).samplerate

def fir(total):
    n=32768; hz=np.fft.rfftfreq(n,1/fs); gain=10**(interp(f,total,hz)/20); gain*=np.sqrt(hz**4/(hz**4+12**4));gain[0]=1e-8
    cep=np.fft.irfft(np.log(np.maximum(gain,1e-8)),n); cc=np.zeros(n);cc[0]=cep[0];cc[1:n//2]=2*cep[1:n//2];cc[n//2]=cep[n//2]
    h=np.fft.irfft(np.exp(np.fft.rfft(cc)),n)[:8192];h[-1024:]*=np.linspace(1,0,1024);return h

def narrow(x):
    m=x.mean(axis=1,keepdims=True);return m+.22*(x-m)

def rms(x):return np.sqrt(np.mean(x*x))
with sf.SoundFile(src) as inp:
    inp.seek(99*fs); x=inp.read(27*fs,dtype='float64')
fade=np.linspace(0,1,int(.12*fs))[:,None]
for name,total in transfer.items():
    h=fir(total); y=sig.oaconvolve(narrow(x),h[:,None],axes=0)[:len(x)][fs:];metrics[name]['preview_rms_change_dB']=float(20*np.log10(rms(y)/rms(x[fs:])))
    y[:len(fade)]*=fade;y[-len(fade):]*=fade[::-1]
    sf.write(P/f'GPU_V3_{name}_preview.wav',y,fs,subtype='PCM_24');
# full captain recording, no loudness normalization
h=fir(transfer['Captain']); tail=np.zeros((len(h)-1,2))
with sf.SoundFile(src) as inp, sf.SoundFile(P/'GPU_V3_Captain_full.wav','w',samplerate=fs,channels=2,subtype='PCM_24') as out:
    for x in inp.blocks(blocksize=fs*10,dtype='float64'):
        x=narrow(x); xx=np.concatenate([tail,x]);y=sig.oaconvolve(xx,h[:,None],axes=0);out.write(y[len(tail):len(tail)+len(x)]);tail=xx[-len(tail):]
# A/B actual relative levels, no normalisation, identical time excerpt.
v2,_=sf.read(P/'GPU_Cockpit_V2_preview.wav'); v3,_=sf.read(P/'GPU_V3_Captain_preview.wav'); sf.write(P/'GPU_V2_V3_AB.wav',np.concatenate([v2[:12*fs],np.zeros((fs,2)),v3[:12*fs]]),fs,subtype='PCM_24')
dims=occ_max-occ_min
# rectangular bounding-box modes only, not physical eigenmodes; no added arbitrary resonances.
metrics['geometry']={'gpu_bounds_m':[gpu_min.tolist(),gpu_max.tolist()],'gpu_center_m':gpu_center.tolist(),'occluder_bounds_m':[occ_min.tolist(),occ_max.tolist()],'occluder_box_dims_m':dims.tolist(),'bounding_box_volume_m3':float(np.prod(dims)),'box_axial_mode_hz':(343/(2*dims)).tolist(),'reference_distance_m':2,'reference_path_diff_m_median':float(np.median(riref-rdref))}
(P/'GPU_V3_geometry.json').write_text(json.dumps(metrics,indent=2),encoding='utf-8');print(json.dumps(metrics,indent=2))
