"""MECH-03 offline audition from actual WWU, Stage positions and PCM. No bus or simulator emulation."""
from pathlib import Path
import argparse
import numpy as np
from scipy import signal
from scipy.io import wavfile
import door01_demo as demo
import mech_build as m
from window01 import CAPTAIN

R=48000
SEATS={'outside':[-13,-1.7,-3],'wing':[-1.4,.76,-3],'captain':CAPTAIN,
       'front':[-1.4,.76,13],'rear':[-1.4,.76,-11.5]}
TIMES={'left':[(2,25/3)],'right':[(2,25/3)],'down':[(13,10)],'up':[(25,10)],
       'lock':[(23,.885),(35,.885)],'nose':[(23,.885),(35,.885)],'air':[(13,22)]}

def render(project,seat):
    xyz=np.array(SEATS[seat])
    mix=np.zeros((36*R,2))
    for name,view,key,source,pos,vol in m.layers():
        if (seat=='outside')!=(view=='Outside'):
            continue
        node=project._find_event_root(name,())
        leaves=[]
        project._collect_leaves(node,0.,0.,0.,[],None,0,leaves)
        leaf,=leaves
        assert leaf.name==name and leaf.spatial_3d==2 and leaf.base_vol==vol
        att=project.attenuations[leaf.attenuation_name]
        delta=project.positions[name]-xyz
        dist=np.linalg.norm(delta)
        theta=np.pi/4*(1+delta[0]/np.hypot(delta[0],delta[2])*(1-att.eval_spread_pct(dist)/100))
        cutoff=demo.wwise_lpf_pct_to_hz(att.eval_lpf_pct(dist))
        r,x=wavfile.read(leaf.wav_path)
        assert r==R and x.ndim==1 and x.dtype==np.int16
        for start,duration in TIMES[key]:
            k=round(start*R)
            n=round(duration*R)
            t=np.arange(n)/R
            ctrl={m.w.MASTER:0,m.w.TAS:150,m.DEPLOY:np.interp(t,[0,10,12,22],[0,100,100,0])}
            gain=leaf.base_vol+att.eval_vol_db(dist)+project._eval_curves(leaf.rtpcs,'Volume',ctrl,n)
            y=signal.sosfilt(signal.butter(2,cutoff,fs=R,output='sos'),np.resize(x,n)/32768.)
            if source!='lock':
                y*=np.clip(np.minimum(t/.09,(duration-t)/.16),0,1)
            mix[k:k+n]+=(y*10**(gain/20))[:,None]*[np.cos(theta),np.sin(theta)]
    return mix

def check(dst,out=None):
    m.verify(dst)
    proj=demo.DoorWwiseProject(dst)
    doc=m.ET.parse(dst/'Stage/sound.xml')
    def live(key,v):
        obj=doc.find(f".//Sound[@WwiseEvent='mech_inside_{key}']")
        assert obj.get('Derived')=='true'
        return any(float(x.get('LowerBound'))<=v<=float(x.get('UpperBound')) for x in obj.findall('Range'))
    for val in [-10,-4,0,4,10]:
        assert live('down',val)==(val>0) and live('up',val)==(val<0)
        assert live('left',val)==live('right',val)==bool(val)
    if out:
        out.mkdir(parents=True,exist_ok=True)
    stats={}
    for seat in SEATS:
        y=render(proj,seat)
        assert not y[:R].any() and np.isfinite(y).all()
        stats[seat]=np.array([demo.rms_db(y[a*R:b*R]) for a,b in [(2,10),(13,23),(25,35)]])
        print(seat,stats[seat].round(1))
        if seat=='outside':
            gain=10**(-1.5/20)/abs(y).max()
        assert abs(y).max()*gain<1
        if out:
            p=out/f'MECH-03-{seat}.wav'
            wavfile.write(p,R,np.rint(y*gain*32767).astype('<i2'))
            r,z=wavfile.read(p)
            assert r==R and z.shape==y.shape and np.max(np.abs(z))<32767
    assert np.all(stats['wing']>stats['captain']+6)
    assert np.all(stats['wing']>stats['rear']) and np.all(stats['front']>stats['captain'])
    print('PASS position, movement and headroom')

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('project',type=Path)
    parser.add_argument('--out',type=Path)
    args=parser.parse_args()
    check(args.project,args.out)
