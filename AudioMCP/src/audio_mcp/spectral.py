"""One-sided spectra and peak-family tracking, independent per channel."""

import csv

import numpy as np
from scipy import signal

from .audio_io import artifact, load


def _spectrum(block, window):
    n = len(block)
    amp = abs(np.fft.rfft(block * window)) / window.sum()
    amp[1 : None if n % 2 else -1] *= 2
    return amp


def _peaks(amp, df, low, high, count, floor):
    y = 20 * np.log10(amp.clip(1e-12))
    peaks = signal.find_peaks(y, height=max(y.max() - floor, -140), prominence=4)[0]
    out = []
    for i in peaks[np.argsort(-y[peaks])]:
        a, b, c = y[i - 1 : i + 2]
        offset = 0.5 * (a - c) / (a - 2 * b + c) if a + c != 2 * b else 0
        hz = float((i + offset) * df)
        if low <= hz <= high:
            out.append((hz, float(b - 0.25 * (a - c) * offset), int(i)))
            if len(out) == count:
                break
    return out


def _setup(path, start, end, channel, size, low, high, scale):
    x, sr = load(path, start, end, channel)
    high = sr / 2 if high is None else high
    if not (
        64 <= size <= 524288
        and len(x) >= 64
        and 0 <= low < high <= sr / 2
        and scale in ("log", "linear")
    ):
        raise ValueError(
            "Check FFT size (64..524288), recording length, Hz range and scale"
        )
    n = min(size, len(x))
    return x, sr, n, high


