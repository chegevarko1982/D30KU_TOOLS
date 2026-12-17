from door02 import *
from cal03_check import engines,audio,signal,R
from scipy.io import wavfile
p=[audio.DoorWwiseProject(f,f) for f in (source,g.out/tags[0])]
rows={}
clips=[]
for label,xyz,tas,n1,n2 in [('CPT',[-.49,.73,19.383],0,30,60),('FO',[.49,.73,19.383],0,30,60),('FE',[-.013,.76,18.19],0,30,60),('cruise',[-.49,.73,19.383],440,85,90),('power',[-.49,.73,19.383],0,95,98),('cabin',[0,.76,12],0,30,60)]:
    def render(pr,v):
        return engines(pr,xyz,3,v,tas,n1,n2)
    def energy(x):
        f,z=signal.welch(x,R,nperseg=R,axis=0)
        return 10*np.log10(1e-20+z[(f>=20)&(f<20000)].sum())
    a,b,c,d=[render(pr,v) for pr in p for v in (1,0)]
    assert np.allclose(a,c,rtol=0,atol=1e-5),label
    prev=energy(b)-energy(a)
    now=energy(d)-energy(c)
    rows[label]=[round(float(prev),3),round(float(now),3)]
    print(label,rows[label],flush=True)
    if label in ('CPT','FO','FE'):assert abs(now+10)<.12
    if label=='cabin':assert np.array_equal(b,d)
    if label in ('CPT','FE'):clips.extend([c,b,d])
out=np.concatenate(clips)
out=out*.8/np.max(abs(out))
wavfile.write(root/'door-open-old-new.wav',R,(out*32767).astype('int16'))
(root/'levels.json').write_text(json.dumps(rows,indent=2))
