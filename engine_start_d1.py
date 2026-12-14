"""Offline cold start comparison based on ENG02C. No simulator connection."""
from engine_c1_build import C,p,c
import numpy as np
from scipy.io import wavfile
import os,csv
from pathlib import Path
rate=c.rate
def db(x):return 10**(x/20)
def ignition(ign,starter):
    # Carry the starter texture through the onset, using only existing material.
    t=np.arange(11*rate)/rate
    overlap=np.interp(t,[0,.04,.16,.33,.6,1.3,2.4],[0,.38,.84,.93,.92,.62,0])
    # Equal-power splice back to the full combustion texture, then let idle take over.
    theta=np.clip((t-4.9)/1.6,0,1)*np.pi/2
    y=np.pad(ign,(0,4*rate))*np.cos(theta)*db(np.interp(t,[3.5,5,6.5],[0,2,4]))
    y+=np.pad(ign,(4*rate,0))*np.sin(theta)*db(np.interp(t,[5,6,7,9,11],[4,0,-3,-5,-9]))
    y+=overlap*np.interp(t+17.25,np.arange(len(starter))/rate,starter,right=0)*db(1.7)
    assert max(abs(y))<.88
    return y
def adjust(s):
    if not s.get('Name').endswith('_in_engine_body_idle'):return
    # additive only on the startup section; the gate still follows the aircraft.
    k='start_body'
    p.offsets[k]=[(0,0),(18,0),(21,0),(22,5),(24,9),(26,12),(28,12),(30,10),(34,6),(40,0),(120,0)]
    p.retune(s,k)
def trajectory(path):
    d={}
    for r in csv.DictReader(path.open()):d.setdefault(r['key'],[]).append((float(r['elapsed']),float(r['value'])))
    def onset(k):return next(t for t,x in d[k] if x>.5)
    zero=onset('combustion_1')
    t=np.arange(-3*rate,13*rate)/rate
    def val(k):return np.interp(t+zero,*zip(*d[k]))
    return t,zero-onset('starter_1'),val('n2_1'),val('int_1'),val('egt_1')
def render(proj,trajectory,trial=False):
    t,delay,n2,gate,egt=trajectory
    tree=p.ET.parse(p.actor(proj))
    group=tree.find(".//BlendContainer[@Name='d30_e1_inside_continuous']")
    vals={'D30KU_T154SND_ENG_MIX':1,'D30KU_T154SND_MASTER_CUT':0,
          'SIMVAR_TURB_ENG_N2_1':n2,'D30KU_T154SND_E1_INT_G':gate}
    mix=np.zeros_like(t)
    for s in tree.iter('Sound'):
        name=s.get('Name')
        if 'e1_' not in name or name.endswith('shutdown'):continue
        loop=name.startswith('e1_in')
        if trial:adjust(s)
        vol=c.curve(s,'Volume',vals)
        if loop:vol+=c.curve(group,'Volume',vals)
        if np.max(vol)<-90:continue
        folder=proj/'Originals/SFX'
        x=p.read(folder/s.findtext('.//AudioFile'))
        if loop:
            speed=2**(c.curve(s,'Pitch',vals)/1200)
            idx=np.cumsum(np.where(gate>.0005,speed,0))
            y=np.interp(idx%len(x),np.arange(len(x)),x)
            y[gate<=.0005]=0
        else:
            if trial and name.endswith('ignition'):x=ignition(x,p.read(folder/'d30_e1_left_inside_starter.wav'))
            y=np.interp((t+(delay if name.endswith('starter') else 0))*rate,np.arange(len(x)),x,left=0,right=0)
        mix+=y*db(vol)
    return mix*np.clip(np.minimum(t-t[0],t[-1]+1/rate-t)/.06,0,1)
if __name__=='__main__':
    trace=trajectory(Path(os.environ['BB_THREAD_STORAGE'])/'ENG02C-165937.csv')
    t,delay,n2,gate,egt=trace
    j=np.where(egt>=200)[0][0]
    print('200 C',t[j],n2[j],gate[j])
    a,b=render(C,trace),render(C,trace,True)
    for sec in [-1,0,.25,.5,.75,1,2,3,4,4.35,5,5.5,6,6.5,7,8,9,10,12]:
        mask=(t>=sec)&(t<sec+.25)
        print(sec,*[round(10*np.log10(np.mean(x[mask]**2)),1) for x in [a,b]])
    print('peak',abs(a).max(),abs(b).max())
    k=.8/max(abs(a).max(),abs(b).max())
    out=np.r_[a,np.zeros(rate),b]*k
    target=p.root/'START-C1b-D1.wav'
    wavfile.write(target,rate,np.rint(out*32768).astype('<i2'))
    assert np.max(abs(p.read(target)-out))<=1.6e-5
