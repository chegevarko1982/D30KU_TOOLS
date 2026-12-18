"""MOTOR-08: parallel exterior ground ray, using only effects present in FlightSim."""
from pathlib import Path
import xml.etree.ElementTree as ET
import uuid, shutil, sys, itertools
from copy import deepcopy
from elec05 import AM, EV, ATT
from motor07_build import sections, g
from gsh01_author import FX

base=g.out/'motor07-first'
rel=Path('GeneratedSoundBanks/Windows')/(g.bank+'.bnk')
pack=Path('GeneratedPCK')/(g.bank+'.PC.PCK')
delay='ENV_GROUND_REFLECTION_DELAY'
tags=('motor08-first','motor08-repeat')
def uid(label):
    return '{'+str(uuid.uuid5(uuid.NAMESPACE_URL,'D30KU/MOTOR08/'+label)).upper()+'}'

def author(p):
    seq=itertools.count(158080001)
    def clone(x):
        y=deepcopy(x)
        mapping={}
        for v in y.iter():
            if v.get('ID') and v.tag in ('RTPC','Curve','Sound','AudioFileSource','Action','CustomState','Effect'):
                i=str(next(seq))
                mapping[v.get('ID')]=uid(i)
                if v.get('ShortID'):v.set('ShortID',i)
        for v in y.iter():
            if v.get('ID') in mapping:v.set('ID',mapping[v.get('ID')])
        return y
    def prop(pl,name,t,value):
        ET.SubElement(pl,'Property',Name=name,Type=t,Value=str(value))
    def curve(rt,points):
        pl=rt.find('.//PointList')
        pl.clear()
        for i,(x,y) in enumerate(points):
            pt=ET.SubElement(pl,'Point')
            for k,v in [('XPos',x),('YPos',y),('Flags',5 if not i else 37 if i==len(points)-1 else 0),('SegmentShape','Linear')]:
                ET.SubElement(pt,k).text=str(v)
    am,ev,fx=[ET.parse(p/f) for f in (AM,EV,FX)]
    state=ET.parse(p/'Master-Mixer Hierarchy/Default Work Unit.wwu').find(".//AuxBus[@Name='reflections']/StateInfo")
    state.find(".//Property[@Name='BusVolume']").set('Name','Volume')
    fxlist=fx.find('.//WorkUnit/ChildrenList')
    eq=ET.SubElement(fxlist,'Effect',Name='M08_ground_LP4k',ID=uid('eq'),PluginName='Wwise Parametric EQ',CompanyID='0',PluginID='105',PluginType='3')
    pl=ET.SubElement(eq,'PropertyList')
    for i in '123':prop(pl,'OnOffBand'+i,'bool','True' if i=='1' else 'False')
    prop(pl,'FilterTypeBand1','int32',0)
    prop(pl,'FrequencyBand1','Real32',4000)
    prop(pl,'QFactorBand1','Real32',0.707107)
    chain=[eq]
    proto=ET.parse(p/'Effects/flanger.wwu').find(".//Effect[@Name='flg_outdoor_ground_reflexion_combfilter_delay_1']")
    # Cumulative taps. Only one crossfade active at a time. No oscillator or feedback.
    for i,(lo,hi) in enumerate([(0,1.48),(1.48,4.432),(4.432,9.203)]):
        fxnode=clone(proto)
        fxnode.set('Name','M08_path_'+str(i))
        pl=fxnode.find('PropertyList')
        pl.clear()
        for key,val in [('DelayTime',round(hi-lo,4)),('DryLevel',0),('FeedForwardLevel',1),('FeedBackLevel',0),('ModDepth',0),('WetDryMix',100)]:
            prop(pl,key,'Real32',val)
        prop(pl,'EnableLFO','bool','False')
        prop(pl,'ProcessCenter','bool','True')
        objs=fxnode.find('ObjectLists/ObjectList')
        for ref in list(objs):
            if ref.find(".//Property[@Value='WetDryMix']") is None or ref.find(f".//ObjectRef[@Name='{delay}']") is None:objs.remove(ref)
        assert len(objs)==1
        curve(objs[0],([(0,-100)] if lo else [])+[(lo,-100),(hi,0),(10,0)])
        chain.append(fxnode)
        fxlist.append(fxnode)
    env=chain[-1].find('.//ObjectRef')
    assert env.get('Name')==delay
    wet={}
    for parent in am.iter('ChildrenList'):
        for src in list(parent.findall('Sound')):
            refs=src.find('ReferenceList')
            send=refs.find("Reference[@Name='ReflectionsAuxSend']")
            if send is None:continue
            refs.remove(send)
            pl=src.find('PropertyList')
            pl.remove(pl.find("Property[@Name='ReflectionsVolume']"))
            w=clone(src)
            w.set('Name','M08_'+src.get('Name'))
            wet[src.get('ID')]=w
            pl=w.find('PropertyList')
            prop(pl,'OverrideEffect','bool','True')
            v=pl.find("Property[@Name='Volume']/ValueList/Value")
            v.text=str(float(v.text)-10)
            for i,f in enumerate(chain):
                r=ET.SubElement(w.find('ReferenceList'),'Reference',Name='Effect'+str(i),**{k:f.get(k) for k in ('PluginName','CompanyID','PluginID','PluginType')})
                ET.SubElement(r,'ObjectRef',Name=f.get('Name'),ID=f.get('ID'),WorkUnitID=fx.find('.//WorkUnit').get('ID'))
            w.insert(3,clone(state))
            objs=w.find("ObjectLists/ObjectList[@Name='RTPC']")
            gate=clone(next(r for r in objs if r.find(".//Property[@Value='Volume']") is not None))
            gate.find('.//ObjectRef').attrib=dict(env.attrib)
            curve(gate,[(0,-96),(0.02,-40),(0.1,-15),(0.35,-4),(0.75,0),(10,0)])
            objs.append(gate)
            parent.append(w)
    assert len(wet)==35
    n=0
    for parent in ev.iter('ChildrenList'):
        for action in list(parent.findall('Action')):
            ref=action.find(".//Reference[@Name='Target']/ObjectRef")
            if ref is None or ref.get('ID') not in wet:continue
            w=wet[ref.get('ID')]
            dup=clone(action)
            dup.find(".//Reference[@Name='Target']/ObjectRef").attrib.update(ID=w.get('ID'),Name=w.get('Name'))
            parent.append(dup)
            n+=1
    assert n==35
    for f,t in [(AM,am),(EV,ev),(FX,fx)]:
        ET.indent(t,space='\t')
        t.write(p/f,encoding='utf-8',xml_declaration=True)

