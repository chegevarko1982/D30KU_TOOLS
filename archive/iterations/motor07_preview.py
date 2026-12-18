"""MOTOR-07 direct sound A/B, matched clocks, world-space geometry, common gain."""
from motor07 import B,D,A,points,profiles,m,generate,ET,np,Path,os,re,digest
from scipy.io import wavfile
from scipy import signal
import door01_demo as dsp
import json
FS=m.FS
hop=dsp.CTRL_HOP
common=Path(os.environ['APPDATA'])/'Microsoft Flight Simulator 2024/Packages/Community2024/tu154m-fs-native/SimObjects/Airplanes/TU154M_NATIVE/common'
cfg=(common/'config/engines.cfg').read_text(errors='replace')
xyz=[]
for i in range(3):
    z,x,y=map(float,re.search(rf'(?im)^Engine\.{i}\s*=\s*([^;\r\n]+)',cfg)[1].split(',')[:3])
    xyz.append([x,y,z])
xyz=np.array(xyz)*.3048
center=xyz.mean(axis=0)
assert np.allclose(xyz[:,0],[-3.01752,0,3.01752])
def sources():
    actors={s.get('ID'):s for s in ET.parse(B/m.AM_REL).iter('Sound')}
    events=ET.parse(B/m.EV_REL)
    rows=[]
    for i in [1,2,3]:
        for side in ('intake','exhaust'):
            ev=events.find(f".//Event[@Name='{m.PREFIX}{i}_combustion_motor_{side}']")
            for act in ev.findall('./ChildrenList/Action'):
                node=actors[m.ref(act,'Target').get('ID')]
                k=int(m.ref(node,'Attenuation').get('Name').split('_')[-1])
                sid=node.find('./ActiveSourceList/ActiveSource').get('ID')
                src=node.find(f".//AudioFileSource[@ID='{sid}']")
                pcm=m.source_pcm(B/m.ORIG_REL/src.findtext('AudioFile'))
                if k==0:
                    lo,hi=[round(FS*float(m.property_value(src,key))) for key in ('LoopBegin','LoopEnd')]
                    pcm=pcm[lo:hi]
                values={t:float(m.property_value(node,t,'0')) for t in ('Pitch','Volume')}
                curves={m.property_value(c,'PropertyName'):m.curve_points(c.find('.//Curve')) for c in node.iter('RTPC') if m.ref(c,'ControlInput').get('Name')==f'SIMVAR_TURB_ENG_N2_{i}'}
                assert 'Volume' in curves
                rows.append((i,side,k,pcm,values,curves))
    assert len(rows)==35
    return rows

def route(scene,t):
    # All azimuths measured from nose. Camera looks at the engine centroid.
    if scene=='flyby':
        v,c=80.,343.
        lateral=52.
        dz=-v*(t-5)
        return center+np.stack([t*0+lateral,t*0-12,dz],axis=1)
    if scene=='orbit':
        a=2*np.pi*t/16
        return center+np.stack([20*np.sin(a),3*np.sin(2*a),20*np.cos(a)],axis=1)
    if scene=='walk':
        return center+np.stack([t*0+8,t*0-1.6,30-5*t],axis=1)
    r=6*np.exp(np.log(300/6)*(.5-.5*np.cos(np.pi*t/12)))
    return center+np.stack([r*.8,r*0,r*(-.6)],axis=1)

def geo(scene,t,i):
    eye=route(scene,t)
    d=eye-xyz[i-1]
    if scene=='flyby':
        for _ in range(7):
            r=np.linalg.norm(d,axis=1)
            d[:,2]=eye[:,2]-xyz[i-1,2]+80*r/343
        clock=t-np.linalg.norm(d,axis=1)/343
    else:clock=t
    r=np.linalg.norm(d,axis=1)
    theta=np.degrees(np.arccos(np.clip(d[:,2]/r,-1,1)))
    pan=np.sin(np.arctan2(d[:,0],d[:,2])-np.arctan2(eye[:,0]-center[0],eye[:,2]-center[2]))
    if scene=='flyby':pan=-d[:,2]/r
    return r,theta,pan,clock

