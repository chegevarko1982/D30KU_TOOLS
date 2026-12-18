"""MOTOR-09 C + three exterior-only far jet voices. Build in isolated projects."""
from pathlib import Path
from copy import deepcopy
from collections import Counter
import uuid,sys,shutil,struct,subprocess
import xml.etree.ElementTree as ET
import numpy as np
from scipy import signal,ndimage
from scipy.io import wavfile
from motor08 import pack,rel,sections,g,AM,EV,ATT,delay
from motor09 import base,D,profiles,points,replace,m,digest
from scipy.interpolate import PchipInterpolator

tags=('motor09-first','motor09-repeat')
cand=D/'far'
C=D/'range-C.wwu'
orig=m.ORIG_REL
rate=48000
name='motor_attenuation_12'
FAR_ID=159090000
# dB relative to the peak of this voice, not total exterior SPL.
range_db=[(0,-200),(25,-200),(40,-65),(65,-35),(90,-19),(125,-9),
          (175,-3),(210,-.5),(235,0),(300,-.7),(500,-2.2),(750,-3.9),
          (1000,-5.7),(1500,-8.7),(2000,-11.2),(3000,-15.4),(4000,-19.2),
          (6000,-25),(8000,-33),(10000,-48),(11500,-75),(12000,-200)]
# Source RMS -16 dBFS. The 3 voices add in power, each has an independent phase.
n2_db=[(0,-200),(20,-200),(30,-85),(40,-60),(50,-48),(55,-44),(60,-43),
       (65,-42),(70,-40),(75,-37),(80,-34),(85,-31),(90,-29),(95,-27.5),(100,-26),(105,-25.5),(120,-25.5)]
def uid(label):
    return '{'+str(uuid.uuid5(uuid.NAMESPACE_URL,'D30KU/M09/'+str(label))).upper()+'}'
def stem(i):return f'm09_e{i}_outside_distant_jet'
def make_loop(i):
    # Shape periodic noise using smoothed local spectral envelopes, not FBW media.
    n=rate*(14+i)
    rng=np.random.default_rng(90730+i)
    freq=np.fft.rfftfreq(n,1/rate)
    def noise(profile):
        z=np.fft.irfft(np.fft.rfft(rng.standard_normal(n))*profile,n)
        return z/np.std(z)
    shape=0
    for wav,w in [('e2_center_outside_exhaust_roar_high',.40),
                  ('e1_left_outside_exhaust_broadband_bed',.42),
                  ('e1_left_outside_exhaust_turbulent_rasp',.18)]:
        pcm=m.source_pcm(base/orig/('d30_'+wav+'.wav'))
        fr,power=signal.welch(pcm,rate,nperseg=8192)
        p=ndimage.gaussian_filter1d(power,5.0)
        shape+=w*p/p.sum()
    # Very slow pressure fluctuations, mild flutter and no hard loop boundary.
    amp=np.sqrt(np.interp(freq,fr,shape))
    amp*=1/np.sqrt(1+(48/np.maximum(freq,.01))**8)/np.sqrt(1+(freq/1550)**6)
    mod=noise(freq*np.exp(-(freq/1.05)**2))
    flutter=noise(freq*np.exp(-(freq/7.8)**2))
    z=noise(amp)*np.exp(.105*mod+.045*flutter)
    z-=z.mean()
    z*=10**(-16/20)/np.std(z)
    assert np.max(np.abs(z))<.98 and abs(z[0]-z[-1])<5*np.std(np.diff(z))
    return np.rint(z*32767).astype('<i2')

