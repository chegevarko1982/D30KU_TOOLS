"""Verify the rendered change and make a level-matched-to-source audition, GSH OFF."""
import json
import shutil
import numpy as np
from scipy import signal
from scipy.io import wavfile
import cal01
import door01_demo as audio
from cal03 import adjust, TRIM, PROFILES
from elec05 import ROOT, WORK, ATT, AM, EV, XML, sha

D = ROOT/'.astra/cal03'
R = audio.FS
base = WORK/'author'


def engines(project, xyz, sec, door=0, tas=0, n1=30, n2=60):
    frames,t = audio.make_ctrl_grid(sec+.25)
    controls = audio.make_rtpcs(len(t),door)
    controls.update(D30KU_GSH_MODE=0,D30KU_CAL02_TAS=tas)
    for i in range(1,4):
        controls[f'SIMVAR_TURB_ENG_N2_{i}']=n2
        controls[f'SIMVAR_TURB_ENG_N1_{i}']=n1
        controls[f'D30KU_T154SND_E{i}_INT_G']=.9
    ears=np.broadcast_to(xyz,(len(t),3))
    return sum(project.render_emitter(f'e{i}',ears,controls,frames,t)
               for i in range(1,4))[R//4:]


def calibrate(video, motor, bed):
    """Approximate the recording's relative balance from narrow frequency bands."""
    def bands(x):
        _, psd = signal.welch(x,R,nperseg=R,axis=0)
        return np.array([psd[h-3:h+4].mean(axis=1).sum() for h in (117,132,169,189,788,2366)])
    m,b=bands(motor),bands(bed)
    estimates=[]
    for start,end in [(5.6,7.2),(8,9),(11.6,13.8)]:
        v=bands(video[round(start*R):round(end*R)])
        engine=np.median(v[:4]/m[:4])
        ambient=np.mean((v[4:]-engine*m[4:])/b[4:])
        assert engine>0 and ambient>0
        estimates.append(float(10*np.log10(engine/ambient)))
    return estimates


def check():
    before=(D/'before'/ATT.name).read_bytes()
    after=adjust(before,(base/AM).read_bytes())
    assert (base/ATT).read_bytes() in (before,after)
    projects=[]
    for label,content in [('baseline',before),('candidate',after)]:
        folder=D/label
        for path in [AM,EV,XML,'Game Parameters/D30KU_Tu154M.wwu']:
            (folder/path).parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(base/path,folder/path)
        (folder/ATT).parent.mkdir(exist_ok=True)
        (folder/ATT).write_bytes(content)
        obj=audio.DoorWwiseProject(folder,base)
        leaves=[lf for key in ('e1','e2','e3') for lf in obj.emitters[key].leaves]
        assert len(leaves)==112 and {lf.attenuation_name for lf in leaves}==set(PROFILES)
        projects.append(obj)
    raw=cal01.b.air_recording()
    clips=[]
    results={'sha':sha(after),'trim':TRIM,'gsh':0}
    for seat in ('Captain','Flight Engineer'):
        xyz=cal01.b.CAM[seat]['xyz_m']
        electric,air,_=cal01.systems(xyz,raw)
        bed=electric+air
        a,b=[engines(p,xyz,8) for p in projects]
        assert np.allclose(b,a*10**(TRIM/20),atol=1e-8,rtol=0)
        if seat=='Captain':
            rate,video=wavfile.read(D/'measured.wav')
            assert rate==R
            offsets=calibrate(video,a,bed)
            results['video_relative_offsets_db']=offsets
            # Compare at the recorded mix ratio. This gain is NOT baked into the bank.
            scale=10**(float(np.median(offsets))/20)
        results[seat+'_raw']=[audio.measure_lufs(x) for x in (bed,a,b)]
        a,b=a*scale,b*scale
        stems=[bed[:len(a)],a,b]
        results[seat]=dict(zip(('bed','old_engine','new_engine'),map(audio.measure_lufs,stems)))
        assert abs(results[seat]['bed']-results[seat]['new_engine'])<1.5
        for motor in [0*a,a,b,a*10**(-20/20)]:
            clips.append(audio.fade_edges((bed[:len(a)]+motor)[R:5*R].copy(),.07))
    for label,xyz,door,tas,n1,n2,target in [
        ('open',[-.49,.73,19.383],1,0,30,60,TRIM),
        ('transition',[.49,.73,19.383],.5,0,30,60,TRIM),
        ('cruise',[-.49,.73,19.383],0,440,78,90,TRIM),
        ('cabin',[0,.76,12],0,0,30,60,0),
        ('rear',[1.4,.76,-11.5],1,0,30,60,0)]:
        a,b=[engines(p,xyz,1,door,tas,n1,n2) for p in projects]
        assert np.linalg.norm(a)>0 and np.allclose(b,a*10**(target/20),atol=1e-8,rtol=0),label
        results[label]=round(float(20*np.log10(np.linalg.norm(b)/np.linalg.norm(a))),3)
    y=np.vstack(clips)
    peak=np.max(abs(signal.resample_poly(y,4,1,axis=0)))
    gain=10**(-3/20)/peak
    pcm=np.rint(y*gain*32767).astype('<i2')
    file=D/'CAL03-CABIN-ABC.wav'
    wavfile.write(file,R,pcm)
    assert np.array_equal(wavfile.read(file)[1],pcm)
    results.update(demo_sha=sha(file.read_bytes()),gain_db=round(float(20*np.log10(gain)),3))
    (D/'verified.json').write_text(json.dumps(results,indent=2))
    print(results)


if __name__=='__main__':
    check()
