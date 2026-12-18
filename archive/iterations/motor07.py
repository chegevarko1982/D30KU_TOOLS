"""MOTOR-07. Exterior-only patch for the DOOR-02 attenuation work unit."""
from pathlib import Path
import copy, hashlib, os, re
import xml.etree.ElementTree as ET
import numpy as np
from scipy.interpolate import PchipInterpolator
import motor02_check as m
from gsh01_build import root,out,digest
B=out/'door02-first'
D=root/'.astra/motor07'
A=B/m.ATT_REL
# Full cone angles in degrees, off-axis attenuation in dB. Front = 0, rear = 180.
# Lower-frequency bed stays wide. High whine rolls off earlier towards the tail.
cones={5:(134,352,-16),6:(110,348,-20),7:(170,340,-14),8:(152,326,-20),
       9:(118,272,-24),10:(138,298,-25),11:(136,302,-24)}
prefix='motor_attenuation_'
def profiles(tree):
    return {int(a.get('Name').split('_')[-1]):a for a in tree.iter('Attenuation')
            if a.get('Name','').startswith(prefix)}
def points(a,key):
    return m.curve_points(a.find(f".//Curve[@Name='{key}']"))
def replace(a,key,x,y):
    curve=a.find(f".//Curve[@Name='{key}']")
    pl=curve.find('PointList')
    pl.clear()
    assert len(x)==len(y) and np.all(np.diff(x)>0)
    for i,(r,v) in enumerate(zip(x,y)):
        p=ET.SubElement(pl,'Point')
        for k,w in [('XPos',r),('YPos',v),('Flags',5 if i==0 else 37 if i==len(x)-1 else 0)]:
            ET.SubElement(p,k).text=f'{w:.10g}'
        if i<len(x)-1:ET.SubElement(p,'SegmentShape').text='Linear'
    ET.indent(pl,space='\t',level=9)

def tune(k,a):
    for prop,v in zip(['ConeInnerAngle','ConeOuterAngle','ConeAttenuation'],cones.get(k,())):
        p=a.find(f"./PropertyList/Property[@Name='{prop}']")
        if p.get('Value') is None:p.find('ValueList/Value').text=str(v)
        else:p.set('Value',str(v))
    # Smooth log-distance rolloff. Retain the old long-range tail and cutoff.
    x,y=points(a,'VolumeDry')
    r=np.array([0,1,5,15,27.5,50,100,200,350,500,700])
    if k in cones:
        db=np.array([0,0,-1.7,-4.25,-7.35,-13.1,-23.65,-32.6,-38.5,*np.interp(r[-2:],x,y)])
        # Only the broad low bed carries further. The highest layers recede sooner.
        tone={5:0,6:-1.6,7:1.0,8:.4,9:1.2,10:-1.2,11:-.9}[k]
        db+=tone*np.array([0,0,0,0,.15,.55,1,.85,.45,0,0])
    else:
        # Startup/body, shutdown and exterior reverse had a 55–60 m flat zone.
        db=np.interp(r,x,y)+[0,0,-.45,-1.45,-2.8,-4.7,-4.6,-3.0,-1.3,0,0]
    xx=np.unique(np.r_[x,r,np.geomspace(1,500,42)])
    dbi=PchipInterpolator(np.log1p(r),db)(np.log1p(np.minimum(xx,500)))
    yy=np.where(xx>=500,np.interp(xx,x,y),dbi)
    assert np.all(np.diff(yy)<=1e-7)
    replace(a,'VolumeDry',xx,yy)
    high=k in (6,10,11)
    replace(a,'LowPassFilter',[0,10,30,60,100,200,400,750,1500,3000],
        [0,0,2,6,10,15,20,26,38,65] if high else [0,0,1,3,5,9,14,20,35,65])
    replace(a,'Spread',[0,2,5,10,25,50,90,200,3000],[75,56,35,23,12,7,4,2,0])

def generate():
    data=A.read_bytes()
    assert digest(B/'GeneratedPCK/D30KU_Tu154M.PC.PCK')=='be95595c07cf8c09ed84054019a64d631be7d4fe17a9e1a202d4d9409b008ab6'
    before=profiles(ET.fromstring(data))
    changed=set(cones)|{0,3}
    actors=ET.parse(B/m.AM_REL)
    names=[s.get('Name') for s in actors.iter('Sound') if any(v.get('Name') in {prefix+str(k) for k in changed} for v in s.iter('ObjectRef'))]
    assert len(names)==46 and all('outside' in n or n.endswith('_shutdown') or n.startswith('m6_e') for n in names)
    for k in sorted(changed):
        marker=f'<Attenuation Name="{prefix}{k}"'.encode()
        assert data.count(marker)==1
        i=data.index(marker)
        j=data.index(b'</Attenuation>',i)+len(b'</Attenuation>')
        a=ET.fromstring(data[i:j])
        tune(k,a)
        data=data[:i]+ET.tostring(a,encoding='utf-8').replace(b'\n',b'\r\n')+data[j:]
    after=profiles(ET.fromstring(data))
    for k in changed:
        x,y=points(after[k],'VolumeDry')
        assert x[-1]==3000 and y[-1]==-200 and np.all(np.diff(y)<=0)
    return data

def author(folder):
    assert __debug__ and folder.resolve().is_relative_to(root/'.astra') and folder.resolve()!=B.resolve()
    target=folder/m.ATT_REL
    assert target.resolve().is_relative_to(folder.resolve()) and digest(target)==digest(A)
    target.write_bytes(generate())
    print('MOTOR-07',digest(target))

if __name__=='__main__':
    dst=D/'candidate'/m.ATT_REL
    dst.parent.mkdir(parents=True,exist_ok=True)
    data=generate()
    dst.write_bytes(data)
    assert generate()==dst.read_bytes()
    print('PASS 9 profiles / 46 exterior voices',digest(dst))
