"""Rebuild a metadata-only Wwise candidate. Never write into the active project."""
import copy
import csv
import json
import shutil
import xml.etree.ElementTree as ET
from pathlib import Path
from scipy import signal

import numpy as np
from scipy.io import wavfile

import cal01_audit as audit
import cal01_jet as jet
from cal01_curves import EXHAUST, KNOTS, PRESETS, attenuation, knots
from panel06_author import AM, ATT, append, render, sha

P = audit.PROJECT
OUT = audit.REPORT.parent
SHARED = "aircraft_player_outside_100m"
SPLIT = ["ATT_GPU_EXT","ATT_APU_EXT"]
PIN = {ATT:"b20544ebaabbf36d5165d81920366816af5630e1d8c0511468a1d7055fc50c49",
       AM:"c3440a203f7568711f1588c71cbf37a6a6eb7af4d36ca45ca0cadc53feb8be08"}


def family(name):
    if name in EXHAUST:
        return "ATT_JET_EXHAUST"
    if name in ("motor_attenuation_5","motor_attenuation_6"):
        return "ATT_JET_INTAKE"
    if name.startswith("motor_"):
        return "ATT_MOTOR_AUX"
    if name.startswith("e04_"):
        return "ATT_ELECTRIC"
    if name.startswith("panel"):
        return "ATT_COCKPIT_LOCAL"
    for tag in ("apu","gpu","window","mech","air02","eng"):
        if tag in name.lower():
            return "ATT_"+dict(eng="JET_INSIDE",air02="AIRFRAME").get(tag,tag.upper())
    if name in PRESETS:
        return name.rsplit("_",1)[0]
    raise ValueError(name)


def clone(template,name,index):
    obj = copy.deepcopy(template)
    obj.attrib.update(Name=name,ShortID=str(148100000+index))
    for j,node in enumerate([obj,*obj.iter("Curve")]):
        node.set("ID",f"{{B1E1CA01-304B-4154-8{index:03X}-{j+1:012X}}}")
    return obj


def curve(obj,key):
    return obj.find(f".//Curve[@Name='{key}']/PointList")


def replace(obj,key,points):
    pl = curve(obj,key)
    pl.clear()
    for j,(x,y) in enumerate(points):
        point = ET.SubElement(pl,"Point")
        for field,value in (("XPos",f"{x:.10g}"),("YPos",f"{y:.10g}"),
                            ("Flags",5 if j==0 else 37 if j==len(points)-1 else 0)):
            ET.SubElement(point,field).text = str(value)
        if j<len(points)-1:
            ET.SubElement(point,"SegmentShape").text = "Linear"


def nodes(file):
    return {o.get("Name"):o for o in ET.parse(file).iter("Attenuation")}


def new_files(law_name):
    raw = (P/ATT).read_bytes()
    base = nodes(P/ATT)
    for name in EXHAUST:
        obj = base[name]
        start = raw.index(f'<Attenuation Name="{name}"'.encode())
        stop = raw.index(b"</Attenuation>",start)+len(b"</Attenuation>")
        replace(obj,"VolumeDry",knots(law_name))
        raw = raw[:start]+render(obj)+raw[stop:]
    new = []
    for i,(name,(law,spread)) in enumerate(PRESETS.items()):
        obj = clone(base["e04_near"],name,i)
        radius = KNOTS[law][-1]
        obj.find("./PropertyList/Property[@Name='RadiusMax']").set("Value",str(radius))
        replace(obj,"VolumeDry",knots(law))
        replace(obj,"Spread",[(0,spread),(radius,spread)])
        new.append(obj)
    # Split the SDK template without editing the shared aircraft work unit.
    shared = nodes(P/"Attenuations/aircraft.wwu")[SHARED]
    copies = [clone(shared,n,20+i) for i,n in enumerate(SPLIT)]
    unit = ET.fromstring(raw).find(".//WorkUnit").get("ID")
    mixer = (P/AM).read_bytes()
    counts = [0,0]
    for obj in ET.fromstring(mixer).iter():
        link = obj.find(f"./ReferenceList/Reference[@Name='Attenuation']/ObjectRef[@Name='{SHARED}']")
        if link is None:
            continue
        idx = int(obj.get("Name").startswith("m6_apu_"))
        assert idx or "gpu" in obj.get("Name")
        counts[idx]+=1
        start = mixer.index(f'<{obj.tag} Name="{obj.get("Name")}" ID="{obj.get("ID")}"'.encode())
        old = ET.tostring(link,encoding="utf-8").rstrip()
        pos = mixer.index(old,start)
        link.attrib.update(Name=SPLIT[idx],ID=copies[idx].get("ID"),WorkUnitID=unit)
        mixer = mixer[:pos]+ET.tostring(link,encoding="utf-8").rstrip()+mixer[pos+len(old):]
    assert counts==[5,2]
    return {ATT:append(raw,new+copies),AM:mixer}


