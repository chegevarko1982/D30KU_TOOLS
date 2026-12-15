"""MECH-03. Author an isolated Wwise project from PANEL-01 and the accepted EXT-02 Stage."""
import argparse, copy, json, shutil, re
from pathlib import Path
import xml.etree.ElementTree as ET
import numpy as np
from scipy.io import wavfile
import door01_build as db
import door01_check as d
import window_build as w
import wwise02_build as b
import switch_build as panel
import window_check
import mech_sources as pcm

BASE=panel.PROJECT
EXT=BASE/'EXT-02-D/Stage'
PROJECT=d.ROOT/'Wwise03-MECH03'
# Effective radiator centres, metres from datum, x right / y up / z forward.
# Main gear position from contact point stations; nose lock is a quieter path.
LAYERS={
    'left': ('flaps',(-7.4,-.9,-4.8),-5),
    'right': ('flaps',(7.4,-.9,-4.8),-5),
    'down': ('down_motion',(0,-1.7,-2.79),-2),
    'up': ('up_motion',(0,-1.7,-2.79),-2),
    'lock': ('lock',(0,-1.7,-2.79),-3),
    'nose': ('lock',(0,-1.6,15.66),-15),
    'air': ('gear_air',(0,-2.35,-2.79),-10)}
CURVES={
    'Inside': ([(0,0),(4,0),(8,-1),(12,-3),(17,-6),(23,-9),(30,-14),(41,-26),(48,-200)],
               [(0,22),(8,27),(15,32),(23,37),(32,41),(48,55)],[(0,82),(8,68),(23,55),(48,70)]),
    'Outside': ([(0,0),(4,0),(8,-3),(16,-9),(32,-15),(64,-23),(120,-38),(180,-200)],
                [(0,0),(8,0),(32,15),(64,25),(180,50)],[(0,55),(8,30),(32,15),(180,10)])}
SPEED=[(0,-200),(25,-60),(55,-18),(100,-6),(150,0),(240,2),(600,2)]
OLD=['t154_f_gear_lock','t154_s_new_snds_gear_noise','d30_gear_extend_inside','d30_gear_retract_inside']
def layers():
    for view in CURVES:
        for key,(source,pos,vol) in LAYERS.items():
            yield 'mech_'+view.lower()+'_'+key,view,key,source,pos,vol+(3 if view=='Outside' else 0)

def attenuation(doc,alloc,view):
    prefix=0xE500+list(CURVES).index(view)
    cl=doc.find('.//ChildrenList')
    obj=copy.deepcopy(cl[0])
    obj.attrib.update(Name='mech_'+view,ID=b.guid_seq(prefix,1),ShortID=alloc.alloc_short_id())
    db.set_property(obj,'RadiusMax','Real64',str(CURVES[view][0][-1][0]))
    curves=obj.find('CurveUsageInfoList')
    for j,(tag,flags,pts) in enumerate(zip(('VolumeDry','LowPassFilter','Spread'),('3','65537','1'),CURVES[view])):
        old=curves.find(tag+'Usage')
        curves.insert(list(curves).index(old),db.make_curve_usage(tag+'Usage',tag,b.guid_seq(prefix,j+2),flags,pts))
        curves.remove(old)
    cl.append(obj)
    return obj.get('Name'),obj.get('ID'),db.ATT_WU_ID

