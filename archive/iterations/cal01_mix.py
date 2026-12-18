"""CAL-01 context check. Offline comparison with identical source clocks and weather."""
import csv
import json
import xml.etree.ElementTree as ET

import numpy as np
from scipy import signal
from scipy.io import wavfile

import cal01_library as lib
import cal01_jet as jet
import door01_demo as door
from cal01 import R, OUT, bands, total, b

M = jet.m
P = jet.PROJECT
DEST = OUT/"mix"
ORDER = "ACD"
INTAKE = ("motor_attenuation_5","motor_attenuation_6")
CASES = [
    ("taxi",55,10,90,False),
    ("rain",55,10,90,True),
    ("ramp",None,27.5,45,False),
    ("rear",100,27.5,0,False),
    ("quarter",100,27.5,45,False),
    ("far",100,90,45,False),
]


def controls():
    stage = ET.parse(P/"Stage/sound.xml")
    for side,heading in (("intake","0"),("exhaust","180")):
        rows = stage.findall(f".//Sound[@CustomSuffix='motor_{side}']")
        assert len(rows)==3 and all(n.get("ConeHeading")==heading for n in rows)
    wind = stage.find(".//Sound[@FileName='t154_s_wind']")
    rain = stage.find(".//Sound[@FileName='t154_s_new_snds_rain_outside_l']")
    assert wind.find("VolumeCurve").get("LocalVar")=="T154SND_wind_G"
    assert rain.get("SimVar")=="AMBIENT PRECIP RATE"
    assert float(rain.find("Range").get("LowerBound"))==.05
    inputs = {}
    for obj in stage.iter():
        for attr in ("LocalVar","SimVar"):
            val = obj.get(attr)
            if val and any(x in val.lower() for x in
                           ("wind","speed","precip","ambient","altitude","pressure","mach",
                            "temperature","surface","velocity","density","door","humidity")):
                inputs.setdefault(val,set()).add(obj.tag)
    (DEST/"inputs.json").write_text(json.dumps({k:sorted(v) for k,v in sorted(inputs.items())},indent=2))


def voices(actual=None):
    from cal01_d import BACKUP, BASE, generate
    actors = {n.get("ID"):n for n in ET.parse(P/M.AM_REL).iter("Sound")}
    events = ET.parse(P/M.EV_REL)
    active = P/M.ATT_REL
    original = active if lib.sha(active)==BASE else BACKUP
    assert lib.sha(original)==BASE
    profiles = lib.nodes(original)
    if actual is None and original==BACKUP:
        assert active.read_bytes()==generate(original.read_bytes())
        actual = active
    approved = lib.nodes(actual) if actual is not None else None
    candidate = approved or lib.nodes(lib.OUT/"candidate-C"/M.ATT_REL)
    result = []
    for i in (1,2,3):
        for side in ("exhaust","intake"):
            event = events.find(f".//Event[@Name='{M.PREFIX}{i}_combustion_motor_{side}']")
            for action in event.findall("./ChildrenList/Action"):
                node = actors[M.ref(action,"Target").get("ID")]
                k = M.ref(node,"Attenuation").get("Name")
                ignition = node.get("Name")==f"m6_e{i}_body"
                if ignition:
                    assert k=="motor_attenuation_0"
                    src = node.find(".//AudioFileSource")
                    pcm = M.source_pcm(P/M.ORIG_REL/src.findtext("AudioFile"))
                    lo,hi = [round(R*float(M.property_value(src,key))) for key in ("LoopBegin","LoopEnd")]
                    pcm = pcm[lo:hi]
                    n2, = [c for c in node.iter("RTPC") if M.ref(c,"ControlInput").get("Name")==f"SIMVAR_TURB_ENG_N2_{i}"]
                    rtpc = {"Volume":M.curve_points(n2.find(".//Curve")),"Pitch":([0,120],[0,0])}
                else:
                    file,rtpc = M.sound_parameters(node,i)
                    pcm = M.source_pcm(P/M.ORIG_REL/file)
                    assert k in (INTAKE if side=="intake" else lib.EXHAUST)
                def xy(profile,key):
                    return M.curve_points(profile.find(f".//Curve[@Name='{key}']"))
                at = profiles[k]
                cone = [0,360,0] if ignition else [float(M.property_value(at,f)) for f in
                        ("ConeInnerAngle","ConeOuterAngle","ConeAttenuation")]
                # D replaces distance on both sides. The cones and spread stay independent.
                trial_c = at if side=="intake" else candidate[k]
                trial_d = approved[k] if approved else (at if ignition else candidate[lib.EXHAUST[0]])
                curves = [xy(n,"VolumeDry") for n in (at,trial_c,trial_d)]
                result.append((i,side,pcm,rtpc,curves,cone,
                               [float(M.property_value(node,p,"0")) for p in ("Volume","Pitch")],
                               xy(at,"Spread"),xy(at,"LowPassFilter")))
    assert len(result)==35
    return result


def weather(t):
    def src(name,sha):
        sr,x = b.media.read(b.SDK/(name+".wav"),sha)
        assert sr==44100
        return signal.resample_poly(x,160,147)[:len(t)]
    # Scenario controls only. Stage's rain threshold is crossed, master_cut is 0.
    y = src("t154_s_new_snds_rain_outside_l","9c333ff6b17e")+.35*src("t154_s_wind","a92911e78a3b")
    return y[:,None]*np.ones(2)/np.sqrt(2)


