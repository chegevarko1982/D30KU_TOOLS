import unittest
import math
import xml.etree.ElementTree as ET
import elec05 as e
from test_gpu_v4_rpn import exec_rpn, tokenize_rpn


class Logic(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        x = ET.fromstring(e.model((e.BASE/e.MODEL).read_bytes()))
        def tokens(component):
            return tokenize_rpn(x.find(f".//Component[@ID='{component}']//UPDATE_CODE").text)
        cls.bat = tokens('D30KU_ELEC05')
        cls.pan = tokens('D30KU_PANEL06')
        cls.keys = {e.panel.output(r) for r in e.rows()} | {e.panel.fallback(f) for f in e.panel.FAMILIES}

    def tick(self,program,t,**values):
        self.env.update({'L:'+k:v for k,v in values.items()})
        self.env['E:SIMULATION TIME']=t/1000
        exec_rpn(program,self.env)

    def setUp(self):
        self.env={'L:T154_HOST_READY':1}

    def test_batteries(self):
        def run(t,states,cut=0):
            self.tick(self.bat,t,T154SND_master_cut=cut,**{
                f'T154_switchers_eng_bat{i}_on':int(v) for i,v in enumerate(states,1)})
            return [self.env.get(f'L:D30KU_E05_BAT_{i}',0) for i in e.POS]
        self.assertEqual(run(0,'1111'),[0]*4)
        self.assertEqual(run(20,'0000'),[0]*4)
        for i in range(1,5):
            self.assertEqual(run(20+i*20,'1'*i+'0'*(4-i)),[1]*i+[0]*(4-i))
        self.assertEqual(run(130,'1111'),[1]*4)
        run(150,'0000')
        self.assertEqual(run(170,'1111'),[2]*4)
        run(190,'1000')
        self.assertEqual(run(210,'0110'),[2,3,3,2])
        run(240,'0000',1)
        self.assertEqual(run(260,'1111'),[2,3,3,2])
        run(280,'0000')
        self.assertEqual(run(1000,'1111'),[2,3,3,2])

    def hits(self):
        return {k:self.env['L:'+k] for k in self.keys if self.env.get('L:'+k)}

    def test_switches(self):
        switches = {r['lvar']:r for r in e.rows() if r['family'] in ('metal','metal2') and int(r['mode'])!=7}
        self.assertEqual(len(switches),147)
        self.assertEqual(len(set(e.EXTRA)-switches.keys()),87)
        for name in list(switches)+e.EXTRA:
            row = switches.get(name)
            key = e.panel.output(row) if row else e.panel.fallback('metal')
            clk = row['clk'] if row else 'T154SND_clk_metal'
            with self.subTest(name=name):
                self.setUp()
                self.tick(self.pan,0,**{name:0})
                self.tick(self.pan,16,**{name:1})
                self.tick(self.pan,65)
                self.assertEqual(self.hits(),{key:1})
                self.tick(self.pan,100,**{name:0,clk:1})
                self.tick(self.pan,120,**{name:1})
                self.tick(self.pan,140,**{clk:2})
                self.tick(self.pan,220)
                self.assertEqual(self.hits(),{key:3})
                self.tick(self.pan,260,**{name:0})
                self.tick(self.pan,310)
                self.assertEqual(self.hits(),{key:4})

    def test_multiple_switches_one_clock(self):
        names=['T154_switchers_ovhd_agr_on','T154_switchers_eng_fire_buzzer']
        self.tick(self.pan,0)
        self.tick(self.pan,16,T154SND_clk_metal=1,**dict.fromkeys(names,1))
        self.tick(self.pan,66)
        self.assertEqual(self.hits(),{e.panel.output(r):1 for r in e.rows() if r['lvar'] in names})
        self.assertEqual(len(self.hits()),2)

    def test_unpositioned_plastic(self):
        n='T154_switchers_eng_bat1_on'
        self.tick(self.pan,0)
        self.tick(self.pan,16,**{n:1})
        self.tick(self.pan,33,T154SND_clk_plastic=1)
        self.tick(self.pan,90)
        self.assertFalse(self.hits())

    def test_quick_reversal(self):
        n='T154_switchers_ovhd_agr_on'
        self.tick(self.pan,0)
        self.tick(self.pan,16,**{n:1})
        self.tick(self.pan,32,**{n:0})
        self.tick(self.pan,85)
        self.assertEqual(sum(self.hits().values()),2)

    def test_three_position_switches(self):
        for r in e.rows():
            if r['mode']!='7':
                continue
            self.setUp()
            self.tick(self.pan,0)
            self.tick(self.pan,16,**{r['lvar']:-1})
            self.tick(self.pan,66)
            self.assertEqual(self.hits(),{e.panel.output(r):1})

    def test_early_native_and_reset(self):
        n='T154_switchers_ovhd_agr_on'
        self.tick(self.pan,0)
        self.tick(self.pan,15,T154SND_clk_metal=1)
        self.tick(self.pan,30,**{n:1})
        self.tick(self.pan,90)
        self.assertEqual(sum(self.hits().values()),1)
        self.tick(self.pan,110,T154SND_master_cut=1,**{n:0})
        self.tick(self.pan,125,T154SND_master_cut=0,**{n:1})
        self.tick(self.pan,180)
        self.assertEqual(sum(self.hits().values()),1)

    def test_routes(self):
        stage=ET.fromstring(e.stage((e.BASE/e.XML).read_bytes()))
        self.assertFalse(stage.findall(".//Sound[@LocalVar='T154SND_bat_click']"))
        for i,pos in e.POS.items():
            node,=stage.findall(f".//Sound[@LocalVar='D30KU_E05_BAT_{i}']")
            self.assertEqual(node.get('WwiseEvent'),e.EVENT[i])
            self.assertEqual(tuple(float(node.get('Position'+v)) for v in 'XYZ'),pos)
            self.assertEqual(node.find('WwiseRTPC').get('LocalVar'),'T154SND_master_cut')
            for camera in [(-.491,.732,19.383),(.49,.732,19.383),(-.013,.76,18.189)]:
                self.assertLess(math.dist(camera,pos),e.GAIN[-1][0])
        self.assertEqual(len(stage.findall(".//VolumeCurve[@LocalVar='T154M_ST_EFB_VOL']")),6)
        self.assertEqual(len(stage.findall(".//WwiseRTPC[@RTPCName='D30KU_GSH_MODE']")),45)