def validate(source,target,dst,law_name):
    assert not source[6] and not target[6]
    assert source[3:5]==target[3:5]
    old = nodes(P/ATT)
    new = nodes(dst/ATT)
    assert new.keys()-old.keys()==set(PRESETS)|set(SPLIT)
    shared = nodes(P/"Attenuations/aircraft.wwu")[SHARED]
    for name in SPLIT:
        assert audit.config_signature(shared)==audit.config_signature(new[name])
    all_nodes = [n for path in (dst/"Attenuations").glob("*.wwu")
                 for n in ET.parse(path).iter() if n.tag in ("Attenuation","Curve")]
    for attr in ("ID","ShortID"):
        values = [o.get(attr) for o in all_nodes if o.get(attr)]
        assert len(values)==len(set(values))
    for name,obj in old.items():
        candidate = copy.deepcopy(new[name])
        if name in EXHAUST:
            replace(candidate,"VolumeDry",[(0,0),(1,0)])
            replace(obj,"VolumeDry",[(0,0),(1,0)])
        assert audit.config_signature(candidate)==audit.config_signature(obj),name
    counts = [0,0,0]
    for a,b in zip(source[2],target[2],strict=True):
        assert a["sound_id"]==b["sound_id"]
        k = a["attenuation_name"]
        if k==SHARED:
            assert b["attenuation_name"]==SPLIT[int("apu" in a["sound"])]
            counts[1]+=1
        else:
            assert a==b
            counts[0 if k in EXHAUST else 2]+=1
    assert counts==[14,9,335],counts
    print("changed / split identically / intact",counts)
    for name in [*EXHAUST,*PRESETS]:
        law = law_name if name in EXHAUST else PRESETS[name][0]
        xx,yy = jet.m.curve_points(new[name].find(".//Curve[@Name='VolumeDry']"))
        assert xx[0]==0 and yy[0]==0 and yy[-1]==-200 and np.all(np.diff(yy)<=0)
        assert xx[-1]==KNOTS[law][-1] and np.all(np.diff(xx)>0)
        grid = np.unique(np.r_[np.linspace(0,xx[-2],120001),np.geomspace(.01,xx[-2],50000)])
        err = np.max(abs(np.interp(grid,xx,yy)-attenuation(law,grid)))
        assert err<.05,(name,err)
        print(name,len(xx),round(err,4))


def catalogue(target,dst):
    by_name = nodes(dst/ATT)
    records = []
    for item in target[0]:
        name = item["name"]
        if not int(item["spatial_leaves"]) and name not in PRESETS:
            continue
        state = ("reserve" if name in PRESETS else "trial" if name in EXHAUST
                 else "split" if name in SPLIT else "preserved")
        radius = item["radius"] or curve(by_name[name],"VolumeDry")[-1].findtext("XPos")
        records.append([family(name),name,state,item["spatial_leaves"],radius,item["id"]])
    with (OUT/"library.csv").open("w",encoding="utf-8-sig",newline="") as fp:
        csv.writer(fp,delimiter=";").writerows([["Family","Wwise","Status","Sounds","Radius_m","GUID"],*sorted(records)])
    # Export lossless curve records for every registered family, including
    # interpolation mode. Equal dry curves can have different cones or filters.
    curves = {}
    for group,name,status,count,radius,uid in records:
        obj = by_name[name]
        assert obj.get("ID")==uid
        props = {p.get("Name"):jet.m.property_value(obj,p.get("Name"))
                 for p in obj.findall("./PropertyList/Property")}
        banks = {}
        for c in obj.iter("Curve"):
            points = [[float(p.findtext("XPos")),float(p.findtext("YPos")),
                       p.findtext("SegmentShape"),p.findtext("Flags")] for p in c.find("PointList")]
            x,y = np.array([p[:2] for p in points]).T
            assert np.isfinite([x,y]).all() and (np.diff(x)>0).all(),name
            assert x[0]==0 and abs(x[-1]-float(radius))<.001,(name,x[-1],radius)
            assert c.get("Name") not in banks
            banks[c.get("Name")] = points
        curves.setdefault(group,{})[name] = dict(guid=uid,status=status,sounds=count,
            radius_m=float(radius),properties=props,curves=banks)
    assert sum(x[3] for x in records)==333
    return curves


def review(result):
    used = {row["name"]:row for row in result[0] if row["spatial_leaves"]}
    table = ["# CAL-01 · действующие профили A", "",
             "Указаны координаты узлов VolumeDry в метрах и дБ. Рост между узлами может быть зональной коррекцией. "
             "Конечный уровень выше −90 дБ требует проверки при пересечении границы слышимости, если она доступна слушателю.",
             "", "| Профиль | Звуков | Плато до, м | Конец, м | Конец, дБ | Макс. рост за шаг, дБ |",
             "|---|---:|---:|---:|---:|---:|"]
    for key,row in sorted(used.items()):
        obj = nodes(P/row["file"])[key]
        xy = [[float(p.findtext(k)) for k in ("XPos","YPos")] for p in curve(obj,"VolumeDry")]
        x,y = np.array(xy).T
        assert np.isfinite([x,y]).all() and np.all(np.diff(x)>0)
        end = next((i for i,v in enumerate(y) if v!=y[0]),len(y))-1
        table.append(f"| {key} | {row['spatial_leaves']} | {x[end]:g} | {x[-1]:g} | {y[-1]:g} | {max(0,max(np.diff(y))):.3f} |")
    (OUT/"review.md").write_text("\n".join(table)+"\n",encoding="utf-8")


