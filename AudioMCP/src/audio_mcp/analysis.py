"""Channel-preserving digital measurements."""

import itertools

import numpy as np
import soundfile as sf

from .audio_io import artifact, check, db, load, source


def audio_info(path: str) -> dict:
    """Stream file metadata and per-channel levels. Paths relative to project or absolute."""
    p = source(path)
    with sf.SoundFile(p) as f:
        check(f)
        peak, total, power, clips = np.zeros((4, f.channels))
        n = 0
        for x in f.blocks(blocksize=65536, always_2d=True):
            if not np.isfinite(x).all():
                raise ValueError("Non-finite samples")
            peak = np.maximum(peak, abs(x).max(0))
            power += (x * x).sum(0)
            total += x.sum(0)
            clips += (abs(x) >= 0.9999).sum(0)
            n += len(x)
        if not n:
            raise ValueError("No samples")
        bits = {"FLOAT": 32, "DOUBLE": 64, "PCM_U8": 8, "PCM_S8": 8}.get(f.subtype)
        if f.subtype.startswith("PCM_") and f.subtype[4:].isdigit():
            bits = int(f.subtype[4:])
        return {
            "format": f.format,
            "codec": f.subtype,
            "bit_depth": bits,
            "sample_rate": f.samplerate,
            "channels": f.channels,
            "duration_s": n / f.samplerate,
            "frames": n,
            "samples": n * f.channels,
            "bytes": p.stat().st_size,
            "peak_dbfs": list(map(db, peak)),
            "rms_dbfs": list(map(db, np.sqrt(power / n))),
            "dc": (total / n).tolist(),
            "near_clip_samples": clips.astype(int).tolist(),
        }


def loudness(x, sr):
    if len(x) < 0.4 * sr or x.shape[1] > 2:
        return None
    import pyloudnorm as pyln

    if not x.any():
        return None
    with np.errstate(divide="ignore", invalid="ignore"):
        value = pyln.Meter(sr).integrated_loudness(x)
    return float(value) if np.isfinite(value) else None


