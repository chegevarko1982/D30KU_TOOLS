"""Build WWISE-03 in an independent authoring folder. Never edit the W2 project."""
import copy, json, math, shutil, subprocess, sys, tempfile, wave
import xml.etree.ElementTree as ET
import numpy as np
import wwise02_build as b
from wwise03_check import DEFAULT_W2_SHA256
from pathlib import Path

root = Path(__file__).resolve().parents[1]
old = root/'WwiseProject'
backup = old/'W2Backup'
project = root/'Wwise03'
pck = 'D30KU_Tu154M.PC.PCK'
w2 = {'sound.xml': DEFAULT_W2_SHA256, pck: 'a7619084906db39a591b3871e780e4761bd7ad95916e80b752e2ec7dfd25ba1b'}
apu = 'd30_apu_run_inside_rpm'
rpm = 'D30KU_APU_RPM'
rpm_id = b.guid_seq(0x7000, 1)
sha = b.sha256_file

def guard(folder, hashes):
    for name, digest in hashes.items():
        path = folder/name
        if path.resolve()!=path or sha(path)!=digest:
            raise ValueError(f'Unexpected file {path}')

def normalize(proj, names):
    records = []
    for name in sorted(names):
        src = b.AUDIO_DIR/(name+'.wav')
        dst = proj/'Originals/SFX'/src.name
        with wave.open(str(src)) as f:
            assert (f.getframerate(),f.getsampwidth(),f.getnchannels())==(48000,2,1)
            x = np.frombuffer(f.readframes(f.getnframes()),'<i2').astype(float)/32768
        mode = int(name.endswith(('_starter','_ignition','_shutdown')))
        before = b._measure_wav(x,48000)
        gain = min(-18-before[mode], -2-before[2])
        y = np.rint(x*32768*10**(gain/20))
        assert np.max(abs(y))<32767
        if not dst.exists():
            with wave.open(str(dst),'wb') as f:
                f.setparams((1,2,48000,len(x),'NONE','NONE'))
                f.writeframes(y.astype('<i2').tobytes())
        with wave.open(str(dst)) as f:
            got = np.frombuffer(f.readframes(f.getnframes()),'<i2')
            assert np.array_equal(got,y), name
        after = b._measure_wav(got.astype(float)/32768,48000)
        assert abs(after[mode]+18)<0.01 and after[2]<=-1.999
        records.append(dict(name=name,sha_source=sha(src),sha_normalized=sha(dst),
                            mode=['rms','active90'][mode],gain_db=gain,before=before,after=after))
    assert len(records)==48
    (proj/'Normalization.json').write_text(json.dumps(records,indent=2))
    return {r['name']:r['gain_db'] for r in records}

def engine(text,i):
    return (text.replace('e1_left','e'+i+{'2':'_center','3':'_right'}[i])
            .replace('e1_', 'e'+i+'_').replace('eng1_', 'eng'+i+'_')
            .replace('E1_INT_G','E'+i+'_INT_G').replace('N2_1','N2_'+i)
            .replace('N2:1','N2:'+i))

def sound_xml(src,stage):
    templates = [s for s in src.iter('Sound') if s.get('WwiseData')=='true']
    assert len(templates)==4
    a = src.find(".//Sound[@FileName='"+apu+"']")
    curves = [a.find(k+'Curve') for k in ('Volume','Pitch')]
    for c in curves:
        a.remove(c)
    a.attrib.pop('FileName')
    a.set('WwiseEvent','apu_inside_rpm')
    a.set('WwiseData','true')
    ET.SubElement(a,'WwiseRTPC',LocalVar=curves[0].get('LocalVar'),RTPCName=rpm)
    for i,side in [('2','center'),('3','right')]:
        prefix = f'd30_e{i}_{side}_inside_'
        seen=set()
        for parent in src:
            for node in list(parent):
                fn=node.get('FileName','')
                if not fn.startswith(prefix): continue
                tag=fn[len(prefix):]
                idx={'starter':0,'ignition':1,'shutdown':2}.get(tag,3)
                pos=list(parent).index(node)
                parent.remove(node)
                if idx in seen: continue
                seen.add(idx)
                repl=ET.fromstring(engine(ET.tostring(templates[idx],encoding='unicode'),i))
                for sub in repl.iter():
                    for key in ('EngineIndex','Index'):
                        if sub.get(key)=='1': sub.set(key,i)
                if idx==3: repl.set('PositionX','0.0' if i=='2' else '3.0')
                parent.insert(pos,repl)
        assert len(seen)==4
    ET.indent(src,space='  ')
    ET.ElementTree(src).write(stage/'sound.xml',encoding='utf-8',xml_declaration=True)
    return curves

