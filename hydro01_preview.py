"""HYDRO-01 local audition. Scripted inputs, no writes into Wwise or DEV."""
from pathlib import Path
import hashlib
import json

import numpy as np
from scipy import signal
from scipy.io import wavfile

import mech_listen as mech
from cal01_curves import attenuation

ROOT = Path(__file__).resolve().parent
OUT = ROOT / ".astra/hydro01"
R = 48000
TAU = np.pi * 2
PUMPS = [(-.8, -.45, -13.65), (.8, -.45, -13.65)]
NOSE = (0, -1.6, 15.66)
# Port, belly and starboard skin intersections at the estimated pump station.
SKIN = np.array([[-1.065,-.45,-13.65],[0,-1.001,-13.65],[1.065,-.45,-13.65]])
MASTER = 1.7544391281762208  # Fixed from the accepted 84 s render.


def exterior_db(eye, pos):
    # Distance to the compartment surface, not the pump shaft or aircraft datum.
    d = np.min(np.linalg.norm(SKIN-eye,axis=1))
    # Effective radiator depth 0.7 m, reference ear clearance 0.3 m.
    loss = -attenuation("outlet",d)
    # Preserve the approved far-side trim, mirrored on the right.
    opposite = np.clip(-np.sign(pos[0])*eye[0]/1.065,0,1)
    return 3 - loss - 2.085925*opposite


def gain(db):
    return 10 ** (db / 20)


def level(y):
    return 10 * np.log10(np.mean(y ** 2) + 1e-20)


def ramp(t, duration):
    return .5 - .5 * np.cos(np.pi * np.clip(t / duration, 0, 1))


def band(y, lo, hi):
    sos = signal.butter(2, [lo, hi], btype="bandpass", fs=R, output="sos")
    return signal.sosfilt(sos, y)


def pump(t, unit, load, rng):
    # Illustrative slip/ripple model. Neither rpm nor piston count is measured.
    age = t[-1] - t
    speed = (.13 + .87 * ramp(t, .55)) * (.11 + .89 * ramp(age, 1.05))
    jitter = band(rng.normal(size=len(t)), 1, 13)
    shaft = (96 - .75 * unit - 2.15 * load + .09 * jitter / jitter.std()) * speed
    phase = TAU * np.cumsum(shaft) / R + unit
    ripple = 9 * phase + .11 * np.sin(2 * phase)
    body = .41 * np.sin(phase) + .21 * np.sin(2 * phase + .4)
    pulse = 1 + (.15 + .21 * load) * np.sin(phase) + .06 * np.sin(np.pi*t)
    whine = (.57 * np.sin(ripple) + (.17 + .17*load)*np.sin(2*ripple)
             + (.06 + .11*load)*np.sin(3*ripple + 1.2))
    noise = rng.normal(size=len(t))
    flow = band(noise, 550, 2650) + 1.6 * band(noise, 110, 340)
    hum = (.07*np.sin(TAU*400*t + unit) + .12*np.sin(TAU*800*t + unit))
    motor = body + pulse * (whine * (.65 + .35*load) + flow * (.58 + .53*load))
    return (motor * speed ** 1.25 + hum*ramp(age-1, .05)) * ramp(t,.045)*ramp(age,.2)


def spatial(y, pos, eye, yaw, outside=False):
    dx, dy, dz = np.subtract(pos, eye)
    d = np.linalg.norm([dx, dy, dz])
    az = np.deg2rad(yaw)
    side = (dx*np.cos(az) - dz*np.sin(az)) / d
    spread = .18 if outside else np.interp(d, [2, 6, 32], [.28, .42, .83])
    angle = np.pi/4 * (1 + side*(1-spread))
    db = (exterior_db(eye, pos) if outside else
          np.interp(d, [0, 4, 12, 20, 32, 40], [0, 0, -7, -13, -22, -28]))
    cutoff = 6900 if outside else np.interp(d,[2,5,14,32],[4200,2800,1100,430])
    z = band(y, 38, cutoff) * gain(db)
    return z[:,None] * [np.cos(angle), np.sin(angle)]


def pumps(seconds, eye, yaw, events, outside=False):
    out = np.zeros((seconds*R, 2))
    for unit, start, end, demands in events:
        a, b = round(start*R), round(end*R)
        t = np.arange(b-a)/R
        load = 1-ramp(t-1.05,.55)
        for on, off in demands:
            load = np.maximum(load, ramp(t+start-on,.16)*ramp(off-t-start,.32))
        y = pump(t,unit,load,np.random.default_rng(4610+unit))
        out[a:b] += spatial(y * gain(-17), PUMPS[unit], eye, yaw, outside)
    return out


def controls(pressure, angle, ground, gs2, hz=30):
    # Offline inputs: normalized brake pressure and actual wheel angle in degrees.
    armed = False
    last = -hz
    brake = np.zeros(len(pressure), bool)
    for k,p in enumerate(pressure):
        if p < .09:
            armed = True
        if armed and p >= .25:
            brake[k] = p-pressure[max(0,k-round(hz*.1))] > .2 and k-last > .35*hz
            if brake[k]:
                last = k
            armed = False
    rate = np.abs(np.diff(angle, prepend=angle[0]))*hz
    return brake, ground & gs2 & (rate > 1.5)


