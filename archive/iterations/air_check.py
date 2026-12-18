"""Verify an AIR-01 C Stage or DEV Audio directory against the approved preview."""

import argparse
from pathlib import Path
import wave

import numpy as np


ROOT = Path(__file__).resolve().parent
BASELINE = ROOT / "Wwise03-MECH03" / "Stage" / "sound.xml"
PREVIEW = ROOT / ".astra" / "previews" / "AIR-01" / "AIR-01-ABC.wav"
OLD_ATTRIBUTE = b'FileName="t154_s_new_snds_ambient_wind_t154_left_inn"'
NEW_ATTRIBUTE = b'FileName="d30_air_inside_c"'
RATE = 48_000
EDGE_FRAMES = round(0.16 * RATE)


def read_pcm(path, minimum_frames):
    with wave.open(str(path), "rb") as wav:
        if (wav.getnchannels(), wav.getsampwidth(), wav.getframerate(), wav.getcomptype()) != (
            2, 2, RATE, "NONE"
        ):
            raise ValueError(f"{path.name}: expected stereo PCM16 at {RATE} Hz")
        frames = wav.getnframes()
        if frames < minimum_frames:
            raise ValueError(f"{path.name}: expected at least {minimum_frames / RATE:g} seconds")
        data = wav.readframes(frames)
    if len(data) != frames * 4:
        raise ValueError(f"{path.name}: truncated WAV data")
    return np.frombuffer(data, dtype="<i2").reshape(-1, 2).astype(np.float64)


def check_xml(path):
    baseline = BASELINE.read_bytes()
    if baseline.count(OLD_ATTRIBUTE) != 1 or NEW_ATTRIBUTE in baseline:
        raise ValueError("unexpected MECH-03 sound.xml baseline")
    if path.read_bytes() != baseline.replace(OLD_ATTRIBUTE, NEW_ATTRIBUTE, 1):
        raise ValueError("sound.xml differs from MECH-03 beyond the approved FileName replacement")


def check_loop(samples):
    # Compare the wrap step to the local first-difference distribution in each channel.
    window = RATE // 20
    steps = np.concatenate((np.diff(samples[:window], axis=0), np.diff(samples[-window:], axis=0)))
    limit = np.maximum(2, 1.5 * np.quantile(np.abs(steps), 0.999, axis=0))
    jump = np.abs(samples[0] - samples[-1])
    if np.any(jump > limit):
        raise ValueError(f"loop seam jumps {jump.tolist()} PCM16 counts, limits {limit.round(1).tolist()}")
    return jump.astype(int).tolist(), limit.round(1).tolist()


def check_mix(samples, preview):
    stop = 8 * RATE - EDGE_FRAMES
    reference = preview[16 * RATE + EDGE_FRAMES:16 * RATE + stop]
    candidate = samples[EDGE_FRAMES:stop]
    energy = np.sum(reference * reference)
    if energy == 0:
        raise ValueError("approved C excerpt is silent")
    gain = np.sum(candidate * reference) / energy
    if not 0 < gain < 1:
        raise ValueError(f"expected an attenuated copy of C, got common gain {gain:.6f}")
    error = np.max(np.abs(candidate - gain * reference))
    if error > 2:
        raise ValueError(f"C residual {error:.3f} PCM16 counts exceeds 2 at common gain {gain:.6f}")
    return 20 * np.log10(gain), error


def check(folder):
    check_xml(folder / "sound.xml")
    samples = read_pcm(folder / "d30_air_inside_c.wav", 9 * RATE)
    if np.any((samples <= -32768) | (samples >= 32767)):
        raise ValueError("candidate WAV hits the PCM16 clipping limit")
    preview = read_pcm(PREVIEW, 24 * RATE)
    gain_db, error = check_mix(samples, preview)
    jump, limit = check_loop(samples)
    print(
        f"PASS AIR-01 C | {len(samples) / RATE:.3f} s | gain {gain_db:+.3f} dB | "
        f"residual {error:.3f} PCM16 counts | seam {jump}, limits {limit} PCM16 counts | XML matched"
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="directory containing sound.xml and d30_air_inside_c.wav")
    args = parser.parse_args()
    try:
        check(args.folder)
    except (OSError, EOFError, ValueError, wave.Error) as exc:
        parser.exit(1, f"FAIL AIR-01 C: {exc}\n")


if __name__ == "__main__":
    main()
