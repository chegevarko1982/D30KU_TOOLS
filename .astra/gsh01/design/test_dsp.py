"""Numerical reference for the GSH mix, using synthetic input only."""
import json
from pathlib import Path

import numpy as np
from scipy import signal

RATE = 48000
FADE_SAMPLES = round(0.180 * RATE)


def biquad(frequency, gain, q, *, shelf=False):
    amplitude = 10 ** (gain / 40)
    omega = 2 * np.pi * frequency / RATE
    cosine = np.cos(omega)
    if shelf:
        term = np.sqrt(amplitude) * np.sin(omega) / q
        plus = amplitude + 1
        minus = amplitude - 1
        coefs = [
            amplitude * (plus + minus * cosine + term),
            -2 * amplitude * (minus + plus * cosine),
            amplitude * (plus + minus * cosine - term),
            plus - minus * cosine + term,
            2 * (minus - plus * cosine),
            plus - minus * cosine - term,
        ]
    else:
        alpha = np.sin(omega) / (2 * q)
        coefs = [
            1 + alpha * amplitude, -2 * cosine, 1 - alpha * amplitude,
            1 + alpha / amplitude, -2 * cosine, 1 - alpha / amplitude,
        ]
    return np.asarray(coefs) / coefs[3]


def mix(dry, wet, changes):
    output = dry.copy()
    weight = 0.0
    target = 0.0
    start = 0.0
    remaining = 0
    for i in range(len(dry)):
        if i in changes:
            start = weight
            target = float(changes[i])
            remaining = FADE_SAMPLES
        if remaining:
            remaining -= 1
            fraction = (FADE_SAMPLES - remaining) / FADE_SAMPLES
            weight = target if not remaining else start + fraction * (target - start)
        if weight == 1:
            output[i] = wet[i]
        elif weight != 0:
            output[i] = dry[i] + weight * (wet[i] - dry[i])
    return output


def main():
    profile = np.array([
        biquad(180, 1.5, 1.2),
        biquad(550, -15, 0.6, shelf=True),
        biquad(2800, -7, 0.8),
    ])
    assert all(max(abs(np.roots(row[3:]))) < 1 for row in profile)
    reference = json.loads((Path(__file__).resolve().parents[1] / "results.json").read_text())["curve"]
    frequencies = [int(frequency) for frequency in reference]
    _, response = signal.sosfreqz(profile, worN=frequencies, fs=RATE)
    measured = 20 * np.log10(abs(response)) - 4
    np.testing.assert_allclose(measured, list(reference.values()), atol=0.012)

    on, off = 100, FADE_SAMPLES + 200
    dry = np.random.default_rng(42).standard_normal((off + FADE_SAMPLES + 100, 2)) / 10
    wet = signal.sosfilt(profile, dry, axis=0) * 10 ** (-4 / 20)
    mixed = mix(dry, wet, {on: 1, off: 0})
    assert mixed[:on].tobytes() == dry[:on].tobytes()
    np.testing.assert_allclose(mixed[on], dry[on] + (wet[on] - dry[on]) / FADE_SAMPLES)
    assert mixed[on + FADE_SAMPLES - 1:off].tobytes() == wet[on + FADE_SAMPLES - 1:off].tobytes()
    assert mixed[off + FADE_SAMPLES - 1:].tobytes() == dry[off + FADE_SAMPLES - 1:].tobytes()

    reversal = on + FADE_SAMPLES // 2
    mixed = mix(dry, wet, {on: 1, reversal: 0})
    fraction = 0.5 * (1 - 1 / FADE_SAMPLES)
    np.testing.assert_allclose(mixed[reversal], dry[reversal] + fraction * (wet[reversal] - dry[reversal]))
    assert mixed[reversal + FADE_SAMPLES - 1:].tobytes() == dry[reversal + FADE_SAMPLES - 1:].tobytes()
    print(f"PASS response, stable filters, {FADE_SAMPLES} samples/180 ms, exact dry endpoint, reversal")


if __name__ == "__main__":
    main()
