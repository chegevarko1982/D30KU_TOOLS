"""Compose the four source patches without installing anything in Community."""
import copy
import json
from pathlib import Path
import shutil
import sys
import unittest
import xml.etree.ElementTree as ET
import elec07 as e
import panel08 as p
import clock01 as c
import devmode as d
import live01_build as build
from test_gpu_v4_rpn import tokenize_rpn
import test_panel08
import test_elec07

W=build.W
SRC=W/'candidate'
MODEL=Path('Model')/p.MODEL
SOUND=Path('Audio/sound.xml')
WASM=Path('Panel/tu154_native.wasm')
PCK=Path('Audio')/build.M.PCK.name
CLOCK_FILES=[Path('Model')/f.name for f in (c.GLTF,c.BIN,c.e.MODEL)]
FILES=[MODEL,SOUND,WASM,PCK,*CLOCK_FILES]
START='Local DevMode RC-40 / MOTOR-11 + EFB-03'
TITLE='LIVE-01 / RC-40 / MOTOR-11 / EFB-04 / ELEC-07 / PANEL-08 / CLOCK-01'


def one(tree,key):
    a,=tree.findall(f".//Sound[@LocalVar='{key}']")
    return a


def author():
    build.bank_check()
    c.check_inputs()
    data,_=p.generate()
    elect=e.generate()
    for rel,v in data.items():
        assert (p.WORK/rel).read_bytes()==v
    for rel in build.WWFILES:
        assert data[rel]==(build.BANK/rel).read_bytes()
    for rel,v in elect.items():
        assert (e.WORK/rel).read_bytes()==v
    model=p.model_patch(elect[e.MODEL])
    base=ET.parse(p.BASE/'sound'/p.SOUND)
    snd=ET.fromstring(data[p.SOUND])
    elec=ET.fromstring(elect[e.SOUND])
    for key in e.old.routes().values():
        spatial=one(snd,key)
        new=one(elec,e.counter(key))
        assert spatial.get('WwiseEvent')==new.get('WwiseEvent')
        spatial.set('LocalVar',new.get('LocalVar'))
        gate=spatial.find('Requires')
        assert gate.get('LocalVar')=='T154_HOST_READY'
        spatial[ list(spatial).index(gate) ]=copy.deepcopy(new.find('Requires'))
    clock=one(snd,'T154SND_clock_tick_LP')
    assert ET.tostring(clock)==ET.tostring(one(base,'T154SND_clock_tick_LP'))
    clock.set('NodeName',c.EMITTER)
    ref=one(ET.parse(c.CAND/c.SOUND),'T154SND_clock_tick_LP')
    assert ET.canonicalize(ET.tostring(clock))==ET.canonicalize(ET.tostring(ref))
    (SRC/'Audio').mkdir(parents=True,exist_ok=True)
    (SRC/'Model').mkdir(exist_ok=True)
    (SRC/'Panel').mkdir(exist_ok=True)
    (SRC/MODEL).write_bytes(model)
    (SRC/SOUND).write_bytes(ET.tostring(snd,encoding='utf-8',xml_declaration=True))
    for f in CLOCK_FILES:
        ref=c.CAND/'model'/f.name
        assert d.sha(ref)==d.read(c.WORK/'checks.json')['sha256'][f.name]
        shutil.copyfile(ref,SRC/f)
    shutil.copyfile(build.MODULE,SRC/WASM)
    shutil.copyfile(build.BANK/build.M.PCK,SRC/PCK)
    verify(SRC)


