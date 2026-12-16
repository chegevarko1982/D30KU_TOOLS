from pathlib import Path
import sys,json
o=Path(__file__).resolve().parent
sys.path[:0]=[str(o.parent/'deps'),str(o.parent)]
from voice_asr import MODEL
from voice01 import read_pcm,resample
import numpy as np
p=o/'selected'
marks=json.loads((o/'marks.json').read_text(encoding='utf8'))
f,x=read_pcm((p/'FO-44.wav').read_bytes());ds={}
for a,b in [(0,13),(13,20),(20,25),(25,32),(32,37),(37,44)]:
 y=x[round((marks[a]['start']-.15)*f):round(marks[b-1]['end']*f),0]
 for sr in [16000,17500]:
  z=np.pad(resample(y,f,sr).astype('f'),(6500,9000))
  ds[str(marks[a]['id'])+'-'+str(sr)]=' '.join(s.text.strip() for s in MODEL.transcribe(z,language='ru',temperature=0,beam_size=4,condition_on_previous_text=False)[0])
  (p/'asr.json').write_text(json.dumps(ds,ensure_ascii=False,indent=2),encoding='utf8')
