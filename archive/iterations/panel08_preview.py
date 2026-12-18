"""PANEL-08 local stereo preview. Equal-power model, not an MSFS capture."""
import json
import re
import numpy as np
from scipy.io import wavfile
from scipy import signal
from panel08 import WORK, WW, old


def main():
    pts=json.loads((WORK/'anchors.json').read_text('utf8'))
    cfg=(old.AIRCRAFT/'config/cameras.cfg').read_text('utf-8-sig')
    def vector(body,k):
        return np.fromstring(re.search('(?im)^'+k+r'\s*=\s*([^;\r\n]+)',body)[1],sep=',')
    z,x,y=vector(cfg,'eyepoint')*.3048
    eyes={}
    for section in cfg.split('[CAMERADEFINITION.')[1:]:
        title=re.search(r'(?im)^Title\s*=\s*"([^"]+)"',section)
        if title:
            eyes[title[1]]=np.array([-x,y,z])+vector(section,'InitialXyz')*[-1,1,1]
    fs,s=wavfile.read(WW/'Originals/SFX/panel_toggle_2_1.wav')
    assert fs==48000 and s.ndim==1 and s.dtype==np.int16
    s=s.astype(float)/32768.
    data=np.zeros((12*fs,2))
    results=[]
    def delta(k,seat):
        return np.array(pts['T154_switchers_'+k]['xyz'])-eyes[seat]
    def click(t,k,seat,right,spread):
        d=delta(k,seat)
        dist=np.linalg.norm(d)
        # Camera right projected onto the emitter vector. The actual Wwise
        # channel mix also depends on speaker layout and the simulator buses.
        pan=(1-spread)*np.clip(np.dot(d,right)/dist,-1,1)
        theta=np.pi*(1+pan)/4
        gain=np.array([np.cos(theta),np.sin(theta)])
        assert np.isclose(gain@gain,1)
        db=np.interp(dist,[0,.6,1,1.5,2,2.5,3,3.5,3.85,4],
                     [0,0,-1.34,-2.77,-4,-8,-16,-32,-60,-200])
        start=round(t*fs)
        data[start:start+len(s)]+=s[:,None]*gain*10**(db/20)
        balance=20*np.log10(gain[1]/gain[0])
        results.append([round(t,2),k,seat,round(float(balance),2)])
        return balance
    for start,spread in [(0,.40),(4,.08)]:
        levels=[click(start+.32+.74*i,'ovhd_'+key,'Overhead',[-1,0,0],spread)
                for i,key in enumerate(['tcas_on','curs_np_on_2','rv5_2_on','micron_2_on','vbe_2_on'])]
        assert levels[0]<0<levels[-1] and np.all(np.diff(levels)>0)
    k='eng_apu_main_switch'
    d=delta(k,'Flight Engineer')
    forward=d/np.linalg.norm(d)
    right=np.cross(forward,[0,1,0])
    right/=np.linalg.norm(right)
    # Pan the view around the same fixed emitter, at constant range.
    for i,angle in enumerate([32,16,0,-16,-32]):
        a=np.deg2rad(angle)
        level=click(8.32+.74*i,k,'Flight Engineer',right*np.cos(a)-forward*np.sin(a),.08)
        assert np.sign(round(level,6))==-np.sign(angle)
    peak=np.max(np.abs(signal.resample_poly(data,4,1,axis=0)))
    assert peak<.85 and np.isfinite(data).all()
    wavfile.write(WORK/'PANEL08-AB.wav',fs,np.rint(data*32767).astype('<i2'))
    (WORK/'preview.json').write_text(json.dumps(results,indent=2),encoding='utf8')
    fs,out=wavfile.read(WORK/'PANEL08-AB.wav')
    assert out.shape==(fs*12,2)
    for t,_,_,db in results:
        start=round(t*fs)
        energy=np.sum(out[start:start+len(s)].astype(float)**2,axis=0)
        assert abs(10*np.log10(energy[1]/energy[0])-db)<.02
    print('PASS 15 stereo clicks (R-L dB)',[x[-1] for x in results],'peak dBTP',round(20*np.log10(peak),2))


if __name__=='__main__':
    main()
