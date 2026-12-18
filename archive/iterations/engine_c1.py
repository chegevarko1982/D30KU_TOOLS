"""Offline ENGINE ACOUSTIC C1, stable idle only. No Wwise or DEV writes."""
import csv, json, subprocess
import numpy as np
from scipy import signal
from scipy.io import wavfile
from psy_idle import B2, p, key
from psy01_preview import loud, rate

REV='90dd72db9151b545b9483b80879295e1debd8094'
def research(name):
    return subprocess.check_output(['git','show',REV+':Tu154M-v0.5.5-Full/Research/GPU-Acoustic/'+name],cwd=p.root).decode('utf-8-sig')

def curve(obj,prop,values):
    total=float(obj.findtext(f"./PropertyList/Property[@Name='{prop}']/ValueList/Value",'0'))
    for rt in obj.findall('./ObjectLists//RTPC'):
        if rt.find('.//Property').get('Value')!=prop: continue
        x=values[rt.find('.//ObjectRef').get('Name')]
        pts=[(float(a.findtext('XPos')),float(a.findtext('YPos'))) for a in rt.iter('Point')]
        assert all(a.text=='Linear' for a in rt.iter('SegmentShape'))
        total+=np.interp(x,*zip(*pts))
    return total

def transfer(src,eye,table):
    # Residual coloration only. Existing Inside material has unknown mic distance.
    # Average a ground reflection over uncertain source height and ground.
    hz=np.geomspace(15,24000,512)
    d=np.linalg.norm(src-eye)
    z=np.random.default_rng(15403)
    heights=src[1]+z.uniform(-.45,.45,1024)
    ground=z.uniform(-4.15,-3.80,1024)
    direct=np.sqrt(d*d-(src[1]-eye[1])**2+(heights-eye[1])**2)
    image=np.sqrt(d*d-(src[1]-eye[1])**2+(heights+eye[1]-2*ground)**2)
    ratio=.89*direct/image
    power=1+ratio**2+1.2*ratio*np.cos(2*np.pi*hz[:,None]*(image-direct)/343)
    ground_db=10*np.log10(power.mean(axis=1)/np.mean(1+ratio**2))
    x,y=zip(*[(float(a['frequency_Hz']),float(a['V2_structural_dB'])) for a in table])
    def structural(f): return np.interp(np.log(f),np.log(x),y)
    # 35% of the slope above 1 kHz is a listening hypothesis, not measured TL.
    tilt=.35*(structural(np.maximum(hz,1000))-structural(1000))
    path=tilt+ground_db+20*np.log10(32/d)
    # Separate empirical test: reduce excess first harmonic, preserve 4.45 kHz.
    tuned=path-18*np.exp(-.5*(np.log2(hz/2230)/.115)**2)
    print('distance',round(d,2),'m, path/tuned dB',*[np.interp([2230,4459,6689],hz,g).round(2) for g in (path,tuned)])
    return [signal.firwin2(2049,np.r_[0,hz],10**(np.r_[g[0],g]/20),fs=rate) for g in (path,tuned)]

def engine(i,eye,table,tree,xml,hashes):
    ev=xml.find(f".//Sound[@WwiseEvent='e{i}_inside_continuous']")
    src=np.array([float(ev.get('Position'+axis)) for axis in 'XYZ'])
    filters=transfer(src,eye,table)
    group=tree.find(f".//BlendContainer[@Name='d30_e{i}_inside_continuous']")
    vals={f'SIMVAR_TURB_ENG_N2_{i}':60,f'D30KU_T154SND_E{i}_INT_G':.76,'D30KU_T154SND_MASTER_CUT':0}
    out=np.zeros((3,rate*10))
    for obj in group.iter('Sound'):
        db=curve(obj,'Volume',vals)+curve(group,'Volume',vals)
        if db < -100: continue
        path=B2/'Originals/SFX'/obj.findtext('.//AudioFile')
        assert p.sha(path)==hashes[path.stem]
        pcm=p.read(path)
        speed=2**(curve(obj,'Pitch',vals)/1200)
        # Fixed independent start offsets, identical across variants.
        idx=(np.arange(out.shape[1])*speed+(i-1)*.3217*rate)%len(pcm)
        audio=np.interp(idx,np.arange(len(pcm)+1),np.r_[pcm,pcm[0]])*10**(db/20)
        if obj.get('Name').endswith(key):
            assert abs(speed-2**(.375))<1e-6
            out[0]+=audio
            for dst,h in zip(out[1:],filters): dst+=signal.fftconvolve(audio,h,mode='same')
        else: out+=audio
    return out

def metrics(a):
    f,v=signal.welch(a,rate,nperseg=16384)
    b=np.array([v[abs(f-h)<50].sum() for h in [2230,4459,6689]])
    return np.round(10*np.log10(b[1:]/b[:-1]),2)

def main():
    eye=np.array(json.loads(research('GPU_V3_geometry.json'))['Flight_Engineer']['eye_m'])
    table=list(csv.DictReader(research('GPU_V3_transfer.csv').splitlines()))
    hashes={e['name']:e['sha_normalized'] for e in json.loads((B2/'Normalization.json').read_text())}
    tree=p.ET.parse(p.actor(B2))
    xml=p.ET.parse(B2/'Stage/sound.xml')
    engines=np.array([engine(i,eye,table,tree,xml,hashes) for i in (1,2,3)])
    t=np.arange(10*rate)/rate
    fade=np.clip(np.minimum(t,10-t)/.15,0,1)
    clips=[]
    for group in [engines[0],engines.sum(axis=0)]:
        for name,x in zip(['B2','C1a','C1b'],group*fade):
            raw=loud(x)
            x*=10**((-23-raw)/20)
            print(name,'raw LUFS',raw,'peak',round(abs(x).max(),3),'band ratios',metrics(x))
            clips.extend([x,np.zeros(rate)])
    file=p.root/'ENGINE-C1.wav'
    data=np.concatenate(clips[:-1])
    assert np.isfinite(data).all() and abs(data).max()<.89
    wavfile.write(file,rate,np.rint(data*32768).astype('<i2'))
    decoded=p.read(file)
    levels=[loud(decoded[i*rate:(i+10)*rate]) for i in range(0,66,11)]
    print('verified LUFS',levels,'duration',len(decoded)/rate)
    assert max(levels)-min(levels)<=.2 and len(decoded)==65*rate
if __name__=='__main__': main()
