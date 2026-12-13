"""Offline tests. No connection to MSFS, no worktree writes."""
import ctypes as C
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch
import queue
import threading
import xml.etree.ElementTree as ET

import live_mixer as app
import live_xml as xml
from mixer_core import CHANNELS, INPUTS, calculate, render, validate


class TestMixer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = xml.baseline(xml.PROJECT)
        cls.original = xml.position_apu(xml.render(cls.base))
        cls.data, cls.layers = render(cls.original)

    def test_scope(self):
        before, after = map(ET.fromstring, (self.original, self.data))
        count = 0
        for a,b in zip(before.iter('Sound'), after.iter('Sound'), strict=True):
            if ET.tostring(a) == ET.tostring(b):
                continue
            self.assertEqual(a.get('ViewPoint'), 'Inside')
            layer = self.layers[count]
            count += 1
            v = b.find('VolumeCurve')
            self.assertEqual(v.attrib, {'LocalVar':layer.name})
            self.assertEqual([(i.get('SimValue'),i.get('Output')) for i in v], [('0','0'),('100','100')])
            b[list(b).index(v)] = a.find('VolumeCurve')
        self.assertEqual(count, 33)
        self.assertEqual(ET.tostring(before),ET.tostring(after))
        self.assertEqual(len(set(l.name for l in self.layers)), count)

    def test_curves(self):
        for layer in self.layers:
            for x,y in layer.points:
                self.assertAlmostEqual(layer.volume(x), y)
            for (x,y),(xx,yy) in zip(layer.points,layer.points[1:]):
                self.assertAlmostEqual(layer.volume((x+xx)/2), (y+yy)/2)
        inputs = [100, 1, 0, 59.9, 0, 0]
        values, limits = calculate(self.layers, inputs, app.DEFAULTS)
        self.assertEqual(values[:7], (56,56,56,35,35,35,85))
        self.assertAlmostEqual(values[7],10.36, places=2)
        self.assertFalse(any(values[16:]))
        self.assertFalse(limits)
        zero, _ = calculate(self.layers, [0,0,1,0,0,0], app.DEFAULTS)
        self.assertFalse(any(zero))
        for key in CHANNELS:
            muted, _ = calculate(self.layers, inputs, dict(app.DEFAULTS, **{key:0}))
            for v, m, l in zip(values, muted, self.layers):
                self.assertEqual(m, 0 if l.channel == key else v)
        boosted, limited = calculate(self.layers, inputs, dict(app.DEFAULTS, apu=150))
        self.assertEqual(boosted[6], 100)
        self.assertEqual(limited, ['apu'])

    def test_profile(self):
        for bad in [None, {}, dict(app.DEFAULTS, other=0),
                    *(dict(app.DEFAULTS, apu=v) for v in [True, -1, 151, 0.1, '1'])]:
            with self.assertRaises(ValueError):
                validate(bad)

    def test_restore(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            (p/'Baseline').mkdir()
            (p/'Baseline/sound.xml').write_bytes(self.base)
            s = p/'PackageSources/Audio/sound.xml'
            s.parent.mkdir(parents=True)
            s.write_bytes(xml.mix_apu(self.original))
            with self.assertRaises(ValueError):
                xml.change(p,'mixer')
            xml.change(p,'mix-restore')
            xml.change(p,'mixer')
            self.assertEqual(s.read_bytes(), self.data)
            self.assertEqual(xml.live_hash(p), xml.sha(self.data))
            xml.change(p, 'apu20')
            standalone = s.read_bytes()
            self.assertNotIn(b'D30KU_DEV_MX_', standalone)
            self.assertEqual(xml.live_hash(p), xml.sha(standalone))
            tree = ET.fromstring(standalone)
            path = ".//Sound[@FileName='d30_apu_run_inside_rpm']/VolumeCurve"
            curve = tree.find(path)
            original = ET.fromstring(self.original)
            for point, old in zip(curve, original.find(path), strict=True):
                self.assertAlmostEqual(float(point.get('Output')), float(old.get('Output')) * .2)
                point.set('Output', old.get('Output'))
            self.assertEqual(ET.tostring(tree), ET.tostring(original))
            xml.change(p, 'apu20-restore')
            self.assertEqual(s.read_bytes(), self.data)
            for action in ('mix-apu','idle-ramp','ignition-mute','apu-restore'):
                with self.assertRaises(ValueError):
                    xml.change(p,action)
            s.write_bytes(self.data+b' ')
            with self.assertRaises(ValueError):
                xml.change(p,'mixer-restore')
            s.write_bytes(self.data)
            xml.change(p,'mixer-restore')
            self.assertEqual(s.read_bytes(),self.original)

    def test_transport(self):
        link = object.__new__(app.Mixer)
        link.connect = link.track = link.add = link.request = Mock()
        link.add = Mock()
        link.errors = []
        link.h = None
        link.begin(self.layers)
        targets = [call.args[2] for call in link.add.call_args_list if call.args[1] == app.WRITE]
        self.assertEqual(targets, [('L:'+l.name).encode() for l in self.layers])
        frames = []
        def write(handle, definition, obj, flags, count, size, ptr):
            self.assertEqual((definition,obj,flags,count,size),(app.WRITE,0,0,1,33*8))
            frames.append(tuple(C.cast(ptr,C.POINTER(C.c_double*33)).contents))
            return 0
        link._set = write
        commands, updates, stop = queue.Queue(), queue.Queue(), threading.Event()
        commands.put(dict(app.DEFAULTS,apu=50))
        def drain():
            if len(frames) > 2:
                self.fail('No confirmation')
            for i,v in enumerate([99,1,0,59.9,0,0],1):
                yield ('value',i,v)
            if frames:
                for i,v in enumerate(frames[-1],app.ECHO):
                    yield ('value',i,v)
                stop.set()
        link.drain = drain
        with patch.object(app.gpu,'verify_vfs'):
            app.run(link,self.layers,'test',commands,updates,stop)
        self.assertEqual(frames[0][6],42.5)
        self.assertEqual(frames[-1][6],85)
        self.assertEqual(updates.get_nowait()['levels']['apu'],50)


if __name__ == '__main__':
    unittest.main()
