from tryvoice import *
import csv
root=o.parent/'ru03'
def table(p):return list(csv.DictReader(p.open(encoding='utf-8-sig'),delimiter=';'))
lines={int(e['id']):e for e in table(root/'plan.csv') if int(e['id']) in ids}
assert set(lines)==set(ids) and all(e['role']=='ВП' and '_rus_' in e['file'] for e in lines.values())
def source(i):
 e=lines[i];p=root/'candidate'/e['file']
 assert hashlib.sha256(p.read_bytes()).hexdigest()==e['output']
 f,x=wavfile.read(p);assert f==44100 and x.shape==(int(e['frames']),)
 return x.astype(float)/32768
def speech(x):
 w=441;a=np.pad(x,(0,(-len(x))%w)).reshape(-1,w)
 levels=np.sqrt(np.mean(a*a,axis=1));k=np.flatnonzero(levels>.1*np.quantile(levels,.95))
 return k[0]*.01,(k[-1]+1)*.01
def develop(name):
 v=load_model(name)
 d=o/name/'raw';d.mkdir(parents=True,exist_ok=True)
 data={}
 for i,rec in lines.items():
  ref=source(i);duration=len(ref)/44100;at,end=speech(ref)
  start=float(max(.012,min(at-.017, .11)))
  ceiling=duration-start-.013
  target=min(ceiling,max(end-at+.079,duration*.75))
  speed=.87 if name=='denis' else .94
  best=None
  for k in range(6):
   x=gen(v,i,speed);lo,hi=audible(x);x=x[lo:hi].copy()
   length=len(x)/22050
   error=abs(length-target)+(max(0,length-ceiling)*1.5)
   if best is None or error<best[0]:best=(error,x,speed)
   if length<=ceiling and length>=target*.92:break
   speed=float(np.clip(speed*(target/length)**.86,.55,1.05))
  _,x,speed=best
  wavfile.write(d/(str(i)+'.wav'),22050,np.rint(x*32767).astype('<i2'))
  data[i]=dict(text=texts[i],phonemes=pronounce(v,i),scale=round(speed,5),length=round(len(x)/22050,4),target=round(target,4),ceiling=round(ceiling,4),shift=round(start,4),id=i,sha=hashlib.sha256((d/(str(i)+'.wav')).read_bytes()).hexdigest())
  if i%10==0:print(name,i,flush=True)
 (o/name/'raw.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf8')
 print(name,[(i,round(e['length']/e['ceiling'],2)) for i,e in data.items() if e['length']>e['ceiling']],flush=True)
if __name__=='__main__':
 for key in sys.argv[1:]:develop(key)
