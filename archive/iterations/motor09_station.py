"""MOTOR-09 range audit. Static rear-quarter stations, one playback gain."""
from motor09 import *
import cal01_jet as jet

fs=preview.FS
def db(x):
    return float(10*np.log10(1e-16+np.mean(np.square(x))))
def main():
    voices=preview.sources()
    # C changes only the distance loss of running engine profiles. Keep
    # MOTOR-08 angles, filters, startup path and media for a controlled test.
    from scipy.interpolate import PchipInterpolator
    trial=ET.parse(base/m.ATT_REL)
    for k,node in profiles(trial).items():
        if k not in range(5,12):continue
        x,y=points(node,'VolumeDry')
        anchor=np.array([15,27.5,50,100,200,300,500,1000,1500,2000])
        offset={5:0,6:-1,7:0,8:-.5,9:-1,10:0,11:-1}[k]
        target=np.array([np.interp(15,x,y),-6.3,-9.6,-14.8,-20.4,-23.8,-29,-38,-46,np.interp(2000,x,y)])
        target+=offset*np.array([0,.2,.6,1,1,1,1,.7,.5,0])
        xx=np.unique(np.r_[x,anchor])
        yy=np.interp(xx,x,y)
        mask=(xx>15)&(xx<2000)
        yy[mask]=PchipInterpolator(np.log(anchor),target)(np.log(xx[mask]))
        assert np.all(np.diff(yy)<=1e-6)
        replace(node,'VolumeDry',xx,yy)
    trial.write(D/'range-C.wwu',encoding='utf-8',xml_declaration=True)
    ab=[profiles(ET.parse(base/m.ATT_REL)),profiles(trial)]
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
                for j,name in enumerate(('A','C')):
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
    for i,name in enumerate(('A','C')):
        path=D/('station-'+name+'.wav')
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
    (D/'station.json').write_text(json.dumps(result,indent=2))
    ref=json.loads((D/'fixed.json').read_text())
    for key,v in result.items():
        if key.startswith('A'):assert abs(v['raw']-ref[key]['raw'])<.001
    for j,r in enumerate((100,300)):
        cuts=[audio[i,(k*12+j*6)*fs:(k*12+j*6+6)*fs] for k in (0,1) for i in (0,1)]
        out=D/f'AC-{r}m.wav'
        wavfile.write(out,fs,np.rint(32767*gain*np.concatenate(cuts)).astype('<i2'))
        sr,pcm=wavfile.read(out)
        assert pcm.shape==(24*fs,2) and sr==48000
        for k,rpm in enumerate((55,100)):
            for i,name in enumerate('AC'):
                start=(12*k+6*i+1)*fs
                assert abs(db(pcm[start:start+4*fs]/32768.)-result[f'{name}-{rpm}-{r}']['dBFS'])<.001
    print('PASS gain',gain)
if __name__=='__main__':main()
