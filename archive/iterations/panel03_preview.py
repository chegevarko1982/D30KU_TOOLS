"""PANEL-03 offline pushbutton audition, original signals and one voice per impulse."""

import hashlib
import json
import xml.etree.ElementTree as ET

import numpy as np
from scipy.io import wavfile
from scipy.ndimage import map_coordinates
from scipy.signal import butter, resample_poly, sosfilt

import door01_check as d

OUT = d.ROOT / ".astra/panel03"
PROJECT = d.ROOT / "Wwise03-DOOR02"
FS = 48000
KEYS = ["nvu_push", "nvu_release", "btn_plastic", "btn_small"]
HASH = ["560b3ca656df", "acca5db8f070", "a5c5aa7d14cb", "6d09138d7db6"]


def read(p, h):
    assert d.sha256_file(p).startswith(h)
    r, y = wavfile.read(p)
    assert y.dtype == np.int16
    x = y.astype(float).reshape(len(y), -1).mean(1) / 32768
    return resample_poly(x, FS, r)


def energy(x):
    return 10 * np.log10(x @ x / (FS * 0.1))


def level(x, target):
    return x * 10 ** ((target - energy(x)) / 20)


def shape(x, hp, lp, n):
    x = sosfilt(butter(2, [hp, lp], fs=FS, btype="bandpass", output="sos"), x)
    start = np.argmax(abs(x)) - 240
    y = np.pad(x, (max(0, -start), n))[max(0, start) : max(0, start) + n]
    t = np.arange(n)
    return (
        y
        * np.sin(np.pi / 2 * np.minimum(1, t / 72)) ** 2
        * np.sin(np.pi / 2 * np.minimum(1, (n - t - 1) / 720)) ** 2
    )


def make(x, i, p, aux):
    hp, lp, n, target, extra = (
        p[k][i] for k in ["hp", "lp", "length", "energy", "aux"]
    )
    assert (
        100 <= hp <= 500
        and hp < lp < 13000
        and 40 <= n <= 180
        and -34 <= target <= -24
        and extra <= -6
    )
    y = level(shape(x, hp, lp, n * 48), target)
    if extra > -100:
        y += level(shape(aux, hp, lp, n * 48), target + extra)
    return level(y, target)


def write(name, x):
    assert np.max(abs(x)) < 1
    dest = OUT / (name + ".wav")
    q = np.rint(x * 32767).astype("<i2")
    wavfile.write(dest, FS, q)
    assert np.array_equal(wavfile.read(dest)[1], q)
    print(
        name, round(len(q) / FS, 2), hashlib.sha256(dest.read_bytes()).hexdigest()[:12]
    )


def main():
    report = json.loads((OUT / "high.json").read_text(encoding="utf-8-sig"))
    assert report["status"] == "SUCCESS"
    config = json.loads(report["response"])
    tree = ET.parse(PROJECT / "Stage/sound.xml")
    inputs = []
    for key, h in zip(KEYS, HASH, strict=True):
        (node,) = tree.findall(f".//Sound[@LocalVar='T154SND_{key}']")
        assert node.get("Continuous") == "false" and node.get("ViewPoint") == "Inside"
        inputs.append(read(d.DEV_AUDIO_DIR / (node.get("FileName") + ".wav"), h))
    aux = read(d.ROOT / ".astra/banks/wav/46383-361-39623af97333.wav", "39623af97333")
    toggle = read(PROJECT / d.ORIG_REL / "panel_toggle_1_1.wav", "51c61c3347a0")
    clips = []
    for k in "ABC":
        mix = np.zeros(8 * FS)
        mix[FS // 2 : FS // 2 + len(toggle)] = toggle
        for i, times in enumerate(
            [[1.25, 2.50], [1.80, 2.78], [4, 4.62, 5.08], [6, 6.42, 6.65, 6.88, 7.11]]
        ):
            for j, at in enumerate(times):
                x = inputs[i]
                if k != "A":
                    p = dict(config[k])
                    p["lp"] = np.array(p["lp"]) * (
                        1 + [0, 0.02, -0.03, 0.04, -0.015][j]
                    )
                    x = make(x, i, p, aux)
                    rate = 1 + [0, -0.013, 0.009, -0.005, 0.014][j]
                    x = map_coordinates(x, [np.arange(0, len(x), rate)], order=3)
                    x = level(x, p["energy"][i] + [0, -0.6, 0.45, 0.2, -0.4][j])
                    assert abs(np.argmax(abs(x)) / 48 - 5) < 1
                if j == 0:
                    print(
                        k,
                        KEYS[i],
                        round(energy(x), 2),
                        round(np.argmax(abs(x)) / 48, 2),
                    )
                start = round(at * FS)
                mix[start : start + len(x)] += x
        clips.append(mix)
    scale = 0.84 / np.max(np.abs(clips))
    print("common trim", 20 * np.log10(scale))
    for k, x in zip("ABC", clips, strict=True):
        assert np.array_equal(x[:FS], clips[0][:FS])
        write("PANEL03-" + k, x * scale)
    write("PANEL03-ABC", np.concatenate(clips) * scale)


if __name__ == "__main__":
    main()