def author(proj, curves, gains):
    paths={p.relative_to(proj).parts[0]:p for p in proj.rglob('D30KU_Tu154M.wwu')}
    docs={k:ET.parse(paths[k]).getroot() for k in ['Events','Game Parameters','Actor-Mixer Hierarchy']}
    gp=docs['Game Parameters'].find('.//ChildrenList')
    ev=docs['Events'].find('.//ChildrenList')
    am=docs['Actor-Mixer Hierarchy'].find('.//ActorMixer/ChildrenList')
    forbidden=set((proj/'structureIDs.txt').read_text().split()) | set((proj/'mediaIDs.txt').read_text().split())
    alloc=b.IdAllocator(forbidden | {x.get('ShortID') for d in docs.values() for x in d.iter()})
    alloc.next_short=103000001
    groups=[(gp,[gp[1],gp[2]]),(ev,list(ev)),(am,list(am))]
    for i in ('2','3'):
        ids={x.get('ID') for _,items in groups for item in items for x in item.iter()
             if x.get('ID') and x.tag not in ('ObjectRef','ActiveSource')}
        for target,items in groups:
            for item in items:
                clone=copy.deepcopy(item)
                if i=='2' and clone.tag=='BlendContainer':
                    children=clone.find('ChildrenList')
                    children.remove(children.find("Sound[@Name='e1_in_low_frequency_bed']"))
                for x in clone.iter():
                    if x.text: x.text=engine(x.text,i)
                    if 'Name' in x.attrib: x.set('Name',engine(x.get('Name'),i))
                    if x.get('ID') in ids: x.set('ID',x.get('ID').replace('{B1E1','{B1E'+i))
                    if 'ShortID' in x.attrib: x.set('ShortID',alloc.alloc_short_id())
                target.append(clone)
    param=copy.deepcopy(gp[1])
    param.set('Name',rpm)
    param.set('ID',rpm_id)
    param.find('Comment').text=curves[0].get('LocalVar')
    gp.append(param)
    specs=[]
    for c,prop,convert in zip(curves,['Volume','Pitch'],[b.legacy_vol_to_db,b.legacy_pitch_to_cents]):
        xs,ys=zip(*[(float(pt.get('SimValue')),float(pt.get('Output'))) for pt in c])
        grid=sorted(set(xs)|set(range(121))|{3.01,3.1,3.25,3.5,3.75})
        pts=[(x,convert(float(np.interp(x,xs,ys)))) for x in grid]
        specs.append((prop,rpm,rpm_id,pts))
    sid=b.guid_seq(0x7000,2)
    bus=('miscellaneous_inside_generic','{893FB4F8-B5B7-4DD2-9589-F17E7FFDF1A0}',b.BUS_WU)
    am.append(b.make_sound_element(alloc,apu,apu+'.wav',sid,alloc.alloc_short_id(),
        b.guid_seq(0x7000,3),round(-gains[apu],2),bus,True,specs,0x7001))
    event=copy.deepcopy(ev[3])
    event.set('Name','Play_D30KU_Tu154M_apu_inside_rpm')
    event.set('ID',b.guid_seq(0x7000,4))
    act=event.find('.//Action')
    act.set('ID',b.guid_seq(0x7000,5))
    act.set('ShortID',alloc.alloc_short_id())
    ref=act.find(".//Reference[@Name='Target']/ObjectRef")
    ref.set('Name',apu)
    ref.set('ID',sid)
    ev.append(event)
    for k,d in docs.items(): b.write_wwise_xml(paths[k],d)
    assert {Path(x.text).stem for x in am.iter('AudioFile')}==set(gains)
    assert len(list(am.iter('Sound')))==51
    b.EXPECTED_EVENTS=[e.get('Name') for e in ev]
    b.EXPECTED_GPS=[p.get('Name') for p in gp]
    assert len(set(b.EXPECTED_EVENTS))==13 and len(set(b.EXPECTED_GPS))==9

def validate(stage):
    subprocess.run([sys.executable,'-B',str(root/'wwise03_check.py'),'--baseline',
                    str(backup/'sound.xml'),'--test-dir',str(stage)],check=True)

def build(proj):
    shutil.copytree(old,proj,ignore=shutil.ignore_patterns('.cache*','*.prof','*.wsettings',
        '*.validationcache','GeneratedPCK','GeneratedSoundBanks','PilotStage*','W2Backup'))
    stage=proj/'Stage'
    stage.mkdir()
    src=ET.parse(backup/'sound.xml').getroot()
    names={x.get('FileName') for x in src.iter('Sound') if x.get('FileName','').startswith(
        ('d30_e2_center_inside_','d30_e3_right_inside_'))}
    names.update(x.stem for x in (proj/'Originals/SFX').glob('d30_e1_left_inside_*.wav'))
    gains=normalize(proj,names|{apu})
    author(proj,sound_xml(src,stage),gains)
    b.WWISE_PROJECT=proj
    bank=b.generate_bank_and_pck(48)
    shutil.copyfile(bank,stage/pck)
    validate(stage)
    hashes={n:sha(stage/n) for n in w2}
    (proj/'Stage.json').write_text(json.dumps(hashes,indent=2))
    print(hashes)

if __name__=='__main__':
    guard(backup,w2)
    if project.exists(): raise FileExistsError(project)
    with tempfile.TemporaryDirectory(dir=root) as temp:
        candidate=Path(temp)/'Wwise03'
        build(candidate)
        candidate.rename(project)
