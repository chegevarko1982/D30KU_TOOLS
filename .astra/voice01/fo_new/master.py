from dry import lines,source,source as original,ids,root,o,texts,speech
import sys
sys.path.insert(0,str(root.parent/'fo46383/final'))
from base import *
from scipy.ndimage import maximum_filter1d
def lev(x):return db(rms(speech_band(x,R)[active(R,x)[1]]))
def fit(z):
 env=maximum_filter1d(abs(z),size=195,axis=0)
 g=uniform_filter1d(np.minimum(1,amp(-1.32)/np.maximum(env,1e-8)),size=101,axis=0)
 x=z*g
 return x*amp(min(0,-1.23-peak(x)))
def previous(i):return resample(source(i)[:,None],44100,R)
def speak(key,i):
 path=o/key/'candidate'/lines[i]['file']
 f,u=read_pcm(path.read_bytes());assert f==44100 and u.shape==(int(lines[i]['frames']),1)
 return resample(u,f,R)
def play(p,x):
 write_pcm(p,R,stereo(x));f,v=read_pcm(p.read_bytes());assert f==R and x.shape[0]==len(v) and peak(v)<-1
def run(key):
 src=o/key;raw=js(src/'raw.json')
 rep=[];marks=[];seq=[];b=[];pos=0
 for i in ids:
  e=raw[str(i)];path=src/'raw'/f'{i}.wav'
  assert sha(path.read_bytes())==e['sha']
  hz,z=read_pcm(path.read_bytes());x=resample(z,hz,R)
  if key=='selected':
   # Smooth low energy frication after the word, preserving the initial burst and vowels.
   ends={3:(.320,.384),9:(.249,.310),23:(.387,.435),25:(.215,.281),31:(.542,.602)}
   if i in ends:
    l,h=ends[i];x*=np.cos(np.clip((np.arange(len(x))/R-l)/(h-l),0,1)*np.pi/2)[:,None]**2
    x=x[:round(h*R)]
   if i==19:
    a=round(1.438*R);n=round(.007*R)
    x[a-n:a]*=np.linspace(1,0,n)[:,None];x[a:a+n]*=np.linspace(0,1,n)[:,None]
    x=np.vstack([x[:a],np.zeros((round(.064*R),1)),x[a:]])
  ref=previous(i);count=int(lines[i]['frames'])
  lead=round(e['shift']*R);lim=int(count*R/44100)-lead-500
  if key=='selected' and i==17:lead+=round(.02*R);lim-=round(.02*R)
  tempo=max(1,len(x)/lim)
  if tempo>1:
   assert tempo<1.12
   x=signal.resample(x,lim,axis=0)
  x=fade(x,.003)
  x=np.pad(x,((lead,round(count*R/44100)-lead-len(x)),(0,0)))
  y=signal.sosfilt(np.stack([bell(550,1,1.1),bell(2000,-2.1,1.4)]),x,axis=0)
  y,meta=process(y,False)
  rng=np.random.default_rng(20261216+i);t=np.arange(len(y))/R
  y*=amp(.12*np.sin(2*np.pi*.7*t+rng.uniform(-np.pi,np.pi)))[:,None]
  idx,mask,_,_=active(R,y)
  w=np.clip(np.minimum(t-idx[0]*.02+.025,(idx[-1]+1)*.02+.03-t)/.018,0,1)
  noise=rng.standard_normal(len(y));freq=np.fft.rfftfreq(len(y),1/R)
  noise=np.fft.irfft(np.fft.rfft(noise)/np.sqrt(np.maximum(freq,80)),len(y))
  noise=signal.sosfilt(filt(3,[300,3100],'bandpass'),noise)
  hum=np.sin(800*np.pi*t)+.5*np.sin(1600*np.pi*t)
  y+=(w*rms(y[mask])*(amp(-47)*noise/rms(noise[mask])+amp(-54)*hum/rms(hum[mask])))[:,None]
  y=fade(y,.003)
  gain=lev(ref)-lev(y)
  for j in range(6):
   u=fit(resample(y*amp(gain),R,44100)[:count])
   diff=lev(ref)-lev(resample(u,44100,R))
   if diff<.35 or j==5:break
   gain+=min(1.9,diff)
  p=src/'candidate'/lines[i]['file'];write_pcm(p,44100,u[:,0]);v=speak(key,i)
  assert len(v)==len(ref) and peak(u)<-1
  rep.append(dict(id=i,text=texts[i],file=p.name,frames=count,ru03=lines[i]['output'],raw_sha=e['sha'],sha=sha(p.read_bytes()),gain=round(gain,3),level_delta=round(lev(v)-lev(ref),2),tp=peak(u),onset_ms=int((active(R,v)[0][0]-active(R,ref)[0][0])*20),tempo=tempo,meta=meta))
  for a,q in [(seq,v),(b,ref)]:a.extend([np.zeros((9600,1)),q*amp(-9)])
  marks.append(dict(id=i,start=round((pos+9600)/R,3),end=round((pos+9600+len(v))/R,3)))
  pos+=9600+len(v)
 tabulate(src/'plan.csv',rep);json_write(src/'plan.json',rep);json_write(o/'marks.json',marks)
 play(src/'FO-44.wav',np.vstack(seq));play(o/'RU03-44.wav',np.vstack(b))
 print(key,'max gain delta',max(abs(e['level_delta']) for e in rep),'max onset',max(abs(e['onset_ms']) for e in rep),'max TP',max(e['tp'] for e in rep))
if __name__=='__main__':
 for key in sys.argv[1:]:run(key)
