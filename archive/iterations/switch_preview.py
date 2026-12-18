"""SWITCH-01: render local alternatives without writing to the aircraft or SDK."""
import hashlib
import json
from pathlib import Path

import numpy as np
from scipy import signal
from scipy.io import wavfile

ROOT = Path(__file__).resolve().parent
DEV = ROOT / "Tu154M-v0.5.5-Full/SDK-Dev/SDKProject/PackageSources/Audio"
OUT = ROOT / ".astra/previews/SWITCH-01"
FS = 48000
N = 8 * FS
SOURCES = {"toggle_latching": (.65, 1.53, 2.26, 3.04),
           "rotary_selector": (4.38, 4.93, 5.46, 5.68, 5.90, 6.12, 6.89, 7.17)}


def gain(db):
    return 10 ** (db / 20)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def attack(x):
    # Maximum 40 ms RMS, independent of silence at either end.
    e = np.r_[0., np.cumsum(x*x)]
    return np.sqrt(np.max(e[1920:] - e[:-1920]) / 1920)


def filter_band(x, lo, hi):
    return signal.sosfilt(signal.butter(2, [lo, hi], btype="bandpass",
                                       fs=FS, output="sos"), x)


def shape(x, toggle, mode, i):
    if mode == "A":
        return x
    if mode == "B2":
        hit = shape(x, toggle, "B", i)
        if not toggle:
            return hit
        # Remove the 90 Hz thump without boosting the remaining click.
        hp = signal.butter(4, 340, btype="highpass", fs=FS, output="sos")
        return signal.sosfiltfilt(hp, np.pad(hit, 2048))[2048:-2048]
    strong = mode == "C"
    # Keep lever travel and the first impact. Tame the later rebounds separately.
    t = np.arange(len(x)) / 48
    if toggle:
        knots = [0, 18, 22, 32, 39, 50, 70]
        levels = [-5, (-1, 1, -2, 0)[i], 0, 0, -11 if strong else -6, -16, -80]
    else:
        knots = [0, 12, 18, 24, 31, 39, 55]
        levels = [-10, (-4, -2, -6, -3)[i], 0, 0, -12 if strong else -5, -20, -80]
    y = x * gain(np.interp(t, knots, levels))
    # Broad bell around the measured resonances, followed by a gentle treble rolloff.
    centre = (3600 if toggle else 3280) + (-120, 80, 140, -50)[i]
    b, a = signal.iirpeak(centre, 1.05, fs=FS)
    y -= (1 - gain(-6 if strong else -3)) * signal.lfilter(b, a, y)
    cutoff = (5900 if toggle else 7100) if strong else 9200
    y = signal.sosfilt(signal.butter(2, cutoff, fs=FS, output="sos"), y)
    if strong:
        # Derive a lower mechanical component from the same impact, aligned
        # at the detent. No delayed copies, room simulation or MP3 material.
        ratio = (165, 153, 170, 158)[i] if toggle else (140, 136, 145, 138)[i]
        body = signal.resample_poly(x, ratio, 100)
        pivot = (28 if toggle else 22) * 48
        offset = round(pivot * (ratio / 100 - 1))
        body = filter_band(body[offset:offset+len(x)], 400, 2100 if toggle else 2600)
        body *= gain(np.interp(t, knots, levels))
        y += body * attack(y) / attack(body) * (.46 if toggle else .53)
    pitch = (96, 103, 99, 105) if toggle else (102, 98, 101, 100)
    rate = pitch[i] + ((9 if toggle else -3) if strong else 0)
    y = signal.resample_poly(y, rate, 100)
    return y * attack(x) / attack(y) * gain((-.45, .35, .45, -.35)[i])


def dry(mode, sources):
    track = np.zeros(N)
    metrics = {}
    for key, times in SOURCES.items():
        x = sources[key]
        hits = [shape(x, key == "toggle_latching", mode, i) for i in range(4)]
        for time, i in zip(times, (0, 1, 2, 3, 1, 0, 3, 2)):
            start = round(time * FS)
            track[start:start+len(hits[i])] += hits[i]
        spectra = [abs(np.fft.rfft(h, FS))**2 for h in hits]
        metrics[key] = dict(
            distinct=len({h.tobytes() for h in hits}),
            attack_delta_db=[round(float(20*np.log10(attack(h)/attack(x))), 2) for h in hits],
            mid_to_low_db=[round(float(10*np.log10(p[2000:5000].sum()/p[500:2000].sum())), 2)
                           for p in spectra])
    return track, metrics


def render():
    from switch_bed import render_bed
    sources, hashes = {}, {}
    for key in SOURCES:
        path = DEV / f"d30_cockpit_{key}.wav"
        fs, x = wavfile.read(path)
        if fs != FS or x.ndim != 1 or x.dtype != np.int16:
            raise ValueError(f"Unexpected DEV format: {path}")
        sources[key] = x.astype(float) / 32768
        hashes[key] = digest(path)
    bed, info = render_bed(N)
    if bed.shape != (N, 2) or not np.isclose(np.mean(bed**2), 1):
        raise ValueError("Invalid APU bed")
    bed *= attack(sources["toggle_latching"]) * gain(-11.7)
    ramp = np.sin(np.linspace(0, np.pi/2, FS//3))**2
    bed[:len(ramp)] *= ramp[:, None]
    bed[-len(ramp):] *= ramp[::-1, None]
    tracks = {}
    report = dict(sources=hashes, times_s=SOURCES, bed=info, modes={})
    for mode in ("A", "B", "C", "B2"):
        clicks, report["modes"][mode] = dry(mode, sources)
        stereo = np.repeat(clicks[:, None], 2, axis=1)
        tracks[mode] = np.concatenate((stereo, stereo + bed))
    scale = gain(-2) / max(np.max(abs(t)) for t in tracks.values())
    OUT.mkdir(parents=True, exist_ok=True)
    for mode, track in tracks.items():
        path = OUT / f"SWITCH-01-{mode}.wav"
        pcm = np.rint(track * scale * 32767).astype("<i2")
        wavfile.write(path, FS, pcm)
        report["modes"][mode]["sha256"] = digest(path)
        print(path, report["modes"][mode]["sha256"][:12])
    (OUT / "measurements.json").write_text(json.dumps(report, indent=2), encoding="utf-8")


if __name__ == "__main__":
    render()