def author(dst,paths):
    docs={rel:ET.parse(dst/rel).getroot() for rel in w.WORK}
    am=docs[d.AM_REL].find('.//ActorMixer/ChildrenList')
    events=docs[d.EV_REL].find('.//ChildrenList')
    gps={x.get('Name'):x.get('ID') for x in docs[d.GP_REL].iter('GameParameter')}
    gp=ET.SubElement(docs[d.GP_REL].find('.//ChildrenList'),'GameParameter',Name=DEPLOY,ID=b.guid_seq(0xE505,1))
    for prop,value in [('InitialValue','0'),('Min','0'),('Max','100')]:
        db.set_property(gp,prop,'Real64',value)
    gps[DEPLOY]=gp.get('ID')
    busdoc=ET.parse(dst/'Master-Mixer Hierarchy/Default Work Unit.wwu')
    ids=ET.parse(dst/'FlightSim.mediaid')
    sfx=ids.find(".//MediaIDs/Language[@Name='SFX']")
    forbidden={x.get('ShortID') for doc in docs.values() for x in doc.iter()}
    forbidden.update(x.get('ID') for x in ids.iter('MediaID'))
    for filename in ('mediaIDs.txt','structureIDs.txt'):
        forbidden.update((dst/filename).read_text().split())
    alloc=b.IdAllocator(forbidden)
    alloc.next_short=118000001
    short=alloc.alloc_short_id
    atts={v:attenuation(docs[d.ATT_REL],alloc,v) for v in CURVES}
    for i,(name,view,key,source,pos,vol) in enumerate(layers()):
        prefix=0xE510+i
        busname='miscellaneous_inside_generic' if view=='Inside' else 'miscellaneous_outside'
        bus=(busname,busdoc.find(f".//Bus[@Name='{busname}']").get('ID'),busdoc.find('.//WorkUnit').get('ID'))
        sid=b.guid_seq(prefix,2)
        filename=name+'.wav'
        r,x=wavfile.read(paths[source])
        if key=='right':
            x=np.roll(x,35460)
        wavfile.write(dst/d.ORIG_REL/filename,r,x)
        specs=[('Volume',w.MASTER,gps[w.MASTER],[(0.,0.),(1.,-200.)])]
        if key=='air':
            specs.append(('Volume',w.TAS,gps[w.TAS],SPEED))
            specs.append(('Volume',DEPLOY,gps[DEPLOY],EXPOSURE))
        loop=source!='lock'
        snd=b.make_sound_element(alloc,name,filename,b.guid_seq(prefix,1),short(),sid,vol,bus,loop,specs,prefix)
        db.set_attenuation_ref(snd,atts[view])
        if loop:
            db.set_virtual_voice(snd)
        am.append(snd)
        obj=ET.SubElement(ET.SubElement(sfx,'File',Name=filename),'WObject',ID=sid)
        ET.SubElement(obj,'MediaID',ID=short())
        for j,eventname in enumerate(event_names(name,key)):
            evt=copy.deepcopy(events.find('Event'))
            evt.attrib.update(Name='Play_D30KU_Tu154M_'+eventname,ID=b.guid_seq(prefix,30+j*2))
            act=evt.find('.//Action')
            act.attrib.update(ID=b.guid_seq(prefix,31+j*2),ShortID=short())
            db.set_property(act,'FadeTime','Real64','0.09' if loop else '0')
            act.find(".//Reference[@Name='Target']/ObjectRef").attrib.update(Name=name,ID=snd.get('ID'))
            events.append(evt)
    for rel in w.WORK:
        b.write_wwise_xml(dst/rel,docs[rel])
    ET.indent(ids,space='  ')
    ids.write(dst/'FlightSim.mediaid',encoding='utf-8',xml_declaration=True)
    b.EXPECTED_EVENTS=[e.get('Name') for e in events]
    b.EXPECTED_GPS=list(gps)
def event_names(name,key):
    return [name]

