"""Offline tests, no SimConnect connection or active workspace writes."""
import ctypes as C
import tempfile
import unittest
from pathlib import Path
import xml.etree.ElementTree as ET

import live_gpu as ctl
import live_xml as xml


class LiveTest(unittest.TestCase):
    def test_apu_position(self):
        base = xml.baseline(xml.PROJECT)
        live = xml.render(base)
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            (p/'Baseline').mkdir()
            (p/'Baseline/sound.xml').write_bytes(base)
            s = p/'PackageSources/Audio/sound.xml'
            s.parent.mkdir(parents=True)
            s.write_bytes(live)
            xml.change(p, 'apu-position')
            spatial = s.read_bytes()
            self.assertEqual(xml.live_hash(p), xml.sha(spatial))
            root = ET.fromstring(spatial)
            for view in ('inside', 'outside'):
                event = root.find(f".//SimVarSounds/Sound[@FileName='d30_apu_run_{view}_rpm']")
                for axis, value in zip('XYZ', ('0','0','-13.65')):
                    self.assertEqual(event.attrib.pop('Position'+axis), value)
            self.assertEqual(ET.tostring(root), ET.tostring(ET.fromstring(live)))
            for action in ('restore', 'apu-position'):
                with self.assertRaises(ValueError):
                    xml.change(p, action)
            s.write_bytes(spatial+b' ')
            with self.assertRaises(ValueError):
                xml.live_hash(p)
            with self.assertRaises(ValueError):
                xml.change(p, 'apu-restore')
            s.write_bytes(spatial)
            xml.change(p, 'apu-restore')
            self.assertEqual(s.read_bytes(), live)

    def test_patch(self):
        base = xml.baseline(xml.PROJECT)
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            (p/'Baseline').mkdir()
            (p/'Baseline/sound.xml').write_bytes(base)
            s = p/'PackageSources/Audio/sound.xml'
            s.parent.mkdir(parents=True)
            s.write_bytes(base)
            xml.change(p,'apply')
            (p/'IMPORT.json').write_text('{}')
            with self.assertRaisesRegex(ValueError, 'LIVE-01 active'):
                xml.dev.probe(p,'mute')
            self.assertFalse((p/'Baseline/before_gpu_probe.xml').exists())
            self.assertEqual(xml.sha(s.read_bytes()),xml.live_hash(p))
            root = ET.parse(s).getroot()
            event = root.find(".//SimVarSounds/Sound[@FileName='t154_s_gpu_run_out']")
            self.assertEqual(event.get('LocalVar'),'T154_anim_gpu_present')
            self.assertEqual(event.find('Range').attrib,dict(LowerBound='0.5',UpperBound='1.5'))
            gate = event.find("Requires[@LocalVar='T154SND_master_cut']/Range")
            self.assertTrue(float(gate.get('LowerBound')) < 0 < float(gate.get('UpperBound')) < 1)
            curve = event.find('VolumeCurve')
            self.assertEqual(curve.get('LocalVar'),xml.NAME)
            self.assertEqual([(i.get('SimValue'),i.get('Output')) for i in curve],
                             [('0','25'),('100','0')])
            # Reverse only the intended semantic changes, compare entire tree.
            curve.set('LocalVar','T154SND_master_cut')
            curve[1].set('SimValue','1')
            event.remove(event.find('Requires'))
            def canonical(tree):
                return ET.canonicalize(ET.tostring(tree), strip_text=True)
            self.assertEqual(canonical(root),canonical(ET.fromstring(base)))
            with self.assertRaises(ValueError):
                xml.change(p,'apply')
            live = s.read_bytes()
            s.write_bytes(live+b' ')
            with self.assertRaises(ValueError):
                xml.change(p,'restore')
            self.assertEqual(s.read_bytes(),live+b' ')
            s.write_bytes(live)
            xml.change(p,'restore')
            self.assertEqual(s.read_bytes(),base)
            (p/'Baseline/before_gpu_probe.xml').touch()
            with self.assertRaises(ValueError):
                xml.change(p,'apply')

    def test_writer(self):
        calls = []
        link = ctl.Link.__new__(ctl.Link)
        link.h = None
        link.track = lambda *a: None
        link.sample = lambda target: {}
        link._set = lambda _,slot,obj,flags,count,size,data: calls.append(
            (ctl.SLOTS[slot-1],obj,flags,count,size,C.cast(data,C.POINTER(C.c_double))[0]))
        for value in (0,25,100):
            link.gain(value)
        self.assertEqual(calls, [('D30KU_DEV_GPU_ATTEN_PCT',0,0,1,8,x) for x in (100,75,0)])
        for value in (-1,101,float('nan'),float('inf'),True,'50'):
            with self.assertRaises(ValueError):
                link.gain(value)
        self.assertEqual(len(calls),3)

    def test_profile(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)/'gain.json'
            p.write_text('{"gpu_percent": 45}')
            self.assertEqual(ctl.profile(p),45)
            for bad in ('{}','{"gpu_percent":101}','{"gpu_percent":50,"name":"other"}'):
                p.write_text(bad)
                with self.assertRaises(ValueError):
                    ctl.profile(p)


if __name__ == '__main__':
    unittest.main()
