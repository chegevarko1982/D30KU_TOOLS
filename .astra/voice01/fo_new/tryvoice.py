from lexicon import *
import numpy as np
from scipy.io import wavfile
def pronounce(v,i):
 raw=''.join(v.phonemize(texts[i])[0]).strip()
 for a,b in [('tʌrmˈoza','tʌrmʌzˈɑ'),('zʌdattʃʲˈik','zʌdˈɑttʃʲik'),('nˈoɭ','nˈolʲ')]:
  raw=raw.replace(a,b)
 return raw
def gen(v,i,speed):
 ph=pronounce(v,i)
 a=v.phoneme_ids_to_audio(v.phonemes_to_ids(list(ph)),SynthesisConfig(length_scale=speed,noise_scale=.44,noise_w_scale=.23))
 if isinstance(a,tuple):a=a[0]
 x=a.astype(float).flatten()
 return x/np.max(abs(x))*.8
def audible(x):
 e=np.sqrt(np.mean(np.pad(x,(0,(-len(x))%110)).reshape(-1,110)**2,axis=1))
 idx=np.flatnonzero(e>np.max(e)*.008)
 return max(0,idx[0]*110-340),min(len(x),(idx[-1]+1)*110+500)
if __name__=='__main__':
 for key in ['denis','dmitri']:
  v=load_model(key)
  seq=[]
  for i in [187,181,182,185,186,31,16,19,29,30,3]:
   x=gen(v,i,.87);l,h=audible(x)
   print(key,i,round(len(x)/22050,2),round((h-l)/22050,2))
   seq.extend([np.zeros(5400),x[l:h]])
  wavfile.write(o/(key+'-test.wav'),22050,(np.concatenate(seq)*31000).astype('<i2'))
