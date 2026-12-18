"""Local CC0 audition, level matched to the original five clicks."""

import numpy as np
from scipy.io import wavfile

from panel03_preview import FS, OUT, d

WEB = OUT / "web"
TIMES = [6, 6.42, 6.65, 6.88, 7.11]


def load(name):
    fs, x = wavfile.read(WEB / (name + ".wav"))
    assert fs == FS and x.dtype == np.int16 and x.ndim == 1
    return x / 32768.0


def cut(name, ms):
    start = round(ms * 48)
    x = load(name)[start : start + 4320].copy()
    t = np.arange(len(x)) / 48
    x *= np.sin(np.clip(np.minimum(t / 1.5, (t[-1] - t) / 22), 0, 1) * np.pi / 2) ** 2
    return x


def save(label, pcm):
    path = WEB / ("PANEL03-" + label + ".wav")
    wavfile.write(path, FS, pcm)
    assert np.array_equal(wavfile.read(path)[1], pcm)
    print(label, len(pcm) / FS, d.sha256_file(path)[:12])


def render(choices):
    path = OUT / "PANEL03-A.wav"
    assert d.sha256_file(path).startswith("723b9834ce7f")
    fs, a = wavfile.read(path)
    assert fs == FS
    original = a[6 * FS : 6 * FS + 4320].astype(float)
    ref = np.linalg.norm(original)
    mixes = [a]
    for key, (name, ms) in choices.items():
        mix = a.copy()
        for j, t in enumerate(TIMES):
            x = cut(name, ms[j] if isinstance(ms, list) else ms)
            x *= ref / np.linalg.norm(x)
            assert np.max(abs(x)) < 32000
            click = np.rint(x).astype("<i2")
            i = round(t * fs)
            assert np.array_equal(mix[i : i + len(x)], original)
            mix[i : i + len(x)] = click
        assert np.array_equal(mix[: 6 * FS], a[: 6 * FS])
        save(key, mix)
        mixes.append(mix)
    save(
        "web-comparison",
        np.concatenate([x[round(5.75 * fs) : round(7.75 * fs)] for x in mixes]),
    )


if __name__ == "__main__":
    render(
        {
            "D": ("841396", 0),
            "E": ("button01", 318),
            "F": ("477614", 0),
            "G": ("613919", [179, 2465, 5402, 7737, 179]),
        }
    )
