"""Run the actual generated model RPN without opening or building MSFS."""
import unittest
import xml.etree.ElementTree as ET
import numpy as np
from scipy.io import wavfile
import panel02 as p
from test_gpu_v4_rpn import exec_rpn,tokenize_rpn

MODEL,SOUND=p.candidate()
TOKENS=tokenize_rpn(ET.fromstring(MODEL).findtext(".//Component[@ID='D30KU_PANEL02']/UseTemplate/UPDATE_CODE"))
KEYS=(*p.EVENTS,'legacy')


class Trace:
    def __init__(self,fps=60):
        self.fps=fps
        self.env={'L:T154_HOST_READY':1}
        self.events=[]
        self.t=0
        self.tick()

    def tick(self, raw=None, anim=None, click=False, idx=0):
        for name,value in zip(p.pair(p.NAMES[idx]),[raw,anim]):
            if value is not None:
                self.env['L:'+name]=value
        if click:
            self.env['L:'+p.CLK]=self.env.get('L:'+p.CLK,0)+1
        self.t+=1
        self.env['E:SIMULATION TIME']=self.t/self.fps
        before=self.env.copy()
        exec_rpn(TOKENS,self.env)
        for key in KEYS:
            var='L:'+p.P+key.upper()
            if self.env.get(var,0)!=before.get(var,0):
                self.events.append((self.t,key))

    def move(self,opening,n,idx=0,delay=0):
        if delay<0:
            for i in range(-delay):
                self.tick(click=i==0)
        for j in range(n+1):
            self.tick(int(opening),j/n if opening else 1-j/n,j==delay,idx)
        for _ in range(self.fps//5):
            self.tick()

    def keys(self):
        return [k for _,k in self.events]


class Panel(unittest.TestCase):
    def test_all_pairs(self):
        assert len(set(p.NAMES))==49
        for i in range(49):
            x=Trace(30)
            x.move(True,12,i,i%5-2)
            x.move(False,10,i,i%5-2)
            self.assertEqual(x.keys(),list(p.EVENTS))

    def test_speeds(self):
        for fps in (20,30,60):
            for secs in (.2,.4,.7,1.0):
                x=Trace(fps)
                n=round(fps*secs)
                x.move(True,n)
                x.move(False,n)
                self.assertEqual(x.keys(),list(p.EVENTS))
                for i in (0,2):
                    dt=(x.events[i+1][0]-x.events[i][0])/fps+.02
                    self.assertLessEqual(abs(dt-n/fps),.06)

    def test_reverse(self):
        x=Trace()
        x.tick(1,.1,True)
        x.tick(1,.3)
        x.tick(0,.27,True)
        for i in range(40):
            x.tick(0,max(0,.26-.03*i))
        self.assertEqual(x.keys(),['open_motion','close_motion','close_stop'])

    def test_stalled(self):
        x=Trace(20)
        x.tick(1,.3,True)
        for _ in range(36):
            x.tick()
        x.tick(anim=1)
        self.assertEqual(x.keys(),['open_motion'])

    def test_unmapped(self):
        x=Trace()
        for i in range(22):
            x.tick(click=i in (0,3,14))
        self.assertEqual(x.keys(),['legacy']*3)

    def test_landing_double(self):
        for fps in (20,30,60):
            for delay in (-2,-1,0,1,2):
                if max(abs(delay), abs(delay+1))/fps > .08:
                    continue
                x=Trace(fps)
                for i in range(-2,10):
                    x.tick(1 if i==0 else None,click=i in (delay,delay+1),
                           idx=p.NAMES.index(p.LANDING))
                self.assertNotIn('legacy',x.keys(),(fps,delay))

    def test_landing_jump_and_unrelated(self):
        for jump,delay in [(2,1),(1,4)]:
            x=Trace()
            x.env['L:'+p.CLK]=jump
            x.tick(1,0,idx=p.NAMES.index(p.LANDING))
            for i in range(1,12):
                x.tick(click=i==delay)
            self.assertEqual(x.keys(),['open_motion','legacy'])

    def test_quick_commands(self):
        for raw,clicks in [((0,1),(2,3)),((2,3),(0,1)),((0,1),(0,1,2))]:
            x=Trace()
            for i in range(15):
                idx=p.NAMES.index(p.LANDING) if i==raw[0] else 41
                x.tick(1 if i in raw else None,click=i in clicks,idx=idx)
            self.assertEqual(x.keys(),['open_motion']*2)

    def test_other_double_preserved(self):
        x=Trace()
        x.tick(1,0,True)
        x.tick(click=True)
        for _ in range(8):
            x.tick()
        self.assertEqual(x.keys(),['open_motion','legacy'])

    def test_hot_load_and_reset(self):
        x=Trace()
        x.env['L:T154_HOST_READY']=0
        x.tick(1,1,True)
        x.env['L:T154_HOST_READY']=1
        x.tick(1,1,True)
        for _ in range(32):
            x.tick()
        self.assertEqual(x.events,[])

    def test_no_travel(self):
        x=Trace()
        x.tick(1,0,True)
        for _ in range(35):
            x.tick()
        self.assertEqual(x.keys(),['open_motion','open_stop'])
        self.assertEqual(x.events[1][0]-x.events[0][0],23)

    def test_routes(self):
        xml=ET.fromstring(SOUND)
        self.assertNotIn(p.CLK.encode(),SOUND)
        for key in KEYS:
            n,=xml.findall(f"./SimVarSounds/Sound[@LocalVar='{p.P+key.upper()}']")
            self.assertEqual(n.get('ViewPoint'),'Inside')
            self.assertEqual(n.get('Continuous'),'false')
            self.assertEqual(n[0].get('LocalVar'),'T154SND_master_cut')
            if key=='legacy':
                self.assertEqual(n.get('FileName'),'d30_cockpit_guard_cover')
            else:
                self.assertEqual(n.get('WwiseEvent'),'panel_cap_'+key)
        self.assertEqual(len(list(xml.iter('Sound'))),len(list(ET.parse(p.BASE/'Stage/sound.xml').iter('Sound')))+4)


def demo():
    sounds=p.approved()
    fs=48000
    track=np.zeros(fs*6)
    for start,opening,n in [(0,True,24),(1.4,False,20),(2.8,True,39),(4.5,False,30)]:
        x=Trace()
        if not opening:
            x.env['L:'+p.P+'0_RAW']=1
        x.move(opening,n)
        assert len(x.events)==2 and 'legacy' not in x.keys()
        for frame,k in x.events:
            s=round(start*fs)+frame*800
            track[s:s+len(sounds[k])]+=sounds[k]
    assert np.max(abs(track))<32767
    wavfile.write(p.OUT/'PANEL-02.wav',fs,track.astype('<i2'))


if __name__=='__main__':
    demo()
    unittest.main()
