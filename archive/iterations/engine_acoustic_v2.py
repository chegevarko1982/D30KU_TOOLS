"""Offline ENGINE ACOUSTIC V2. All pressure gains are relative listening hypotheses."""
import json,csv,os,hashlib
from pathlib import Path
import numpy as np
from scipy import signal
from scipy.io import wavfile
from engine_d1_build import D,p
from engine_start_d1 import trajectory,rate,db
from engine_c1 import research,curve,loud,metrics
dest=p.root/'EngineAcousticV2'
cfg=Path('F:/MSFS2024_ADDONS/tu154m-fs-native/SimObjects/Airplanes/TU154M_NATIVE/common')
geo=json.loads(research('GPU_V3_geometry.json'))
bounds=np.array(geo['geometry']['occluder_bounds_m'])
seats={k:np.array(v['eye_m']) for k,v in geo.items() if 'eye_m' in v}
tree=p.ET.parse(p.actor(D))
xml=p.ET.parse(D/'Stage/sound.xml')
hz=np.geomspace(15,24000,384)
v2=list(csv.DictReader(research('GPU_V3_transfer.csv').splitlines()))
def interp(f,pts):
    x,y=zip(*pts)
    return np.interp(np.log(f),np.log(x),y)
shell=interp(hz,[(float(a['frequency_Hz']),float(a['V2_structural_dB'])) for a in v2])

def positions():
    import re
    data=(cfg/'config/engines.cfg').read_text(encoding='utf-8-sig')
    g=json.loads((cfg/'model/x0_TU154M_2024_ext.gltf').read_bytes())
    parent={i:j for j,n in enumerate(g['nodes']) for i in n.get('children',[])}
    def plug(name):
        j=next(j for j,n in enumerate(g['nodes']) if n.get('name','').endswith(name))
        mesh=g['meshes'][g['nodes'][j]['mesh']]
        a=g['accessors'][mesh['primitives'][0]['attributes']['POSITION']]
        xyz=np.mean([a['min'],a['max']],axis=0)
        while j is not None:
            n=g['nodes'][j]
            assert not {'rotation','scale','matrix'}.intersection(n)
            xyz+=n.get('translation',[0,0,0])
            j=parent.get(j)
        return xyz
    for i in (1,2,3):
        m=re.search(rf'(?im)^\s*Engine\.{i-1}\s*=([^;\n]+)',data)
        lon,lat,up=map(float,m[1].split(','))
        yield np.array([plug(f'eng{i}_in_clk'),np.array([-lat,up,lon])*.3048,plug(f'eng{i}_ex_clk')])
sources=list(positions())
assert sources[0][0,0]>0>sources[2][0,0] and sources[1][0,1]>3

def reflected(src,eye,seed):
    rng=np.random.default_rng(seed)
    q=src+rng.uniform(-1,1,(4096,3))*[.38,.38,.15]
    image=q.copy()
    image[:,1]=2*rng.uniform(-4.15,-3.8,4096)-q[:,1]
    direct=np.linalg.norm(q-eye,axis=1)
    bounce=np.linalg.norm(image-eye,axis=1)
    r=rng.uniform(.8,.98,4096)*direct/bounce
    k=rng.uniform(.45,.8,4096)
    delta=2*np.pi*(bounce-direct)/343
    return 10*np.log10(np.mean(1+r*r+2*k*r*np.cos(hz[:,None]*delta),axis=1))

def response(i,eye):
    inlet,body,nozzle=sources[i-1]
    di,dbody,de=np.linalg.norm(sources[i-1]-eye,axis=1)
    # Reference the Inside stems to the side engine at the engineer station.
    # Do not apply a second full shell loss to pre-filtered Inside recordings.
    gi=reflected(inlet,eye,15400+i)
    ge=reflected(nozzle,eye,15500+i)
    forward=(eye-inlet)[2]/di
    rear=-(eye-nozzle)[2]/de
    lobe=lambda cos: 20*np.log10(.25+.75*(1+cos)*.5)
    air=20*np.log10(26.4/di)+lobe(forward)+gi-10*np.log10(1+.89**2)
    air+=.18*(shell-np.interp(500,hz,shell)).clip(max=0)
    duct=interp(hz,[(63,0),(250,-.6),(1000,-2),(2200,-3),(4500,-5),(9000,-6)]) if i==2 else np.zeros_like(hz)
    # Low-frequency structural path via mounts. Coupling and speed are assumed.
    structure=20*np.log10(32/dbody)+interp(hz,[(30,0),(100,1),(250,0),(600,-3),(1500,-8),(6000,-15)])
    if i==2:structure+=interp(hz,[(100,1.5),(350,0),(1200,-3)])
    # Outside samples: arbitrary calibration at 10m, with V2 shell as a proxy.
    exhaust=20*np.log10(10/de)+lobe(rear)+ge+shell
    # Early reflected paths from an assumed rear bulkhead entry to the listener.
    entry=np.array([.22*body[0],.25,bounds[0,2]+.16])
    d=np.linalg.norm(entry-eye)
    taps=[]
    for wall in bounds:
        for j in range(3):
            mirror=entry.copy()
            mirror[j]=2*wall[j]-entry[j]
            length=np.linalg.norm(mirror-eye)
            taps.append(((length-d)/343,.19*d/length))
    room=1+sum(a*np.exp(-2j*np.pi*hz*t) for t,a in taps)/(1+1j*hz/1800)
    # Approximate duct length from excess separation of the two openings.
    extra=max(0,np.linalg.norm(nozzle-inlet)-6.2) if i==2 else 0
    return dict(air=air,duct=duct,structure=structure,exhaust=exhaust,room=20*np.log10(abs(room))),taps,[(di+extra)/343,dbody/2500,de/343]

