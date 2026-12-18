"""MOTOR-11 direct field. Measure before any trim, then make one matched A/B."""
import json
import xml.etree.ElementTree as ET
import numpy as np
from scipy import signal
from scipy.io import wavfile

import motor02_check as m
from motor11 import AM, ATT, BASE, WORK, profile
from door01_demo import wwise_lpf_pct_to_hz

# RC-40 engine centres, metres, relative to their centroid.
XYZ = np.array([[-3.01752, .48768, -13.62395], [0, .79248, -18.196],
                [3.01752, .48768, -13.62395]])
XYZ -= XYZ.mean(axis=0)
FS = 48000


def load(folder):
    am = ET.parse(folder / AM)
    att = ET.parse(folder / ATT)
    rows = []
    for node in am.iter("Sound"):
        name = node.get("Name")
        if not name.startswith(("motor_d30_e", "m09_e", "m6_e")):
            continue
        i = int(name.split("_e")[1][0])
        idx = int(m.ref(node, "Attenuation").get("Name").split("_")[-1])
        src = node.find(".//AudioFileSource")
        pcm = m.source_pcm(BASE / m.ORIG_REL / src.findtext("AudioFile"))
        if idx == 0:
            start, end = [round(FS * float(m.property_value(src, k))) for k in ("LoopBegin", "LoopEnd")]
            pcm = pcm[start:end]
        vals = {k: float(m.property_value(node, k, "0")) for k in ("Pitch", "Volume")}
        curves = {m.property_value(c, "PropertyName"): m.curve_points(c.find(".//Curve"))
                  for c in node.iter("RTPC")
                  if m.ref(c, "ControlInput").get("Name") == f"SIMVAR_TURB_ENG_N2_{i}"}
        rows.append((i, "compressor" in name, idx, pcm, vals, curves, np.mean(pcm**2)))
    assert len(rows) == 38 and sum(r[2] == 12 for r in rows) == 3
    return rows, att


def transfer(att, i, intake, idx, r, angle):
    node = profile(att, idx)
    pos = np.stack((r*np.sin(angle), np.zeros_like(r), -r*np.cos(angle)), axis=-1)
    delta = pos - XYZ[i-1]
    distance = np.linalg.norm(delta, axis=-1)
    theta = np.degrees(np.arccos(np.clip(delta[..., 2]/distance, -1, 1)))
    db = np.interp(distance, *m.curve_points(node.find(".//Curve[@Name='VolumeDry']")))
    if node.find("./PropertyList/Property[@Name='ConeUse']") is not None:
        inner, outer, floor = [float(m.property_value(node, k)) for k in
                               ("ConeInnerAngle", "ConeOuterAngle", "ConeAttenuation")]
        off = theta if intake else 180-theta
        w = np.clip((2*off-inner)/(outer-inner), 0, 1)
        db += 20*np.log10(1-w*(1-10**(floor/20)))
    lp = np.interp(distance, *m.curve_points(node.find(".//Curve[@Name='LowPassFilter']")))
    return db, lp


def level(row, n2, key):
    return row[4][key] + (np.interp(n2, *row[5][key]) if key in row[5] else 0)


def sweep(rows, att):
    radii = np.r_[np.arange(12, 1001), np.arange(1005, 12001, 5)]
    rpms = (55, 65, 75, 85, 90, 95, 100, 105)
    worst = 0.
    for angle in range(0, 360, 10):
        power = np.zeros((len(rpms), len(radii)))
        for row in rows:
            db, _ = transfer(att, *row[:3], radii, np.deg2rad(angle))
            power += row[-1]*10**((db[None, :] + level(row, rpms, "Volume")[:, None])/10)
        levels = 10*np.log10(power)
        worst = max(worst, float(np.max(levels-np.minimum.accumulate(levels, axis=1))))
    print("288 distance sweeps, largest local rise (dB)", worst, flush=True)
    assert worst < .15
    return worst


def render(pair, radius, degrees, seconds, n2=100):
    rows, att = pair
    signal_sum = np.zeros(FS*seconds)
    for row in rows:
        i, intake, idx, pcm = row[:4]
        gain = level(row, n2, "Volume")
        if gain < -85:
            continue
        db, lp = transfer(att, i, intake, idx, np.asarray(float(radius)), np.deg2rad(degrees))
        rate = 2**(level(row, n2, "Pitch")/1200)
        if rate > 1.01:
            pcm = signal.sosfiltfilt(signal.butter(6, .98/rate, output="sos"), np.pad(pcm, 256, mode="wrap"))[256:-256]
        x = m.baked_loop(pcm, np.arange(-2048, len(signal_sum)), rate, m.ENGINE_PHASE_OFFSET[i])
        sos = signal.butter(2, wwise_lpf_pct_to_hz(lp), fs=FS, output="sos")
        signal_sum += signal.sosfilt(sos, x)[2048:] * 10**((db+gain)/20)
    # Equal power for the two outputs when facing the aircraft.
    return signal_sum / np.sqrt(2)


def main():
    before, after = load(BASE), load(WORK/"candidate")
    results = {"worst_rise_db": sweep(*after)}
    # A320 lateral measurements from the two-engine bank model, default exterior
    # master. Whole-aircraft K-weighting, not an absolute EPNL to dBFS conversion.
    reference_k = {-90: -15.88, 90: -15.92}
    for deg, baseline in reference_k.items():
        mono = render(after, 500, deg, 12) * np.sqrt(2)
        pre = signal.lfilter([1.53512485958697, -2.69169618940638, 1.19839281085285],
                             [1, -1.69065929318241, .73248077421585], mono)
        weighted = signal.lfilter([1, -2, 1], [1, -1.99004745483398, .99007225036621], pre)
        delta = 10*np.log10(np.mean(weighted**2)) - baseline
        results[f"advantage_K_{deg}"] = delta
        print("500 m, K delta", deg, round(delta, 2), flush=True)
        assert 1.5 < delta < 2.6
    clips = []
    for radius in (25, 30, 50, 75, 100, 235, 500, 1000, 2000):
        for deg in (-90, 0, 45, 90, 180):
            x = render(after, radius, deg, 6)
            tp = 20*np.log10(np.max(np.abs(signal.resample_poly(x, 4, 1))))
            rms = 10*np.log10(np.mean(x*x)*2)
            results[f"{radius}/{deg}"] = [rms, tp]
            if deg == 90 and radius >= 100:
                print(radius, "total dB, channel dBTP", round(rms, 2), round(tp, 2), flush=True)
                clips.extend([render(before, radius, deg, 6), x])
    peak = max(v[1] for v in results.values() if isinstance(v, list))
    print("Maximum direct channel dBTP", peak, flush=True)
    assert peak < 0, peak
    trim = min(0, -3-peak)
    results["demo_trim_db"] = trim
    fade = np.sin(np.linspace(0, np.pi/2, 2400))**2
    for x in clips:
        x[:2400] *= fade
        x[-2400:] *= fade[::-1]
    demo = np.concatenate(clips) * 10**(trim/20)
    assert np.max(np.abs(demo)) < 1 and np.isfinite(demo).all()
    wavfile.write(WORK/"side-AB.wav", FS, np.rint(demo*32767).astype("<i2"))
    (WORK/"check.json").write_text(json.dumps(results, indent=2), encoding="utf8")


if __name__ == "__main__":
    main()