def author():
    assert digest(base/pack)=='57247d02099fc383eedfe0c82b1e94fe7d7c8a80ee9fa16c77f9d8f6cef2769d'
    assert digest(C)=='b1870990293afaacaaa42669b03000c6035f1cce1240d9ca501decf9117e22c5'
    att,am,ev=ET.parse(C),ET.parse(base/AM),ET.parse(base/EV)
    proto=profiles(att)[7]
    parent=next(a for a in att.iter('ChildrenList') if proto in a)
    far=deepcopy(proto)
    far.attrib.update(Name=name,ID=uid('atten'),ShortID=str(FAR_ID))
    for j,c in enumerate(far.iter('Curve')):c.set('ID',uid('curve'+str(j)))
    for k,v in [('RadiusMax',12000),('ConeInnerAngle',164),('ConeOuterAngle',342),('ConeAttenuation',-13)]:
        prop=far.find(f"./PropertyList/Property[@Name='{k}']")
        if prop.get('Value') is not None:prop.set('Value',str(v))
        else:prop.find('ValueList/Value').text=str(v)
    r,db=np.array(range_db).T
    grid=np.unique(np.r_[r,np.geomspace(32,11990,104)])
    replace(far,'VolumeDry',grid,PchipInterpolator(r,db)(grid))
    xx=[0,125,235,500,1000,2000,4000,8000,12000]
    replace(far,'LowPassFilter',xx,[0,0,1,3,7,14,24,40,65])
    replace(far,'Spread',xx,[10,7,5,4,3,2,1,0,0])
    parent.append(far)
    (cand/orig).mkdir(exist_ok=True,parents=True)
    for i in (1,2,3):
        event=ev.find(f".//Event[@Name='{m.PREFIX}{i}_combustion_motor_exhaust']/ChildrenList")
        action,=[x for x in event.findall('Action') if m.ref(x,'Target').get('Name').startswith('motor_') and m.ref(x,'Target').get('Name').endswith('exhaust_roar_high')]
        source=am.find(".//Sound[@ID='%s']"%m.ref(action,'Target').get('ID'))
        parent=next(a for a in am.iter('ChildrenList') if source in a)
        node,play=deepcopy(source),deepcopy(action)
        ids={}
        for j,v in enumerate([a for t in (node,play) for a in t.iter() if a.tag in ('Sound','Action','AudioFileSource','RTPC','Curve')]):
            key=FAR_ID+100*i+j
            ids[v.get('ID')]=uid(key)
            if v.get('ShortID'):v.set('ShortID',str(key))
        for t in (node,play):
            for v in t.iter():
                if v.get('ID') in ids:v.set('ID',ids[v.get('ID')])
        node.set('Name',stem(i))
        m.ref(play,'Target').set('Name',stem(i))
        assert m.ref(play,'Target').get('ID')==node.get('ID')
        m.ref(node,'Attenuation').attrib.update(Name=name,ID=far.get('ID'))
        src=node.find('.//AudioFileSource')
        src.set('Name',stem(i))
        src.find('AudioFile').text=stem(i)+'.wav'
        node.find('.//ActiveSource').set('Name',stem(i))
        assert node.find('.//ActiveSource').get('ID')==src.get('ID')
        for prop in node.findall('./PropertyList/Property'):
            if prop.get('Name') in ('Pitch','Volume'):prop.find('ValueList/Value').text='0'
        for rt in node.iter('RTPC'):
            ctl=m.ref(rt,'ControlInput').get('Name')
            if ctl=='ENV_DOPPLERCENTS':continue
            assert ctl==f'SIMVAR_TURB_ENG_N2_{i}'
            if m.property_value(rt,'PropertyName')=='Volume':curve(rt,n2_db)
            else:curve(rt,[(0,-400),(40,-400),(55,-355),(70,-280),(85,-150),(100,0),(110,50),(120,50)])
        assert len(list(node.iter('RTPC')))==3
        parent.append(node)
        event.append(play)
        wavfile.write(cand/orig/src.findtext('AudioFile'),rate,make_loop(i))
    for path,t in [(AM,am),(EV,ev),(ATT,att)]:
        (cand/path).parent.mkdir(exist_ok=True,parents=True)
        ET.indent(t,space='\t')
        t.write(cand/path,encoding='utf-8',xml_declaration=True)
        print(path,digest(cand/path)[:12])

def curve(rt,points):
    pl=rt.find('.//PointList')
    pl.clear()
    for i,(x,y) in enumerate(points):
        pt=ET.SubElement(pl,'Point')
        for k,v in [('XPos',x),('YPos',y),('Flags',5 if not i else 37 if i==len(points)-1 else 0),('SegmentShape','Linear')]:
            ET.SubElement(pt,k).text=str(v)
def build(tag):
    assert __debug__ and tag in tags
    p=g.out/tag
    assert not p.exists() and digest(cand/ATT).startswith('29a4cc811602')
    assert digest(base/pack)=='57247d02099fc383eedfe0c82b1e94fe7d7c8a80ee9fa16c77f9d8f6cef2769d'
    shutil.copytree(base,p,ignore=shutil.ignore_patterns('.cache*','*.validationcache','*.prof','*.wsettings','GeneratedPCK','GeneratedSoundBanks'))
    for f in [AM,EV,ATT]+[orig/(stem(i)+'.wav') for i in [1,2,3]]:
        shutil.copy2(cand/f,p/f)
    sb=ET.parse(base/rel.with_suffix('.xml'))
    b=g.b
    b.WWISE_PROJECT=p
    b.EXPECTED_EVENTS=[v.get('Name') for v in sb.iter('Event')]
    b.EXPECTED_GPS=[v.get('Name') for v in sb.iter('GameParameter')]
    run=subprocess.run
    def audit(cmd,*args,**kwargs):
        result=run(cmd,*args,**kwargs)
        if 'generate-soundbank' in cmd:
            (D/f'{tag}.log').write_text(result.stdout+'\n'+result.stderr,encoding='utf8')
        return result
    subprocess.run=audit
    try:
        print(tag,digest(b.generate_bank_and_pck(308)),flush=True)
    finally:
        subprocess.run=run
