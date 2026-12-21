"""Bounded file access. Paths are relative to the project, never the client CWD."""

import json
import math
import os
import shutil
import subprocess
import uuid
from pathlib import Path

import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parents[2]
PROJECT = ROOT.parent
CONFIG = ROOT / "config/local.json"
settings = json.loads(CONFIG.read_text("utf-8-sig")) if CONFIG.exists() else {}
INPUTS = [(PROJECT / d).resolve() for d in settings.get("inputs", ["."])]
OUTPUT = (ROOT / settings.get("output", "output")).resolve()
if OUTPUT == PROJECT or any(
    x.lower() in ("archive", "packages", ".git") for x in OUTPUT.parts
):
    raise ValueError("Unsafe output location")
MAX_VALUES = 16_000_000


def source(path):
    if (
        not isinstance(path, str)
        or not path
        or path.replace("/", "\\").startswith("\\\\")
        or ":" in path[2:]
    ):
        raise ValueError("Provide a local audio path")
    if Path(path).drive and not Path(path).is_absolute():
        raise ValueError("Drive-relative paths are not supported")
    p = (PROJECT / path).resolve()
    if not any(p.is_relative_to(r) for r in INPUTS + [OUTPUT]):
        raise ValueError("Outside allowed audio directories")
    if p.suffix.lower() not in {
        ".wav",
        ".wave",
        ".flac",
        ".mp3",
        ".ogg",
        ".aiff",
        ".aif",
        ".opus",
    }:
        raise ValueError("Unsupported audio extension")
    if not p.is_file() or not 0 < p.stat().st_size <= 2_147_483_648:
        raise ValueError("Missing, empty or oversized audio file (2 GiB limit)")
    return p


def check(f):
    if not (1 <= f.channels <= 8 and 8000 <= f.samplerate <= 192000 and f.frames > 0):
        raise ValueError("Need nonempty audio, 1–8 channels at 8–192 kHz")


def load(path, start=0, end=None, channel=None):
    with sf.SoundFile(source(path)) as f:
        check(f)
        sr = f.samplerate
        a = round(start * sr)
        b = f.frames if end is None else round(end * sr)
        if not 0 <= a < b <= f.frames or start < 0:
            raise ValueError("Invalid interval (seconds)")
        if (b - a) * f.channels > MAX_VALUES:
            raise ValueError("Select a shorter interval (16M decoded values max)")
        if channel is not None and not 0 <= channel < f.channels:
            raise ValueError("Channel index out of range (zero based)")
        f.seek(a)
        x = f.read(b - a, always_2d=True)
        if len(x) != b - a or not np.isfinite(x).all():
            raise ValueError("Invalid or truncated audio")
        return (x if channel is None else x[:, channel : channel + 1]), sr


def artifact(stem, ext):
    if not all(
        s and s.replace("_", "").replace("-", "").isalnum()
        for s in (stem, ext.lstrip("."))
    ):
        raise ValueError("Invalid artifact name")
    OUTPUT.mkdir(parents=True, exist_ok=True)
    return OUTPUT / f"{stem}_{uuid.uuid4().hex}.{ext.lstrip('.')}"


def db(amplitude):
    return 20 * math.log10(max(float(amplitude), 1e-12))


def save(x, sr, fmt="wav24", stem="audio", dither=False):
    types = {
        "wav16": "PCM_16",
        "wav24": "PCM_24",
        "float": "FLOAT",
        "flac": "PCM_24",
        "mp3": None,
    }
    if fmt not in types or not 8000 <= sr <= 192000:
        raise ValueError("Choose wav16, wav24, float, flac or mp3 at 8–192 kHz")
    x = np.asarray(x, dtype=np.float64)
    if not x.size or x.size > 64_000_000 or not np.isfinite(x).all():
        raise ValueError("Empty, invalid or oversized output")
    if fmt != "float" and np.max(np.abs(x)) > 1 + 1e-10:
        raise ValueError("Output exceeds 0 dBFS. Reduce gain, limit or choose float.")
    p = artifact(stem, fmt if fmt in ("flac", "mp3") else "wav")
    if fmt == "mp3":
        exe = shutil.which("ffmpeg", path=os.environ.get("PATH", ""))
        if not exe:
            raise ValueError("MP3 requires FFmpeg on PATH")
        channels = x.shape[1] if x.ndim > 1 else 1
        if channels > 2 or sr not in (32000, 44100, 48000):
            raise ValueError("320 kbps MP3 needs mono/stereo at 32, 44.1 or 48 kHz")
        subprocess.run(
            [
                exe,
                "-nostdin",
                "-v",
                "error",
                "-n",
                "-f",
                "f32le",
                "-ar",
                str(sr),
                "-ac",
                str(channels),
                "-i",
                "pipe:0",
                "-c:a",
                "libmp3lame",
                "-b:a",
                "320k",
                str(p),
            ],
            input=x.astype("<f4").tobytes(),
            check=True,
            timeout=60,
            capture_output=True,
        )
    else:
        if dither and fmt != "float":
            rng = np.random.default_rng()
            x = x + (rng.random(x.shape) - rng.random(x.shape)) / (
                32768 if fmt == "wav16" else 8388608
            )
        with sf.SoundFile(
            p, "x", sr, x.shape[1] if x.ndim > 1 else 1, subtype=types[fmt]
        ) as f:
            f.write(x)
    return str(p)
