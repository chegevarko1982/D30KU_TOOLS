"""PANEL-03 A2. Dampen only the plastic button after its initial transient."""

import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, sosfiltfilt

from panel03_preview import FS, OUT, d


def soften(x, fs):
    ms = np.arange(len(x)) * 1000 / fs

    def ramp(a, b):
        return np.sin(np.clip((ms - a) / (b - a), 0, 1) * np.pi / 2) ** 2

    ring = sosfiltfilt(
        butter(2, [2250, 3200], fs=fs, btype="bandpass", output="sos"), x
    )
    y = x - (1 - 10 ** (-5 / 20)) * ramp(5, 13) * ring
    return y * 10 ** ((-3 * ramp(10, 32) - 9 * ramp(30, 75)) / 20)


def main():
    path = OUT / "PANEL03-A.wav"
    assert (
        d.sha256_file(path)
        == "723b9834ce7f4a906fdf1cde607355b5a2a36e938ecb08ef1f2504e45553e3ae"
    )
    fs, a = wavfile.read(path)
    assert fs == FS and a.dtype == np.int16
    b = a.copy()
    mask = np.zeros(len(a), bool)
    for t in (4, 4.62, 5.08):
        i = round(t * fs)
        clip = slice(i, i + round(0.12 * fs))
        x = a[clip].astype(float)
        y = soften(x, fs)
        assert np.max(abs(y)) < 32767
        b[clip] = np.rint(y).astype("<i2")
        mask[i + 240 : clip.stop] = True
    assert np.array_equal(a[~mask], b[~mask]) and np.max(abs(a)) == np.max(abs(b))
    for start, end in [(0, 5), (15, 45), (45, 100)]:
        sl = slice(start * 48, end * 48)
        print(
            start,
            end,
            "ms delta dB",
            round(20 * np.log10(np.linalg.norm(y[sl]) / np.linalg.norm(x[sl])), 2),
        )
    section = slice(round(3.75 * fs), round(5.75 * fs))
    for name, q in [("A2", b), ("A-A2", np.concatenate([a[section], b[section]]))]:
        dest = OUT / f"PANEL03-{name}.wav"
        wavfile.write(dest, fs, q)
        assert np.array_equal(wavfile.read(dest)[1], q)
        print(name, d.sha256_file(dest)[:12])


if __name__ == "__main__":
    main()
