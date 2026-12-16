from pathlib import Path
import sys,subprocess,wave
from functools import lru_cache
o=Path(__file__).resolve().parent
r=o.parent/'fo46383/refine'
sys.path[:0]=[str(r.parent/'final'),str(o.parents[1]/'gsh01/design')]
from base import *
from test_dsp import biquad
from scipy.ndimage import maximum_filter1d
assert sha((r/'plan.json').read_bytes())=='778c1c914d49fccbf39e7fcf75a81bb25e6c29c3825cf75b33e4716c5e39c360'
plan={e['id']:e for e in js(r/'plan.json')}
fo={int(e['id']):e for e in table(r/'FO.csv')}
assert len(fo)==44 and len(plan)==271 and all('_rus_' in e['file'] for e in plan.values())
rolemap={'cop':'ВП','copilot':'ВП','cpt':'КВС','engineer':'БИ','eng':'БИ','nav':'ШТ','navigator':'ШТ','ground':'Земля'}
def role(i):return 'ШТ' if i==900 else rolemap[plan[i]['file'].split('_')[4]]
def level(x):
 return db(rms(speech_band(x,R)[active(R,x)[1]]))
@lru_cache(None)
def original(i):
 if i==900:
  x=process(load([219])[219],True)[0]
  return x*amp(min(-1.6-peak(x),float(np.mean([level(original(j)) for j in [257,258,259]]))-level(x)))
 e=plan[i];p=(r/'delta' if i in (7,235) else dest/'candidate')/e['file']
 b=p.read_bytes();assert sha(b)==e['out_sha']
 f,x=read_pcm(b);assert f==44100 and x.shape==(e['frames'],1)
 return resample(x,f,R)
# 550 Hz, 2 kHz, final level, mic noise, estimated distance variation range (dB).
profiles={'КВС':(.35,-.3,0,-49,.22),'ВП':(.65,-.65,-.15,-47,.30),'ШТ':(-.45,.35,.15,-48,.18),'БИ':(.2,.45,-.05,-46,.25),'Земля':(-.4,-.1,-.3,-45,.32)}
def reg(x,i):
 # DSP comparison only. Keep the 12 recordings already selected from the archive intact.
 if i not in fo or plan[i]['bank']:return x
 q=.952
 a=np.pad(x,((7200,7200),(0,0)))
 b=subprocess.run(['ffmpeg','-hide_banner','-loglevel','error','-f','f32le','-ar',str(R),'-ac','1','-i','pipe:0','-af','rubberband=pitch=%.7f:tempo=1:formant=shifted:window=short'%q,'-f','f32le','pipe:1'],input=a.astype('<f4').tobytes(),capture_output=True,check=True)
 y=np.frombuffer(b.stdout,'<f4').astype(float)[7200:7200+len(x),None]
 assert y.shape==x.shape
 y=fade(y,.002)
 return y*amp(level(x)-level(y))
@lru_cache(None)
def mic(i,trial=False):
 x=original(i);a,b,g,n,d=profiles[role(i)]
 y=reg(x,i) if trial else x
 rng=np.random.default_rng(20261216+i);t=np.arange(len(y))/R
 y=signal.sosfilt(np.stack([bell(550,a,1.1),bell(2000,b,1.35)]),y[:,0])
 y*=amp(rng.uniform(-d,d)+.12*np.sin(2*np.pi*.7*t+rng.uniform(-np.pi,np.pi)))
 idx,mask,_,_=active(R,x)
 w=np.clip(np.minimum(t-idx[0]*.02+.025,(idx[-1]+1)*.02+.03-t)/.018,0,1)
 noise=rng.standard_normal(len(y));freq=np.fft.rfftfreq(len(y),1/R)
 noise=np.fft.irfft(np.fft.rfft(noise)/np.sqrt(np.maximum(freq,80)),len(y))
 noise=signal.sosfilt(filt(3,[300,3100],'bandpass'),noise)
 hum=np.sin(800*np.pi*t)+.5*np.sin(1600*np.pi*t)
 y+=w*rms(y[mask])*(amp(n)*noise/rms(noise[mask])+amp(-54)*hum/rms(hum[mask]))
 y=fade(y[:,None],.002)
 return y*amp(min(g,-1.25-peak(y)))
