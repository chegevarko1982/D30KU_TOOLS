"""CAL-01 MIX D. Change only the seven approved VolumeDry point lists."""
import hashlib
import os
from pathlib import Path
import sys
import xml.etree.ElementTree as ET

import numpy as np

from cal01_curves import EXHAUST, attenuation, knots

ROOT = Path(__file__).resolve().parent
OUT = ROOT/".astra/cal01/D"
ATT = Path("Attenuations/D30KU_Tu154M.wwu")
ACTIVE = ROOT/"Wwise03-DOOR02"/ATT
BACKUP = OUT/"before"/ATT
TRIAL = OUT/"candidate"/ATT
NAMES = ("motor_attenuation_5","motor_attenuation_6",*EXHAUST)
BASE = "b20544ebaabbf36d5165d81920366816af5630e1d8c0511468a1d7055fc50c49"
MIX = "6ea11e79921e512384046d948115ee4d1c6ba83221d53da279344bf3cd208224"
TIMBRE = "54bde267a3d66ed4705cb398413b015d66215a227bb9d7bc38207039826c784d"
APPROVED = "f17c5420f8747170f7dd7223d4eaa6823c42b117a4a25848cb04898604032b97"


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def generate(raw):
    assert digest(raw)==BASE
    points = ET.Element("PointList")
    values = knots("moderate")
    for i,(x,y) in enumerate(values):
        p = ET.SubElement(points,"Point")
        ET.SubElement(p,"XPos").text = f"{x:.10g}"
        ET.SubElement(p,"YPos").text = f"{y:.10g}"
        ET.SubElement(p,"Flags").text = "5" if not i else "37" if i==len(values)-1 else "0"
        if i<len(values)-1:
            ET.SubElement(p,"SegmentShape").text = "Linear"
    ET.indent(points,space="\t",level=9)
    block = ET.tostring(points,encoding="utf-8").replace(b"\n",b"\r\n")
    for name in NAMES:
        start = raw.index(f'<Attenuation Name="{name}"'.encode())
        end = raw.index(b"</Attenuation>",start)
        curve = raw.index(b'<Curve Name="VolumeDry"',start,end)
        stop = raw.index(b"</Curve>",curve,end)
        first = raw.index(b"<PointList>",curve,stop)
        last = raw.index(b"</PointList>",first,stop)+len(b"</PointList>")
        raw = raw[:first]+block+raw[last:]
    assert digest(raw)==APPROVED
    return raw


def verify(path):
    import cal01_audit as audit
    import cal01_mix as mix
    old = BACKUP.read_bytes()
    data = path.read_bytes()
    assert data==generate(old)
    grid = np.r_[np.arange(0,101,.001),np.arange(101,2200.01,.01)]
    docs = [ET.fromstring(raw) for raw in (old,data)]
    for name in NAMES:
        before,after = [root.find(f".//Attenuation[@Name='{name}']//Curve[@Name='VolumeDry']") for root in docs]
        x,y = mix.M.curve_points(after)
        assert x[0]==0 and x[-1]==3000 and y[-1]==-200 and np.all(np.diff(y)<=0)
        assert np.max(abs(np.interp(grid,x,y)-attenuation("moderate",grid)))<.05
        after.remove(after.find("PointList"))
        before.remove(before.find("PointList"))
    assert ET.tostring(docs[0])==ET.tostring(docs[1])
    assert digest((mix.DEST/"CAL-01-MIX.wav").read_bytes())==MIX
    assert digest((mix.DEST/"CAL-01-TIMBRE-CD.wav").read_bytes())==TIMBRE
    original = mix.DEST
    try:
        mix.DEST = OUT/("active-files" if path==ACTIVE else "trial-files")
        mix.main(path)
        assert digest((mix.DEST/"CAL-01-MIX.wav").read_bytes())==MIX
        assert digest((mix.DEST/"CAL-01-TIMBRE-CD.wav").read_bytes())==TIMBRE
    finally:
        mix.DEST = original
    if path==ACTIVE:
        result = audit.audit(mix.P)
        assert not result[6] and len(result[4])==263
        counts = [sum(v["attenuation_name"]==name for v in result[2]) for name in NAMES]
        assert counts==[12,6,2,3,3,3,3]
        audit.REPORT = OUT/"audit"
        audit.write_report(mix.P,result)
    print("PASS",path,digest(data))


def install(source,expected):
    temp = ACTIVE.with_suffix(".wwu.cal01.tmp")
    with temp.open("xb") as file:
        file.write(source)
    assert temp.read_bytes()==source and ACTIVE.read_bytes()==expected
    os.replace(temp,ACTIVE)


def main(mode):
    if not __debug__:
        raise RuntimeError("Enable assertions")
    if mode=="candidate":
        assert digest(ACTIVE.read_bytes())==BASE
        BACKUP.parent.mkdir(exist_ok=True,parents=True)
        if not BACKUP.exists():
            with BACKUP.open("xb") as out:
                out.write(ACTIVE.read_bytes())
        TRIAL.parent.mkdir(exist_ok=True,parents=True)
        TRIAL.write_bytes(generate(BACKUP.read_bytes()))
        verify(TRIAL)
    elif mode=="promote":
        verify(TRIAL)
        old = BACKUP.read_bytes()
        new = generate(old)
        install(new,old)
        try:
            verify(ACTIVE)
        except BaseException:
            install(old,new)
            raise
    elif mode=="verify":
        verify(ACTIVE)
    else:
        raise SystemExit("candidate | promote | verify")


if __name__=="__main__":
    main(*sys.argv[1:])
