"""PANEL-07. Apply after ELEC-05 in an isolated Wwise project only."""
import copy
import json
import shutil
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path
import elec05 as base

ROOT = base.ROOT
WORK = ROOT/'.astra/panel07'
AUDIO = ROOT/'Tu154M-v0.5.5-Full/SDK-Dev/SDKProject/PackageSources/Audio'
MEDIA = Path('FlightSim.mediaid')
CENTER = (0,.75,19.1)
# sound.xml metres, X reversed from glTF. Shared counters use a zone centre.
PARK = (-.734,.119,20.269)
NVU = (.139,.024,19.626)
ABSU = (-.146,.012,19.585)
LIGHT = (.747,1.012,17.716)
LEGACY = {
    'flap_lever': (0,.969,19.994),  # nodes 405/406, not flaps_sel
    'gear_lever': (.251,.959,19.943),
    'throttle_click': (.012,-.194,19.796),
    'trim_click': (.055,.721,20.022),
    'park_off': PARK, 'park_on': PARK,
    'nvu_push': NVU, 'nvu_release': NVU,
    'absu_dn': ABSU, 'absu_up': ABSU,
    'fe_light': LIGHT, 'knob_squeak': LIGHT,
    'btn_plastic': CENTER, 'D30KU_CAP_LEGACY': CENTER,
    'clk_ark': (0,1.02,19.55), 'rod': CENTER,
}
CURVE = [(0,0),(.6,0),(1,-1.34),(1.5,-2.77),(2,-4),(2.5,-8),
         (3,-16),(3.5,-32),(3.85,-60),(4,-200)]
PROFILE = 'panel07_local'
N = len(LEGACY)

def guid(key):
    return '{'+str(uuid.uuid5(uuid.NAMESPACE_URL,'D30KU/panel07/'+key)).upper()+'}'

def profile(tree):
    att = copy.deepcopy(tree.find(".//Attenuation[@Name='panel06_c']"))
    att.attrib.update(Name=PROFILE,ID=guid(PROFILE),ShortID='160000000')
    att.find("./PropertyList/Property[@Name='RadiusMax']").set('Value','4')
    for curve in att.iter('Curve'):
        key = curve.get('Name')
        curve.set('ID',guid(key))
        points = {'VolumeDry': CURVE, 'Spread': [(0,40),(4,40)]}[key]
        pl = curve.find('PointList')
        pl.clear()
        for i,(x,y) in enumerate(points):
            p = ET.SubElement(pl,'Point')
            for k,v in [('XPos',x),('YPos',y),('Flags',5 if not i else 37 if i==len(points)-1 else 0),('SegmentShape','Linear')]:
                ET.SubElement(p,k).text=str(v)
    tree.find('.//WorkUnit/ChildrenList').append(att)

def position(obj, ref):
    props = obj.find('PropertyList')
    for name,kind,value in [('3DSpatialization','int16','2'),('OverridePositioning','bool','True')]:
        prop = props.find(f"Property[@Name='{name}']")
        if prop is None:
            prop = ET.SubElement(props,'Property',Name=name,Type=kind)
        prop.set('Value',value)
    refs = obj.find('ReferenceList')
    if refs is None:
        refs = ET.Element('ReferenceList')
        obj.insert(1,refs)
    old = refs.find("Reference[@Name='Attenuation']")
    if old is not None:
        refs.remove(old)
    refs.append(copy.deepcopy(ref))

def generate():
    raw = base.generated()
    trees = {k:ET.fromstring(v) for k,v in raw.items() if k!=base.MODEL}
    stage,events,actors,att = [trees[k] for k in (base.XML,base.EV,base.AM,base.ATT)]
    media = trees[MEDIA] = ET.parse(base.BASE/MEDIA).getroot()
    lang = media.find(".//Language[@Name='SFX']")
    profile(att)
    objs = actors.find('.//ActorMixer/ChildrenList')
    template = objs.find("Sound[@Name='elec03_bat_click']")
    ref = copy.deepcopy(template.find("./ReferenceList/Reference[@Name='Attenuation']"))
    ref.find('ObjectRef').attrib.update(Name=PROFILE,ID=guid(PROFILE))
    ev = events.find('.//WorkUnit/ChildrenList')
    sample = ev.find(f"Event[@Name='{base.PREFIX+base.CLICK}']")
    clock = stage.find(".//Sound[@WwiseEvent='panel_toggle']/WwiseRTPC")
    files = {}
    for i,(key,pos) in enumerate(LEGACY.items(),1):
        lv = key if key.startswith('D30KU_') else 'T154SND_'+key
        s, = stage.findall(f".//Sound[@LocalVar='{lv}']")
        assert s.get('Continuous')=='false' and s.get('ViewPoint')=='Inside'
        assert [x.tag for x in s]==['VolumeCurve'] and s[0].get('LocalVar')=='T154SND_master_cut'
        assert [(p.get('SimValue'),p.get('Output')) for p in s[0]]==[('0','100'),('1','0')]
        wav = s.attrib.pop('FileName')+'.wav'
        files[Path('Originals/SFX')/wav] = (AUDIO/wav).read_bytes()
        name = 'panel07_'+key.lower()
        s.attrib.update(WwiseData='true',WwiseEvent=name)
        s[:] = [copy.deepcopy(clock)]
        s.attrib.update({'Position'+k:str(v) for k,v in zip('XYZ',pos)})
        obj,event = copy.deepcopy(template),copy.deepcopy(sample)
        ident = 160000000+i*10
        for node in [obj,event]:
            for x in node.iter():
                if x.tag in ('Sound','Event','Action','AudioFileSource','ActiveSource','RTPC','Curve'):
                    x.set('ID',guid(name+'/'+('AudioFileSource' if x.tag=='ActiveSource' else x.tag)))
                if x.tag in ('Sound','RTPC','Action'):
                    x.set('ShortID',str(ident+{'Sound':1,'RTPC':2,'Action':4}[x.tag]))
        obj.set('Name',name)
        obj.find(".//Property[@Name='Volume']/ValueList/Value").text = '-4' if key=='flap_lever' else '0'
        src = obj.find('.//AudioFileSource')
        src.set('Name',name)
        src.find('AudioFile').text = wav
        obj.find('.//ActiveSource').set('Name',name)
        assert lang.find(f"File[@Name='{wav}']") is None
        entry = ET.SubElement(lang,'File',Name=wav)
        ET.SubElement(ET.SubElement(entry,'WObject',ID=src.get('ID')),'MediaID',ID=str(ident+3))
        event.set('Name',base.PREFIX+name)
        event.find(".//Reference[@Name='Target']/ObjectRef").attrib.update(Name=name,ID=obj.get('ID'))
        ev.append(event)
        objs.append(obj)
    for s in stage.iter('Sound'):
        k = s.get('WwiseEvent','')
        if not k.startswith('panel'):
            continue
        if 'PositionZ' not in s.attrib:
            s.attrib.update({'Position'+k:str(v) for k,v in zip('XYZ',CENTER)})
    for obj in objs:
        if obj.get('Name','').startswith('panel'):
            position(obj,ref)
    for k,t in trees.items():
        ET.indent(t,space='  ' if k in (MEDIA,base.XML) else '\t')
        raw[k] = ET.tostring(t,encoding='utf-8',xml_declaration=True).replace(b'\n',b'\r\n')
    return raw | files