def wav(name,x):
 path=o/(name+'.wav');write_pcm(path,R,stereo(x))
 f,y=read_pcm(path.read_bytes());assert len(y)==len(x) and f==R and peak(y)<-1
def seq(ids,fn):return np.vstack([np.vstack([np.zeros((round(R*.19),1)),fn(i)*amp(-9)]) for i in ids])
chapters=[
 ('ВСУ и связь с землёй',0,[220,224]),
 ('Перед запуском · фрагмент карты',0,[192,134,168,34,161,95,144,87,157,96,152,98]),
 ('Обмен при запуске',0,[209,228,210,217,231,218,232,219,233,211,229,215,193,230]),
 ('Перед выруливанием · фрагмент карты',1,[192,136,145,86,120,97,158,34,131,16,49]),
 ('Руление',1,[187,190,191,181]),
 ('Механизация и предварительный старт',1,[195,244,254,240,255,192,116,151,20,131,16,49,180,17,50,169,48]),
 ('Разбег · включая дополнительное 180',2,[206,221,263,257,900,258,259,271,251]),
 ('Набор высоты',2,[197,185,250,214,239,199,247,194,245,256,246,186,188]),
 ('Подготовка к снижению · фрагмент карты',3,[189,192,124,121,122]),
 ('Заход и выпуск шасси',4,[208,196,182,183,213,184,192,133,154,212,200,198,248]),
 ('Короткие доклады модели',4,[252,249,235,238,237,236,234]),
 ('Пробег и реверс',5,[204,216,264,205,222]),
 ('После пробега',1,[203,245,246]),
 ('Стоянка и команда выключения',0,[202])]
def loop(x,n):
 x=x[7680:-7680];z=x.copy();a=12000;t=np.linspace(0,np.pi/2,a)[:,None]
 while len(z)<n:z=np.vstack([z[:-a],z[-a:]*np.cos(t)+x[:a]*np.sin(t),x[a:]])
 return fade(z[:n],.15)
def pressure(i):
 e=plan[i];raw=(SDK/e['file']).read_bytes();assert sha(raw)==e['src_sha']
 f,v=read_pcm(raw);u=resample(v,f,R)
 hp=signal.sosfiltfilt(signal.butter(2,[280,3650],fs=R,btype='bandpass',output='sos'),u,axis=0)
 a=resample(.68*u+.32*hp,R,44100)[:len(v)]
 return a*amp(min(0,-1.35-peak(a)))
