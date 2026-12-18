"""SPACE-04 / ELEC-04. Authoring inputs, acoustics and deterministic PCM."""

import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, resample, sosfilt

from elec03_author import PROJECT, chk
from panel06_map import COMMON

FS = 48000
OUT = PROJECT.parent / ".astra/space04"
ORIG = chk.ORIG_REL
PREFIX = "D30KU_E04_"
# PositionX right, Y up, Z forward. Lower deck points are estimates.
POS = {
    "v1": (-0.65, -1.0, 18.60),
    "v2": (0.65, -0.95, 19.10),
    "low": (0, -0.52, 18.85),
    "reserve": (-0.69, -1.0, 18.42),
    "vu": (0, -0.85, 18.85),
    "pts": (0, -0.55, 13.4),
    "po": (0, -0.55, 15.4),
    "agr": (-0.299, 0.555, 20.246),
    "f1": (-0.360, 0.927, 19.799),
    "f2": (0.378, 0.943, 19.780),
    "f3": (0.556, 1.119, 18.693),
    "r1": (-1.07, 0.106, 19.011),
    "r2": (1.015, 0.106, 19.011),
    "rr": (-1.07, 0.14, 18.90),
    "bat": (0, -0.6, 18.0),
}
# (spread %, distance/gain knots in m,dB). Existing cabin recordings include transmission losses.
CURVES = {
    "floor": (
        51,
        [
            (0, 0),
            (1.6, 0),
            (1.8, -0.25),
            (2.2, -2.35),
            (3, -4.5),
            (5, -9),
            (9, -22),
            (16, -48),
            (24, -200),
        ],
    ),
    "body": (
        82,
        [(0, 0), (1.9, 0), (3, -1), (6, -6), (10, -16), (18, -44), (28, -200)],
    ),
    "remote": (
        70,
        [(0, 0), (2, 0), (4, -1.5), (6, -4), (8, -8), (12, -20), (18, -42), (26, -200)],
    ),
    "near": (
        34,
        [
            (0, 0),
            (0.65, 0),
            (1, -1.2),
            (1.6, -3.6),
            (2.6, -7.2),
            (5, -18),
            (9, -40),
            (15, -200),
        ],
    ),
    "relay": (
        24,
        [(0, 0), (0.7, 0), (1.4, -2), (2.5, -5), (5, -15), (8, -36), (12, -200)],
    ),
}
OLD = {
    "bat_click": ("bat", "floor"),
    **{f"{k}_{s}": (k, "remote") for k in ("pts", "po") for s in ("start", "run_lp")},
    "po_stop": ("po", "remote"),
}
# Source LVar -> legacy file stem, verified DEV hash, new key(s).
LEGACY = {
    "cockpit_fan_LP": ("cockpit_fan", "8c523906541f", ("f1", "f2", "f3")),
    "gyro_agr72_LP": ("new_snds_agr_72", "cfe7c07236d9", ("agr",)),
    "vu6_run_LP": ("new_snds_vu6_run_l", "2d070064e427", ("vu_run",)),
    "vu6_start": ("new_snds_vu6_start_l", "9925a7286e2c", ("vu_start",)),
    "inverters_res_LP": ("inverters_res_l", "8e8af9a59051", ("reserve",)),
}
REPLACE = {"inverters_LP": ("low", "v1", "v2"), **{k: v[2] for k, v in LEGACY.items()}}
RELAY = [f"{k}_{s}" for k in ("r1", "r2", "rr") for s in ("on", "off")]


def info(k):
    if k in OLD:
        return OLD[k]
    if k in RELAY:
        return k.split("_")[0], "relay"
    if k.startswith("vu_"):
        return "vu", "body"
    if k in ("agr", "f1", "f2", "f3"):
        return k, "near"
    return k, "body" if k == "low" else "floor"


def loop(k):
    return k not in RELAY and k != "vu_start"


def var(k):
    if k in ("v1", "v2"):
        return PREFIX + "LOW"
    for origin, keys in REPLACE.items():
        if k in keys and len(keys) == 1:
            return "T154SND_" + origin
    return PREFIX + k.upper()


def name(k):
    return ("elec03_" if k in OLD else "e04_") + k


def wav(k):
    return ORIG / (name(k) + ".wav")


def read(path, h=None):
    if h:
        assert chk.sha256_file(path).startswith(h)
    rate, x = wavfile.read(path)
    assert x.dtype == np.int16 and x.ndim == 1
    return rate, x.astype(float) / 32768


def legacy(k):
    stem, h, _ = LEGACY[k]
    rate, x = read(COMMON / "sound" / ("t154_s_" + stem + ".wav"), h)
    return resample(x, round(len(x) * FS / rate))


def media():
    rate, x = read(PROJECT / ORIG / "elec03_inverters_lp.wav", "98c595834ecc")
    assert rate == FS and len(x) == 8 * FS
    # Complex complementary crossover: unity sum and equal total power.
    spec = np.fft.rfft(x)
    theta = np.pi * np.clip((np.fft.rfftfreq(len(x), 1 / FS) - 250) / 100, 0, 1)
    low = (1 + np.exp(1j * theta)) / 2
    low[-1] = 1
    y = np.fft.irfft(spec * low)
    l = np.fft.irfft(spec * (1 - low) * (0.5 + 0.5j))
    r = np.fft.irfft(spec * (1 - low) * (0.5 - 0.5j))
    assert np.max(abs(x - y - l - r)) < 1e-10
    assert abs(np.corrcoef(l, r)[0, 1]) < 1e-6
    assert abs(np.sum(y * y + l * l + r * r) / np.sum(x * x) - 1) < 1e-6
    samples = {"low": y, "v1": l, "v2": r}
    for origin, (_, _, keys) in LEGACY.items():
        src = legacy(origin)
        for i, key in enumerate(keys):
            samples[key] = np.roll(src, [0, 34460, 96174][i]) * (
                0.79 if len(keys) == 3 else 1
            )
    # Short secondary DMR transients from the approved battery contactor, not a second battery trigger.
    rate, contact = read(PROJECT / wav("bat_click"), "d2b79a3d44e6")
    assert rate == FS
    for i, key in enumerate(RELAY):
        off = key.endswith("off")
        core = contact[round(0.026 * FS) : round(0.156 * FS)]
        core = sosfilt(
            butter(
                2, [175, 4150 if off else 3350], fs=FS, btype="bandpass", output="sos"
            ),
            core,
        )
        core *= np.exp(-np.arange(len(core)) / FS / (0.036 if off else 0.055))
        core[-480:] *= np.linspace(1, 0, 480)
        samples[key] = resample(
            core, round(len(core) * ([0.96, 0.84, 1, 0.87, 0.94, 0.81][i]))
        ) * (0.48 if off else 0.66)
    assert set(samples) == {k for keys in REPLACE.values() for k in keys} | set(RELAY)
    assert all(0.0001 < max(abs(v)) < 0.98 for v in samples.values())
    return samples
