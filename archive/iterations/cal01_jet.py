"""CAL-01 external takeoff, static isolated jet mix. No bank writes."""
import csv
import hashlib
import re
import xml.etree.ElementTree as ET

import numpy as np
from scipy import signal
from scipy.io import wavfile

import motor02_check as m
from space04_geometry import COMMON
from cal01 import OUT, R, F, bands
from cal01_curves import jet_level as radial

PROJECT = m.ROOT/"Wwise03-DOOR02"
DEST = OUT/"jet"
WEIGHTS = np.array([4,11,21,24,17,11,7,3,2])/100
RANGES = [1,2,3,5,10,15,20,25,27.5,30,40,50,75,100,150,200]
ORIGIN = np.array([0.,.8,-18.2])


def geometry():
    cfg = (COMMON/"config/engines.cfg").read_text(errors="replace")
    xyz = []
    for i in range(3):
        line = re.search(rf"(?im)^Engine\.{i}\s*=\s*([^;\r\n]+)",cfg)[1]
        z,x,y = map(float,line.split(",")[:3])
        xyz.append([x,y,z])
    return np.array(xyz)*.3048


def position(r,angle):
    a = np.deg2rad(angle)
    return ORIGIN+r*np.array([np.sin(a),0,-np.cos(a)])


def angles(xyz,eye):
    delta = eye-xyz
    r = np.linalg.norm(delta,axis=1)
    return r,np.rad2deg(np.arctan2(np.linalg.norm(delta[:,:2],axis=1),-delta[:,2]))


def polar(r,angle):
    a = np.asarray(angle)[...,None]
    sigma = np.where(a<40,18.,35*(F/250)**(-.12))
    # Taper axial shadow smoothly to zero at 40 deg, no artificial peak plateau.
    shadow = np.cos(np.pi/2*np.minimum(a/40,1))**2
    lobes = np.exp(-.5*((a-40)/sigma)**2)*(1-.75*shadow)
    lobes = np.maximum(lobes,.03)
    near = 16/(np.asarray(r)[...,None]**2+16)
    return near+(1-near)*lobes


def field(xyz,eye):
    r,a = angles(xyz,eye)
    energy = WEIGHTS*polar(r,a)*10**(radial(r)[:,None]/10)
    return energy


def level(p):
    return 10*np.log10(np.sum(p))


def sources():
    from cal01_d import APPROVED, BACKUP, BASE
    am = {n.get("ID"):n for n in ET.parse(PROJECT/m.AM_REL).iter("Sound")}
    # Keep the pre-D reference for the historical A/B comparison.
    path = PROJECT/m.ATT_REL
    if hashlib.sha256(path.read_bytes()).hexdigest()==APPROVED:
        path = BACKUP
    assert hashlib.sha256(path.read_bytes()).hexdigest()==BASE
    att = {n.get("ID"):n for n in ET.parse(path).iter("Attenuation")}
    events = ET.parse(PROJECT/m.EV_REL)
    voices = []
    for idx in (1,2,3):
        event = events.find(f".//Event[@Name='{m.PREFIX}{idx}_combustion_motor_exhaust']")
        for action in event.findall("./ChildrenList/Action"):
            obj = am[m.ref(action,"Target").get("ID")]
            if obj.get("Name")==f"m6_e{idx}_body":
                # Ignition body muted above 70% N2.
                from motor06_pcm import BODY_VOLUME
                assert np.interp(100,*zip(*BODY_VOLUME))<=-190
                continue
            file,curves = m.sound_parameters(obj,idx)
            node = att[m.ref(obj,"Attenuation").get("ID")]
            dist,loss = m.curve_points(node.find("./CurveUsageInfoList/VolumeDryUsage/CurveUsageInfo/Curve"))
            cone = [float(m.property_value(node,k)) for k in
                    ("ConeInnerAngle","ConeOuterAngle","ConeAttenuation")]
            def at(k):
                return float(m.property_value(obj,k,"0"))+np.interp(100,*curves[k])
            pcm = m.source_pcm(PROJECT/m.ORIG_REL/file)
            wave = m.baked_loop(pcm,np.arange(6*R),2**(at("Pitch")/1200),m.ENGINE_PHASE_OFFSET[idx])
            voices.append((idx-1,dist,loss,cone,wave*m.gain(at("Volume"))))
    assert [sum(v[0]==j for v in voices) for j in range(3)]==[5,4,5]
    return voices


def current(voices,xyz,eye):
    r,a = angles(xyz,eye)
    tracks = np.zeros((3,6*R))
    for j,d,l,(inner,outer,floor),wave in voices:
        frac = np.clip((2*a[j]-inner)/(outer-inner),0,1)
        tracks[j] += wave*m.gain(np.interp(r[j],d,l))*(1-frac*(1-m.gain(floor)))
    return tracks


def power(x):
    return np.mean(x*x,axis=1)


def write(name,rows):
    with (DEST/name).open("w",encoding="utf-8-sig",newline="") as fp:
        csv.writer(fp,delimiter=";").writerows(rows)


