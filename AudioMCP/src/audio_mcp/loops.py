"""Loop extraction and numerical seam screening for rotating machinery."""

import numpy as np
from scipy import signal

from .audio_io import db, load, save
from .processing import _blend, _number


def _rms(x):
    return float(np.sqrt(np.mean(x * x)))


def _similarity(a, b):
    norm = np.sqrt(np.sum(a * a) * np.sum(b * b))
    return (
        float(np.clip(np.sum(a * b) / norm, -1, 1))
        if norm
        else float(np.array_equal(a, b))
    )


def _seam(y, sr):
    """Compare local derivatives and spectra. Extrapolate a tonal phase to the join."""
    n = min(len(y) // 2, sr // 10, 8192)
    if n < 32:
        raise ValueError("Loop must have at least 64 frames")
    head, tail = y[:n], y[-n:]
    jump = head[0] - tail[-1]
    slopes = np.stack((tail[-1] - tail[-2], head[1] - head[0]))
    curvature = np.max(abs(slopes - jump), axis=0)
    delta = abs(jump)
    reference = []
    for order in (1, 2):
        power = sum(
            np.mean(np.diff(v, n=order, axis=0) ** 2, axis=0) for v in (head, tail)
        )
        reference.append(np.maximum(1e-5, np.sqrt(power / 2)))
    jump_ratio = float(np.max(delta / reference[0]))
    curvature_ratio = float(np.max(curvature / reference[1]))
    window = np.hanning(n)[:, None]
    head_mag, tail_mag = [np.abs(np.fft.rfft(v * window, axis=0)) for v in (head, tail)]
    spectral = 1 - _similarity(head_mag, tail_mag)
    diff = db(_rms(head)) - db(_rms(tail))
    # Estimate a shared narrow peak and project both edges with origin at the seam.
    mag = head_mag + tail_mag
    k, ch = np.unravel_index(mag.argmax(), mag.shape)
    phase = hz = None
    if 1 < k < len(mag) - 1 and mag[k, ch] ** 2 > 0.1 * np.sum(mag[:, ch] ** 2):
        l, m, r = np.log(np.maximum(1e-20, mag[k - 1 : k + 2, ch]))
        frac = (l - r) / (2 * (l - 2 * m + r)) if l - 2 * m + r else 0
        hz = float((k + frac) * sr / n)
        vector = np.exp(-2j * np.pi * hz * np.arange(n) / sr) * window[:, 0]
        a = np.sum(head[:, ch] * vector)
        b = np.sum(tail[:, ch] * vector) * np.exp(2j * np.pi * hz * n / sr)
        if abs(a * b) > 1e-15:
            phase = float(np.angle(a * np.conj(b), deg=True))
    flags = []
    if jump_ratio > 5 or curvature_ratio > 6:
        flags.append("sample_or_slope_outlier")
    if abs(diff) > 3:
        flags.append("edge_level_change")
    if spectral > 0.35:
        flags.append("edge_spectrum_change")
    if phase is not None and abs(phase) > 60:
        flags.append("dominant_phase_change")
    if max(_rms(head), _rms(tail)) < 1e-8:
        flags.append("silent_edges")
    return {
        "pass_boundary": not flags,
        "flags": flags,
        "jump": float(delta.max()),
        "derivative_jump": float(curvature.max()),
        "jump_ratio": jump_ratio,
        "derivative_ratio": curvature_ratio,
        "rms_delta_db": diff,
        "spectral_distance": spectral,
        "phase_deg": phase,
        "phase_tone_hz": hz,
    }


def _periodic(y, sr):
    # Repeating this single-period RMS contour yields the repeated-loop envelope.
    count = min(512, max(4, round(len(y) / (sr * 0.025))))
    levels = np.array([db(_rms(part)) for part in np.array_split(y, count)])
    depth = float(np.ptp(levels))
    envelope = np.abs(np.fft.rfft(levels - levels.mean()))
    k = int(envelope[1:].argmax()) + 1
    return {
        "period_hz": sr / len(y),
        "modulation_db": depth,
        "modulation_hz": k * sr / len(y) if depth >= 0.1 else None,
        "check_periodic_pumping": depth > 3,
    }


def _preview(y, sr, repeats):
    if (
        type(repeats) is not int
        or not 2 <= repeats <= 8
        or y.size * repeats > 24_000_000
    ):
        raise ValueError("Use 2..8 repeats with <=24M scalar samples in the preview")
    return save(np.tile(y, (repeats, 1)), sr, "float", "repeat")


def audio_loop_validate(path: str, repeats: int = 3) -> dict:
    """Screen the full file as one period and render repeated playback. Audition required."""
    y, sr = load(path)
    return dict(
        **_seam(y, sr),
        **_periodic(y, sr),
        preview=_preview(y, sr, repeats),
        note="Numerical screen only. Audition for timbral shifts, clicks and pulsing.",
    )


def _stability(y, sr):
    """Follow the strongest partials across five windows of the unblended period."""
    n = min(len(y) // 2, sr // 8, 8192)
    win = np.hanning(n)[:, None]
    mags = np.stack(
        [
            np.sqrt(np.sum(abs(np.fft.rfft(y[i : i + n] * win, axis=0)) ** 2, axis=1))
            for i in np.linspace(0, len(y) - n, 5, dtype=int)
        ]
    )
    mean = np.mean(mags, axis=0)
    peaks = signal.find_peaks(mean, height=0.1 * mean.max())[0]
    peaks = peaks[np.argsort(-mean[peaks])[:6]]
    shifts = []
    for k in peaks:
        a, b = max(1, k - 3), min(len(mean), k + 4)
        p = mags[:, a:b] ** 2
        centers = (p @ np.arange(a, b)) / np.maximum(p.sum(axis=1), 1e-25)
        shifts.append(float(np.ptp(centers) * sr / n))
    drift = max(shifts, default=0.0)
    variation = float(np.ptp([db(_rms(v)) for v in mags]))
    return {
        "partials": len(peaks),
        "partial_drift_hz": drift,
        "envelope_span_db": variation,
    }


def _align(x, a, b, overlap, sr):
    """Search ±15 ms for the best energy-normalized match to the head."""
    n = min(overlap or sr // 100, sr // 20, (b - a) // 4)
    target = b - overlap
    radius = round(0.015 * sr)
    lo, hi = (
        max(target - radius, a + max(n, overlap, 64)),
        min(target + radius, len(x) - (overlap or n)),
    )
    if hi <= lo:
        return b
    ref, scan = x[a : a + n], x[lo : hi + n]
    corr = sum(
        signal.correlate(c, r, "valid", method="fft") for c, r in zip(scan.T, ref.T)
    )
    p = np.r_[0, np.cumsum(np.sum(scan**2, axis=1))]
    norm = np.sqrt(np.maximum(1e-30, (p[n:] - p[:-n]) * np.sum(ref * ref)))
    quality = corr / norm - 1e-5 * np.abs(np.arange(lo, hi + 1) - target)
    return lo + int(quality.argmax()) + overlap


def _candidate(x, a, b, overlap, curve):
    if overlap:
        return np.concatenate(
            (
                _blend(x[b - overlap : b], x[a : a + overlap], curve),
                x[a + overlap : b - overlap],
            )
        )
    return x[a:b]


def audio_loop(
    path: str,
    duration: float | None = None,
    start: float | None = None,
    end: float | None = None,
    crossfade_ms: float = 50,
    curve: str = "linear",
    candidates: int = 3,
    repeats: int = 3,
) -> dict:
    """Rank loop candidates. Seconds; set start/end for exact source cuts or duration for output."""
    x, sr = load(path)
    if type(candidates) is not int or not 1 <= candidates <= 8:
        raise ValueError("Request 1..8 candidates")
    if curve not in ("linear", "equal_power"):
        raise ValueError("Expected linear or equal_power")
    overlap = round(sr * _number(crossfade_ms, 0, 10000, "crossfade_ms") / 1000)
    if overlap == 1:
        raise ValueError("Use zero or at least two overlap frames")
    if end is not None and duration is not None:
        raise ValueError("Choose end or duration")
    total = len(x)
    a = round(sr * _number(0 if start is None else start, 0, total / sr, "start"))
    if end is not None:
        raw = round(sr * _number(end, 0, total / sr, "end")) - a
    elif duration is not None:
        raw = round(sr * _number(duration, 0, total / sr, "duration")) + overlap
    else:
        raw = min(
            4 * sr + overlap, max((total - a) * 2 // 3, 2 * overlap, 64 + overlap)
        )
    if not max(64 + overlap, 2 * overlap) <= raw <= total - a:
        raise ValueError("Need room for two overlaps and at least 64 rendered frames")
    manual = start is not None or end is not None
    starts = [a] if manual else np.unique(np.linspace(a, total - raw, 32, dtype=int))
    ranked = []
    for i in map(int, starts):
        b = i + raw
        if duration is None and end is None:
            aligned = _align(x, i, b, overlap, sr)
            if aligned - i >= max(64 + overlap, 2 * overlap):
                b = aligned
        j = b - overlap
        n = min(overlap or sr // 100, sr // 10, (j - i) // 2)
        corr = _similarity(
            x[i : i + n], x[j : j + n] if j + n <= total else x[j - n : j]
        )
        m = _seam(x[i:j], sr)
        stability = _stability(x[i:j], sr)
        if "silent_edges" in m["flags"]:
            continue
        cost = (
            2 * (1 - corr)
            + 2 * m["spectral_distance"]
            + abs(m["rms_delta_db"]) / 6
            + min(m["derivative_ratio"], 20) / 10
            + abs(m["phase_deg"] or 0) / 180
            + stability["envelope_span_db"] / 6
            + stability["partial_drift_hz"] / 30
            + 2 * int(not m["pass_boundary"])
        )
        ranked.append(
            dict(start_frame=i, end_frame=b, correlation=corr, cost=cost, **stability)
        )
    selected = sorted(ranked, key=lambda r: r["cost"])[:candidates]
    if not selected:
        raise ValueError("No candidates with audible edge energy; adjust boundaries")
    if (
        sum(r["end_frame"] - r["start_frame"] - overlap for r in selected) * x.shape[1]
        > 32_000_000
    ):
        raise ValueError(
            "Reduce candidate count or duration (32M scalar samples total)"
        )
    for rank, record in enumerate(selected):
        y = _candidate(x, record["start_frame"], record["end_frame"], overlap, curve)
        peak = np.max(np.abs(y))
        if rank == 0:
            preview = _preview(y, sr, repeats)
        fmt = "wav24" if peak <= 1 else "float"
        record.update(
            path=save(y, sr, fmt, "loop"),
            duration=len(y) / sr,
            peak_dbfs=db(peak),
            format=fmt,
            **_seam(y, sr),
            **_periodic(y, sr),
        )
    return {
        "path": selected[0]["path"],
        "preview": preview,
        "sample_rate": sr,
        "overlap_frames": overlap,
        "candidates": selected,
        "note": "Lower cost is preferred. Audition all joins; float indicates over-range.",
    }
