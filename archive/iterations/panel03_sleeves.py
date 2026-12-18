import json

import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, sosfilt

from panel03_web import FS, OUT, cut, d

folder = OUT / "accepted-G"
p = json.loads(
    json.loads((folder / "blend.json").read_text(encoding="utf-8-sig"))["response"]
)
assert [p["soft_db"], p["clear_db"], p["offset_ms"]] == [-14, -9, 0.5]
aux = sosfilt(butter(2, 1500, fs=FS, btype="high", output="sos"), cut("841396", 0))
mixes = []
for gain in [None, -14, -9]:
    track = np.zeros(4 * FS)
    for i, profile in enumerate([2, 3, 5, 4, 1]):
        rate, q = wavfile.read(
            d.ROOT / "Wwise03-DOOR02" / d.ORIG_REL / f"panel_toggle_{profile}_1.wav"
        )
        assert rate == FS
        x = q / 32768.0
        if gain and i in (0, 3):
            start = np.argmax(abs(x)) - np.argmax(abs(aux)) + 24
            assert 0 <= start and start + len(aux) <= len(x)
            y = x.copy()
            y[start : start + len(aux)] += (
                aux * 10 ** (gain / 20) * np.linalg.norm(x) / np.linalg.norm(aux)
            )
            x = y * np.linalg.norm(x) / np.linalg.norm(y)
        j = round((0.4 + 0.7 * i) * FS)
        track[j : j + len(x)] = x
    assert np.max(abs(track)) < 1
    mixes.append(np.rint(track * 32768).astype("<i2"))
for x in mixes[1:]:
    assert np.array_equal(x[FS : 2 * FS], mixes[0][FS : 2 * FS]) and np.array_equal(
        x[3 * FS :], mixes[0][3 * FS :]
    )
path = folder / "sleeves-ABC.wav"
wavfile.write(path, FS, np.concatenate(mixes))
assert np.array_equal(wavfile.read(path)[1], np.concatenate(mixes))
print(d.sha256_file(path)[:12])