def xml_bytes():
    raw=(EXT/'sound.xml').read_bytes()
    for filename in OLD:
        raw,n=re.subn(rb'    <Sound [^>]*FileName="'+filename.encode()+rb'"[^>]*>.*?</Sound>\r?\n',b'',raw,flags=re.S)
        assert n==1
    items=[]
    for name,view,key,source,pos,vol in layers():
        snd=ET.Element('Sound',WwiseData='true',WwiseEvent=name,ViewPoint=view,
                       PositionX=str(pos[0]),PositionY=str(pos[1]),PositionZ=str(pos[2]))
        if source=='lock':
            snd.attrib.update(LocalVar='T154SND_gear_lock',Continuous='false')
        else:
            sim='TRAILING EDGE FLAPS '+key.upper()+' PERCENT' if source=='flaps' else GEAR
            snd.attrib.update(SimVar=sim,Units='PERCENT',Index='0',Continuous='true',FadeOutType='1',FadeOutTime='0.16')
            if key=='air':
                ET.SubElement(snd,'Range',LowerBound='1',UpperBound='101')
                ET.SubElement(snd,'WwiseRTPC',SimVar='AIRSPEED TRUE',Units='knots',RTPCName=w.TAS)
                ET.SubElement(snd,'WwiseRTPC',SimVar=GEAR,Units='PERCENT',Index='0',RTPCName=DEPLOY)
            else:
                snd.attrib.update(Derived='true',ContinuousStopDelay='0.08')
                if key!='up':
                    ET.SubElement(snd,'Range',LowerBound='0.01',UpperBound='200')
                if key!='down':
                    ET.SubElement(snd,'Range',LowerBound='-200',UpperBound='-0.01')
        ET.SubElement(snd,'WwiseRTPC',LocalVar='T154SND_master_cut',RTPCName=w.MASTER)
        ET.indent(snd,space='  ',level=2)
        items.append(b'    '+ET.tostring(snd,encoding='utf-8')+b'\n')
    end=b'  </SimVarSounds>'
    assert raw.count(end)==1
    return raw.replace(end,b''.join(items)+end)

GEAR='GEAR TOTAL PCT EXTENDED'
DEPLOY='D30KU_MECH_GEAR_PCT'
EXPOSURE=[(0,-200),(1,-55),(15,-17),(50,-5),(100,0)]
COUNT=164+len(LAYERS)*2

def verify(dst):
    stage=dst/'Stage'
    assert (stage/'sound.xml').read_bytes()==xml_bytes()
    media,objects=window_check.unpack(stage/d.PCK_NAME)
    old,before=window_check.unpack(EXT/d.PCK_NAME)
    assert len(media)==COUNT and old.items()<=media.items()
    changed={k for k,v in before.items() if objects.get(k)!=v}
    assert changed <= {(7,100000011)},changed
    meta=ET.parse(dst/d.META_REL)
    events={x.get('Name'):x for x in meta.findall('.//Events/Event')}
    assert len(events)==27+len(LAYERS)*2
    assert len(meta.findall('.//GameParameters/GameParameter'))==23
    for name,view,key,source,pos,vol in layers():
        ev=events['Play_D30KU_Tu154M_'+name]
        assert ev.get('DurationType')==('OneShot' if source=='lock' else 'Infinite'),(name,ev.attrib)
    print('MECH-03 PASS',len(media),'media',len(events),'events',len(objects),'HIRC')

def build(dst):
    dst=dst.resolve()
    if not __debug__ or dst.exists() or not (dst==PROJECT or dst.is_relative_to((d.ROOT/'.astra').resolve())):
        raise ValueError('Choose a fresh local project')
    panel.verify(BASE)
    import wwise_current as current
    current.p.guard(EXT,current.expected('EXT' if 'EXT' in current.projects else 'All'))
    paths=pcm.generate()
    shutil.copytree(BASE,dst,ignore=shutil.ignore_patterns('.cache*','*.prof','*.wsettings','*.validationcache',
        'GeneratedPCK','GeneratedSoundBanks','Stage','Stage.json','*.akd','EXT-02-D'))
    author(dst,paths)
    b.WWISE_PROJECT=dst
    pck=b.generate_bank_and_pck(COUNT)
    stage=dst/'Stage'
    stage.mkdir()
    for file in EXT.glob('*.wav'):
        shutil.copyfile(file,stage/file.name)
    shutil.copyfile(pck,stage/d.PCK_NAME)
    (stage/'sound.xml').write_bytes(xml_bytes())
    hashes={p.name:d.sha256_file(p) for p in sorted(stage.iterdir())}
    (dst/'Stage.json').write_text(json.dumps(hashes,indent=2))
    print(hashes)
    verify(dst)

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('out',type=Path)
    build(parser.parse_args().out)