def model():
    data={}
    with (dest/'transfer.csv').open('w',newline='') as f:
        out=csv.writer(f)
        out.writerow(['seat','engine','Hz','air_dB','duct_dB','structure_dB','exhaust_dB','room_dB'])
        for seat,eye in seats.items():
            for i in (1,2,3):
                gains,taps,delays=response(i,eye)
                assert np.isfinite(list(gains.values())).all()
                for row in zip(hz,*gains.values()):out.writerow([seat,i,*np.round(row,5)])
                data[seat,i]=(gains,taps,delays)
                print(seat,i,np.linalg.norm(sources[i-1]-eye,axis=1).round(2))
    (dest/'paths.json').write_text(json.dumps({f'{s}_E{i}':dict(eye=seats[s].tolist(),
        inlet_body_nozzle=sources[i-1].tolist(),air_structure_exhaust_s=v[2],room_s_gain=v[1])
        for (s,i),v in data.items()},indent=2))
    return data

def loop(x,speed,t,offset):
    idx=np.cumsum(np.broadcast_to(speed,t.shape)*(t>=0))+offset*rate
    return np.interp(idx%len(x),np.arange(len(x)+1),np.r_[x,x[0]])

def stems(i,trace,idle):
    t,delay,n2,gate,_=trace
    offset=(i-1)*.3217 if idle else 0
    group=tree.find(f".//BlendContainer[@Name='d30_e{i}_inside_continuous']")
    vals={'D30KU_T154SND_ENG_MIX':1,'D30KU_T154SND_MASTER_CUT':0,
          f'SIMVAR_TURB_ENG_N2_{i}':n2,f'D30KU_T154SND_E{i}_INT_G':gate}
    air,body,ex=np.zeros((3,len(t)))
    for s in tree.iter('Sound'):
        name=s.get('Name')
        if f'e{i}_' not in name or name.endswith('shutdown'):continue
        running=name.startswith(f'e{i}_in')
        if idle and not running:continue
        vol=curve(s,'Volume',vals)
        if running:vol+=curve(group,'Volume',vals)
        if np.max(vol)<-90:continue
        x=p.read(D/'Originals/SFX'/s.findtext('.//AudioFile'))
        if running:
            y=loop(x,2**(curve(s,'Pitch',vals)/1200),t,offset)*db(vol)*(gate>.0005)
        else:
            y=np.interp((t+(delay if name.endswith('starter') else 0))*rate,np.arange(len(x)),x,left=0,right=0)*db(vol)
        if 'compressor' in name or name.endswith('starter'):air+=y
        else:body+=y
    for s in xml.iter('Sound'):
        name=s.get('FileName','')
        if not (name.startswith(f'd30_e{i}_') and '_outside_exhaust_' in name):continue
        def value(k):
            pts=[(float(a.get('SimValue')),float(a.get('Output'))) for a in s.find(k)]
            return np.interp(n2,*zip(*pts))
        gain=value('VolumeCurve')/100
        if not np.max(gain):continue
        x=p.read(p.audio/(name+'.wav'))
        ex+=loop(x,value('PitchCurve'),t,offset)*gain*np.minimum(gate/.76,1)
    return air,body,ex

def shift(x,dt):
    n=round(dt*rate)
    return np.pad(x,(n,0))[:len(x)]
def filt(x,g):
    h=signal.firwin2(2049,np.r_[0,hz],db(np.r_[g[0],g]),fs=rate)
    return signal.fftconvolve(x,h,mode='same')
