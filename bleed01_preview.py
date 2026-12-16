"""BLEED-01. Local scripted listening sequence. No package or Wwise writes."""
import hashlib
import json
from pathlib import Path

import numpy as np
from scipy import signal
from scipy.io import wavfile

import space04_media as media
from space04_preview import gains

ROOT = Path(__file__).resolve().parent
OUT = ROOT / ".astra/bleed01"
R = 48000
SDK = ROOT / "Tu154M-v0.5.5-Full/SDK-Dev/SDKProject/PackageSources/Audio"
CAM = json.loads((media.OUT / "geometry.json").read_text())["cameras"]
TAU = np.pi * 2


def gain(db):
    return 10 ** (db/20)


def db(y):
    return 10*np.log10(np.mean(y.astype(float)**2)+1e-20)


def ramp(t, duration):
    return .5-.5*np.cos(np.pi*np.clip(t/duration, 0, 1))


def band(x, lo, hi, target):
    sos = signal.butter(3, (lo, hi), btype="bandpass", fs=R, output="sos")
    y = signal.sosfilt(sos, x)
    return y*gain(target-db(y))


def air_recording():
    rate, x = media.read(SDK/"t154_s_air_noise.wav", "9ddbf9748837")
    assert rate == 44100
    y = signal.resample_poly(x,160,147)
    # Circular overlap for the long cockpit pass.
    n = R//2
    a = TAU/4*np.linspace(0,1,n)
    y[-n:] = y[-n:]*np.cos(a)+y[:n]*np.sin(a)
    return y[n:]


class Scene:
    def __init__(self, seconds, eye, yaw=0, seed=154):
        self.t = np.arange(seconds*R)/R
        self.eye = np.array(eye)
        self.yaw = np.deg2rad(yaw)
        self.rng = np.random.default_rng(seed)
        self.mix = np.zeros((len(self.t),2))

    def gate(self, a, b, up=.25, down=.25):
        return ramp(self.t-a,up)*ramp(b-self.t,down)

    def noise(self, lo, hi, target):
        return band(self.rng.normal(size=len(self.t)),lo,hi,target)

    def put(self, y, xyz, spread=.6, reach=1.5):
        x, v, z = np.subtract(xyz,self.eye)
        d = np.linalg.norm([x,v,z])
        side = (x*np.cos(self.yaw)-z*np.sin(self.yaw))/d
        angle = np.pi/4*(1+side*(1-spread))
        self.mix += y[:,None]*[np.cos(angle),np.sin(angle)]*min(1,reach/d)

    def electric(self, ac, fans):
        for k in ("low","v1","v2",*fans):
            rate, x = media.read(media.PROJECT/media.wav(k))
            assert rate == R
            env = fans.get(k,ac)
            self.mix += (np.resize(x,len(self.t))*env)[:,None]*gains(k,self.eye,self.yaw)
        for i in (-1,1):
            # Separate avionics airflow hypothesis, not a second DV-3 trigger.
            buzz = self.noise(800,2500,-38) + self.noise(390,410,-43)
            buzz += .003*np.sin(TAU*400*self.t+i)
            self.put(buzz*ac,(i*.56,.38,20.13),.44)

    def ducts(self, raw, flow, power, cabin=False):
        # Two decorrelated branches of the stock recording. No extra full-band loop.
        for i in (-1,1):
            x = np.resize(np.roll(raw,i*R*4),len(self.t))
            low = band(x,100,600,-25 if cabin else -26)
            high = band(x,520,2800,-32)
            rush = self.noise(780,4800,-36)
            y = flow*(low*(.91+.25*power)+high*(.82+.48*power)+rush*(.6+power))
            self.put(y,(i*.92,-.22,18.95) if not cabin else (i*1.1,-.28,-2.5),
                     .71,8 if cabin else 2)
            if cabin:
                for z in (12,5,-2,-8):
                    jet = self.noise(370,6500,-29)+self.noise(1400,5400,-35)
                    self.put(jet*flow*(.92+.19*power),(i*1.28,1.29,z),.38,2.4)

    def vents(self, flow, glass, feet):
        for i, valve in zip((-1,1),glass):
            jet = self.noise(1500,6000,-24)+self.noise(2420,2690,-32)
            phase = TAU*np.cumsum(2540+95*valve+26*flow+4*np.sin(self.t*5+i))/R
            jet += .006*np.sin(phase)
            self.put(jet*flow*valve,(i*.89,.80,20.02),.18)
            self.put(self.noise(230,1800,-30)*flow*feet,(i*.48,-.17,20.04),.41)

    def finish(self):
        return self.mix*self.gate(0,self.t[-1],.13,.22)[:,None]


def cockpit(raw, seat):
    cam = CAM[seat]
    main = seat == "Captain"
    s = Scene(36 if main else 9,cam["xyz_m"],cam["pitch_bank_heading_deg"][2])
    t = s.t
    if main:
        ac = s.gate(.25,36,1.1,.7)
        apu = s.gate(5,20,4,1.55)
        engines = s.gate(19.65,34,4,2)
        power = s.gate(25,31,2,2)
        # The dip comes from a temporary loss of flow, never a source-change trigger.
        flow = np.maximum(apu,engines)*(.95+.22*power+.018*np.sin(2*t))
        fans = {"f1":s.gate(2,5.6,.4,.6)}
        glass = (s.gate(10,16,.68,.7),s.gate(12,16,.68,.7))
        feet = s.gate(14,18,.5,.5)
        assert not flow[t<5].any() and flow[round(19.9*R)] < .04
    else:
        ac = np.ones_like(t)
        flow = ac*.94
        power = ac*0
        fans = {"f2" if seat=="First Officer" else "f3":s.gate(1,4,.4,.55)}
        glass = (s.gate(6,8.7),s.gate(4,8.7))
        feet = s.gate(5,8)
    s.electric(ac,fans)
    s.ducts(raw,flow,power)
    s.vents(flow,glass,feet)
    return s.finish()


