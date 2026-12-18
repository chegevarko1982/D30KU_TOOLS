"""Local SWITCH-02 listening test. Two passes over the same six switches."""
import json

import numpy as np
from scipy import signal
from scipy.io import wavfile

from switch_preview import FS, OUT, digest, gain

SOURCE = OUT / "SWITCH-01-B2.wav"
DEST = OUT.parent / "SWITCH-02"
APPROVED = "d60a546436f5eb7134f7e85b055d7518e4d06dc3024e083b74d5667a149e1955"
# Stable personality: cents, emphasis near contact, travel, rebound, level (dB).
PROFILES = [(0, 0, 0, 0, 0), (-86, -2.4, 3, -4, .45),
            (68, 1.4, -4, 2, -.55), (-35, 1.1, 2, -3, -.25),
            (94, -1.6, -2, -5, .25), (-61, -1, 4, 2.5, .1)]
MICRO = (9, -12, 6, 14, -8, 11)


def strike(x, mode, index, repeat):
    if mode == "A":
        return x
    amount = .55 if mode == "B" else 1.15
    cents, colour, travel, rebound, level = PROFILES[index]
    drift = MICRO[index] * (1 if repeat else -1)
    ms = np.arange(len(x)) * 1000 / FS
    env = np.interp(ms, [0, 16, 22, 30, 39, 60],
                    [travel, travel, 0, 0, rebound, rebound])
    y = x * gain(amount * env)
    b, a = signal.iirpeak(3400, 1.4, fs=FS)
    y += (gain(amount * colour) - 1) * signal.lfilter(b, a, y)
    # Vary a given mechanism less between passes than between neighbours.
    rate = round(1000 * 2 ** (-(amount * cents + drift) / 1200))
    y = signal.resample_poly(y, rate, 1000)
    hp = signal.butter(4, 310, fs=FS, btype="highpass", output="sos")
    y = signal.sosfiltfilt(hp, np.pad(y, 1024))[1024:-1024]
    return y * np.linalg.norm(x) / np.linalg.norm(y) * gain(amount * level + drift / 100)


def render():
    if digest(SOURCE) != APPROVED:
        raise ValueError("Expected the approved SWITCH-01 B2 preview")
    fs, audio = wavfile.read(SOURCE)
    if fs != FS or audio.dtype != np.int16:
        raise ValueError("Expected PCM16 at 48 kHz")
    # First dry B2 toggle only, ending long before the second hit.
    x = audio[round(.65*FS):round(.85*FS), 0].astype(float)
    DEST.mkdir(parents=True, exist_ok=True)
    report = {"source": APPROVED, "series": {}}
    for mode in "ABC":
        track = np.zeros(10 * FS)
        for repeat in range(2):
            for i in range(6):
                start = round((.6 + repeat*5 + i*.68) * FS)
                hit = strike(x, mode, i, repeat)
                track[start:start+len(hit)] = hit
        if not np.isfinite(track).all() or np.max(abs(track)) >= 32767:
            raise ValueError("Invalid peak")
        path = DEST / f"SWITCH-02-{mode}.wav"
        wavfile.write(path, FS, np.repeat(np.rint(track[:, None]).astype("<i2"), 2, axis=1))
        report["series"][mode] = digest(path)
        print(mode, digest(path)[:12])
    (DEST / "measurements.json").write_text(json.dumps(report, indent=2), encoding="utf-8")


if __name__ == "__main__":
    render()
