"""Offline regression checks for independent cockpit-window paths."""
import unittest
import numpy as np

import window01 as w
from window_sources import outside


class WindowTests(unittest.TestCase):
    def test_travel(self):
        values = np.linspace(-.48, 3., 3481)
        areas = w.aperture(values)
        self.assertTrue(np.all(areas[values <= .2] == 0))
        self.assertTrue(np.all(areas[values >= 1.] == 1))
        self.assertTrue(np.all(np.diff(areas) >= 0))
        np.testing.assert_array_equal(w.motion(np.array([1., 5., 10., 15., 21.])),
                                      [[0, 1, 1, 0, 0], [0, 0, 1, 1, 0]])

    def test_shadow_and_seal(self):
        n = w.FS
        sources = {"apu": np.random.default_rng(42).standard_normal(n)}
        positions = {"apu": np.array([0., 0., -19.5])}
        for index in (0, 1):
            def sound(value, seat=w.CAPTAIN):
                return w.through_window(index, np.full(n, value), sources, positions, 12., 1., seat)
            self.assertFalse(sound(.2).any())
            self.assertFalse(sound(1., np.array([0., .76, w.demo.Z_FWD])).any())
            opened = sound(1.)
            self.assertLess(w.rms(sound(.4)), w.rms(opened))
            high = w.band(opened, 1800, 8000)
            self.assertGreater(w.rms(high[:, index]), 1.6 * w.rms(high[:, 1-index]))

    def test_flow(self):
        self.assertFalse(w.airflow(w.FS, 0, 0).any())
        left = w.airflow(w.FS, 12, 0)
        self.assertGreater(w.rms(left), w.rms(w.airflow(w.FS, 6, 0)))
        self.assertLess(abs(np.corrcoef(left, w.airflow(w.FS, 12, 1))[0, 1]), .25)

    def test_exterior_sources(self):
        controls = w.demo.make_rtpcs(2, .1, "idle_low")
        tracks = outside(w.FS, controls)
        self.assertEqual(set(tracks), {"e1", "e2", "e3", "apu", "gpu"})
        for track in tracks.values():
            self.assertEqual(track.shape, (w.FS,))
            self.assertGreater(w.rms(track), 1e-6)
        for key in controls:
            controls[key] = np.zeros(2)
        for track in outside(w.FS, controls).values():
            self.assertFalse(track.any())


if __name__ == "__main__":
    unittest.main()
