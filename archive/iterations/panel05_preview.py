"""PANEL-05. Offline A/B on the same legacy WAVs; pitch and volume only."""

import xml.etree.ElementTree as ET

import numpy as np
from scipy.io import wavfile
from scipy.signal import resample_poly

from panel03_preview import FS, PROJECT, d, energy, read

OUT = d.ROOT / ".astra/panel05"
ROUTES = [
    ("rot_big", "ac5d687b7a84", 15, [0, 0.55, 1.05, 1.28, 1.51, 1.74, 1.97, 2.2]),
    ("metal2", "02aeb229d246", 20, [0, 0.5, 1.1, 1.58, 2.03, 2.41]),
    ("plastic", "8bfbef9c979a", 25, [0, 0.55, 1.05, 1.32, 1.59, 1.86, 2.13, 2.4]),
]
PITCH = [0, -0.8, 0.55, -0.35, 1, -1, 0.3, 0.75]
GAIN = [0, 0.35, -0.55, 0.6, -0.25, -0.15, 0.45, -0.45]


def save(name, x):
    dest = OUT / f"PANEL05-{name}.wav"
    wavfile.write(dest, FS, x)
    assert np.array_equal(wavfile.read(dest)[1], x)
    print(name, len(x) / FS, d.sha256_file(dest)[:12])


def variation(x, spread, index):
    if not index:
        return x
    return resample_poly(
        x, 2000, 2000 + round(2 * spread * PITCH[index]), window=("kaiser", 9.0)
    ) * 10 ** (GAIN[index] / 20)


def main():
    original = OUT / "before-B/Stage/sound.xml"
    xml = ET.parse(original if original.exists() else PROJECT / "Stage/sound.xml")
    pair = np.zeros((2, 9 * FS))
    for block, (key, h, spread, times) in enumerate(ROUTES):
        (node,) = xml.findall(f".//Sound[@LocalVar='T154SND_clk_{key}']")
        assert node.get("WwiseData") == "false" and node.get("Continuous") == "false"
        x = read(d.DEV_AUDIO_DIR / (node.get("FileName") + ".wav"), h)
        for j, t in enumerate(times):
            # A fixed sequence keeps comparative listening reproducible.
            index = 0 if not j else 1 + (j - 1 + 2 * block) % 7
            y = variation(x, spread, index)
            assert abs(energy(y) - energy(x)) < 0.8
            i = round((3 * block + 0.22 + t) * FS)
            for track, sample in zip(pair, [x, y], strict=True):
                assert i + len(sample) < (block + 1) * 3 * FS and not np.any(
                    track[i : i + len(sample)]
                )
                track[i : i + len(sample)] = sample
        print(
            key,
            "delta dB",
            round(
                energy(pair[1, block * 3 * FS : (block + 1) * 3 * FS])
                - energy(pair[0, block * 3 * FS : (block + 1) * 3 * FS]),
                3,
            ),
        )
    assert np.max(abs(pair)) < 1
    a, b = np.rint(pair * 32767).astype("<i2")
    for i, (name, *_) in enumerate(ROUTES):
        sl = slice(3 * i * FS, (3 * i + 3) * FS)
        assert np.array_equal(
            a[sl][: FS // 2], b[sl][: FS // 2]
        ) and not np.array_equal(a[sl], b[sl])
        save(name, np.concatenate([a[sl], b[sl]]))
    save("A", a)
    save("B", b)
    save("AB", np.concatenate([a, b]))
    print("peak dBFS", 20 * np.log10(np.max(abs(pair))))


if __name__ == "__main__":
    main()
