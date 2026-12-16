from dry import *
from master import play,process,resample,R,fade,amp,peak,lev,bell,signal,fit
d=o/'takes';d.mkdir(exist_ok=True)
v=load_model('dmitri')
orig=json.loads((o/'dmitri/raw.json').read_text(encoding='utf8'))
cases={3:[('nˈoɭ.',.79),('nˈoɭʲ.',.74),('nˈoɭ,',.8)],9:[('pʲˈɑtʲ,',.83),('pʲˈɑtʲ!',.78),('pʲˈɑtʲ.',.81)],18:[('vˈypuɕina, zakrˈyɭkʲɪ.',.93),('vˈypuɕina, zakrˈyɭkʲɪ,',.97)],23:[('ˈopa.',1.01),('ˈopːa!',1.0)],25:[('tˈɑk,',1.0),('tˈɑk.',.92)],32:[('stʌbʲiɭʲizˈɑtʌr nˈoɭ.',.92),('stʌbʲiɭʲizˈɑtʌr nˈoɭʲ.',.92)],34:[('fkɭʲutʃʲˈɵn.',.73),('fkɭʲutʃʲˈɵn,',.7)],5:[('stˈo dvˈɑtsʌtʲ.',.88),('stˈo dvˈɑtsʌtʲ,',.78)]}
m={};seq=[]
for i,variants in cases.items():
 for j,(ph,sc) in enumerate(variants):
  a=v.phoneme_ids_to_audio(v.phonemes_to_ids(list(ph)),SynthesisConfig(length_scale=sc,noise_scale=.39,noise_w_scale=.15))
  if isinstance(a,tuple):a=a[0]
  x=a.astype(float).flatten();x=x*.8/np.max(abs(x));l,h=audible(x);x=x[l:h]
  key=f'{i}-{j}';path=d/(key+'.wav')
  wavfile.write(path,22050,np.rint(x*32767).astype('<i2'))
  length=len(x)/22050
  m[key]=dict(phonemes=ph,scale=sc,sha=hashlib.sha256(path.read_bytes()).hexdigest(),length=length)
  y=np.pad(resample(x[:,None],22050,R),((1000,1000),(0,0)))
  y=process(signal.sosfilt(np.stack([bell(550,1,1.1),bell(2000,-2.1,1.4)]),y,axis=0),False)[0]
  seq.extend([np.zeros((13500,1)),y*amp(-7-peak(y))])
  print(key,round(length,3),orig[str(i)]['ceiling'])
play(d/'options.wav',np.vstack(seq));(d/'options.json').write_text(json.dumps(m,ensure_ascii=False,indent=2),encoding='utf8')
