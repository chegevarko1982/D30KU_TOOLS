from master import *
import wave
dest=o/'selected'
prev=js(root/'qc.json')
assert sha((root/'dialogue.csv').read_bytes())==prev['sha']['dialogue.csv']
events=[e for e in table(root/'dialogue.csv') if e['role']=='ВП'];assert len(events)==13 and all(int(e['id']) in ids for e in events)
def lookup():
 log=[]
 for e in events:
  i=int(e['id']);gain=amp(float(e['gain']));a=previous(i)*gain
  pos=round(float(e['at'])*R)
  with wave.open(str(root/'Flight-B.wav'),'rb') as w:
   w.setpos(pos-30);s=np.frombuffer(w.readframes(len(a)+60),dtype='<i2').reshape(-1,2).mean(1)/32768.
  cr=signal.correlate(s,a[:,0],mode='valid',method='fft')
  j=int(np.argmax(cr));assert abs(j-30)<=24
  ratio=cr[j]/np.sum(a*a)
  assert .95<ratio<1.05,(i,ratio)
  log.append(dict(id=i,frame=pos+j-30,gain_db=e['gain'],corr_gain=float(ratio)))
 return log
moves=lookup()
def render(tag):
 path=root/(tag+'.wav')
 assert sha(path.read_bytes())==prev['sha'][path.name]
 f,m=read_pcm(path.read_bytes());assert f==R and m.shape[1]==2
 x=m.copy();b=m.copy() if tag=='Flight-B' else None;last=0
 for e in moves:
  i=e['id'];start=e['frame'];gain=amp(float(e['gain_db']))
  ref=previous(i)*gain;sl=slice(start,start+len(ref))
  assert np.array_equal(m[last:start],x[last:start]) and last<=start
  bed=m[sl]-ref
  y=speak('selected',i)*gain
  x[sl]=bed+y
  assert np.max(abs(np.diff(x[sl]-m[sl],axis=1)))<1e-12
  mask=active(R,y)[1]
  e[tag]=round(lev(y)-db(rms(speech_band(bed,R)[mask])),2)
  if b is not None:b[sl]=bed+speak('denis',i)*gain
  last=sl.stop
 assert np.array_equal(m[last:],x[last:])
 peak_max=max(peak(x[max(0,j-100):j+10*R+100]) for j in range(0,len(x),10*R))
 assert peak_max<-1
 p=dest/(tag.replace('Flight-B','Flight-FO')+'.wav');write_pcm(p,R,x)
 f,z=read_pcm(p.read_bytes());assert z.shape==m.shape and f==R
 last=0
 for e in moves:
  t=e['frame'];assert np.array_equal(z[last:t],m[last:t]);last=t+len(previous(e['id']))
 assert np.array_equal(z[last:],m[last:])
 print(p.name,peak_max,min(e[tag] for e in moves),flush=True)
 if b is not None:
  def montage(q,times):
   return np.vstack([fade(q[round(t*R):round(u*R)],.025) for t,u in times])
  pairs=[(70.537,79.014),(158.105,164.94)]
  play(o/'ABC.wav',np.vstack([montage(q,pairs) for q in (m,b,x)]))
  play(o/'Crew.wav',montage(x,[(63.00,70.537),(70.537,79.014),(90.31,101.395),(121.309,126.48),(138.715,142.438),(158.105,164.94)]))
  play(o/'Taxi.wav',montage(x,pairs[:1]))
  play(o/'Gear.wav',montage(x,pairs[1:]))
render('Flight-B');render('Flight-B-GSH')
tabulate(o/'mix.csv',moves)
checks=[]
for e in js(dest/'plan.json'):
 i=e['id'];p=dest/'candidate'/e['file'];assert sha(p.read_bytes())==e['sha']
 assert sha((root/'candidate'/e['file']).read_bytes())==e['ru03']
 with wave.open(str(p),'rb') as a,wave.open(str(root/'candidate'/e['file']),'rb') as b:
  assert a.getparams()==b.getparams() and a.getnchannels()==1 and a.getsampwidth()==2 and a.getframerate()==44100
  raw=np.frombuffer(a.readframes(a.getnframes()),dtype='<i2')/32768.
  assert peak(raw)<-1 and max(abs(raw[0]),abs(raw[-1]))<.001
 checks.append(e['sha'])
assert len(set(checks))==44 and len(list((dest/'candidate').glob('*.wav')))==44
json_write(o/'verified.json',dict(voice='Piper ru_RU-dmitri-medium',n=44,events=len(moves),sha={str(p.relative_to(o)):sha(p.read_bytes()) for p in [*sorted(dest.glob('*.wav')),*sorted(o.glob('*.wav')),dest/'plan.json',dest/'raw.json',o/'mix.csv',*sorted(o.glob('*.py'))]}))
print('PASS 44 mono WAVs, identical duration, 13 dialogue replacements, both listening profiles')