def passenger(raw,z):
    s = Scene(7,(-.63,.76,z))
    s.ducts(raw,np.ones_like(s.t),.25,True)
    return s.finish()


MASTER = 1.6274748009864386  # Same gain as the accepted 92 s mix.


def outlet_gain(distance):
    return 1 / max(1., distance + .7)


def outside():
    # Listener in front of the wing facing aft. Physical left is on the right.
    s = Scene(17,(0,-2.6,2.2),180)
    t = s.t
    examples = []
    for i, start, stop in [(-1,.35,12),(1,4.7,16.9)]:
        flow = s.gate(start,stop,3.8,2.35)
        speed = s.gate(start,stop+.1,4.4,2.65)
        f = (4230+i*88)*(1+.002*np.sin(6*t+i))*(.48+.52*speed)
        phase = TAU*np.cumsum(f)/R
        whistle = .013*np.sin(phase)+.004*np.sin(1.59*phase)
        whistle += s.noise(3000,7900,-32)+s.noise(3910+88*i,4440+88*i,-34)
        dump = s.noise(180,1400,-26)+s.noise(850,6400,-24)
        # Both layers radiate through the underside outlet. Keep distinct spread.
        outlet = np.array([i*3,-1.49,0])
        distance = np.linalg.norm(s.eye-outlet)
        attenuation = outlet_gain(distance)
        turbine, exhaust = whistle*speed**2, dump*flow
        # Retain the approved single-side levels at 30 cm from each outlet.
        turbine *= 3.8/np.linalg.norm([3,1.5,2.2])
        exhaust *= 3.8/np.linalg.norm([3,1.11,2.2])
        s.put(turbine,outlet,.28,distance*attenuation)
        s.put(exhaust,outlet,.44,distance*attenuation)
        if i == -1:
            # Isolated port outlet directly overhead, identical steady-state excerpt.
            ref = (turbine+exhaust)[5*R:10*R]
            edge = s.gate(0,5,.12,.18)[:len(ref)]
            stereo = (ref*edge)[:,None]*np.ones(2)/np.sqrt(2)
            for d in (.3,2,5,10):
                examples.append(stereo*outlet_gain(d))
    print("Outlet distance, gain dB",distance,20*np.log10(attenuation))
    return s.finish(), np.vstack(examples)


def main():
    OUT.mkdir(exist_ok=True,parents=True)
    raw = air_recording()
    clips = [cockpit(raw,k) for k in ("Captain","First Officer","Flight Engineer")]
    exterior, demo = outside()
    clips += [passenger(raw,z) for z in (12,-2,-8)] + [exterior]
    track = np.vstack(clips)
    assert track.shape==(92*R,2) and np.isfinite(track).all()
    track *= MASTER
    demo *= MASTER
    assert np.max(abs(demo)) < 1 and np.max(abs(track)) < 1
    comparison = OUT/"BLEED-01-distance.wav"
    wavfile.write(comparison,R,np.rint(demo*32767).astype("<i2"))
    rate, pcm = wavfile.read(comparison)
    assert rate == R and pcm.shape == (20*R,2)
    levels = [db(y) for y in np.split(pcm,4)]
    np.testing.assert_allclose(np.subtract(levels,levels[0]),[0,-8.627,-15.117,-20.588],atol=.002)
    print(comparison.name,hashlib.sha256(comparison.read_bytes()).hexdigest())
    path = OUT/"BLEED-01.wav"
    wavfile.write(path,R,np.rint(track*32767).astype("<i2"))
    rate, x = wavfile.read(path)
    assert rate==R and x.shape==track.shape and abs(x).max()<32767
    x = x/32768.
    def section(a,b):
        return x[round(a*R):round(b*R)]
    def tilt(a,b):
        y = section(a,b)
        return db(y[:,0])-db(y[:,1])
    for a,b in zip([0,36,45,54,61,68,75],[36,45,54,61,68,75,92]):
        assert not x[a*R].any() and not x[b*R-1].any()
        print(a,b,round(db(section(a,b)),2))
    print("L-R", [round(tilt(a,b),2) for a,b in [(11,12),(49.5,50.5),(78,79),(88,89)]])
    print("RMS", [round(db(section(a,b)),2) for a,b in
                  [(1.4,2),(9,10),(13,14),(18,18.5),(19.75,20.25),(24,25),(27,29)]])
    assert tilt(11,12)>1 and tilt(49.5,50.5)>1
    assert tilt(78,79)<-3 and tilt(88,89)>3
    assert db(section(19.75,20.25)) < db(section(18,18.5))-2
    assert db(section(27,29)) > db(section(24,25))+1
    assert db(section(13,14)) > db(section(9,10))+2
    print(hashlib.sha256(path.read_bytes()).hexdigest())


if __name__ == "__main__":
    main()
