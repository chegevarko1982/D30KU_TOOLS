"""Cabin R1. Diffuse tail after the V2b first-order reflections, mono."""
from engine_acoustic_v2 import *
def tail(seat,coef):
    size=np.diff(bounds,axis=0)[0]
    vol=np.prod(size)
    area=2*vol*np.sum(1/size)
    mean_path=4*vol/area
    # Eyring estimate for a proxy box, unmeasured mean absorption by octave.
    alpha=np.array([.16,.19,.24,.31,.39,.48,.56])
    rt=.161*vol/(-area*np.log1p(-alpha))
    # Start beyond the latest of the modeled first reflections.
    last=max(max(t for t,a in response(i,seats[seat])[1]) for i in [1,2,3])
    start=last+mean_path/343
    t=np.arange(round(.65*rate))/rate-start
    rng=np.random.default_rng(15423)
    out=np.zeros_like(t)
    info=[]
    for mid,decay in zip([125,250,500,1000,2000,4000,8000],rt):
        band=signal.butter(3,[mid/np.sqrt(2),mid*np.sqrt(2)],fs=rate,btype='bandpass',output='sos')
        # One reproducible common room response, not one random echo per voice.
        v=signal.sosfilt(band,rng.normal(size=len(t)))
        v*=np.clip(t/.004,0,1)*np.exp(-np.log(1000)*np.maximum(t,0)/decay)
        out+=v
        info.append([mid,round(decay,3)])
    out*=db(coef)/np.linalg.norm(out)
    for row in info:
        mid=row[0]
        v=signal.sosfilt(signal.butter(3,[mid/np.sqrt(2),mid*np.sqrt(2)],fs=rate,btype='bandpass',output='sos'),out)
        energy=np.cumsum(v[::-1]**2)[::-1]
        level=10*np.log10(energy/energy[0]+1e-20)
        mask=(level<=-5)&(level>=-25)
        slope=np.polyfit(t[mask],level[mask],1)[0]
        row.append(round(-60/slope,3))
    print('tail onset ms',round(start*1000,2),'Hz model measured_T20_extrapolated',info)
    return out,info

if __name__=='__main__':
    dest.mkdir(exist_ok=True)
    seat='Flight_Engineer'
    par=[response(i,seats[seat]) for i in [1,2,3]]
    trace=trajectory(Path(os.environ['BB_THREAD_STORAGE'])/'ENG02C-165937.csv')
    a=stems(1,trace,False)
    t=np.arange(10*rate)/rate
    idle=t,0,np.full_like(t,60),np.full_like(t,.76),None
    first=render(a,par[0],reference=par[0][0])
    all3=sum(render(stems(i,idle,True),par[i-1],reference=par[0][0]) for i in [1,2,3])
    h,info=tail(seat,-25)
    wavfile.write(dest/'BI-tail-only.wav',rate,h.astype('<f4'))
    with (dest/'R1-decay.csv').open('w',newline='') as f:
        csv.writer(f).writerows([['Hz','assumed_RT60_s','estimated_RT60_from_T20_s'],*info])
    def versions(x):
        wet=signal.fftconvolve(x,h)[:len(x)]
        print('tail vs input dB',20*np.log10(np.linalg.norm(wet)/np.linalg.norm(x)))
        return [x,x+wet,x+wet*db(6)]
    save('BI-cabin-R1.wav',versions(first)+versions(all3))
    # A short cut with silent space for hearing the decay, not a shutdown simulation.
    probe=all3[:rate*3].copy()
    probe[-240:]*=np.linspace(1,0,240)
    save('BI-decay-test.wav',versions(np.r_[probe,np.zeros(rate)]))
