"""MOTOR-09 C: matched comparison with/without the far jet. No gain riding."""
from motor09_build import *
from motor09 import preview
import cal01_jet as jet
import json

def voices():
    am=ET.parse(cand/AM)
    for i in [1,2,3]:
        node=am.find(f".//Sound[@Name='{stem(i)}']")
        pcm=m.source_pcm(cand/orig/node.findtext('.//AudioFile'))
        assert abs(10*np.log10(np.mean(pcm**2))+16)<.01
        curves={m.property_value(c,'PropertyName'):m.curve_points(c.find('.//Curve')) for c in node.iter('RTPC') if m.ref(c,'ControlInput').get('Name')!='ENV_DOPPLERCENTS'}
        yield i,'exhaust',12,pcm,{'Volume':0,'Pitch':0},curves

def sweep():
    far=list(voices())
    layers=preview.sources()+far
    bank=profiles(ET.parse(cand/ATT))
    old=profiles(ET.parse(C))
    for k in old:
        for param in ('VolumeDry','LowPassFilter','Spread'):
            assert np.array_equal(points(old[k],param),points(bank[k],param))
    for a in far:
        for b in far:
            if a[0]<b[0]:
                n=min(len(a[3]),len(b[3]))
                assert abs(np.corrcoef(a[3][:n],b[3][:n])[0,1])<.025
    # Distance transfer audit, no interference approximation for independent layers.
    r=np.r_[np.arange(15,1000),np.arange(1000,12001,5)]
    out={}
    for rpm in (55,60,70,80,90,100):
        for deg in (0,45,90,135,180):
            eye=jet.ORIGIN+r[:,None]*(jet.position(1,deg)-jet.ORIGIN)
            energy=np.zeros((2,len(r)))
            for i,side,k,pcm,v,c in layers:
                dx=eye-preview.xyz[i-1]
                dist=np.linalg.norm(dx,axis=1)
                angle=np.rad2deg(np.arccos(np.clip(dx[:,2]/dist,-1,1)))
                vol=v['Volume']+np.interp(rpm,*c['Volume'])
                loss=preview.response(bank[k],dist,angle,side)
                energy[int(k==12)]+=np.mean(pcm**2)*10**((loss+vol)/10)
            level=10*np.log10(energy.sum(axis=0))
            assert np.all(np.isfinite(level))
            assert np.max(np.diff(level[r>=60]))<.04
            assert np.max(abs(level[r<20]-10*np.log10(energy[0,r<20])))<.0001
            out[f'{rpm}-{deg}']={str(x):round(float(level[r==x][0]),2) for x in (50,100,235,300,500,1000,2000,3000,5000,8000,12000)}
            if deg==45: print(rpm, out[f'{rpm}-{deg}'],flush=True)
    (D/'far-sweep.json').write_text(json.dumps(out,indent=2))
    original=preview.route
    try:
        # Four seconds at each point, with identical engine clocks.
        positions=[100,235,300,500,1000,2000,3000,5000]
        def route(scene,t):
            ix=np.clip((t//4).astype(int),0,len(positions)-1)
            return np.array([jet.position(positions[j],45) for j in ix])
        preview.route=route
        for rpm in (55,100):
            dry=preview.render('fixed',rpm,len(positions)*4,layers[:-3],[old])[0]
            add=preview.render('fixed',rpm,len(positions)*4,far,[bank])[0]
            total=dry+add
            assert np.all(np.isfinite(total))
            scale=.78/max(np.max(abs(signal.resample_poly(v,4,1,axis=0))) for v in (dry,total))
            fade=np.sin(np.linspace(0,np.pi/2,2400))**2
            def rms(v):return round(float(10*np.log10(np.mean(v**2)+1e-18)),2)
            for tag,v in [('C',dry),('far',total)]:
                db=[]
                for j in range(len(positions)):
                    clip=v[j*4*rate:(j+1)*4*rate]
                    clip[:2400]*=fade[:,None]
                    clip[-2400:]*=fade[::-1,None]
                    db.append(rms(clip[rate:-rate]))
                print(tag,rpm,db,flush=True)
                wavfile.write(D/f'{tag}-{rpm}.wav',rate,np.rint(v*scale*32767).astype('<i2'))
    finally:
        preview.route=original
    print('PASS 30 sweeps and 4 direct renders')
if __name__=='__main__':sweep()