def chart(rows):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    x = np.array(rows[1:])
    fig,axes = plt.subplots(1,2,figsize=(12,5.6))
    fig.subplots_adjust(left=.075,right=.975,bottom=.22,top=.79,wspace=.27)
    fig.suptitle("Ту-154М   /   Выхлоп трёх двигателей на взлётном режиме",fontsize=16,y=.95)
    a,c = axes
    z = x[x[:,1]==45]
    for k,color,title in [(7,"#596881","A · кривые WWU"),(8,"#007c76","B · модель")]:
        a.semilogx(z[:,0],z[:,k],".-",lw=2,color=color,label=title)
    a.set_xticks([1,3,5,10,25,50,100,200],["1","3","5","10","25","50","100","200"])
    a.set(xlabel="Расстояние от центра E2, м",ylabel="дБ относительно 27,5 м при 45°",title="Дальность в секторе 45°")
    for r,color in [(27.5,"#af5714"),(50,"#596881"),(100,"#007c76")]:
        z = x[(x[:,0]==r)&(x[:,1]<=120)]
        c.plot(z[:,1],z[:,5]-max(z[:,5]),lw=2,color=color,label=f"{r:g} м")
    c.axvspan(35,45,color="#00a288",alpha=.1)
    c.set(xlabel="Угол от оси назад, °",ylabel="дБ относительно максимума на дуге",title="Направленность модели B")
    for ax in axes:
        ax.grid(alpha=.22)
        ax.legend(frameon=False)
    fig.text(.075,.06,"Расчёт без отражений и экранирования. Интервал 1–5 м условный. За 100 м — экстраполяция.",fontsize=10)
    fig.savefig(DEST/"CAL-01-JET.png",dpi=155)
    plt.close(fig)


def main():
    DEST.mkdir(parents=True,exist_ok=True)
    xyz = geometry()
    print("engine proxies",xyz.round(3))
    voices = sources()
    base = position(27.5,45)
    raw = current(voices,xyz,base)
    norm = level(power(raw))
    anchor = level(field(xyz,base))
    print("anchor",anchor,"N2 100. Radii",sorted(set(max(d[l==0]) for _,d,l,_,_ in voices)))
    rows = [["m","deg","E1","E2","E3","sum_SPL_model","sum_minus_loudest",
             "A_relative","B_relative","B_minus_A",*[str(f)+" Hz" for f in F]]]
    # Use the covariance of the active layers per engine, incoherent between engines.
    groups = [[v for v in voices if v[0]==j] for j in range(3)]
    cov = [np.cov([v[-1] for v in group],bias=True) for group in groups]
    def original(eye):
        r,a = angles(xyz,eye)
        total = 0.
        for j,g in enumerate(groups):
            w = np.array([m.gain(np.interp(r[j],d,l))*(1-np.clip((2*a[j]-i)/(o-i),0,1)
                         *(1-m.gain(f))) for _,d,l,(i,o,f),_ in g])
            total += w@cov[j]@w
        return level(total)-norm
    assert abs(original(base))<.01
    for d in RANGES:
        for deg in range(121 if d>=25 else 91):
            eye = position(d,deg)
            p = field(xyz,eye)
            single = 10*np.log10(p.sum(axis=1))
            full = level(p)
            old = original(eye)
            new = full-anchor
            rows.append([d,deg,*np.round([*single,full,full-single.max(),old,new,new-old,
                                         *10*np.log10(p.sum(axis=0))],3)])
            assert 0<=full-single.max()<=10*np.log10(3)+1e-8
        subset = [v for v in rows[1:] if v[0]==d]
        print(d,"m, 45 deg",subset[45][5:10],"max angle",max(subset,key=lambda v:v[5])[1])
    write("field.csv",rows)
    chart(rows)
    assert np.argmax(polar(50,np.arange(181))@WEIGHTS)==40
    assert np.allclose(level(field(xyz,position(50,-45))),level(field(xyz,position(50,45))))
    assert np.allclose(WEIGHTS.sum(),1)
    assert np.all(np.diff(radial(np.arange(1,201)))<0)
    assert np.all((radial(np.arange(1,6))>=145)&(radial(np.arange(1,6))<=155))
    for r,lo,hi in [(25,130,138),(27.5,130,138),(30,130,138),(50,120,128),(100,110,115)]:
        assert lo<=level(field(xyz,position(r,45)))<=hi
    # Keep approved source timbre. B tests geometry and overall attenuation only.
    # Per-engine fixed offline RMS calibration, common output gain for all points.
    spectrum = 10**(bands(raw.T)/10)
    write("spectrum.csv",[["Hz","WWU %","model %"],*zip(F,100*spectrum/spectrum.sum(),100*WEIGHTS)])
    clips = []
    for r,a in [(27.5,45),(27.5,0),(27.5,90),(5,45),(50,45),(100,45)]:
        eye = position(r,a)
        old = current(voices,xyz,eye)
        desired = field(xyz,eye).sum(axis=1)*10**((norm-anchor)/10)
        new = raw*np.sqrt(desired/power(raw))[:,None]
        assert abs(level(power(new))-norm-(level(desired)-norm))<.001
        dist,_ = angles(xyz,eye)
        for tracks in (old,new):
            # Face the centre engine. Geometric delays are relative to the closest.
            mix = np.zeros((4*R,2))
            for j,y in enumerate(tracks):
                offset = R-round((dist[j]-min(dist))*R/343)
                side = np.dot(xyz[j]-eye,[np.cos(np.deg2rad(a)),0,np.sin(np.deg2rad(a))])/dist[j]
                theta = np.pi/4*(1-.8*side)
                mix += y[offset:offset+4*R,None]*[np.cos(theta),np.sin(theta)]
            clips.append(mix)
    audio = signal.sosfilt(signal.butter(4,25,"highpass",fs=R,output="sos"),np.array(clips),axis=1)
    fade = np.sin(np.linspace(0,np.pi/2,R//6))**2
    audio[:,:len(fade)] *= fade[:,None]
    audio[:,-len(fade):] *= fade[::-1,None]
    audio *= m.gain(-4)/np.max(abs(audio))
    path = DEST/"CAL-01-JET-AB.wav"
    wavfile.write(path,R,np.rint(np.vstack(audio)*32767).astype("<i2"))
    rate,data = wavfile.read(path)
    assert rate==R and data.shape==(48*R,2) and abs(data).max()<32767
    print(hashlib.sha256(path.read_bytes()).hexdigest())


if __name__=="__main__":
    main()
