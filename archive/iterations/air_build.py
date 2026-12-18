"""Build the AIR-01 C interior loop without modifying MECH-03 or the aircraft."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import numpy as np
from scipy import signal
from scipy.io import wavfile

import bank_index
import door01_demo as demo
import wwise_current as current

ROOT = current.p.root
BASE = current.mech / "Stage"
DEST = current.mech / "AIR-01-C"
STOCK = "t154_s_new_snds_ambient_wind_t154_left_inn"
NAME = "d30_air_inside_c"
SOURCE = "7f4b31494d0503ed7aaf7953101ebb4590294b7dfb655124a32533cf711de73f"
STOCK_SHA = "614a82c7867a87511b49230c27d5eaf379a0f2ddc99afe3e7bd09a34055d0a20"
RATE = 48000


def decode(path):
    raw = subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(path), "-vn",
                                   "-ar", str(RATE), "-ac", "2", "-f", "f32le", "-"])
    return np.frombuffer(raw, "<f4").reshape(-1, 2).astype(float)


def match(x, target, n):
    return x * 10 ** ((target - demo.measure_lufs(x[:n])) / 20)


def render():
    stock = current.p.audio / (STOCK + ".wav")
    if current.p.sha(stock) != STOCK_SHA:
        raise ValueError("Unexpected original interior wind WAV")
    row = next(r for r in bank_index.catalog()["files"] if r["sha256"] == SOURCE)
    a = decode(stock)
    b = decode(bank_index.extract(row))
    k = round(.12 * RATE)
    angle = np.linspace(0, np.pi / 2, k)[:, None]
    period = np.concatenate([b[k:-k], b[-k:] * np.cos(angle) + b[:k] * np.sin(angle)])
    detail = signal.sosfilt(signal.butter(2, [280, 3700], btype="bandpass", fs=RATE, output="sos"),
                            np.resize(period, a.shape), axis=0)
    # Reuse the audition gains. Only the leading 120 ms is overlapped with the tail.
    mix = match(a, -24, 8 * RATE) + match(detail, -32, 8 * RATE)
    mix[:k] = mix[-k:] * np.cos(angle) + mix[:k] * np.sin(angle)
    loop = match(mix[:-k], demo.measure_lufs(a), len(a))
    if not np.isfinite(loop).all() or abs(loop).max() >= .95:
        raise ValueError("Invalid AIR-01 loop")
    return np.rint(loop * 32767).astype("<i2")


def build(dst):
    dst = dst.resolve()
    if dst.exists() or not (dst == DEST or dst.is_relative_to((ROOT / ".astra").resolve())):
        raise ValueError("Use a new local staging directory")
    current.p.guard(BASE, current.expected("MECH" if "MECH" in current.projects else "All"))
    data = (BASE / "sound.xml").read_bytes()
    marker = f'FileName="{STOCK}"'.encode()
    if data.count(marker) != 1:
        raise ValueError("Expected one stock inside wind binding")
    loop = render()
    stage = dst / "Stage"
    stage.mkdir(parents=True)
    for name in (current.p.pck, *current.BODY):
        shutil.copyfile(BASE / name, stage / name)
    (stage / "sound.xml").write_bytes(data.replace(marker, f'FileName="{NAME}"'.encode()))
    wavfile.write(stage / (NAME + ".wav"), RATE, loop)
    hashes = {p.name: current.p.sha(p) for p in sorted(stage.iterdir())}
    (dst / "Stage.json").write_text(json.dumps(hashes, indent=2))
    print(hashes[NAME + ".wav"], hashes["sound.xml"], len(loop), demo.measure_lufs(loop / 32768))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    build(parser.parse_args().out)
