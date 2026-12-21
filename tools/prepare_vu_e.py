"""Reproduce the two VU-E loops from the original local PCM16 assets."""
from hashlib import sha256
from pathlib import Path

import numpy as np


SFX = Path(__file__).resolve().parents[1] / "WwiseProject/Originals/SFX"
# SHA-256 of original and rendered WAV, including the canonical 44-byte header.
FILES = {
    "e04_v1.wav": (
        "a8403b12ab051a114169b95df993cff88a90cc3010bcf78596377af765ec7f1f",
        "3208fe9e032968881cb0463fb81ebb72c95b6cd6989b896de2f4e267068764f8",
    ),
    "e04_v2.wav": (
        "3316645beb79204fa7ad9b218d88a6180ae1e07239db46e6b98ef551b2ccf3c9",
        "e1518a0d8da2e632658e87d0ad6d9b6e4da9d0d49b37540c58fd878316e01af6",
    ),
}


def render(source: bytes) -> bytes:
    pcm = np.frombuffer(source, dtype="<i2", offset=44)
    freq = np.fft.rfftfreq(len(pcm), 1 / 48000)
    # Apply periodic filters to the full loop. Preserve the intermediate D
    # quantization so the resulting PCM is byte-identical to the tested E.
    for db, ramp in (
        (-2.5, (22 - np.abs(freq - 789)) / 15),
        (-2.0, (freq - 1650) / 550),
    ):
        weight = 0.5 - 0.5 * np.cos(np.clip(ramp, 0, 1) * np.pi)
        spectrum = np.fft.rfft(pcm / 32768.0)
        y = np.fft.irfft(spectrum * 10 ** (db * weight / 20), n=len(pcm))
        if not np.max(np.abs(y)) < 0.95:
            raise ValueError("Unexpected peak in VU loop")
        pcm = np.rint(y * 32768).astype("<i2")
    return source[:44] + pcm.tobytes()


def prepare(folder: Path) -> None:
    pending = {}
    for name, (original, expected) in FILES.items():
        source = (folder / name).read_bytes()
        if sha256(source).hexdigest() != original:
            raise ValueError(f"Unexpected original WAV: {name}")
        data = render(source)
        if sha256(data).hexdigest() != expected:
            raise ValueError(f"Render differs from bank E: {name}")
        path = folder / "VU-E" / name
        if path.exists():
            if path.read_bytes() != data:
                raise FileExistsError(f"Preserving modified file: {path}")
        else:
            pending[path] = data
    for path, data in pending.items():
        path.parent.mkdir(exist_ok=True)
        with path.open("xb") as stream:
            stream.write(data)
    for name, (_, expected) in FILES.items():
        if sha256((folder / "VU-E" / name).read_bytes()).hexdigest() != expected:
            raise OSError(f"Verification failed: {name}")
        print(f"PASS VU-E/{name} {expected[:12]}")


if __name__ == "__main__":
    prepare(SFX)