def audio_analyze(
    path: str, start: float = 0, end: float | None = None, channel: int | None = None
) -> dict:
    """Levels, loudness, spectrum and artifacts. Seconds, zero-based channel or all."""
    from scipy import signal

    x, sr = load(path, start, end, channel)
    if len(x) < 128:
        raise ValueError("Need at least 128 samples")
    result = []
    for y in x.T:
        peak = np.max(abs(y))
        rms = np.sqrt(np.mean(y * y))
        # Overlap protects the interpolator against artificial internal edges.
        tp = peak
        for i in range(0, len(y), 131072):
            a = max(i - 64, 0)
            z = signal.resample_poly(y[a : i + 131136], 4, 1)
            tp = max(tp, abs(z[(i - a) * 4 : (i - a + 131072) * 4]).max())
        w = min(len(y), round(sr * 0.05))
        env = 10 * np.log10(1e-24 + (y[: len(y) // w * w].reshape(-1, w) ** 2).mean(1))
        f, p = signal.welch(y, sr, nperseg=min(65536, len(y)), detrend=False)
        energy = max(p.sum(), 1e-24)
        idx = signal.find_peaks(p, height=p.max() * 1e-8)[0]
        peaks = sorted(idx, key=p.__getitem__, reverse=True)[:8] if peak else []
        edges = [0, 80, 250, 1000, 4000, 16000, 96001]
        bands = {
            f"{a}-{min(b, sr // 2)}": float(p[(f >= a) & (f < b)].sum() / energy)
            for a, b in itertools.pairwise(edges)
            if a < sr / 2
        }
        flags = []
        if peak >= 0.9999:
            flags.append("near full scale")
        if tp > 1:
            flags.append("possible intersample overload")
        if abs(y.mean()) > 0.005:
            flags.append("DC offset")
        if min(env) < -70:
            flags.append("quiet blocks")
        result.append(
            {
                "peak_dbfs": db(peak),
                "true_peak_est_dbtp": db(tp),
                "rms_dbfs": db(rms),
                "crest_db": db(peak) - db(rms),
                "dc": float(y.mean()),
                "near_clip_samples": int((abs(y) >= 0.9999).sum()),
                "dynamic_range_db": float(
                    np.percentile(env, 95) - np.percentile(env, 5)
                ),
                "noise_floor_proxy_dbfs": float(np.percentile(env, 5)),
                "silence_fraction": float(np.mean(env < -70)),
                "dominant_hz": f[peaks].tolist(),
                "centroid_hz": float(f @ p / energy),
                "rolloff95_hz": float(f[np.argmax(p.cumsum() >= 0.95 * energy)]),
                "band_energy_fraction": bands,
                "flags": flags,
            }
        )
    return {
        "sample_rate": sr,
        "duration_s": len(x) / sr,
        "lufs_i": loudness(x, sr),
        "channels": result,
        "method": "Welch Hann; 4x FIR peak estimate; 50 ms RMS P95-P5, P5 includes signal; quiet < -70 dBFS. LUFS gated mono/stereo >=400 ms; uncalibrated.",
    }


def audio_spectrogram(
    path: str,
    start: float = 0,
    end: float | None = None,
    channel: int = 0,
    size: int = 4096,
    overlap: float = 0.75,
    low: float = 0,
    high: float | None = None,
    scale: str = "linear",
    dynamic_db: float = 90,
) -> dict:
    """STFT PNG. Seconds, channel 0-based, Hz, scale linear/log, overlap fraction."""
    import matplotlib.pyplot as plt
    from scipy import signal

    x, sr = load(path, start, end, channel)
    high = sr / 2 if high is None else high
    if not (
        32 <= size <= min(32768, len(x))
        and 0 <= overlap <= 0.95
        and 0 <= low < high <= sr / 2
        and scale in ("log", "linear")
        and 1 <= dynamic_db <= 200
    ):
        raise ValueError("Invalid STFT parameters, range or short input")
    hop = max(1, round(size * (1 - overlap)))
    frames = 1 + (len(x) - size) // hop
    step = max(1, int(np.ceil(frames / min(2600, 8_000_000 // size))))
    # Decimate display columns before computing the transforms.
    windows = np.lib.stride_tricks.sliding_window_view(x[:, 0], size)[:: hop * step]
    w = signal.windows.hann(size, sym=False)
    f = np.fft.rfftfreq(size, 1 / sr)
    keep = (f >= low) & (f <= high) & ((f > 0) if scale == "log" else True)
    if keep.sum() < 2:
        raise ValueError("Need at least two frequency bins")
    mag = abs(np.fft.rfft(windows * w)) / w.sum()
    mag[:, 1 : None if size % 2 else -1] *= 2
    z = 20 * np.log10(np.maximum(mag[:, keep], 1e-12))
    t = start + (np.arange(len(z)) * hop * step + size / 2) / sr
    fig, ax = plt.subplots(figsize=(13, 6))
    top = max(-120, float(z.max()))
    if len(t) == 1:
        t = [start, start + size / sr]
        z = np.repeat(z, 2, axis=0)
    im = ax.pcolormesh(
        t,
        f[keep],
        z.T,
        shading="nearest",
        cmap="inferno",
        vmin=top - dynamic_db,
        vmax=top,
    )
    ax.set(
        xlabel="Time (s)",
        ylabel="Frequency (Hz)",
        yscale=scale,
        title=f"Hann STFT · channel {channel} · {sr / size:.2f} Hz/bin",
    )
    ax.set_ylim(f[keep][0], f[keep][-1])
    fig.colorbar(im, ax=ax, label="Amplitude (dBFS)")
    out = artifact("spectrogram", "png")
    fig.savefig(out, dpi=180, bbox_inches="tight")
    plt.close(fig)
    return {
        "png": str(out),
        "bin_hz": sr / size,
        "display_hop_s": step * hop / sr,
        "frame_stride": step,
        "channel": channel,
    }