def scene(layers,rpm,r,angle,wet):
    xyz = jet.geometry()
    eye = jet.position(r,angle)
    dist,theta = jet.angles(xyz,eye)
    t = np.arange(4*R)/R
    n2 = np.full_like(t,rpm) if rpm else 72+28*b.ramp(t-.35,3.2)
    env = weather(t) if wet else np.zeros((len(t),2))
    out = np.zeros((3,2,len(t),2))
    for i,side,pcm,rtpc,curves,cone,base,spread,lpf in layers:
        j = i-1
        d = dist[j]
        assert np.interp(d,*lpf)==0
        vol = np.interp(n2,*rtpc["Volume"])+base[0]
        if max(vol)<-90:
            continue
        rate = 2**((np.interp(n2,*rtpc["Pitch"])+base[1])/1200)
        clock = np.cumsum(rate)-rate
        wave = M.baked_loop(pcm,clock,1,M.ENGINE_PHASE_OFFSET[i])*M.gain(vol)
        # Relative propagation time, static listener, no extra distance multiplier.
        delay = (d-min(dist))/343
        wave = np.interp(t-delay,t,wave,left=0)
        az = np.deg2rad(angle)
        x = np.dot(xyz[j]-eye,[np.cos(az),0,np.sin(az)])/d
        pan = np.pi/4*(1+x*(1-np.interp(d,*spread)/100))
        off = theta[j] if side=="exhaust" else 180-theta[j]
        inner,outer,floor = cone
        direct = 1-np.clip((2*off-inner)/(outer-inner),0,1)*(1-M.gain(floor))
        levels = M.gain(np.array([np.interp(d,*xy) for xy in curves]))
        stereo = wave[:,None]*[np.cos(pan),np.sin(pan)]*direct
        out[:,int(side=="intake")] += levels[:,None,None]*stereo
    # Same band limit on the combined signal and all diagnostic taps.
    y = np.concatenate((out,np.broadcast_to(env,(3,1,*env.shape))),axis=1)
    return signal.sosfilt(signal.butter(4,25,"highpass",fs=R,output="sos"),y,axis=2)


def metrics(x):
    v = x.sum(axis=0)
    spectra = [bands(y) for y in [*x,v]]
    mix = spectra[-1]
    return [door.measure_lufs(v),*(total(q) for q in spectra),total(spectra[1])-total(spectra[0]),
            np.mean(mix[5:8])-np.mean(mix[2:5]),b.db(v[:,0])-b.db(v[:,1])]


def matched(mix):
    # Separate diagnostic only. The main render retains absolute level differences.
    pairs = mix[[7,8,13,14,16,17]]
    loud = np.array([door.measure_lufs(y) for y in pairs])
    pairs = pairs*b.gain(-24-loud)[:,None,None]
    pairs *= min(1.,b.gain(-4)/np.max(abs(pairs)))
    path = DEST/"CAL-01-TIMBRE-CD.wav"
    wavfile.write(path,R,np.rint(np.vstack(pairs)*32767).astype("<i2"))
    rate,y = wavfile.read(path)
    assert rate==R and y.shape==(24*R,2)
    check = [door.measure_lufs(x/32768.) for x in np.split(y,6)]
    assert np.ptp(check)<.21
    print("matched LUFS",check,lib.sha(path))


def main(actual=None):
    DEST.mkdir(exist_ok=True,parents=True)
    controls()
    layers = voices(actual)
    audio = []
    rows = [["scene","variant","LUFS","exhaust_A","intake_A","weather_A","mix_A",
             "intake_minus_exhaust","mean_1_4k_minus_125_500","L_minus_R"]]
    for key,rpm,r,angle,wet in CASES:
        scene_data = scene(layers,rpm,r,angle,wet)
        assert np.array_equal(scene_data[0,1],scene_data[1,1])
        assert np.array_equal(scene_data[1,0],scene_data[2,0])
        if key=="taxi":
            dry = scene_data[:,:2].copy()
        if key=="rain":
            assert np.array_equal(dry,scene_data[:,:2]) and np.any(scene_data[:,2])
        for label,x in zip(ORDER,scene_data):
            values = metrics(x[:,R//4:-R//4])
            rows.append([key,label,*np.round(values,2)])
            audio.append(x.sum(axis=0))
            print(key,label,round(values[0],1),round(values[5],1))
    mix = np.array(audio)
    fade = np.sin(np.linspace(0,np.pi/2,R//7))**2
    mix[:,:len(fade)] *= fade[:,None]
    mix[:,-len(fade):] *= fade[::-1,None]
    matched(mix)
    scale = b.gain(-4)/np.max(abs(mix))
    path = DEST/"CAL-01-MIX.wav"
    wavfile.write(path,R,np.rint(np.vstack(mix)*scale*32767).astype("<i2"))
    rate,y = wavfile.read(path)
    assert rate==R and y.shape==(72*R,2) and abs(y).max()<32767
    with (DEST/"mix.csv").open("w",encoding="utf-8-sig",newline="") as fp:
        csv.writer(fp,delimiter=";").writerows(rows)
    print(lib.sha(path),20*np.log10(scale))


if __name__=="__main__":
    main()
