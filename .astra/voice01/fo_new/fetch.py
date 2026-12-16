from pathlib import Path
import requests, hashlib,json
root=Path(__file__).resolve().parent/'models'
rev='58a8b9408e89ae616f72cdef2df05ebce43aa58d'
d={'denis':'879bc365cb14d1380e3f5ed6044162ccf54c99f6161871569b7f830aec3ce841','dmitri':'9ed9941bac7373f2ec1be36627e0e71a349a59ca5522d4363fd50701db05193a'}
for name,h in d.items():
 folder='ru/ru_RU/'+name+'/medium/';prefix='ru_RU-'+name+'-medium.onnx'
 for file in ['MODEL_CARD',prefix+'.json',prefix]:
  url='https://huggingface.co/rhasspy/piper-voices/resolve/'+rev+'/'+folder+file
  dst=root/(file if file!='MODEL_CARD' else name+'.md')
  if not dst.exists():
   res=requests.get(url,timeout=60)
   assert res.status_code==200,(name,res.status_code)
   data=res.content
   if file==prefix:assert hashlib.sha256(data).hexdigest()==h
   if file.endswith('.json'):json.loads(data)
   dst.write_bytes(data)
  if file==prefix:assert hashlib.sha256(dst.read_bytes()).hexdigest()==h
  print(dst.name,dst.stat().st_size,flush=True)