def audio_fft(
    path: str,
    start: float = 0,
    end: float | None = None,
    channel: int | None = None,
    size: int = 65536,
    window: str = "hann",
    low: float = 0,
    high: float | None = None,
    scale: str = "log",
    average: bool = True,
    peak_count: int = 10,
) -> dict:
    """Amplitude FFT in dBFS, 50% hop power average or first frame. CSV + PNG."""
    import matplotlib.pyplot as plt

    x, sr, n, high = _setup(path, start, end, channel, size, low, high, scale)
    if (
        window not in ("hann", "hamming", "boxcar", "blackman", "flattop")
        or not 1 <= peak_count <= 40
    ):
        raise ValueError(
            "Choose hann, hamming, boxcar, blackman, flattop and 1..40 peaks"
        )
    w = signal.get_window(window, n)
    f = np.fft.rfftfreq(n, 1 / sr)
    keep = (f >= low) & (f <= high)
    if keep.sum() < 2:
        raise ValueError("Select more bins")
    results = []
    columns = [f[keep]]
    fig, ax = plt.subplots(figsize=(12, 5))
    for ch, y in enumerate(x.T):
        starts = range(0, len(y) - n + 1, n // 2) if average else [0]
        if len(starts) > 30000:
            raise ValueError("Increase size or shorten interval")
        power = sum(_spectrum(y[i : i + n], w) ** 2 for i in starts) / len(starts)
        peaks = _peaks(np.sqrt(power), sr / n, low, high, peak_count, 80)
        label = ch if channel is None else channel
        results.append({"channel": label, "peaks_hz_dbfs": [p[:2] for p in peaks]})
        level = 10 * np.log10(power[keep].clip(1e-24))
        columns.append(level)
        ax.plot(f[keep], level, label=f"Ch {label}", lw=0.8)
    data = artifact("fft", "csv")
    np.savetxt(
        data,
        np.stack(columns, axis=1),
        delimiter=",",
        fmt="%.9g",
        comments="",
        header="Hz," + ",".join(f"ch{c['channel']}_dBFS" for c in results),
    )
    ax.set(
        xscale=scale,
        xlabel="Frequency (Hz)",
        ylabel="Amplitude (dBFS)",
        title=f"{window}, N={n}, frames={len(starts)}",
    )
    ax.grid(alpha=0.25)
    ax.legend()
    out = artifact("fft", "png")
    fig.savefig(out, dpi=160, bbox_inches="tight")
    plt.close(fig)
    return {
        "bin_hz": sr / n,
        "size": n,
        "frames": len(starts),
        "channels": results,
        "csv": str(data),
        "png": str(out),
    }


def _families(peaks, df):
    used = set()
    found = []
    # Require the candidate fundamental itself and two higher partials.
    for base in sorted(peaks):
        if base[2] in used or base[0] < df * 3:
            continue
        members = {}
        for p in peaks:
            order = round(p[0] / base[0])
            if (
                1 <= order <= 32
                and p[2] not in used
                and order not in members
                and abs(p[0] - order * base[0]) <= max(df * 0.75, p[0] * 0.002)
            ):
                members[order] = p
        if len(members) >= 3:
            used.update(p[2] for p in members.values())
            found.append((base[0], members))
    return found


def audio_harmonics(
    path: str,
    start: float = 0,
    end: float | None = None,
    channel: int = 0,
    size: int = 16384,
    hop_s: float = 0.1,
    low: float = 20,
    high: float | None = None,
    relative_floor_db: float = 45,
) -> dict:
    """Track local peaks and candidate harmonic families. Hz, seconds, one channel."""
    import matplotlib.pyplot as plt

    x, sr, n, high = _setup(path, start, end, channel, size, low, high, "linear")
    if not (0.01 <= hop_s <= 10 and 6 <= relative_floor_db <= 100):
        raise ValueError("Check hop (0.01..10 s) and floor (6..100 dB)")
    starts = range(0, len(x) - n + 1, round(sr * hop_s))
    if len(starts) > 5000 or n * len(starts) > 100_000_000:
        raise ValueError("Increase hop_s or shorten selection")
    w = signal.windows.hann(n, sym=False)
    data = artifact("harmonics", "csv")
    rows, dominant, series, fractions = [], [], [], []
    with data.open("w", newline="") as fp:
        writer = csv.writer(fp)
        writer.writerow(["center_s", "Hz", "dBFS", "candidate_f0_Hz", "order"])
        for i in starts:
            t = start + (i + n / 2) / sr
            amp = _spectrum(x[i : i + n, 0], w)
            peaks = _peaks(amp, sr / n, low, high, 48, relative_floor_db)
            families = _families(peaks, sr / n)
            members = {
                p[2]: (base, k) for base, group in families for k, p in group.items()
            }
            series.extend(base for base, _ in families)
            if peaks:
                dominant.append(peaks[0][0])
            mask = np.zeros(len(amp), bool)
            for hz, level, j in peaks:
                rows.append((t, hz, level))
                writer.writerow([t, hz, level, *members.get(j, ("", ""))])
                mask[max(0, j - 2) : j + 3] = True
            fractions.append(float(np.sum(amp[mask] ** 2) / max(np.sum(amp**2), 1e-24)))
    fig, ax = plt.subplots(figsize=(12, 5))
    if rows:
        t, h, l = np.array(rows).T
        im = ax.scatter(t, h, c=l, s=8, cmap="viridis")
        fig.colorbar(im, ax=ax, label="Amplitude (dBFS)")
    ax.set(
        xlabel="Time (s)",
        ylabel="Frequency (Hz)",
        title="Detected tones · local harmonic assignments in CSV",
    )
    out = artifact("harmonics", "png")
    fig.savefig(out, dpi=160, bbox_inches="tight")
    plt.close(fig)
    candidates = []
    if series:
        bins, counts = np.unique(
            np.rint(np.array(series) / (sr / n)), return_counts=True
        )
        for k in np.argsort(-counts)[:8]:
            group = [f for f in series if round(f / (sr / n)) == bins[k]]
            freq = float(np.median(group))
            candidates.append(
                {"f0_hz": freq, "frames": len(group), "rpm_if_1x": freq * 60}
            )
    return {
        "channel": channel,
        "frames": len(starts),
        "bin_hz": sr / n,
        "dominant_median_hz": float(np.median(dominant)) if dominant else None,
        "dominant_std_hz": float(np.std(dominant)) if dominant else None,
        "tonal_fraction": float(np.mean(fractions)),
        "broadband_remainder": float(1 - np.mean(fractions)),
        "candidates": candidates,
        "csv": str(data),
        "png": str(out),
        "warning": "Frame-local hypotheses. Blade count, gearing, independent shafts and missing fundamentals unresolved. Dominant tone may switch.",
    }
