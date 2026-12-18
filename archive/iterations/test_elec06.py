"""Static bindings and RC-40 clock replay for the overhead changes."""
import unittest
import xml.etree.ElementTree as ET
import elec06 as m
from test_gpu_v4_rpn import exec_rpn,tokenize_rpn

class Overhead(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mapping=m.routes()
        cls.before=ET.parse(m.XML)
        cls.after=ET.fromstring(m.patch(m.XML.read_bytes()))
        model=ET.fromstring(m.model((m.BASE/'model/TU154M_2024_ext.xml').read_bytes()))
        cls.tokens=tokenize_rpn(model.find(".//Component[@ID='D30KU_PANEL06']//UPDATE_CODE").text)

    def test_only_118(self):
        old=list(self.before.iter('Sound'))
        new=list(self.after.iter('Sound'))
        self.assertEqual(len(old),len(new))
        changed=0
        for a,b in zip(old,new):
            key=a.get('LocalVar')
            if key not in self.mapping:
                self.assertEqual(ET.tostring(a),ET.tostring(b))
                continue
            changed+=1
            self.assertEqual(b.attrib,a.attrib|{'LocalVar':self.mapping[key]})
            self.assertEqual(b.find('Requires').attrib,{'LocalVar':'T154_HOST_READY'})
            self.assertEqual(b.find('Requires/Range').attrib,{'LowerBound':'0.5'})
            self.assertEqual(b.find('WwiseRTPC').attrib,a.find('WwiseRTPC').attrib)
        self.assertEqual(changed,118)

    def test_first_click(self):
        # Sound XML dispatch model, not a simulator playback test.
        names={s.get('LocalVar') for s in self.after.iter('Sound')}
        fallback=m.e.panel.fallback('metal')
        self.assertIn(fallback,names)
        for key in self.mapping.values():
            with self.subTest(key=key):
                env={'L:T154_HOST_READY':1,'L:'+key:0}
                def tick(ms,state,clock):
                    env.update({'E:SIMULATION TIME':ms/1000,'L:'+key:state,'L:T154SND_clk_metal':clock})
                    exec_rpn(self.tokens,env)
                tick(0,0,0)
                for ms,state,clock in [(20,1,1),(180,0,2),(360,1,2),(380,0,2),(510,1,2)]:
                    prev=env.copy()
                    tick(ms,state,clock)
                    tick(ms+12,state,clock)
                    changes={k[2:] for k,v in env.items() if k.startswith('L:') and k[2:] in names and prev.get(k,0)!=v}
                    self.assertEqual(changes,{key})
                tick(580,1,2)
                self.assertEqual(env.get('L:'+fallback,0),0)

    def test_center_positions(self):
        for n in ('window_heat_1','window_heat_2','window_heat_3','nvu_calc_set','tks_mode'):
            key='T154_switchers_ovhd_'+n
            center=int(n=='tks_mode')
            env={'L:T154_HOST_READY':1}
            for step,state in enumerate([center,center+1,center,center-1,center]):
                env.update({'E:SIMULATION TIME':step*.25,'L:'+key:state,'L:T154SND_clk_metal':step})
                exec_rpn(self.tokens,env)
                self.assertEqual(env.get('L:'+m.e.panel.fallback('metal'),0),0)
                self.assertEqual(env['L:'+key],state)
                self.assertEqual(len(self.after.findall(f".//Sound[@LocalVar='{key}']")),1)

    def test_video(self):
        events={s.get('LocalVar'):s for s in self.after.iter('Sound')}
        for n in ('vhf_1_on','vhf_2_on','stabil_ga_main','stabil_ga_reserv','micron_1_on','micron_2_on'):
            s=events['T154_switchers_ovhd_'+n]
            self.assertTrue(s.get('WwiseEvent').startswith('panel06_metal_'))
            self.assertEqual(s.get('Continuous'),'false')
            self.assertIsNone(s.find('Range'))
        for n in ('window_heat_1','window_heat_2','window_heat_3','nvu_calc_set','tks_mode'):
            s=events['T154_switchers_ovhd_'+n]
            self.assertIsNone(s.find('Range'))
            self.assertEqual(s.get('Continuous'),'false')

    def frame(self,env,ms,**kw):
        env.update({'L:'+k:v for k,v in kw.items()})
        env['E:SIMULATION TIME']=ms/1000
        exec_rpn(self.tokens,env)
        return env.get('L:'+m.e.panel.fallback('metal'),0)

    def test_engineer_shared(self):
        keys=[k for k in m.e.EXTRA if m.engineer(k)]
        self.assertEqual(len(keys),42)
        for key in keys:
            with self.subTest(key=key):
                env={'L:T154_HOST_READY':1}
                self.assertEqual(self.frame(env,0),0)
                for i,(v,clock) in enumerate([(1,0),(0,1),(1,2),(0,2)],1):
                    self.assertEqual(self.frame(env,100*i,**{key:v,'T154SND_clk_metal':clock}),i)
                    self.assertEqual(self.frame(env,100*i+60),i)

    def test_engineer_timing(self):
        key='T154_switchers_eng_gen_1_on'
        for delay in (-16,0,16,33):
            env={'L:T154_HOST_READY':1}
            self.frame(env,0)
            for ms in sorted({100,100+delay,180}):
                n=self.frame(env,ms,**{key:int(ms>=100),'T154SND_clk_metal':int(ms>=100+delay)})
            self.assertEqual(n,1,delay)
        env={'L:T154_HOST_READY':1}
        self.frame(env,0)
        self.assertEqual(self.frame(env,16,**{key:1}),1)
        self.assertEqual(self.frame(env,32,**{key:0}),2)
        self.assertEqual(self.frame(env,60,**{key:1}),3)
        self.assertEqual(self.frame(env,95),3)

    def test_opposing_edges(self):
        env={'L:T154_HOST_READY':1}
        a,b=['T154_switchers_eng_bat%d_on'%i for i in [1,2]]
        self.frame(env,0,**{a:1,b:0})
        self.assertEqual(self.frame(env,20,**{a:0,b:1}),1)
        self.assertEqual(self.frame(env,40),2)
        self.assertEqual(self.frame(env,100),2)
        self.assertEqual(self.frame(env,120,T154SND_master_cut=1,**{a:1}),2)
        self.assertEqual(self.frame(env,180,T154SND_master_cut=0),2)
        self.assertEqual(self.frame(env,230),2)

    def test_fe_contactors(self):
        def comp(path,component):
            return ET.parse(path).find(f".//Component[@ID='{component}']//UPDATE_CODE").text
        orig=m.BASE/'model'/m.e.MODEL
        code=comp(orig,'D30KU_ELEC05')
        new=ET.fromstring(m.model(orig.read_bytes()))
        self.assertEqual(code,new.find(".//Component[@ID='D30KU_ELEC05']//UPDATE_CODE").text)
        for i in range(1,5):
            env={'L:T154_HOST_READY':1}
            for ms,v,count,contacts in [(0,0,0,0),(100,1,1,1),(200,0,2,1),(300,1,3,2)]:
                self.assertEqual(self.frame(env,ms,**{f'T154_switchers_eng_bat{i}_on':v,'T154SND_clk_metal':count}),count)
                exec_rpn(tokenize_rpn(code),env)
                self.assertEqual([env.get(f'L:D30KU_E05_BAT_{j}',0) for j in range(1,5)],
                                 [contacts if i==j else 0 for j in range(1,5)])

    def test_engineer_dual_and_hold(self):
        keys={v['lvar'] for v in m.e.rows() if m.engineer(v['lvar']) and v['family']=='metal2'}
        self.assertEqual(len(keys),8)
        for key in keys:
            env={'L:T154_HOST_READY':1}
            self.frame(env,0)
            for j,state in enumerate([1,0],1):
                self.frame(env,j*150,**{key:state})
                self.frame(env,j*150+60)
                self.assertEqual(sum(env.get('L:'+m.e.panel.output(row),0) for row in m.e.rows() if row['lvar']==key),j,key)

if __name__=='__main__':unittest.main()
