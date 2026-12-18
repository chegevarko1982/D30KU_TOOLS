"""Exercise the actual candidate XML and behavior code, including cold-start edges."""
import xml.etree.ElementTree as ET
import unittest
from test_gpu_v4_rpn import exec_rpn,tokenize_rpn
import elec07 as e


class TestClicks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        model,sound = e.prepare()
        root = ET.parse(model)
        cls.tokens = tokenize_rpn(root.find(".//Component[@ID='D30KU_PANEL06']//UPDATE_CODE").text)
        cls.keys = list(e.old.routes().values())
        cls.before = ET.parse(e.BASE/'sound'/e.SOUND)
        cls.after = ET.parse(sound)

    def test_routes(self):
        changed=0
        for a,b in zip(self.before.iter('Sound'),self.after.iter('Sound'),strict=True):
            raw=a.get('LocalVar')
            if raw in self.keys:
                alias=e.counter(raw)
                self.assertEqual(len(self.after.findall(f".//Sound[@LocalVar='{alias}']")),1)
                self.assertEqual(b.attrib,a.attrib|{'LocalVar':alias})
                self.assertEqual(b.find('Requires').attrib,{'LocalVar':alias})
                self.assertEqual(b.find('Requires/Range').attrib,{'LowerBound':'1.5'})
                self.assertEqual(ET.tostring(a.find('WwiseRTPC')),ET.tostring(b.find('WwiseRTPC')))
                changed+=1
            else:
                self.assertEqual(ET.tostring(a),ET.tostring(b))
        self.assertEqual(changed,118)

    def setUp(self):
        self.env={'L:T154_HOST_READY':1}
        self.t=0

    def tick(self,elapsed=25,clock=0,**changes):
        self.t+=elapsed
        self.env.update({'L:'+k:v for k,v in changes.items()})
        self.env['E:SIMULATION TIME']=self.t/1000
        self.env['L:T154SND_clk_metal']=self.env.get('L:T154SND_clk_metal',0)+clock
        prev=dict(self.env)
        exec_rpn(self.tokens,self.env)
        counts=[k for k in self.env if k.startswith('L:D30KU_E07_')]
        self.assertEqual(self.env.get('L:D30KU_PANEL06_METAL_FALLBACK',0),0)
        return {k[2:] for k in counts if self.env[k]!=prev.get(k,0) and self.env[k]>=1.5}

    def test_all_independent(self):
        self.assertEqual(self.tick(),set())
        for key in self.keys:
            name=e.counter(key)
            self.assertEqual(self.env['L:'+name],1)
            for i,state in enumerate([1,0,1,0]):
                self.assertEqual(self.tick(clock=i%2,**{key:state}),{name})
                self.assertEqual(self.env['L:'+name],i+2)
                self.assertEqual(self.tick(),set())

    def test_recorded_pattern(self):
        self.tick()
        locations=[(637,1),(710,0),(757,1),(813,0),(1030,1),(1087,0),(1143,1),(1210,0)]
        for i,(t,state) in enumerate(locations):
            key='T154_switchers_ovhd_'+('micron_2_on' if i<4 else 'sd75_1_on')
            while self.t<t*10-30:
                self.assertEqual(self.tick(),set())
            self.assertEqual(self.tick(elapsed=t*10-self.t,**{key:state}),{e.counter(key)})

    def test_reset_and_opposite(self):
        a,b=self.keys[:2]
        self.assertFalse(self.tick(**{a:1,b:0}))
        self.assertEqual(self.tick(**{a:0,b:1}),{e.counter(a),e.counter(b)})
        for inhibit,state in [('T154_HOST_READY',0),('T154SND_master_cut',1)]:
            self.assertFalse(self.tick(**{inhibit:state,a:1}))
            self.assertFalse(self.tick(**{inhibit:1-state}))
            self.assertEqual(self.tick(**{a:0}),{e.counter(a)})
        self.assertFalse(self.tick(700,**{a:1}))
        self.assertEqual(self.tick(**{a:0}),{e.counter(a)})
        key='T154_switchers_ovhd_window_heat_1'
        for value in (1,0,-1,0):
            self.assertEqual(self.tick(**{key:value}),{e.counter(key)})


if __name__=='__main__':
    unittest.main()
