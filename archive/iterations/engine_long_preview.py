"""Long2x comparison using separate recorded ENG01 ramps and a shared gain."""
import os,csv,datetime
from scipy.ndimage import uniform_filter1d
from engine_idle7 import p,Path,rate,v,signal,wavfile,np,approved
proj=p.root/'Wwise03-R1B-Long2x'
v.D=proj
v.tree=p.ET.parse(p.actor(proj))
rows=list(csv.DictReader((Path(os.environ['BB_THREAD_STORAGE'])/'ENG01-133417.csv').open()))
t=np.arange(25*rate)/rate
clips=[]
for i in [1,2,3]:
    k=f'n2_{i}'
    j=next(j for j,r in enumerate(rows) if float(r[k])>=43.9)
    window=rows[j:j+30]
    ts=np.array([datetime.datetime.fromisoformat(r['time']).timestamp() for r in window])
    assert ts[-1]-ts[0]>25 and max(np.diff(ts))<1.5
    def read(key):return np.interp(t,ts-ts[0],[float(r[key]) for r in window])
    n=read(k)
    trace=t,40,n,read(f'int_{i}'),None
    y=sum(v.stems(i,trace,True)[:2])
    if i==1:
        prev=v.tree
        v.tree=p.ET.parse(p.actor(approved))
        assert np.array_equal(y,sum(v.stems(i,trace,True)[:2]))
        v.tree=prev
    w=signal.sosfilt(signal.butter(4,[3200,4800],fs=rate,btype='bandpass',output='sos'),y)
    level=10*np.log10(uniform_filter1d(np.mean(w.reshape(-1,480)**2,axis=1),50))
    peak=level.argmax()
    low=level<level[peak]-3
    l=peak-low[:peak+1][::-1].argmax()
    r=peak+low[peak:].argmax()
    print(i,'peak seconds',peak/100,'N2',n[peak*480],'width',(r-l)/100,'level',level[peak])
    assert 47<n[peak*480]<54 and np.isfinite(y).all()
    clips.extend([y*np.clip(np.minimum(t,25-t)/.12,0,1),np.zeros(rate)])
out=np.concatenate(clips[:-1])
out*=.42/max(abs(out))
path=v.dest/'Long2x-E1-E2-E3.wav'
wavfile.write(path,rate,np.rint(out*32768).astype('<i2'))
assert len(out)==77*rate and max(abs(p.read(path)-out))<1.6e-5
