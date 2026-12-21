"""Level-preserving A/B measurements with conservative residual gating."""

import json
from math import gcd

import numpy as np
import pyloudnorm as pyln
from scipy import ndimage, signal

from .audio_io import artifact, db, load, save
from .spatial import _bands, _corr, _lag, _rms, _spectrum, _stereo, _tone


def _lufs(x, sr):
    if len(x) < 0.4 * sr or sr < 8000 or not np.any(x):
        return None
    with np.errstate(divide="ignore", invalid="ignore"):
        v = pyln.Meter(sr).integrated_loudness(x)
    return float(v) if np.isfinite(v) else None


def _env(x, sr):
    hop = max(1, round(0.05 * sr))
    indices = np.arange(0, len(x), hop)
    return np.sqrt(
        np.add.reduceat(np.mean(x * x, axis=1), indices)
        / np.diff(np.r_[indices, len(x)])
    )


def _harmonic_candidates(f, p):
    if not np.any(p):
        return []
    peaks = signal.find_peaks(p, height=p.max() * 1e-5)[0]
    peaks = peaks[np.argsort(-p[peaks])[:40]]
    tones = f[peaks]
    result = []
    for i, base in enumerate(tones[:10]):
        orders = np.rint(tones / base)
        hits = (orders > 1) & (orders <= 16) & (np.abs(tones - orders * base) <= f[1])
        result.append(
            {
                "hz": float(base),
                "relative_db": db(np.sqrt(p[peaks[i]] / p.max())),
                "possible_harmonics_hz": tones[hits][:8].tolist(),
            }
        )
    return result[:5]


def _metrics(x, sr):
    f, p = _spectrum(x, sr)
    power = p.mean(1)
    per_channel = [
        {
            "dominant_hz": _tone(f, col),
            "rms_dbfs": db(_rms(x[:, i])),
            "candidates": _harmonic_candidates(f, col),
        }
        for i, col in enumerate(p.T)
    ]
    result = {
        "peak_dbfs": db(np.max(np.abs(x))),
        "rms_dbfs": db(_rms(x)),
        "lufs": _lufs(x, sr),
        "bands_dbfs": _bands(f, power),
        "channels": per_channel,
    }
    if x.shape[1] == 2:
        result["stereo"] = _stereo(x, sr)
    return result, f, power, _env(x, sr)


def _plot(f, levels, envelopes, traces, seconds):
    import matplotlib

    matplotlib.use("Agg")
    from matplotlib import pyplot as plt

    png = artifact("compare", "png")
    csv = artifact("delta", "csv")
    np.savetxt(
        csv,
        np.column_stack(
            [f, *levels, levels[1] - levels[0], *envelopes, envelopes[1] - envelopes[0]]
        ),
        delimiter=",",
        header="Hz,A_dBFS_Hz,B_dBFS_Hz,B_minus_A_dB,A_smooth_dB,B_smooth_dB,smooth_delta_dB",
        comments="",
        fmt="%.8g",
    )
    fig, axes = plt.subplots(3, 1, figsize=(10, 8), layout="constrained")
    try:
        for i, label in enumerate(("A", "B")):
            axes[0].semilogx(f[1:], levels[i][1:], label=label, lw=0.7)
            axes[2].plot(seconds, traces[i], label=label)
        axes[0].legend()
        axes[0].set(xlabel="Frequency (Hz)", ylabel="PSD (dBFS/Hz)")
        axes[1].semilogx(f[1:], (levels[1] - levels[0])[1:], alpha=0.4, lw=0.7)
        axes[1].semilogx(f[1:], (envelopes[1] - envelopes[0])[1:], lw=1)
        axes[1].set(xlabel="Frequency (Hz)", ylabel="B minus A (dB)")
        axes[2].set(xlabel="Elapsed time (s)", ylabel="50 ms RMS (dBFS)")
        for ax in axes:
            ax.grid(True, alpha=0.3)
        fig.savefig(png, dpi=160)
    finally:
        plt.close(fig)
    return {"plot_png": str(png), "delta_csv": str(csv)}