def response(a,r,theta,side):
    gain=np.interp(r,*points(a,'VolumeDry'))
    if a.find("./PropertyList/Property[@Name='ConeUse']") is not None:
        inner,outer,floor=[float(m.property_value(a,k)) for k in ('ConeInnerAngle','ConeOuterAngle','ConeAttenuation')]
        off=theta if side=='intake' else 180-theta
        w=np.clip((2*off-inner)/(outer-inner),0,1)
        gain+=20*np.log10(1-w*(1-10**(floor/20)))
    return gain
def render(scene,n2,duration,voices,ab):
    n=FS*duration
    t=np.arange(0,n+hop,hop)/FS
    time=np.arange(n)/FS
    audio=np.zeros((2,n,2))
    for i in [1,2,3]:
        r,theta,pan,clock=geo(scene,t,i)
        samples=np.interp(time,t,clock)*FS
        groups={}
        for engine,side,k,pcm,values,curves in voices:
            if engine!=i:continue
            vol=values['Volume']+np.interp(n2,*curves['Volume'])
            if vol<=-89:continue
            pitch=values['Pitch']+(np.interp(n2,*curves['Pitch']) if 'Pitch' in curves else 0)
            rate=2**(pitch/1200)
            if rate>1.01:
                pcm=signal.sosfiltfilt(signal.butter(6,.98/rate,output='sos'),np.pad(pcm,256,mode='wrap'))[256:-256]
            src=m.baked_loop(pcm,samples,rate,m.ENGINE_PHASE_OFFSET[i])*10**(vol/20)
            groups[k,side]=groups.get((k,side),0)+src
        for j,profileset in enumerate(ab):
            stems={}
            for (k,side),src in groups.items():
                a=profileset[k]
                g=10**(response(a,r,theta,side)/20)
                alpha=np.pi/4*(1+pan*(1-np.interp(r,*points(a,'Spread'))/100))
                lpf=points(a,'LowPassFilter')
                key=lpf.tobytes()
                if key not in stems:stems[key]=[np.zeros((n,2)),np.interp(r,*lpf)]
                track=stems[key][0]
                for ch,trig in enumerate([np.cos,np.sin]):
                    track[:,ch]+=src*np.interp(time,t,trig(alpha)*g)
            for track,lpf in stems.values():
                audio[j]+=dsp.apply_time_varying_lpf(track,lpf,hop)
    fade=np.sin(np.linspace(0,np.pi/2,2400))**2
    audio[:,:2400]*=fade[None,:,None]
    audio[:,-2400:]*=fade[::-1][None,:,None]
    return audio

def main():
    voices=sources()
    trial=D/'candidate'/m.ATT_REL
    assert trial.read_bytes()==generate()
    ab=[profiles(ET.parse(f)) for f in (A,trial)]
    stats={}
    for scene,n2,duration in [('walk',60,12),('orbit',96,16),('range',90,12),('flyby',90,10)]:
        audio=render(scene,n2,duration,voices,ab)
        scale=.76/max(np.max(abs(signal.resample_poly(x,4,1,axis=0))) for x in audio)
        out=np.concatenate([audio[0],np.zeros((FS,2)),audio[1]])*scale
        wavfile.write(D/(scene+'-AB.wav'),FS,np.rint(out*32767).astype('<i2'))
        assert np.isfinite(out).all() and np.max(np.abs(out))<1
        db=10*np.log10(np.mean((scale*audio.reshape(2,-1,FS//4,2))**2,axis=(2,3))+1e-14)
        stats[scene]=dict(n2=n2,seconds=duration,scale=scale,rms250=db.round(2).tolist())
        print(scene,np.round(db[:,1::4],1),flush=True)
    (D/'measurements.json').write_text(json.dumps(stats,indent=2))
if __name__=='__main__':main()
