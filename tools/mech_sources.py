"""Render the approved MECH-02 clear timbre as local mono Wwise sources."""

from math import gcd
from pathlib import Path

import numpy as np
from scipy import signal
from scipy.io import wavfile


ROOT = Path(__file__).resolve().parents[1]
MECH = ROOT / '.astra' / 'mech01'
SDK_AUDIO = ROOT / 'Tu154M-v0.5.5-Full' / 'SDK-Dev' / 'SDKProject' / 'PackageSources' / 'Audio'
OUTPUT = MECH / 'pcm'
RATE = 48_000
FULL_SCALE = 32_768
TARGET_RMS_DB = -21.0
PEAK_CEILING_DB = -3.0


def gain(db):
    return 10 ** (db / 20)


def rms(samples):
    return np.sqrt(np.mean(np.square(samples)))


def read_mono(path, low, high):
    rate, pcm = wavfile.read(path)
    samples = pcm.astype(np.float64)
    if samples.ndim == 2:
        samples = samples.mean(axis=1)
    if rate != RATE:
        divisor = gcd(rate, RATE)
        samples = signal.resample_poly(samples, RATE // divisor, rate // divisor)
    bandpass = signal.butter(3, [low, high], 'bandpass', fs=RATE, output='sos')
    return signal.sosfilt(bandpass, samples - samples.mean())


def fade_edges(samples, attack, release):
    result = samples.copy()
    for edge, seconds in ((result, attack), (result[::-1], release)):
        size = round(RATE * seconds)
        edge[:size] *= np.sin(np.linspace(0, np.pi / 2, size)) ** 2
    return result


def loop_period(samples):
    overlap = round(0.16 * RATE)
    blend = np.sin(np.linspace(0, np.pi / 2, overlap)) ** 2
    seam = samples[-overlap:] * (1 - blend) + samples[:overlap] * blend
    return np.concatenate((samples[overlap:-overlap], seam))


def clarity(samples, bass_db, detail_db, cutoff):
    structure = signal.butter(2, cutoff, fs=RATE, output='sos')
    bass = signal.butter(2, 285, fs=RATE, output='sos')
    detail = signal.butter(2, 950, 'highpass', fs=RATE, output='sos')
    filtered = signal.sosfilt(structure, samples)
    return (
        filtered
        + (gain(bass_db) - 1) * signal.sosfiltfilt(bass, filtered)
        + (gain(detail_db) - 1) * signal.sosfiltfilt(detail, filtered)
    )


def clarity_loop(period, bass_db, detail_db, cutoff):
    # Filter a full period on either side to keep filter transients off the seam.
    filtered = clarity(np.tile(period, 3), bass_db, detail_db, cutoff)
    return filtered[len(period):2 * len(period)]


def mono_pan_gain(pan):
    return (np.sqrt(1 - pan) + np.sqrt(1 + pan)) / 2


def make_flaps():
    flaps = read_mono(MECH / 'src' / 'flaps154m.wav', 65, 5600)
    motor = loop_period(flaps[round(0.15 * RATE):])
    # Fold the same two motor paths from the Captain preview down to one emitter.
    main = mono_pan_gain(-0.24) * motor
    secondary = mono_pan_gain(0.62) * gain(-7) * np.roll(motor, -35_460)
    return clarity_loop(main + secondary, -5, 2.5, 3700)


def make_lock():
    raw = read_mono(SDK_AUDIO / 't154_f_gear_lock.wav', 52, 5600)
    hit = fade_edges(raw[:round(0.77 * RATE)], 0.003, 0.14)
    hit *= gain(-3) / rms(hit)
    delayed = round(0.115 * RATE)
    lock = np.zeros(len(hit) + delayed)
    lock[:len(hit)] += mono_pan_gain(-0.48 * 0.36 + 0.09) * hit
    lock[delayed:] += mono_pan_gain(0.48 * 0.36 + 0.09) * gain(-3) * hit
    return fade_edges(clarity(lock, -4, 2, 4500), 0.003, 0.025)


def make_gear(samples, lock):
    output = np.zeros(10 * RATE)
    lock_start = len(output) - len(lock)
    motion_end = lock_start + round(0.15 * RATE)
    motion = fade_edges(signal.resample(samples, motion_end), 0.12, 0.18)
    motion *= gain(-3) * mono_pan_gain(-0.11) / rms(motion)
    output[:motion_end] = fade_edges(clarity(motion, -3.5, 1.5, 3400), 0.003, 0.025)
    output[lock_start:] += lock
    return output


def make_gear_loop(samples):
    # Trim the quiet start and stop so a long travel has a continuous motor bed.
    moving = samples[round(0.35 * RATE):-round(0.45 * RATE)]
    period = signal.resample(loop_period(moving), 10 * RATE)
    return clarity_loop(period, -3.5, 1.5, 3400)


def normalize(samples):
    rms_gain = gain(TARGET_RMS_DB) / rms(samples)
    peak_gain = gain(PEAK_CEILING_DB) / np.max(np.abs(samples))
    return samples * min(rms_gain, peak_gain)


def build_sources():
    """Return full-scale mono float samples at 48 kHz, keyed by WAV stem."""
    lock = make_lock()
    wind = read_mono(SDK_AUDIO / 't154_s_wind.wav', 55, 720)
    down = read_mono(MECH / 'src' / 'gear_down.wav', 55, 5400)
    up = read_mono(MECH / 'src' / 'gear_up.wav', 55, 5400)
    sources = {
        'flaps': make_flaps(),
        'gear_down': make_gear(down, lock),
        'gear_up': make_gear(up, lock),
        'down_motion': make_gear_loop(down),
        'up_motion': make_gear_loop(up),
        'lock': lock,
        'gear_air': clarity_loop(loop_period(wind), -3.5, 1.5, 3400),
    }
    return {name: normalize(samples) for name, samples in sources.items()}


def generate():
    """Write signed PCM16 WAV files and return their paths by stem."""
    sources = build_sources()
    OUTPUT.mkdir(parents=True, exist_ok=True)
    paths = {name: OUTPUT / f'{name}.wav' for name in sources}
    for name, samples in sources.items():
        pcm = np.rint(samples * FULL_SCALE).astype('<i2')
        wavfile.write(paths[name], RATE, pcm)
    return paths


if __name__ == '__main__':
    for path in generate().values():
        print(path.relative_to(ROOT))
