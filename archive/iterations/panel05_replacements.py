"""PANEL-05 C/D offline. Preserve approved B plastic section verbatim."""

import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, sosfilt

from panel05_preview import FS, OUT, ROUTES, d

WEB = OUT / "replacements"
# Freesound CC0, public HQ previews. Durations and strongest impacts in ms.
SOURCES = {
    "C": [
        (877301, [265, 379, 497, 1605, 1690, 2308, 2395, 2563], 700, 9900, 69),
        (188194, [1395, 2989, 4244, 5604, 7728, 18083], 300, 9500, 98),
    ],
    "D": [
        (369964, [881, 1981, 2963, 3908, 1981, 881, 3908, 2963], 440, 8900, 75),
        (795663, [32, 900, 32, 900, 32, 900], 280, 8100, 98),
    ],
}


def write(name, q):
    f = WEB / f"PANEL05-{name}.wav"
    wavfile.write(f, FS, q)
    assert np.array_equal(wavfile.read(f)[1], q)
    print(name, len(q) / FS, d.sha256_file(f)[:12])


def render():
    ref = OUT / "PANEL05-B.wav"
    assert (
        d.sha256_file(ref)
        == "b576e2db4e134bd26e204347ae3184cf325349079b5dfd1fd1927b6a9cb92086"
    )
    rate, b = wavfile.read(ref)
    assert rate == FS and len(b) == 9 * FS
    clips = []
    for name, pair in SOURCES.items():
        track = np.zeros(6 * FS)
        for k, (source, peaks, hp, lp, length) in enumerate(pair):
            r, raw = wavfile.read(WEB / f"{source}.wav")
            assert r == FS and raw.dtype == np.int16
            audio = sosfilt(
                butter(3, [hp, lp], fs=FS, btype="bandpass", output="sos"),
                raw / 32768.0,
            )
            for j, (peak, at) in enumerate(zip(peaks, ROUTES[k][3], strict=True)):
                offset = (peak - 12) * 48
                x = audio[offset : offset + length * 48].copy()
                t = np.arange(len(x)) / 48
                x *= (
                    np.sin(
                        np.clip(np.minimum(t / 3, (t[-1] - t) / 22), 0, 1) * np.pi / 2
                    )
                    ** 2
                )
                assert 4 < np.argmax(abs(x)) / 48 < 30
                level = [-24.8, -25.5][k] + [
                    0,
                    -0.35,
                    0.2,
                    0.4,
                    -0.3,
                    0.05,
                    0.15,
                    -0.15,
                ][j]
                x *= 10 ** (level / 20) * np.sqrt(FS * 0.1) / np.linalg.norm(x)
                i = round((3 * k + 0.22 + at) * FS)
                track[i : i + len(x)] = x
            y = track[3 * k * FS : 3 * (k + 1) * FS]
            power = abs(np.fft.rfft(y)) ** 2
            print(
                name,
                source,
                round(10 * np.log10(y @ y / (len(peaks) * FS * 0.1)), 2),
                "dB, peak",
                round(20 * np.log10(abs(y).max()), 2),
                "bass %",
                round(100 * sum(power[:1050]) / sum(power), 3),
            )
        clips.append(track)
    trim = min(1.0, 0.87 / np.max(np.abs(clips)))
    print("shared trim", 20 * np.log10(trim))
    tracks = []
    for name, x in zip(SOURCES, clips, strict=True):
        q = np.concatenate([np.rint(x * trim * 32767).astype("<i2"), b[6 * FS :]])
        assert (
            np.array_equal(q[6 * FS :], b[6 * FS :])
            and np.max(abs(q.astype(float))) < 32767
        )
        write(name, q)
        tracks.append(q)
    write("CD", np.concatenate([q[: 6 * FS] for q in tracks]))
    for i, tag in enumerate(["rotary", "momentary"]):
        write(
            tag + "-CD",
            np.concatenate([q[3 * i * FS : 3 * (i + 1) * FS] for q in tracks]),
        )


if __name__ == "__main__":
    render()
