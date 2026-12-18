"""MOTOR-09: exterior direct field comparison. No live package changes."""
from motor07 import profiles,points,replace,ET,np,digest,root,out,m,prefix
import motor07_preview as preview
from scipy import signal
from scipy.io import wavfile
import json

D=root/'.astra/motor09'
base=out/'motor08-first'
# Full cone angles, outer gain, selective distance relief at 100 m.
targets={5:(148,356,-10,5),6:(126,354,-14,5),7:(170,340,-14,1),
         8:(152,326,-20,1),9:(118,272,-24,0),10:(162,330,-22,5),11:(146,312,-22,2)}

def generate():
    data=(base/m.ATT_REL).read_bytes()
    assert data==(out/'motor07-first'/m.ATT_REL).read_bytes()
    for k,(inner,outer,floor,lift) in targets.items():
        if not lift:continue
        start=data.index(f'<Attenuation Name="{prefix}{k}"'.encode())
        end=data.index(b'</Attenuation>',start)+len(b'</Attenuation>')
        a=ET.fromstring(data[start:end])
        for key,value in zip(('ConeInnerAngle','ConeOuterAngle','ConeAttenuation'),(inner,outer,floor)):
            node=a.find(f"./PropertyList/Property[@Name='{key}']")
            if node.get('Value') is None:node.find('ValueList/Value').text=str(value)
            else:node.set('Value',str(value))
        x,y=points(a,'VolumeDry')
        dy=lift*np.interp(x,[0,10,27.5,50,100,200,350,500],[0,0,.32,.7,1,.85,.4,0])
        assert np.all(np.diff(y+dy)<=1e-6)
        replace(a,'VolumeDry',x,y+dy)
        if k in (5,6,10):
            replace(a,'LowPassFilter',[0,10,30,60,100,200,400,750,1500,3000],[0,0,0,1,2,5,12,25,38,65])
        data=data[:start]+ET.tostring(a,encoding='utf-8').replace(b'\n',b'\r\n')+data[end:]
    return data

def main():
    trial=D/'candidate'/m.ATT_REL
    trial.parent.mkdir(exist_ok=True,parents=True)
    data=generate()
    assert data==generate()
    trial.write_bytes(data)
    ab=[profiles(ET.parse(path)) for path in (base/m.ATT_REL,trial)]
    voices=preview.sources()
    stats={}
    fs=preview.FS
    for scene,n2,seconds in [('range',55,12),('walk',60,12),('orbit',55,16),('flyby',90,10)]:
        audio=preview.render(scene,n2,seconds,voices,ab)
        scale=.76/max(np.max(abs(signal.resample_poly(x,4,1,axis=0))) for x in audio)
        buf=np.concatenate([audio[0],np.zeros((fs,2)),audio[1]])*scale
        assert np.isfinite(buf).all() and np.max(np.abs(buf))<1
        wavfile.write(D/(scene+'-AB.wav'),fs,np.rint(buf*32767).astype('<i2'))
        stats[scene]=dict(n2=n2,seconds=seconds,scale=scale)
        for label,lo,hi in [('body',30,200),('presence',1000,4000)]:
            band=signal.sosfilt(signal.butter(4,[lo,hi],fs=fs,btype='bandpass',output='sos'),audio,axis=1)
            db=10*np.log10(np.mean(band.reshape(2,seconds,fs,2)**2,axis=(2,3))+1e-14)
            stats[scene][label]=db.tolist()
            print(scene,label,(db[1]-db[0]).round(1),flush=True)
    (D/'measurements.json').write_text(json.dumps(stats,indent=2))
    print('PASS',digest(trial))

if __name__=='__main__':main()