def verify():
    def media(table):
        rows=list(struct.iter_unpack('<III',table[b'DIDX']))
        data={idx:table[b'DATA'][start:start+n] for idx,start,n in rows}
        assert len(data)==len(rows) and all(len(data[i])==n and n>0 for i,_,n in rows)
        return data
    def key(i):return struct.pack('<I',i)
    assert __debug__ and digest(base/pack)=='57247d02099fc383eedfe0c82b1e94fe7d7c8a80ee9fa16c77f9d8f6cef2769d'
    a,x=sections(base/rel)
    old=media(a)
    for tag in tags:
        p=g.out/tag
        assert digest(p/pack)=='ee207285c6a58955e443d90724f78b4b4db9be4065f78e96fc955cd711953859'
        assert digest(p/rel)=='505b1f906e091a9b25538b51fb52fd3349a89af811e060453061f548f5d9741c'
        assert (p/rel).read_bytes() in (p/pack).read_bytes()
        for f in [AM,EV,ATT]+[orig/(stem(i)+'.wav') for i in [1,2,3]]:
            assert digest(p/f)==digest(cand/f)
        b,y=sections(p/rel)
        new=media(b)
        assert len(old)==305 and len(new)==308
        assert all(new[i]==data for i,data in old.items())
        sb=ET.parse(p/rel.with_suffix('.xml')).find('.//SoundBank')
        assert [len(sb.find(k)) for k in ('Media','Events','GameParameters')]==[308,303,45]
        assert Counter(v.get('LibName') for v in sb.iter('Plugin'))=={'Wwise Parametric EQ':2,'Wwise Flanger':3}
        ids={v.findtext('ShortName'):int(v.get('Id')) for v in sb.findall('./Media/File')}
        assert {ids[stem(i)+'.wav'] for i in (1,2,3)}==set(new)-set(old)
        forbidden={int(s.strip()) for s in (p/'mediaIDs.txt').read_text('utf-8-sig').splitlines() if s.strip().isdigit()}
        assert not (set(new)&forbidden)
        assert x.keys()<=y.keys()
        changed={k for k in x if x[k]!=y[k]}
        assert Counter(k[0] for k in changed)=={14:7,4:3,7:1}
        assert Counter(k[0] for k in y if k not in x)=={14:1,2:3,3:3}
        for i in (1,2,3):
            event=sb.find(f"./Events/Event[@Name='{m.PREFIX}{i}_combustion_motor_exhaust']")
            assert float(event.get('MaxAttenuation'))==12000
            eid=int(event.get('Id'))
            sid=FAR_ID+100*i
            assert (4,eid) in changed and key(sid+8) in y[4,eid]
            assert key(sid) in y[3,sid+8]
            sound=y[2,sid]
            for idx in (ids[stem(i)+'.wav'],FAR_ID,g.b.fnv1_32(f'SIMVAR_TURB_ENG_N2_{i}'),g.b.fnv1_32('ENV_DOPPLERCENTS')):
                assert key(idx) in sound
            assert key(g.b.fnv1_32(delay)) not in sound
        for k,node in profiles(ET.parse(p/ATT)).items():
            if k<5:continue
            idx=int(node.get('ShortID'))
            if k<12:assert (14,idx) in changed
            data=y[14,idx]
            # Wwise bank schema 145, cone in use, VolumeDry table 0.
            scale,n=struct.unpack_from('<BH',data,46)
            xp,yp=points(node,'VolumeDry')
            assert scale==2 and len(xp)==n
            xx,yy=np.array([struct.unpack_from('<ff',data,49+j*12) for j in range(n)]).T
            assert np.allclose(xx,xp) and np.allclose(1+yy,10**(yp/20),atol=2e-7)
        print('PASS',tag,'305 original + 3 new media, C curves, far layer, 303 events',flush=True)
    return p/pack

if __name__=='__main__':
    assert __debug__ and sys.argv[1:] in (['author'],['build'],['verify'])
    if sys.argv[1]=='author':author()
    else:
        if sys.argv[1]=='build':
            for tag in tags:build(tag)
        verify()
