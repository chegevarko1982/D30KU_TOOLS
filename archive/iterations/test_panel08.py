"""Offline checks for the spatial patch. No MSFS, bank or DEV writes."""
from collections import Counter
import json
import unittest
import xml.etree.ElementTree as ET
import numpy as np
import panel08 as p
from test_gpu_v4_rpn import exec_rpn,tokenize_rpn


class Spatial(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        files,cls.points=p.generate()
        for name,data in files.items():
            assert (p.WORK/name).read_bytes()==data
        assert cls.points==json.loads((p.WORK/'anchors.json').read_text())
        cls.xml=ET.parse(p.WORK/p.SOUND)
        cls.events=ET.parse(p.WORK/p.e.EV)
        cls.tokens=tokenize_rpn(ET.parse(p.WORK/p.MODEL).find(
            ".//Component[@ID='D30KU_PANEL06']//UPDATE_CODE").text)

    def test_positions(self):
        old=ET.parse(p.BASE/'sound'/p.SOUND)
        orig=old.findall('.//SimVarSounds/Sound')
        new=self.xml.findall('.//SimVarSounds/Sound')
        self.assertEqual(len(new),len(orig)+87)
        names=[s.get('WwiseEvent') for s in new]
        self.assertNotIn(p.FALL,[s.get('LocalVar') for s in new])
        for a,b in zip(orig,new):
            strip=lambda x:{k:v for k,v in x.attrib.items() if not k.startswith('Position') and k!='NodeName'}
            before=strip(a)
            if before.get('LocalVar')==p.FALL:before['LocalVar']=p.UNKNOWN
            self.assertEqual(before,strip(b))
            self.assertEqual([ET.tostring(v) for v in a],[ET.tostring(v) for v in b])
        for i,k in enumerate(p.EXTRA):
            self.assertEqual(names.count(p.event(i)),1)
            node=self.xml.find(f".//Sound[@WwiseEvent='{p.event(i)}']")
            self.assertEqual(node.get('LocalVar'),p.output(i))
            self.assertEqual(node.get('Continuous'),'false')
            self.assertEqual(node.find('WwiseRTPC').get('LocalVar'),'T154SND_master_cut')
        for s in new:
            if s.get('NodeName'):
                self.assertFalse(any('Position'+axis in s.attrib for axis in 'XYZ'))
        for k,r in self.points.items():
            self.assertLess(r.get('error',0),.025)
        for suf in ('ovhd_micron_2_on','ovhd_sd75_1_on','eng_apu_main_switch','eng_apu_start_mode'):
            key='T154_switchers_'+suf
            self.assertEqual(self.xml.find(f".//Sound[@LocalVar='{key}']").get('NodeName'),self.points[key]['node'])

    def test_wwise(self):
        evs=list(self.events.iter('Event'))
        original=list(ET.parse(p.WW/p.e.EV).iter('Event'))
        self.assertEqual(len(evs),len(original)+87)
        self.assertEqual([ET.tostring(n) for n in evs[:len(original)]],[ET.tostring(n) for n in original])
        for n in evs[len(original):]:
            self.assertEqual(n.find(".//Reference[@Name='Target']/ObjectRef").get('Name'),'panel_toggle')
        def short_id(name):
            h=2166136261
            for b in name.lower().encode('ascii'):
                h=((h*16777619)&0xffffffff)^b
            return h
        self.assertEqual(len({short_id(n.get('Name')) for n in evs}),len(evs))
        ids=[int(n.get('ShortID')) for n in self.events.iter('Action')]
        self.assertEqual(len(set(ids)),len(ids))
        before=ET.parse(p.WW/p.e.ATT)
        after=ET.parse(p.WORK/p.e.ATT)
        parent=after.find('.//WorkUnit/ChildrenList')
        new=parent.find("Attenuation[@Name='panel08_switch']")
        self.assertEqual([y.text for y in new.findall(".//Curve[@Name='Spread']//Point/YPos")],['8','8'])
        old=parent.find("Attenuation[@Name='panel07_local']")
        def dry(node):
            return [(v.findtext('XPos'),v.findtext('YPos')) for v in node.findall(".//Curve[@Name='VolumeDry']//Point")]
        self.assertEqual(dry(old),dry(new))
        parent.remove(new)
        self.assertEqual(ET.tostring(before.getroot()),ET.tostring(after.getroot()))
        am=ET.parse(p.WORK/p.e.AM)
        old_am=ET.parse(p.WW/p.e.AM)
        refs=am.findall(".//Reference[@Name='Attenuation']/ObjectRef[@Name='panel08_switch']")
        self.assertEqual(len(refs),3)
        for ref in refs:
            self.assertEqual(ref.get('ID'),new.get('ID'))
            ref.attrib.update(Name=old.get('Name'),ID=old.get('ID'))
        self.assertEqual(ET.tostring(am.getroot()),ET.tostring(old_am.getroot()))
        occupied={int(n.get('ShortID')) for f in (p.e.AM,p.e.ATT,p.e.EV) for n in ET.parse(p.WW/f).iter() if n.get('ShortID')}
        self.assertTrue(occupied.isdisjoint(range(168000000,168000088)))


    def setUp(self):
        self.env={'L:T154_HOST_READY':1}
        self.tick(0)

    def tick(self,ms,**kw):
        self.env.update({'L:'+k:v for k,v in kw.items()})
        self.env['E:SIMULATION TIME']=ms/1000
        exec_rpn(self.tokens,self.env)
        return Counter({k[2:]:v for k,v in self.env.items() if v and (
            k.startswith('L:D30KU_P08_SWITCH_') or k=='L:'+p.UNKNOWN)})

    def test_individual(self):
        expected=Counter()
        for i,key in enumerate(p.EXTRA):
            for j,state in enumerate([1,0]):
                t=i*300+j*150+80
                self.tick(t,**{key:state})
                expected[p.output(i)]+=1
                self.assertEqual(self.tick(t+65),expected,key)

    def test_clocks(self):
        key='T154_switchers_eng_bat1_on'
        for delay in (-25,0,20,34):
            self.setUp()
            for t in sorted({100,100+delay,180,260}):
                out=self.tick(t,**{key:int(t>=100),'T154SND_clk_metal':int(t>=100+delay)})
            self.assertEqual(out,{p.output(p.EXTRA.index(key)):1},delay)

    def test_simultaneous(self):
        keys=['T154_switchers_eng_bat1_on','T154_switchers_eng_bat2_on',p.EXTRA[0],p.EXTRA[1]]
        self.tick(100,**dict.fromkeys(keys,1))
        for t in range(120,320,20):out=self.tick(t)
        self.assertEqual(out,Counter(p.output(p.EXTRA.index(k)) for k in keys))
        self.assertFalse(any(v for k,v in self.env.items() if k.startswith('L:D30KU_P08_Q_')))

    def test_unmatched_and_reset(self):
        self.assertFalse(self.tick(100,T154SND_clk_metal=1))
        self.assertEqual(self.tick(145),{p.UNKNOWN:1})
        self.tick(170,T154SND_master_cut=1)
        self.tick(210,**{p.EXTRA[0]:1})
        self.tick(260,T154SND_master_cut=0)
        self.assertEqual(self.tick(330),{p.UNKNOWN:1})


if __name__=='__main__':
    unittest.main()