def trial_voices(v,dst):
    names = {node.get("ID"):node.get("Name") for node in ET.parse(P/ATT).iter("Attenuation")}
    objs = {n.get("ID"):n for n in ET.parse(P/AM).iter("Sound")}
    events = ET.parse(P/jet.m.EV_REL)
    new = nodes(dst/ATT)
    trial = []
    for idx in (1,2,3):
        event = events.find(f".//Event[@Name='{jet.m.PREFIX}{idx}_combustion_motor_exhaust']")
        for action in event.findall("./ChildrenList/Action"):
            obj = objs[jet.m.ref(action,"Target").get("ID")]
            if obj.get("Name")==f"m6_e{idx}_body":
                continue
            name = names[jet.m.ref(obj,"Attenuation").get("ID")]
            assert name in EXHAUST
            j,_,_,cone,wave = v[len(trial)]
            assert j==idx-1
            x,y = jet.m.curve_points(new[name].find(".//Curve[@Name='VolumeDry']"))
            trial.append((j,x,y,cone,wave))
    assert len(trial)==len(v)
    return trial


def listen():
    v = jet.sources()
    xyz = jet.geometry()
    variants = [v,trial_voices(v,OUT/"candidate-B"),trial_voices(v,OUT/"candidate-C")]
    clips = []
    results = [["m","A dB","B dB","C dB","B-A","C-A"]]
    for d in (1,5,10,27.5,50,100):
        eye = jet.position(d,45)
        dist,_ = jet.angles(xyz,eye)
        levels = []
        for vs in variants:
            tracks = jet.current(vs,xyz,eye)
            levels.append(jet.level(jet.power(tracks)))
            mix = np.zeros((jet.R*3,2))
            for j,y in enumerate(tracks):
                offset = jet.R-round((dist[j]-min(dist))*jet.R/343)
                side = np.dot(xyz[j]-eye,[.5**.5,0,.5**.5])/dist[j]
                angle = np.pi/4*(1-.8*side)
                mix += y[offset:offset+len(mix),None]*[np.cos(angle),np.sin(angle)]
            clips.append(mix)
        assert levels[1]<levels[2]<levels[0]
        results.append([d,*np.round([*levels,levels[1]-levels[0],levels[2]-levels[0]],3)])
    y = signal.sosfilt(signal.butter(4,25,"highpass",fs=jet.R,output="sos"),np.array(clips),axis=1)
    fade = np.sin(np.linspace(0,np.pi/2,jet.R//6))**2
    y[:,:len(fade)] *= fade[:,None]
    y[:,-len(fade):] *= fade[::-1,None]
    y = np.vstack(y)*jet.m.gain(-4)/np.max(abs(y))
    path = OUT/"ATT-ABC.wav"
    wavfile.write(path,jet.R,np.rint(y*32767).astype("<i2"))
    rate,s = wavfile.read(path)
    assert rate==jet.R and s.shape==(54*rate,2) and abs(s).max()<32767
    print(sha(path))
    with (OUT/"distance.csv").open("w",newline="") as fp:
        csv.writer(fp,delimiter=";").writerows(results)


def main():
    assert __debug__ and all(sha(P/f)==h for f,h in PIN.items())
    baseline = audit.audit(P)
    audit.write_report(P,baseline)
    review(baseline)
    files = [Path(f) for group in baseline[7:10] for f in group]+[Path("Stage/sound.xml")]
    original = {f:sha(P/f) for f in files}
    hashes = {f.as_posix():{"A":original[f]} for f in files}
    for label,law in [("B","jet"),("C","moderate")]:
        dst = OUT/("candidate-"+label)
        changes = new_files(law)
        for f in files:
            dest = dst/f
            dest.parent.mkdir(parents=True,exist_ok=True)
            if f in changes:
                dest.write_bytes(changes[f])
            else:
                shutil.copyfile(P/f,dest)
            hashes[f.as_posix()][label] = sha(dest)
        target = audit.audit(dst)
        validate(baseline,target,dst,law)
        catalogue_data = catalogue(target,dst)
        (OUT/f"library-{label}.json").write_text(json.dumps(catalogue_data,indent=2,allow_nan=False))
    listen()
    assert all(sha(P/f)==h for f,h in original.items())
    (OUT/"manifest.json").write_text(json.dumps(hashes,indent=2))


if __name__=="__main__":
    main()