def author(folder):
    assert __debug__ and folder.resolve().is_relative_to(ROOT/'.astra')
    assert all(base.sha((folder/k).read_bytes())==v for k,v in base.PRE.items())
    data = generate()
    for k,v in data.items():
        f = folder/k
        assert f.resolve().is_relative_to(folder.resolve())
        assert not f.exists() or f.read_bytes()==(base.BASE/k).read_bytes()
        f.write_bytes(v)
    return verify(folder)

def verify(folder):
    assert __debug__
    data = generate()
    for k,v in data.items():
        actual = (folder/k).read_bytes()
        if k==MEDIA and actual!=v:
            # Wwise 2022.1.13 rewrites XML and adds 95 Windows conversion hashes.
            # Pin both exact revisions, including the complete MediaID mapping.
            assert base.sha(v)=='56ada8aa4788552c3ba0af9b3952f0ec75621d6096987a4d21457488207fc939'
            assert base.sha(actual)=='fa26b0617e8a8f958f9566d225f1e3326c290e7f24e627e863caa650c4ca213c'
            data[k]=actual
        else:
            assert actual==v,k
    stage,ev,am,att = [ET.parse(folder/k) for k in (base.XML,base.EV,base.AM,base.ATT)]
    assert len(list(ev.iter('Event')))==287+N
    profile_node = att.find(f".//Attenuation[@Name='{PROFILE}']")
    assert profile_node.get('ID')==guid(PROFILE)
    points = profile_node.findall(".//Curve[@Name='VolumeDry']/PointList/Point")
    assert [(float(p.findtext('XPos')),float(p.findtext('YPos'))) for p in points]==CURVE
    targets = {e.get('Name'):e.find(".//Reference[@Name='Target']/ObjectRef") for e in ev.iter('Event')}
    objects = {o.get('ID'):o for o in am.find('.//ActorMixer/ChildrenList')}
    routes = []
    for s in stage.iter('Sound'):
        name = s.get('WwiseEvent','')
        if not name.startswith('panel'):
            continue
        xyz = [float(s.get('Position'+axis)) for axis in 'XYZ']
        assert 17<xyz[2]<22 and abs(xyz[0])<2
        obj = objects[targets[base.PREFIX+name].get('ID')]
        assert obj.find("./ReferenceList/Reference[@Name='Attenuation']/ObjectRef").get('ID')==guid(PROFILE)
        assert obj.find("./PropertyList/Property[@Name='3DSpatialization']").get('Value')=='2'
        assert s.find("WwiseRTPC[@RTPCName='D30KU_T154SND_MASTER_CUT']") is not None
        if name.startswith('panel07_'):
            src = obj.find('.//AudioFileSource')
            assert src.get('ID')==obj.find('.//ActiveSource').get('ID')
            assert (folder/'Originals/SFX'/src.findtext('AudioFile')).is_file()
            assert float(obj.findtext(".//Property[@Name='Volume']/ValueList/Value"))==(-4 if name=='panel07_flap_lever' else 0)
        routes.append(name)
    assert len([n for n in routes if n.startswith('panel07_')])==N
    print('PASS',len(routes),'local panel events,',N,'new mono sources')
    return {str(k):base.sha(v) for k,v in data.items()}

if __name__=='__main__':
    from gsh01_author import listing,verifyconsole
    dest = WORK/'author'
    if not dest.exists():
        shutil.copytree(base.BASE,dest,ignore=shutil.ignore_patterns(
            '.cache*','*.validationcache','*.prof','*.wsettings','GeneratedPCK','GeneratedSoundBanks'))
        hashes = author(dest)
    else:
        hashes = verify(dest)
    assert listing(dest)==listing(base.BASE)|hashes
    assert verifyconsole(base.BASE)==verifyconsole(dest)
    (WORK/'verified.json').write_text(json.dumps(hashes,indent=2))
