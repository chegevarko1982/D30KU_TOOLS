"""Deterministic media for CAL-02. Never edit original WAVs."""

import numpy as np
from scipy import signal
from scipy.io import wavfile

import bleed01_preview as b
import cal01
import door01_demo as d
from cal01_flight import PROJECT, Flight

R = d.FS
WARNINGS = ("kav_alert", "mrp_bell", "rv5_tone", "short_siren", "taws_rus_dont_sink")


def loop(x):
    # Wrap the unused edges; preserve samples 1..8 of the accepted demo.
    n = R // 2
    a = np.linspace(0, np.pi / 2, n)
    y = x[n:].copy()
    y[-n:] = y[-n:] * np.cos(a) + x[:n] * np.sin(a)
    y = np.roll(y, n)
    assert np.max(abs(y)) < 0.999
    pcm = np.rint(y * 32768).astype("<i2")
    assert abs(int(pcm[0]) - int(pcm[-1])) < max(
        500, np.max(abs(np.diff(pcm.astype(float))))
    )
    return R, pcm


def media():
    result = {}
    rate, rev = wavfile.read(PROJECT / "Originals/SFX/t154_s_engines_inn_reverse.wav")
    assert rate == 44100 and rev.ndim == 1
    shifted = np.roll(rev, -round(1.37 * rate))
    assert abs(np.corrcoef(shifted, rev)[0, 1]) < 0.0559
    result["eng3_reverse_inside"] = (rate, shifted)
    eye = b.CAM["Captain"]["xyz_m"]
    raw = b.air_recording()
    for cabin in (False, True):
        scene = b.Scene(9, eye)
        capture = []
        scene.put = lambda y, xyz, spread=0.6, reach=1.5, capture=capture: (
            capture.append((y, xyz, spread, reach))
        )
        scene.electric(np.ones_like(scene.t), {})
        assert len(capture) == 2
        if not cabin:
            for i, (y, xyz, spread, reach) in enumerate(capture):
                result[f"cal02_reo_{i + 1}"] = (loop(y), xyz, spread, reach, 14)
        capture.clear()
        scene.ducts(raw, np.ones_like(scene.t), 0.25, cabin)
        assert len(capture) == (10 if cabin else 2)
        for i, (y, xyz, spread, reach) in enumerate(capture):
            if cabin:
                name = f"cal02_cabin_{i + 1:02d}"
                limit = 20 if reach == 8 else (6 if xyz[2] == 12 else 18)
                y = y * 10 ** (-3 / 20)
            else:
                name = f"cal02_cockpit_{i + 1}"
                limit = 6
            result[name] = (loop(y), xyz, spread, reach, limit)
    eng, air = Flight().render(eye, 9)
    electric, _, vent = cal01.systems(eye, raw)
    bed = eng[R:] * 10 ** (-8 / 20) + (air[R:] + electric + vent)
    n = R // 2
    t = np.linspace(0, np.pi / 2, n)[:, None]
    mix = np.vstack((bed[:-n], bed[-n:] * np.cos(t) + bed[:n] * np.sin(t), bed[n:]))
    bed_gain = -30 - d.measure_lufs(d.fade_edges(mix[: 13 * R], 0.15))
    assert abs(bed_gain + 17.6) < 0.01
    calibration = {}
    for name in WARNINGS:
        rate, x = wavfile.read(b.SDK / ("t154_s_" + name + ".wav"))
        assert rate == 44100 and x.ndim == 1 and x.dtype == np.int16
        y = np.repeat(
            signal.resample_poly(x.astype(float) / 32768, R, rate)[:, None], 2, axis=1
        ) / np.sqrt(2)
        calibration[name] = float(
            round(min(-20 - d.measure_lufs(y), -5 - d.peak_db(y)) - bed_gain, 5)
        )
        result[name] = (rate, x)
    return result, calibration