def verify(src):
    for f in FILES:
        assert d.sha(src/f)==d.sha(SRC/f)
    assert d.sha(src/WASM)=='9f7470976a9a56bc73511c4fe83bfa56e7bc291aa20038ba2e9ad5f827f3426a'
    assert d.sha(src/PCK)=='3c87baca7cebcb210f0651c33da1678e2ecdf304574031fa4b7305146dd10e0b'
    tree=ET.parse(src/SOUND)
    old=ET.parse(p.WORK/p.SOUND)
    route=e.old.routes()
    for a,b in zip(old.iter('Sound'),tree.iter('Sound'),strict=True):
        k=a.get('LocalVar')
        if k in route.values():
            assert b.get('LocalVar')==e.counter(k)
            assert b.find('Requires').get('LocalVar')==e.counter(k)
            assert b.find('Requires/Range').attrib=={'LowerBound':'1.5'}
            assert a.attrib|{'LocalVar':e.counter(k)}==b.attrib
            assert list(a).index(a.find('Requires'))==list(b).index(b.find('Requires'))
            for x,y in zip(a,b,strict=True):
                if x.tag!='Requires':assert ET.tostring(x)==ET.tostring(y)
        elif k=='T154SND_clock_tick_LP':
            a.set('NodeName',c.EMITTER)
            assert ET.tostring(a)==ET.tostring(b)
        else:
            assert ET.tostring(a)==ET.tostring(b)
    anchors=d.read(p.WORK/'anchors.json')
    scene=c.Scene(src/CLOCK_FILES[0])
    assert len(scene.names[c.EMITTER])==1
    for k,point in anchors.items():
        if k in p.EXTRA:var=p.output(p.EXTRA.index(k))
        elif k in route.values():var=e.counter(k)
        else:var=p.e.panel.output(next(r for r in p.e.rows() if r['lvar']==k))
        s=one(tree,var)
        if 'node' in point:
            assert len(scene.names[point['node']])==1 and s.get('NodeName')==point['node']
        else:
            x,y,z=point['xyz']
            for axis,v in zip('XYZ',(-x,y,z)):
                assert abs(float(s.get('Position'+axis))-v)<1e-6
    meta=ET.parse((build.BANK/build.M.BNK).with_suffix('.xml'))
    events={x.get('Name') for x in meta.iter('Event')}
    routed=set()
    for s in tree.findall(".//Sound[@WwiseData='true']"):
        name=s.get('WwiseEvent')
        if name=='NonCombustion':name='eng'+s.get('EngineIndex')+'_non_combustion'
        elif name=='Combustion':name='eng'+s.get('EngineIndex')+'_combustion_'+s.get('CustomSuffix')
        routed.add(p.e.PREFIX+name)
    assert not routed-events and events-routed=={p.e.PREFIX+'elec03_inverters_lp'},(len(routed),list(routed-events)[:2],list(events-routed)[:2])
    assert len(events)==390
    print('PASS 243 switch positions, 118 first edges, one clock, 389 routes + 1 reserved event')
    tokens=tokenize_rpn(ET.parse(src/MODEL).find(".//Component[@ID='D30KU_PANEL06']//UPDATE_CODE").text)
    class Clicks(test_elec07.TestClicks):
        @classmethod
        def setUpClass(cls):
            cls.tokens=tokens
            cls.keys=list(route.values())
    class Spatial(test_panel08.Spatial):
        @classmethod
        def setUpClass(cls):cls.tokens=tokens
    suite=unittest.TestSuite([Clicks('test_'+n) for n in ('all_independent','recorded_pattern','reset_and_opposite')]+
        [Spatial('test_'+n) for n in ('individual','clocks','simultaneous','unmatched_and_reset')])
    assert unittest.TextTestRunner().run(suite).wasSuccessful()


def promote():
    d.compare(d.baseline(),d.sources(),'expected original')
    root=d.PROJECT/'PackageSources'
    desc=d.PROJECT/d.DEF
    base=W/'before'
    assert desc.read_bytes()==(base/d.DEF).read_bytes() and desc.read_bytes().count(START.encode())==1
    saved=[]
    try:
        for f in FILES:
            dest=root/f
            if f in CLOCK_FILES:
                assert not dest.exists()
            else:
                assert d.sha(dest)==d.sha(base/'PackageSources'/f)
            saved.append(f)
            shutil.copyfile(SRC/f,dest)
        desc.write_bytes(desc.read_bytes().replace(START.encode(),TITLE.encode()))
        verify(root)
        result=d.sources()
        ref=d.baseline()
        diff={k for k in result if result[k]!=ref.get(k)}
        expected={d.COMMON+{'Model':'model','Audio':'sound','Panel':'panel'}[f.parts[0]]+'/'+f.name for f in FILES}
        assert len(result)==2046 and ref.keys()<=result.keys() and expected==diff
        (W/'inputs.json').write_text(json.dumps(result,sort_keys=True,indent=2))
        print('PASS candidate in DevMode, changed or added:',sorted(diff))
    except BaseException:
        shutil.copyfile(base/d.DEF,desc)
        for f in saved:
            if f in CLOCK_FILES:
                if (root/f).is_file():(root/f).rename(W/('rejected-'+f.name))
            else:shutil.copyfile(base/'PackageSources'/f,root/f)
        raise


if __name__=='__main__':
    assert __debug__
    for step in sys.argv[1:]:
        {'author':author,'promote':promote,'verify':lambda:verify(d.PROJECT/'PackageSources')}[step]()
