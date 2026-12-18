"""MOTOR-09 range audit. Static rear-quarter stations, one playback gain."""
from motor09 import *
import cal01_jet as jet

fs=preview.FS
def db(x):
    return float(10*np.log10(1e-16+np.mean(np.square(x))))
def main():
    voices=preview.sources()
    ab=[profiles(ET.parse(path)) for path in (base/m.ATT_REL,D/'candidate'/m.ATT_REL)]
    original=preview.route
    result={}
    clips=[]
    try:
        for rpm in (55,100):
            for r in (100,300):
                eye=jet.position(r,45)
                preview.route=lambda scene,t: np.broadcast_to(eye,(len(t),3))
                full=preview.render('fixed',rpm,6,voices,ab)
                body=preview.render('fixed',rpm,6,[v for v in voices if v[2]==0],ab)
                for j,name in enumerate(('A','B')):
                    x=full[j,fs:-fs]
                    z=body[j,fs:-fs]
                    f,p=signal.welch(x,fs,nperseg=8192,axis=0)
                    key=f'{name}-{rpm}-{r}'
                    result[key]=dict(raw=db(x),body=db(z),rest=db(x-z),
                        below200=float(p[f<200].sum()/p.sum()),
                        peakHz=float(f[p.mean(axis=1).argmax()]))
                    print(key,{k:round(v,3) for k,v in result[key].items()},flush=True)
                clips.append(full)
    finally:
        preview.route=original
    audio=np.concatenate(clips,axis=1)
    gain=.76/max(np.abs(signal.resample_poly(track,4,1,axis=0)).max() for track in audio)
    for i,name in enumerate(('A','B')):
        path=D/('fixed-'+name+'.wav')
        wavfile.write(path,fs,np.rint(32767*gain*audio[i]).astype('<i2'))
        sr,pcm=wavfile.read(path)
        assert pcm.shape==(24*fs,2) and sr==48000
        assert np.max(np.abs(pcm))<30000
        for k,rpm in enumerate((55,100)):
            for h,r in enumerate((100,300)):
                start=(12*k+6*h+1)*fs
                row=result[f'{name}-{rpm}-{r}']
                row['dBFS']=db(pcm[start:start+4*fs]/32768.)
                assert abs(row['dBFS']-row['raw']-20*np.log10(gain))<.01
    (D/'fixed.json').write_text(json.dumps(result,indent=2))
    print('PASS gain',gain)
if __name__=='__main__':main()
