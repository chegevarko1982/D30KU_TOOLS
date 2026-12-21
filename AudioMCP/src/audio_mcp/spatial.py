"""Signal-domain stereo diagnostics. Positive lag and ILD refer to right minus left."""

import itertools

import numpy as np
from scipy import signal

from .audio_io import artifact, db, load


def _rms(x):
    return float(np.sqrt(np.mean(np.square(x))))


def _corr(a, b):
    a, b = a - np.mean(a), b - np.mean(b)
    norm = np.sqrt(np.mean(a * a) * np.mean(b * b))
    return float(np.clip(np.mean(a * b) / norm, -1, 1)) if norm else None


def _lag(a, b, sr, max_ms):
    """Estimate signed peak and lag on at most 10 seconds around high energy."""
    if not 0 < max_ms <= 2000:
        raise ValueError("max_delay_ms must be in (0, 2000]")
    n = len(a)
    if n > 10 * sr:
        envelope = np.add.reduceat(a * a + b * b, np.arange(0, n, sr))
        start = min(n - 10 * sr, max(0, (int(envelope.argmax()) - 5) * sr))
        a, b = a[start : start + 10 * sr], b[start : start + 10 * sr]
        n = len(a)
    a, b = a - np.mean(a), b - np.mean(b)
    norm = np.sqrt(np.sum(a * a) * np.sum(b * b))
    if not norm:
        return {"samples": None, "ms": None, "peak": None, "ambiguous": True}
    k = min(n // 3, round(sr * max_ms / 1000))
    c = signal.correlate(b, a, mode="full", method="fft")[n - 1 - k : n + k] / norm
    ac = np.abs(c)
    i = int(ac.argmax())
    lag = i - k
    peaks = signal.find_peaks(np.r_[0, ac, 0])[0] - 1
    ambiguous = (
        ac[i] < 0.6 or np.count_nonzero(ac[peaks] >= ac[i] * 0.98) > 1 or abs(lag) == k
    )
    return {
        "samples": lag,
        "ms": 1000 * lag / sr,
        "peak": float(c[i]),
        "ambiguous": bool(ambiguous),
    }


def _spectrum(x, sr):
    # Accumulate short Welch segments so long recordings do not allocate a full STFT.
    n = min(len(x), 2**15)
    p = np.zeros((n // 2 + 1, x.shape[1]))
    for i in range(0, len(x) - n + 1, n * 8):
        chunk = x[i : i + n * 8 + n // 2]
        f, power = signal.welch(chunk, sr, nperseg=n, axis=0)
        p += power * (1 + (len(chunk) - n) // (n // 2))
    return f, p / (1 + (len(x) - n) // (n // 2))


def _tone(f, p):
    i = int(np.argmax(p))
    if p[i] <= 0 or i == 0:
        return None
    d = 0.0
    if i + 1 < len(p):
        a, b, c = np.log(p[i - 1 : i + 2] + 1e-32)
        if a - 2 * b + c < 0:
            d = 0.5 * (a - c) / (a - 2 * b + c)
    return float((i + d) * f[1])


def _bands(f, p):
    edges = [0, 80, 250, 500, 1000, 2000, 4000, 8000, 16000, 1e9]
    return {
        f"{lo}-{min(hi, round(f[-1]))}": db(
            np.sqrt(p[(f >= lo) & (f < hi)].sum() * f[1])
        )
        for lo, hi in itertools.pairwise(edges)
        if lo < f[-1]
    }


def _frame(x):
    l, r = x.T
    mid, side = (l + r) * 0.5, (l - r) * 0.5
    ml, sl = _rms(mid), _rms(side)
    lr = [db(_rms(l)), db(_rms(r))]
    return {
        "rms_dbfs": lr,
        "ild_db": lr[1] - lr[0],
        "correlation": _corr(l, r),
        "mid_dbfs": db(ml),
        "side_dbfs": db(sl),
        "side_energy_fraction": sl * sl / (sl * sl + ml * ml) if ml or sl else None,
        "mono_change_db": db(ml) - db(_rms(x)),
    }


def _stereo(x, sr, max_delay_ms=5.0):
    if x.shape[1] != 2 or len(x) < 32:
        raise ValueError("Stereo analysis requires two channels and >=32 frames")
    info = _frame(x)
    f, p = _spectrum(x, sr)
    l, r = x.T
    tones = [_tone(f, col) for col in p.T]
    bl, br = [_bands(f, col) for col in p.T]
    lag = _lag(l, r, sr, max_delay_ms)
    if not np.any(l) or not np.any(r):
        label = "silent_channel"
    elif info["correlation"] is not None and abs(info["correlation"]) > 0.99:
        label = "inverted" if info["correlation"] < 0 else "dual_mono"
    elif not lag["ambiguous"]:
        label = "correlated"
    elif (
        all(tones)
        and abs(tones[0] - tones[1]) > 2 * f[1]
        and np.all(p.max(0) > 0.15 * p.sum(0))
    ):
        label = "distinct_tones"
    else:
        label = "mixed_or_unresolved"
    return dict(
        **info,
        classification=label,
        peak_dbfs=[db(maximum) for maximum in np.max(np.abs(x), axis=0)],
        dominant_hz=tones,
        right_delay=lag,
        cancellation_risk=info["mono_change_db"] < -6,
        band_ild_db={k: br[k] - bl[k] for k in bl},
    )


def audio_stereo(
    path: str, start: float = 0.0, end: float | None = None, max_delay_ms: float = 5.0
) -> dict:
    """Measure L/R, mid/side, mono fold and candidate right lag. No position inference."""
    x, sr = load(path, start=start, end=end)
    return _stereo(x, sr, max_delay_ms)


def audio_spatial_compare(path: str, other: str, window_s: float = 1.0) -> dict:
    """Compare two stereo perspectives; export independent channel trajectories."""
    if not 0.05 <= window_s <= 60:
        raise ValueError("window_s must be 0.05 to 60 seconds")
    import csv

    target = artifact("spatial", "csv")
    reports = []
    with target.open("w", encoding="utf-8", newline="") as out:
        writer = csv.writer(out)
        writer.writerow(
            [
                "recording",
                "time_s",
                "left_dbfs",
                "right_dbfs",
                "ild_db",
                "correlation",
                "side_energy_fraction",
                "mono_change_db",
                "right_delay_samples",
                "ambiguous",
            ]
        )
        for tag, source in (("A", path), ("B", other)):
            x, sr = load(source)
            reports.append(_stereo(x, sr))
            n = round(sr * window_s)
            if len(x) / n > 5000:
                raise ValueError("Use a longer window (maximum 5000 windows)")
            for i in range(0, len(x) - 31, n):
                block = x[i : i + n]
                frame = _frame(block)
                lag = _lag(*block.T, sr, 5.0)
                writer.writerow(
                    [
                        tag,
                        i / sr,
                        *frame["rms_dbfs"],
                        frame["ild_db"],
                        frame["correlation"],
                        frame["side_energy_fraction"],
                        frame["mono_change_db"],
                        lag["samples"],
                        lag["ambiguous"],
                    ]
                )
    a, b = reports
    return {
        "a": a,
        "b": b,
        "ild_change_db": b["ild_db"] - a["ild_db"],
        "trajectory_csv": str(target),
        "interpretation": "Independent clocks. No inferred 3D positions.",
    }