def _compare(path, other, align, match_loudness, max_delay_ms, residual):
    a, sr = load(path)
    b, srb = load(other)
    if a.shape[1] != b.shape[1] or a.shape[1] > 2:
        raise ValueError(
            "Compare matched mono or stereo layouts; convert channels explicitly"
        )
    if srb != sr:
        g = gcd(srb, sr)
        if len(b) * sr / srb * b.shape[1] > 12_000_000 or max(sr, srb) / g > 4096:
            raise ValueError("Resample shorter inputs first")
        b = signal.resample_poly(b, sr // g, srb // g, axis=0)
    n = min(len(a), len(b))
    if n < 128:
        raise ValueError("Need at least 128 overlapping frames")
    delays = [_lag(x, y, sr, max_delay_ms) for x, y in zip(a[:n].T, b[:n].T)]
    reliable = [d["samples"] for d in delays if not d["ambiguous"]]
    consistent = len(reliable) > 0 and max(reliable) - min(reliable) <= 1
    shift = reliable[0] if align and consistent else 0
    a, b = a[max(0, -shift) :], b[max(0, shift) :]
    n = min(len(a), len(b))
    a, b = a[:n], b[:n]
    gain = 0.0
    if match_loudness:
        la, lb = _lufs(a, sr), _lufs(b, sr)
        if la is None or lb is None:
            raise ValueError(
                "Loudness matching requires gated, non-silent audio >= 400 ms"
            )
        gain = la - lb
        b = b * (10 ** (gain / 20))
    ma, f, pa, ea = _metrics(a, sr)
    mb, _, pb, eb = _metrics(b, sr)
    levels = 10 * np.log10(np.maximum([pa, pb], 1e-18))
    smooth = 10 * np.log10(
        np.maximum(
            ndimage.gaussian_filter1d(
                np.array([pa, pb]), sigma=max(1.0, 50 / f[1]), axis=1
            ),
            1e-18,
        )
    )
    traces = 20 * np.log10(np.maximum([ea, eb], 1e-9))
    times = np.arange(len(ea)) * round(0.05 * sr) / sr
    delta = {
        key: mb[key] - ma[key] if None not in [ma[key], mb[key]] else None
        for key in ["rms_dbfs", "peak_dbfs", "lufs"]
    }
    delta["bands_db"] = {
        k: mb["bands_dbfs"][k] - v for k, v in ma["bands_dbfs"].items()
    }
    delta["envelope_mae_db"] = float(np.mean(np.abs(traces[1] - traces[0])))
    corr = [_corr(x, y) for x, y in zip(a.T, b.T)]
    report = dict(
        a=ma,
        b=mb,
        b_minus_a=delta,
        sample_rate=sr,
        original_b_rate=srb,
        frames=n,
        channel_correlation=corr,
        b_delays=delays,
        shift_samples=shift,
        matched=match_loudness,
        b_gain_db=gain,
        alignment="Common overlap. Positive shift discards leading B samples. No drift correction.",
        **_plot(f, levels, smooth, traces, times),
    )
    if residual:
        eligible = all(not d["ambiguous"] and d["samples"] == shift for d in delays)
        if eligible and all(v is not None and abs(v) >= 0.9 for v in corr):
            diff = b - a
            report["residual"] = {
                "path": save(diff, sr, "float", "residual"),
                "peak_dbfs": db(np.abs(diff).max()),
                "rms_dbfs": db(_rms(diff)),
            }
        else:
            report["residual_skipped"] = (
                "Requires unique corrected delay and |correlation| >=0.90 in each channel"
            )
    target = artifact("comparison", "json")
    target.write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
    return dict(report_json=str(target), **report)


def audio_compare(
    path: str,
    other: str,
    align: bool = False,
    match_loudness: bool = False,
    max_delay_ms: float = 500.0,
) -> dict:
    """Compare B against A over common time; positive dB means louder B."""
    return _compare(path, other, align, match_loudness, max_delay_ms, False)


def audio_difference(
    path: str,
    other: str,
    align: bool = True,
    match_loudness: bool = False,
    max_delay_ms: float = 500.0,
) -> dict:
    """Export B-A spectra and a float residual only under reliable alignment."""
    return _compare(path, other, align, match_loudness, max_delay_ms, True)
