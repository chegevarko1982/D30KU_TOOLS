"""Regression checks and dry A/B preview for the isolated PANEL-07 overlay."""
import math
import unittest
import wave
from pathlib import Path
import xml.etree.ElementTree as ET
import panel07 as p
from panel07 import base as b

def gain(distance):
    for (x,a),(y,c) in zip(p.CURVE,p.CURVE[1:]):
        if distance<=y:
            return a+(distance-x)*(c-a)/(y-x)
    return -200

class TestPanel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = p.generate()
        cls.old = b.generated()
        cls.stage = ET.fromstring(cls.data[b.XML])

    def test_isolation(self):
        self.assertEqual(self.data[b.MODEL],self.old[b.MODEL])
        before=list(ET.fromstring(self.old[b.XML]).iter('Sound'))
        after=list(self.stage.iter('Sound'))
        self.assertEqual(len(before),len(after))
        new=shared=positioned=0
        for a,z in zip(before,after):
            self.assertEqual(a.get('LocalVar'),z.get('LocalVar'))
            if not z.get('WwiseEvent','').startswith('panel'):
                self.assertEqual(ET.tostring(a),ET.tostring(z))
                continue
            if a.get('WwiseData')=='false':
                new+=1
                self.assertIsNone(z.get('FileName'))
                wav=a.get('FileName')+'.wav'
                with wave.open(str(p.AUDIO/wav)) as f:
                    self.assertEqual(f.getnchannels(),1)
                self.assertEqual(self.data[Path('Originals/SFX')/wav],(p.AUDIO/wav).read_bytes())
            elif a.get('PositionZ') is None:
                shared+=1
            else:
                positioned+=1
                self.assertEqual(a.attrib,z.attrib)
        self.assertEqual((new,shared,positioned),(16,7,167))

    def test_ids(self):
        ids=[e.get('ID') for e in ET.fromstring(self.data[p.MEDIA]).iter('MediaID')]
        banned=set((b.BASE/'mediaIDs.txt').read_text().split())
        for i in range(1,p.N+1):
            ident=str(160000003+i*10)
            self.assertEqual(ids.count(ident),1)
            self.assertNotIn(ident,banned)
        for k in (b.AM,b.ATT,b.EV):
            short=[e.get('ShortID') for e in ET.fromstring(self.data[k]).iter() if 'ShortID' in e.attrib]
            for ident in short:
                if 160000000<=int(ident)<160001000:
                    self.assertEqual(short.count(ident),1)

    def test_range(self):
        for s in self.stage.iter('Sound'):
            if s.get('WwiseEvent','').startswith('panel'):
                self.assertGreater(float(s.get('PositionZ'))-12,4)
        self.assertEqual(gain(4),-200)
        self.assertEqual(gain(2),-4)
        self.assertTrue(all(x<y and a>=c for (x,a),(y,c) in zip(p.CURVE,p.CURVE[1:])))

def demo():
    import numpy as np
    from scipy.io import wavfile
    fs,src=wavfile.read(p.AUDIO/'t154_s_flaps_hnd.wav')
    assert src.dtype==np.int16
    out=np.zeros(fs*9)
    for i,xyz in enumerate([(-.490728,.73152,19.382842),(-.012728,.75952,18.188842),(0,.76,12)]):
        db=-4+gain(math.dist(xyz,p.LEGACY['flap_lever']))
        print('preview',i,round(db,2),'dB')
        for t,level in [(0.25,1),(.72,1),(1.6,10**(db/20)),(2.07,10**(db/20))]:
            start=int((3*i+t)*fs)
            out[start:start+len(src)]=src*level
    assert not np.any(np.rint(out[fs*7:]))
    wavfile.write(p.WORK/'flaps-AB.wav',fs,np.rint(out).astype(np.int16))

if __name__=='__main__':
    demo()
    unittest.main()
