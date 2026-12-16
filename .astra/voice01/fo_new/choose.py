from dry import *
import shutil
def choose():
 tgt=o/'selected';tgt.mkdir(exist_ok=True)
 d=tgt/'raw';d.mkdir(exist_ok=True)
 data=json.loads((o/'dmitri/raw.json').read_text(encoding='utf8'))
 options=json.loads((o/'takes/options.json').read_text(encoding='utf8'))
 for i,t in [(3,1),(5,1),(9,0),(18,1),(23,1),(25,1),(32,1)]:
  key=f'{i}-{t}'
  data[str(i)].update(options[key],take=key)
 for k,e in data.items():
  p=(o/'takes'/(e['take']+'.wav')) if 'take' in e else (o/'dmitri/raw'/(k+'.wav'))
  assert hashlib.sha256(p.read_bytes()).hexdigest()==e['sha']
  shutil.copyfile(p,d/(k+'.wav'))
 for k,shift in [('3',.046),('5',.012),('9',.01),('17',.078),('34',.005),('36',.006)]:
  data[k]['shift']=shift
 (tgt/'raw.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf8')
if __name__=='__main__':choose()