def render(stem,params,duct=True,reference=None):
    a,b,e=stem
    g,taps,delay=params
    # Relative version: D1 already carries the E1 engineer's cabin coloration.
    # Only add differential transfer, including room amplitude compensation.
    air,body=g['air'],g['structure']
    if reference is not None:
        air=air-reference['air']-reference['room']
        body=body-reference['structure']-reference['room']
    y=shift(filt(a,air+(g['duct'] if duct else 0)),delay[0])
    y+=shift(filt(b,body),delay[1])+shift(filt(e,g['exhaust']),delay[2])
    reflected=sum(amp*shift(y,dt) for dt,amp in taps)
    return y+signal.sosfilt(signal.butter(1,1800,fs=rate,output='sos'),reflected)

def save(name,clips):
    out=[]
    for x in clips:
        t=np.arange(len(x))/rate
        x=x*np.clip(np.minimum(t,len(t)/rate-t)/.14,0,1)
        out.extend([x*db(-23-loud(x)),np.zeros(rate)])
    x=np.concatenate(out[:-1])
    assert np.isfinite(x).all() and abs(x).max()<.89
    path=dest/name
    wavfile.write(path,rate,np.rint(x*32768).astype('<i2'))
    y=p.read(path)
    off=0
    levels=[]
    for clip in clips:
        levels.append(loud(y[off:off+len(clip)]))
        off+=len(clip)+rate
    print(name,len(y)/rate,levels,abs(y).max())
    assert max(levels)-min(levels)<=.21 and len(y)==off-rate

def compare(items):
    rows=[]
    for label,(s,x) in items.items():
        f,v=signal.welch(x,s,nperseg=int(s*.5))
        def band(a,b):return 10*np.log10(v[(f>=a)&(f<b)].sum()/v[(f>=30)&(f<11000)].sum())
        rows.append([label,*np.round([band(a,b) for a,b in [(30,250),(250,1000),(1000,2000),(2000,6000),(6000,11000)]],2),
            round(band(4409,4509)-band(2180,2280),2)])
        print(rows[-1])
    with (dest/'comparison.csv').open('w',newline='') as f:
        csv.writer(f).writerows([['clip','30-250','250-1000','1000-2000','2000-6000','6000-11000','4459/2230 dB'],*rows])

if __name__=='__main__':
    dest.mkdir(exist_ok=True)
    assert p.sha(p.actor(D))=='839acec90f65ab899a85367994ce53a2c1edc32cfb7fc432b25c79e9fb4bba03'
    params=model()
    seat='Flight_Engineer'
    storage=Path(os.environ['BB_THREAD_STORAGE'])
    tr=trajectory(storage/'ENG02C-165937.csv')
    t=np.arange(10*rate)/rate
    idle=t,0,np.full_like(t,60),np.full_like(t,.76),None
    a=stems(1,tr,False)
    b=[stems(i,idle,True) for i in [1,2,3]]
    dry=lambda x:x[0]+x[1]
    x,y=dry(a),render(a,params[seat,1])
    u=sum(map(dry,b))
    w=sum(render(v,params[seat,i]) for i,v in enumerate(b,1))
    save('BI-D1-V2a.wav',[x,y,u,w])
    def relative(stem,i,station=seat,duct=True):
        return render(stem,params[station,i],duct,params[seat,1][0])
    wb=sum(relative(v,i) for i,v in enumerate(b,1))
    save('BI-D1-V2b.wav',[x,relative(a,1),u,wb])
    save('E2-duct.wav',[dry(b[1]),relative(b[1],2,duct=False),relative(b[1],2)])
    save('Seats.wav',[sum(relative(v,i,s) for i,v in enumerate(b,1)) for s in seats])
    with (dest/'relative.csv').open('w',newline='') as f:
        out=csv.writer(f)
        out.writerow(['seat','engine','Hz','air_with_duct_and_room_dB','structure_with_room_dB','exhaust_with_room_dB'])
        refg=params[seat,1][0]
        for (seatname,i),(g,_,_) in params.items():
            room=g['room']-refg['room']
            for row in zip(hz,g['air']-refg['air']+g['duct']+room,g['structure']-refg['structure']+room,g['exhaust']+g['room']):
                out.writerow([seatname,i,*np.round(row,5)])
    sr,ref=wavfile.read(storage/'ref24.wav')
    compare({'Reference_100-124':(sr,ref[100*sr:124*sr].astype(float)),'D1_E1':(rate,dry(b[0])),
             'V2a_E1':(rate,render(b[0],params[seat,1])),'D1_all':(rate,u),'V2a_all':(rate,w),
             'V2b_E1':(rate,relative(b[0],1)),'V2b_all':(rate,wb)})
