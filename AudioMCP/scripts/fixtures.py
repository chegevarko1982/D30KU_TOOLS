"""Fifteen deterministic PCM24 fixtures. Existing files are preserved."""

from pathlib import Path

import numpy as np
import soundfile as sf
from scipy import signal


def generate(folder):
    folder.mkdir(exist_ok=True, parents=True)
    sr = 48000
    t = np.arange(sr) / sr
    rng = np.random.default_rng(42)

    def tone(hz):
        return 0.5 * np.sin(2 * np.pi * hz * t)

    a = tone(440)
    noise = 0.1 * rng.normal(size=sr)
    pink = np.fft.irfft(np.fft.rfft(noise) / np.sqrt(np.arange(sr // 2 + 1).clip(1)))
    data = {
        "440 Гц": a,
        "electrical": tone(400) + tone(800) / 3 + tone(1200) / 5,
        "series": sum(tone(i) / 4 for i in [100, 200, 300, 400]),
        "sweep": 0.5 * signal.chirp(t, 50, 1, 16000, method="logarithmic"),
        "white": noise,
        "pink": pink * 0.1 / pink.std(),
        "clipped": np.clip(3 * a, -1, 1),
        "dc": a + 0.08,
        "stereo": np.c_[a, tone(880)],
        "delay": np.c_[noise, np.r_[np.zeros(53), noise[:-53]]],
        "inverse": np.c_[a, -a],
        "clean": tone(100),
        "defective": a[:-27],
        "acceleration": sum(
            0.2 * signal.chirp(t, k * 100, 1, k * 360) for k in (1, 2, 3)
        )
        + 0.1 * noise,
        "idle-load-idle": np.r_[tone(100) / 2, tone(150), tone(100) / 2]
        + np.tile(noise, 3) * 0.1,
    }
    paths = {}
    for name, y in data.items():
        p = folder / (name + ".wav")
        if not p.exists():
            sf.write(p, y, sr, subtype="PCM_24")
        paths[name] = str(p)
    return paths


if __name__ == "__main__":
    print(len(generate(Path(__file__).resolve().parents[1] / "fixtures")), "fixtures")
