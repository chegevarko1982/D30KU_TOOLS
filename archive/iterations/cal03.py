"""Cabin-referenced trim for the eight spatial continuous engine profiles."""
import hashlib
import xml.etree.ElementTree as ET
import numpy as np

TRIM = -16.0
BEFORE = '86b74d8b336ce3792fe3080a270cb23d5773375a1ba1138864d12cfd9defa5b8'
# Distances in metres to the outboard pair and centre engine, respectively.
RAMPS = {'13': (29.5, 31.7), '2': (33.9, 36.2)}
PROFILES = {f'cab02_d30ku_inside_eng{k}_{part}_{state}_45m': ramp
            for k, ramp in RAMPS.items() for part in ('air','body')
            for state in ('closed','open')}


def points(curve):
    pts = curve.findall('./PointList/Point')
    assert all(pt.findtext('SegmentShape')=='Linear' for pt in pts[:-1])
    return np.array([(float(p.findtext('XPos')),float(p.findtext('YPos'))) for p in pts]).T


def adjust(raw, actors):
    if hashlib.sha256(raw).hexdigest()!=BEFORE:
        raise ValueError('Expected ELEC-05 attenuation input before CAL-03')
    am = ET.fromstring(actors)
    roots = [am.find(f".//BlendContainer[@Name='d30_e{i}_inside_continuous']") for i in (1,2,3)]
    allowed = {n for obj in roots for n in obj.iter('ObjectRef')}
    refs = {n for n in am.iter('ObjectRef') if n.get('Name') in PROFILES}
    assert refs <= allowed and {n.get('Name') for n in refs}==set(PROFILES)
    for name,(start,end) in PROFILES.items():
        marker = f'<Attenuation Name="{name}"'.encode()
        assert raw.count(marker)==1
        begin = raw.index(b'<Curve Name="VolumeDry"',raw.index(marker))
        stop = raw.index(b'</Curve>',begin)+len(b'</Curve>')
        curve = ET.fromstring(raw[begin:stop])
        x,y = points(curve)
        assert x[0]==0 and x[-1]==45 and np.all(np.diff(x)>0)
        pl = curve.find('PointList')
        # Preserve the old knots; insert the same smooth distance transition
        # on both door paths so the crossfade and sound colour stay intact.
        knots = np.linspace(start,end,5)
        weights = TRIM * np.array([0,.15625,.5,.84375,1])
        pl.clear()
        for r in sorted(set(x)|set(knots)):
            pt = ET.SubElement(pl,'Point')
            ET.SubElement(pt,'XPos').text = str(float(r))
            db = np.interp(r,x,y)+np.interp(r,knots,weights)
            ET.SubElement(pt,'YPos').text = str(float(db))
            ET.SubElement(pt,'Flags').text = '5' if r==0 else '37' if r==45 else '0'
            if r!=45:
                ET.SubElement(pt,'SegmentShape').text = 'Linear'
        grid = np.linspace(0,45,45001)
        delta = np.interp(grid,*points(curve))-np.interp(grid,x,y)
        assert np.allclose(delta,np.interp(grid,knots,weights),atol=1e-8)
        ET.indent(pl,space='\t',level=9)
        value = ET.tostring(pl,encoding='utf-8').rstrip().replace(b'\n',b'\r\n')
        a = raw.index(b'<PointList>',begin,stop)
        b = raw.index(b'</PointList>',a,stop)+len(b'</PointList>')
        raw = raw[:a]+value+raw[b:]
    return raw