def build(tag):
    p=g.out/tag
    assert tag in tags and not p.exists()
    assert g.digest(base/pack).startswith('a49a6fd213eb')
    shutil.copytree(base,p,ignore=shutil.ignore_patterns('.cache*','*.validationcache','*.prof','*.wsettings','GeneratedPCK','GeneratedSoundBanks'))
    author(p)
    b=g.b
    b.WWISE_PROJECT=p
    sb=ET.parse(base/rel.with_suffix('.xml'))
    b.EXPECTED_EVENTS=[v.get('Name') for v in sb.iter('Event')]
    b.EXPECTED_GPS=[v.get('Name') for v in sb.iter('GameParameter')]+[delay]
    import subprocess
    run=subprocess.run
    def audit(cmd,*args,**kwargs):
        result=run(cmd,*args,**kwargs)
        if 'generate-soundbank' in cmd:
            (g.root/'.astra/motor08'/f'{tag}.log').write_text(result.stdout+'\n'+result.stderr,encoding='utf8')
        return result
    subprocess.run=audit
    try:
        print(tag,g.digest(b.generate_bank_and_pck(305)),flush=True)
    finally:
        subprocess.run=run

def verify():
    from collections import Counter
    import struct, math
    def key(name):return struct.pack('<I',g.b.fnv1_32(name))
    a,x=sections(base/rel)
    assert g.digest(base/pack).startswith('a49a6fd213eb')
    for tag in tags:
        p=g.out/tag
        assert (p/ATT).read_bytes()==(base/ATT).read_bytes()
        b,y=sections(p/rel)
        assert a.keys()==b.keys() and all(a[k]==b[k] for k in a if k!=b'BKHD')
        assert x.keys()<=y.keys()
        changed={k for k in x if x[k]!=y[k]}
        assert Counter(k[0] for k in changed)=={2:35,4:6,7:1}
        assert Counter(k[0] for k in y if k not in x)=={1:35,2:35,3:35,16:4}
        for k in changed:
            if k[0]==2:
                assert key('reflections') in x[k] and key('reflections') not in y[k]
                assert key('ENV_DOPPLERCENTS') in y[k]
        for k,v in y.items():
            if k in x:continue
            if k[0]==1:assert v.endswith(struct.pack('<f',-108))
            if k[0]==2:
                for name in [delay,'ENV_DOPPLERCENTS','INSIDE','VIEWPOINT','M08_ground_LP4k','M08_path_0','M08_path_1','M08_path_2']:
                    assert v.count(key(name))==1,name
        taps=[]
        for i in range(3):
            data=y[16,g.b.fnv1_32('M08_path_'+str(i))]
            assert key(delay) in data
            t,dry,forward,feedback=struct.unpack_from('<ffff',data,12)
            assert (dry,forward,feedback)==(0,1,0) and data[28]==0
            taps.append(t)
        assert struct.unpack_from('<Iff',y[16,g.b.fnv1_32('M08_ground_LP4k')],12)==(0,0,4000)
        for h,t in [(30,sum(taps[:2])),(150,sum(taps))]:
            target=1000*(math.hypot(60,h+1.7)-math.hypot(60,h-1.7))/343
            assert abs(target-t)<0.001,(target,t)
        sb=ET.parse(p/rel.with_suffix('.xml')).find('.//SoundBank')
        assert [len(sb.find(k)) for k in ('Media','Events','GameParameters')]==[305,303,45]
        assert Counter(v.get('LibName') for v in sb.iter('Plugin'))=={'Wwise Parametric EQ':2,'Wwise Flanger':3}
        assert (p/rel).read_bytes() in (p/pack).read_bytes()
        assert g.digest(p/pack)=='57247d02099fc383eedfe0c82b1e94fe7d7c8a80ee9fa16c77f9d8f6cef2769d'
        assert g.digest(p/rel)==g.digest(g.out/tags[0]/rel)
        print('PASS',tag,g.digest(p/rel),taps,flush=True)
    return p/pack

if __name__=='__main__':
    assert __debug__ and sys.argv[1:] in (['build'],['verify'])
    if sys.argv[1]=='build':
        for tag in tags:build(tag)
    verify()