def main():
 beds=[background(s) for s in ['01-APU','02-Taxi','03-Takeoff','04-Card','05-Gear','06-Landing']]
 eq=np.stack([biquad(180,1.5,1.2),biquad(550,-15,.6,shelf=True),biquad(2800,-7,.8)])
 roles=[];tracks=[];marks=[];pos=0;tech=[];clips=[]
 for i,e in plan.items():
  x=original(i);y=mic(i);f=plan[i]['file'];z=resample(y,R,44100)[:e['frames']]
  z*=amp(min(0,-1.2-peak(z)))
  if i in (97,186):z=pressure(i)
  path=o/'candidate'/f;write_pcm(path,44100,z[:,0]);b=path.read_bytes();hz,u=read_pcm(b)
  assert hz==44100 and u.shape==(e['frames'],1) and peak(u)<-1
  v=resample(u,hz,R);diff=level(v)-level(x)
  if i in (97,186):
   assert b==(o/'test/light'/f).read_bytes()
   print('pressure',i,diff,flush=True)
  else:assert abs(diff)<1.6,(i,diff)
  roles.append(dict(id=i,role=role(i),file=f,source=('stock-light' if i in (97,186) else e['bank'] or 'stock'),input=(e['src_sha'] if i in (97,186) else e['out_sha']),output=sha(b),frames=len(z),tp=peak(u),level_delta=round(diff,3),onset_delta_ms=int(20*(active(R,v)[0][0]-active(R,x)[0][0]))))
  if i in fo:
   a=mic(i,True);tech.append(dict(id=i,source=e['bank'] or 'stock',trial_ratio=1 if e['bank'] else .952,trial_delta=round(level(a)-level(y),3),onset_ms=int(20*(active(R,a)[0][0]-active(R,y)[0][0]))))
 tabulate(o/'plan.csv',roles);tabulate(o/'FO.csv',tech)
 def final(i):
  if i==900:return mic(i)
  f,u=read_pcm((o/'candidate'/plan[i]['file']).read_bytes());return resample(u,f,R)
 wav('Numbers',seq([97,186,204,216,205],final))
 wav('FO-44',seq(list(fo),final))
 demo=[187,181,185,182,183,184,186]
 wav('FO-AB',np.vstack([seq(demo,final),np.zeros((24000,1)),seq(demo,lambda i:mic(i,True))]))
 wav('FO-test',seq(list(fo),lambda i:mic(i,True)))
 wfiles={}
 for name in ['A','B','B-GSH']:
  w=wave.open(str(o/('Flight-'+name+'.wav')),'wb');w.setparams((2,2,R,0,'NONE',''));wfiles[name]=w
 try:
  repeats={}
  for k,(title,bedid,ids) in enumerate(chapters):
   slots=[];end=0;tail=0;marks.append(dict(start=round(pos/R,3),title=title))
   for i in ids:
    repeats[i]=repeats.get(i,0)+1
    gain=-9+(.22,-.16,.13,-.24)[repeats[i]%4] if repeats[i]>1 else -9
    x=original(i)*amp(gain);y=final(i)*amp(gain);assert len(x)==len(y)
    ix=active(R,y)[0];target=.245 if k in [6,10,11] else .395
    j=max(end+2160,tail+round(target*R)-int(ix[0])*960) if slots else 21600
    gap=(j+int(ix[0])*960-tail)/R if slots else None
    slots.append((i,j,x,y,gap,gain));end=j+len(y);tail=j+min(len(y),int(ix[-1]+1)*960)
   n=end+19200;bed=loop(beds[bedid],n);wet=signal.sosfilt(eq,bed,axis=0)*amp(-4)
   a=bed.copy();b=bed.copy();c=wet.copy()
   for i,j,x,y,gap,gain in slots:
    sl=slice(j,j+len(x));a[sl]+=x;b[sl]+=y;c[sl]+=y
    mask=active(R,y)[1]
    def margin(v):return round(level(y)-db(rms(speech_band(v[sl],R)[mask])),2)
    tracks.append(dict(chapter=k+1,gain=gain,at=round((pos+j)/R,3),id=i,role=role(i),file=plan[i]['file'] if i!=900 else 'demo-only 46383-219',gap=gap,off=margin(bed),on=margin(wet)))
   assert np.max(abs((b-bed)-(c-wet)))<1e-12
   for (name,w),m in zip(wfiles.items(),[a,b,c]):
    tp=peak(m);assert tp < -1.02,(k,tp)
    w.writeframes(np.rint(m*32768).astype('<i2').tobytes())
   if k in [4,6,9,10,11]:clips.append((a,b,c))
   if k in [1,3,6,7,9,11,13]:wav('check-%02d'%(k+1),seq(ids,final))
   pos+=n
 finally:
  for w in wfiles.values():w.close()
 wav('Highlights',np.vstack([v[1] for v in clips]))
 wav('SPU-AB',np.vstack([np.vstack([v[i] for v in clips[:2]]) for i in [0,1]]))
 wav('GSH-AB',np.vstack(clips[1][1:]))
 tabulate(o/'dialogue.csv',tracks);json_write(o/'chapters.json',marks)
 info=dict(seconds=pos/R,count=len(tracks),profiles=profiles,min_margin=[min(e[k] for e in tracks) for k in ['off','on']],max_shift=max(abs(e['onset_delta_ms']) for e in roles),max_level=max(abs(e['level_delta']) for e in roles),trial_max_shift=max(abs(e['onset_ms']) for e in tech),extra_source=rows[219]['sha256'])
 print(info,flush=True)
 info['sha']={p.name:sha(p.read_bytes()) for p in sorted(o.iterdir()) if p.suffix in ('.wav','.csv','.py')}
 json_write(o/'qc.json',info)
if __name__=='__main__':main()
