from pathlib import Path
import json,csv,hashlib,wave
from collections import Counter
p=Path(__file__).resolve().parent
def read(n):return json.loads((p/n).read_text(encoding='utf8'))
def rows(n):return list(csv.DictReader((p/n).open(encoding='utf-8-sig'),delimiter=';'))
def sha(f):return hashlib.sha256(f.read_bytes()).hexdigest()
q=read('qc.json')
for n,h in q['sha'].items():assert sha(p/n)==h,n
plan=rows('plan.csv');events=rows('dialogue.csv')
assert {e['file'] for e in plan}=={x.name for x in (p/'candidate').glob('*.wav')} and len(plan)==271
sdk=Path('Tu154M-v0.5.5-Full/SDK-Dev/SDKProject/PackageSources/Audio')
orig={str(e['id']):e for e in read('../fo46383/refine/plan.json')}
for e in plan:
 assert '_rus_' in e['file']
 src=sdk/e['file'];dest=p/'candidate'/e['file']
 assert sha(src)==orig[e['id']]['src_sha'] and sha(dest)==e['output']
 with wave.open(str(src),'rb') as a,wave.open(str(dest),'rb') as b:
  assert a.getparams()==b.getparams() and b.getnchannels()==1 and b.getsampwidth()==2
 assert float(e['tp'])<=-1
for key in ['Flight-A','Flight-B','Flight-B-GSH']:
 with wave.open(str(p/(key+'.wav')),'rb') as f:assert f.getnframes()==round(q['seconds']*48000) and f.getnchannels()==2
ids=[int(e['id']) for e in events]
for seq in [[157,96,152,98],[136,145,86,120,97,158,34],[257,900,258,259,271,251],[197,185,250],[196,182,183,213,184],[204,216,264,205,222]]:
 assert any(ids[i:i+len(seq)]==seq for i in range(len(ids)))
assert all(e['gap']=='' or float(e['gap'])>0 for e in events)
assert sum(e['id']=='900' for e in events)==1
missing=[e for e in plan if e['role']=='ВП' and e['source'].startswith('stock')]
assert len(missing)==32
with (p/'FO-recording.csv').open('w',encoding='utf-8-sig',newline='') as f:
 w=csv.writer(f,delimiter=';');w.writerow(['id','file','duration_ms','reference','status'])
 for e in missing:w.writerow([e['id'],e['file'],round(int(e['frames'])/44.1),str(sdk/e['file']),'Нужна запись отдельного диктора'])
with (p/'rollback.csv').open('w',encoding='utf-8-sig',newline='') as f:
 w=csv.writer(f,delimiter=';');w.writerow(['path','stock_sha','candidate_sha'])
 for e in plan:w.writerow([str(sdk/e['file']),orig[e['id']]['src_sha'],e['output']])
print(len(plan),len(events),len(set(ids)),max(float(e['tp']) for e in plan),Counter(e['role'] for e in plan if e['source'].startswith('46383')))
