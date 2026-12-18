"""ELEC-03. Isolated FE comparison of existing routes, not a simulator capture."""

import xml.etree.ElementTree as ET

import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, resample_poly, sosfilt, sosfiltfilt

import door01_check as d

FS = 48000
OUT = d.ROOT / ".astra/elec03"
PROJECT = d.ROOT / "Wwise03-DOOR02"
original = OUT / "before-B2/Stage/sound.xml"
routes = ET.parse(original if original.exists() else PROJECT / "Stage/sound.xml")
N = 24 * FS


def db(x):
    return 10 ** (x / 20)


def rms(x):
    return np.sqrt(np.mean(x * x))


def load(f):
    r, x = wavfile.read(f)
    assert x.dtype == np.int16
    g = np.gcd(FS, r)
    return (
        resample_poly(x / 32768.0, FS // g, r // g, axis=0) if r != FS else x / 32768.0
    )


def legacy(key):
    (n,) = routes.findall(f".//Sound[@LocalVar='T154SND_{key}']")
    assert n.get("ViewPoint") == "Inside"
    path = d.DEV_AUDIO_DIR / (n.get("FileName") + ".wav")
    if key == "inverters_LP":
        assert d.sha256_file(path).startswith("1477d672")
    return load(path)


def hp(x, hz):
    return sosfilt(butter(2, hz, btype="highpass", fs=FS, output="sos"), x, axis=0)


def fade(x, attack, release):
    t = np.arange(len(x)) / FS
    g = np.sin(np.clip(t / attack, 0, 1) * np.pi / 2) * np.sin(
        np.clip((t[-1] - t) / release, 0, 1) * np.pi / 2
    )
    return x * g.reshape((-1,) + (1,) * (x.ndim - 1))


def mix(track, t, x, gain=0):
    i = round(t * FS)
    assert i + len(x) <= len(track)
    track[i : i + len(x)] += db(gain) * (x[:, None] if x.ndim == 1 else x)


def loop(x, duration):
    return x[np.arange(round(duration * FS)) % len(x)]


def switch(n):
    return load(PROJECT / d.ORIG_REL / f"panel_toggle_{n}_1.wav")


def diffuse():
    # Retain the broadband texture only. Avoid beating against the accepted tones.
    f = next((d.ROOT / ".astra/banks/wav").glob("46383-416-*.wav"))
    assert d.sha256_file(f).startswith("04a7785eb791")
    y = load(f)
    y = sosfiltfilt(
        butter(3, [180, 3200], fs=FS, btype="bandpass", output="sos"), y, axis=0
    )
    for k in [1, 2, 3, 4]:
        y = sosfiltfilt(
            butter(
                3, [k * 797 - 44, k * 797 + 44], fs=FS, btype="bandstop", output="sos"
            ),
            y,
            axis=0,
        )
    return y / rms(y) * db(-46)


def render(version, smooth=False):
    # Controlled test sequence. Only battery 3/4 get the existing contact sound.
    track = np.zeros((N, 2))
    idx = "ABC".index(version)
    contact = legacy("bat_click")
    for n, at in enumerate([0.55, 1.22, 1.89, 2.56], 1):
        mix(track, at, switch(n))
        if n >= 3:
            y = contact
            if idx:
                y = hp(y, 63)
                y = fade(y, 0.002, 0.095)
            mix(track, at + [0, 0.026, 0.039][idx], y, [0, 11, 15][idx])
    # Isolated examples. Transients replace each other with a short crossfade.
    for key, at, level in [
        ("pts", 3.65, [0, 8, 11][idx]),
        ("po", 5.75, [0, 7, 10][idx]),
    ]:
        mix(track, at, switch(5 if key == "pts" else 6))
        start = legacy(key + "_start")
        run = legacy(key + "_run_LP")
        end = 15.3
        if idx:
            start, run = hp(start, 36), hp(run, 36)
        t = at + 0.045
        mix(track, t, fade(start, 0.008, 0.075), level)
        rt = t + len(start) / FS - 0.075
        mix(track, rt, fade(loop(run, end - rt), 0.075, 0.18), level)
        if key == "po":
            stop = legacy("po_stop")
            mix(
                track,
                end - 0.1,
                fade(hp(stop, 36) if idx else stop, 0.065, 0.16),
                level,
            )
    # Fixed ELEC-02 reference shared between versions. No assignment to battery power.
    bed = legacy("inverters_LP")
    if smooth:
        # Pre-roll from the loop tail to retain the original phase and release.
        lead = round(1.50 * FS)
        y = np.concatenate((bed[-lead:], bed[:round(5.15 * FS)]))
        ramp = np.sin(np.minimum(np.arange(len(y)) / (2.80 * FS), 1) * np.pi / 2)
        mix(track, 8.65, fade(y, 2.80, 0.25) * ramp**2)
    else:
        mix(track, 10.15, fade(loop(bed, 5.15), 0.18, 0.25))
    if version == "C":
        # Start with the PO run loop, stop with it.
        mix(track, rt, fade(diffuse()[: round((end - rt) * FS)], 0.4, 0.25))
    assert np.all(track[: FS // 2] == 0) and np.all(track[-FS // 2 :] == 0)
    return track


def smooth_preview():
    dest = OUT / "smooth"
    dest.mkdir(exist_ok=True, parents=True)
    pairs = []
    for k in "ABC":
        rate, old = wavfile.read(OUT / f"ELEC03-{k}.wav")
        x = render(k, smooth=True)
        assert rate == FS and abs(x).max() < 1
        new = np.rint(x * 32767).astype("<i2")
        a, b = round(8.65 * FS), round(11.45 * FS)
        assert np.array_equal(old[:a], new[:a]) and np.array_equal(old[b:], new[b:])
        path = dest / f"ELEC03-{k}2.wav"
        wavfile.write(path, FS, new)
        assert np.array_equal(wavfile.read(path)[1], new)
        pairs.append(new)
        print(k, d.sha256_file(path)[:12])
        if k == "B":
            clip = np.vstack([fade(v[7*FS:13*FS].astype(float), .04, .1) for v in (old, new)])
            wavfile.write(dest / "B-before-after.wav", FS, np.rint(clip).astype("<i2"))
    wavfile.write(dest / "ELEC03-A2B2C2.wav", FS, np.vstack(pairs))


def main():
    OUT.mkdir(exist_ok=True, parents=True)
    tracks = [render(k) for k in "ABC"]
    scale = min(1.0, 0.84 / max(np.max(abs(x)) for x in tracks))
    pair = []
    for k, x in zip("ABC", tracks):
        y = np.rint(x * scale * 32767).astype("<i2")
        path = OUT / f"ELEC03-{k}.wav"
        wavfile.write(path, FS, y)
        assert np.array_equal(wavfile.read(path)[1], y)
        pair.append(y)
        print(
            k,
            d.sha256_file(path)[:12],
            round(20 * np.log10(abs(y).max() / 32768), 2),
            [
                round(20 * np.log10(rms(x[round(a * FS) : round(b * FS)])), 2)
                for a, b in [
                    (1.96, 2.18),
                    (4.8, 5.55),
                    (8.8, 10),
                    (10.6, 14.7),
                    (15.6, 19.5),
                ]
            ],
        )
    assert all(
        np.array_equal(pair[0][: int(1.89 * FS)], x[: int(1.89 * FS)]) for x in pair
    )
    wavfile.write(
        OUT / "ELEC03-AKB-ABC.wav", FS, np.vstack([x[: int(3.5 * FS)] for x in pair])
    )
    wavfile.write(OUT / "ELEC03-ABC.wav", FS, np.vstack(pair))
    print("common gain", scale)
    smooth_preview()


if __name__ == "__main__":
    main()