def taxi(eye, yaw):
    hz = 30
    f = np.arange(10*hz)/hz
    angle = 24*(ramp(f-1,1.6)-ramp(f-3.4,1.35))
    pressure = np.interp(f,[0,5.2,5.3,6.6,6.9,7.6,7.7,9],[0,0,.8,.8,0,0,.63,0])
    brake, turn = controls(pressure, angle, True, True)
    assert brake.sum()==2 and not turn[81:100].any()
    assert not controls(pressure,angle,False,True)[1].any()
    assert not controls(pressure,angle,True,False)[1].any()
    for p in (np.ones_like(f), f/10):
        assert not controls(p,angle,True,True)[0].any()
    out = pumps(10,eye,yaw,[(0,.15,9.9,[(1,2.6),(3.4,4.75)])])
    t = np.arange(len(out))/R
    active = signal.sosfilt(signal.butter(2,9,fs=R,output="sos"),np.repeat(turn,R//hz)*1.)
    rng = np.random.default_rng(154)
    y = band(rng.normal(size=len(t)), 74, 360)
    y += .055*np.sin(TAU*127*t + 1.5*np.sin(TAU*3*t))
    out += spatial(y*active*gain(-21),NOSE,eye,yaw)
    for k in np.flatnonzero(brake):
        a = k*R//hz
        u = np.arange(round(.34*R))/R
        hiss = band(rng.normal(size=len(u)),540,4900)
        hiss *= ramp(u,.012)*np.exp(-u/.079)*ramp(u[-1]-u,.04)
        out[a:a+len(u)] += spatial(hiss*gain(-19), (0,-.55,19),eye,yaw)
    return out


def main():
    cameras = json.loads((OUT.parent/"space04/geometry.json").read_text())["cameras"]
    cap = cameras["Captain"]["xyz_m"]
    mech.SEATS["captain"] = cap
    proj = mech.demo.DoorWwiseProject(ROOT/"Wwise03-DOOR02")
    cycle = mech.render(proj,"captain")
    wing = mech.render(proj,"wing")[R:12*R].copy()
    wing += pumps(11,mech.SEATS["wing"],0,[(0,.1,10.95,[(1,9.33)])])
    rear = (0,.76,-9.6)
    pair = [(0,.25,8,[(3,4.75)]),(1,5,12.7,[(9,10.8)])]
    aft = pumps(13,rear,0,pair)
    cab = pumps(13,cap,0,pair)
    distances = (.3,2,5,10)
    samples = [pumps(13,SKIN[0]-[d,0,0],90,pair,True) for d in distances]
    apron = samples[0]
    for d,clip in zip(distances,samples):
        diff = level(clip)-level(apron)
        assert abs(diff + 20*np.log10(d+.7)) < .001
        assert abs(exterior_db(SKIN[0]-[d,0,0],PUMPS[0])
                   - exterior_db(SKIN[2]+[d,0,0],PUMPS[1])) < .001
        print(d,round(diff,2))
    comparison = np.vstack(samples)*MASTER
    assert np.max(abs(comparison)) < 1
    wavfile.write(OUT/"HYDRO-01-distance.wav",R,np.rint(comparison*32767).astype("<i2"))
    assert level(apron)>level(aft)>level(cab)+18
    assert level(aft[R:4*R,0])>level(aft[R:4*R,1])+.8
    assert level(aft[9*R:11*R,1])>level(aft[9*R:11*R,0])+.8
    # Retain MECH travel and final lock. Add only short release and line noise.
    gear = cycle[12*R:].copy()
    rng = np.random.default_rng(210)
    for a in (R,13*R):
        t = np.arange(10*R)/R
        noise = rng.normal(size=len(t))
        oil = band(noise,170,1400)*ramp(t,.25)*ramp(10-t,.32)
        click = (band(noise,850,3600)+.16*np.sin(TAU*685*t))*np.exp(-t/.033)*ramp(t,.002)
        gear[a:a+len(t)] += spatial(gain(-25)*oil+gain(-14)*click,NOSE,cap,0)
    clips = [("rear",aft),("outside_left",apron),("captain",cab),
             ("taxi",taxi(cap,0)),("wing",wing),("gear",gear)]
    track = np.vstack([y for _,y in clips])
    track *= MASTER
    assert np.isfinite(track).all() and np.max(abs(track)) < 1
    path = OUT/"HYDRO-01.wav"
    wavfile.write(path,R,np.rint(track*32767).astype("<i2"))
    rate,s = wavfile.read(path)
    assert rate==R and s.shape==(84*R,2) and np.max(np.abs(s))<32767
    a = 0
    for name,y in clips:
        b = a + len(y)
        print(name,a//R,b//R,round(level(s[a:b]/32768.),2))
        assert np.max(np.abs(s[a]))<5 and np.max(np.abs(s[b-1]))<5
        a = b
    print(hashlib.sha256(path.read_bytes()).hexdigest())


if __name__ == "__main__":
    main()
