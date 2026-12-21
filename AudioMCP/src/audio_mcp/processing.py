"""Ordered, channel-preserving DSP. All gain and level controls are in dB."""

import math

import numpy as np
import pyloudnorm as pyln
import soundfile as sf
from scipy import ndimage, signal

from .audio_io import check, db, load, save, source


def _number(value, lo, hi, name):
    if type(value) not in (int, float) or not lo <= value <= hi:
        raise ValueError(f"{name} must be a number in [{lo}, {hi}]")
    return value


def _size(frames, channels):
    if not 1 <= frames * channels <= 24_000_000:
        raise ValueError("Render must contain 1..24000000 scalar samples")


def _rate(value):
    if type(value) is not int or not 8000 <= value <= 192000:
        raise ValueError("Expected integer sample_rate in 8000..192000 Hz")
    return value


def _resample(x, sr, target):
    if _rate(target) == sr:
        return x
    _size(math.ceil(len(x) * target / sr), x.shape[1])
    divisor = math.gcd(sr, target)
    return signal.resample_poly(x, target // divisor, sr // divisor, axis=0)


def _metrics(x, sr):
    peak = float(np.max(np.abs(x)))
    return {
        "sample_rate": sr,
        "frames": len(x),
        "channels": x.shape[1],
        "duration": len(x) / sr,
        "peak_dbfs": db(peak),
        "rms_dbfs": db(float(np.sqrt(np.mean(x * x)))),
        "over_full_scale": peak > 1,
    }


def _render(x, sr, fmt, stem, dither=False):
    _size(*x.shape)
    return dict(
        path=save(x, sr, fmt=fmt, stem=stem, dither=dither),
        format=fmt,
        **_metrics(x, sr),
    )


def _fades(x, sr, fade_in_ms=0, fade_out_ms=0):
    for ms, view in [(fade_in_ms, x), (fade_out_ms, x[::-1])]:
        n = round(_number(ms, 0, len(x) * 1000 / sr, "fade ms") * sr / 1000)
        if n:
            view[:n] *= np.linspace(0, 1, n)[:, None]
    return x


def _blend(a, b, curve):
    if curve not in ("linear", "equal_power") or len(a) < 2:
        raise ValueError("Use linear or equal_power with at least two overlap frames")
    w = np.linspace(0, 1, len(a))[:, None]
    if curve == "linear":
        return (1 - w) * a + w * b
    return np.cos(w * np.pi / 2) * a + np.sin(w * np.pi / 2) * b


def _eq(x, sr, op, hz, db, q=1.0):
    """RBJ peaking EQ and low/high shelves, with Q controlling transition."""
    w = 2 * np.pi * _number(hz, 1, sr / 2 - 1, "hz") / sr
    a = 10 ** (_number(db, -36, 36, "db") / 40)
    c, alpha = np.cos(w), np.sin(w) / (2 * _number(q, 0.1, 100, "q"))
    if op == "eq":
        b = [1 + alpha * a, -2 * c, 1 - alpha * a]
        d = [1 + alpha / a, -2 * c, 1 - alpha / a]
    else:
        sign = 1 if op == "low_shelf" else -1
        p, m, beta = a + 1, a - 1, 2 * np.sqrt(a) * alpha
        u, v = p - sign * m * c, p + sign * m * c
        b = a * np.array([u + beta, 2 * (sign * m - p * c), u - beta])
        d = [v + beta, -2 * (sign * m + p * c), v - beta]
    return signal.lfilter(b, d, x, axis=0)


def _compress(x, sr, threshold_db=-18, ratio=4, attack_ms=10, release_ms=100):
    threshold = _number(threshold_db, -96, 0, "threshold_db")
    slope = 1 - 1 / _number(ratio, 1, 100, "ratio")

    def follower(values, ms):
        coef = math.exp(-1000 / (sr * _number(ms, 0.05, 5000, "time ms")))
        return signal.lfilter([1 - coef], [1, -coef], values)

    power = follower(np.max(x * x, axis=1), attack_ms)
    reduction = (
        np.maximum(0, 10 * np.log10(np.maximum(power, 1e-20)) - threshold) * slope
    )
    held = np.maximum(reduction, follower(reduction, release_ms))
    return x * 10 ** (-held[:, None] / 20)


def _limit(x, sr, ceiling_db=-1, lookahead_ms=5):
    ceiling = 10 ** (_number(ceiling_db, -60, 0, "ceiling_db") / 20)
    width = 2 * round(sr * _number(lookahead_ms, 0, 100, "lookahead_ms") / 1000) + 1
    gain = ceiling / np.maximum(np.max(np.abs(x), axis=1), ceiling)
    # Each window minimum averaged into sample i includes i itself.
    minima = ndimage.minimum_filter1d(gain, width, mode="nearest")
    smooth = ndimage.uniform_filter1d(minima, width, mode="nearest")
    return x * np.minimum(gain, smooth)[:, None]


def _denoise(x, sr, reduction_db=9):
    floor = 10 ** (-_number(reduction_db, 0, 36, "reduction_db") / 20)
    if len(x) < 2048 or x.size > 6_000_000:
        raise ValueError("Denoising requires >=2048 frames and <=6M scalar samples")
    args = {"fs": sr, "nperseg": 1024, "noverlap": 512}
    _, _, z = signal.stft(x.T, **args)
    power = np.mean(np.abs(z) ** 2, axis=0)
    noise = np.percentile(power, 10, axis=-1, keepdims=True)
    mask = np.maximum(floor, 1 - noise / np.maximum(power, 1e-30))
    z *= ndimage.gaussian_filter(mask, (1, 1))
    return signal.istft(z, **args)[1].T[: len(x)]


def _chain(x, sr, chain):
    if not isinstance(chain, list) or len(chain) > 32:
        raise ValueError("Expected up to 32 ordered chain steps")
    for step in chain:
        if not isinstance(step, dict) or not isinstance(step.get("op"), str):
            raise ValueError("Each step requires a string op")  # noqa: TRY004 - uniform chain validation
        args = step.copy()
        op = args.pop("op")
        try:
            x, sr = _step(x, sr, op, args)
        except (KeyError, TypeError) as exc:
            raise ValueError(f"Check parameters for {op} in PROCESSING.md") from exc
        if not np.all(np.isfinite(x)) or np.max(np.abs(x)) > 1e6:
            raise ValueError(f"Unsafe output after {op}")
    return x, sr


def _step(x, sr, op, args):
    if op in ("gain", "peak", "loudness"):
        level = 0
        if op == "peak":
            peak = np.max(np.abs(x))
            if not peak:
                raise ValueError("Cannot normalize silence")
            level = 20 * np.log10(peak)
        if op == "loudness":
            if len(x) < sr * 0.4 or x.shape[1] > 2:
                raise ValueError("LUFS normalization requires mono/stereo and >=400 ms")
            level = pyln.Meter(sr).integrated_loudness(x)
            if not np.isfinite(level):
                raise ValueError("Loudness below gate")
        target = _number(
            args.pop("lufs" if op == "loudness" else "db"),
            -120,
            60 if op == "gain" else 0,
            "target",
        )
        x = x * 10 ** ((target - level) / 20)
    elif op in ("lowpass", "highpass", "bandpass", "bandstop"):
        hz, order = args.pop("hz"), args.pop("order", 4)
        if type(order) is not int or not 1 <= order <= 12:
            raise ValueError("Filter order must be 1..12")
        if op.startswith("band"):
            if not isinstance(hz, list) or len(hz) != 2:
                raise ValueError("Band filters require hz=[low,high]")
            hz = [_number(h, 1, sr / 2 - 1, "hz") for h in hz]
        else:
            _number(hz, 1, sr / 2 - 1, "hz")
        sos = signal.butter(order, hz, btype=op, fs=sr, output="sos")
        x = signal.sosfilt(sos, x, axis=0)
    elif op == "notch":
        hz = _number(args.pop("hz"), 1, sr / 2 - 1, "hz")
        q = _number(args.pop("q", 20), 1, 500, "q")
        x = signal.lfilter(*signal.iirnotch(hz, q, fs=sr), x, axis=0)
    elif op in ("eq", "low_shelf", "high_shelf"):
        return _eq(x, sr, op, **args), sr
    elif op in ("compress", "limit", "denoise", "fade"):
        func = {
            "compress": _compress,
            "limit": _limit,
            "denoise": _denoise,
            "fade": _fades,
        }[op]
        return func(x, sr, **args), sr
    elif op == "dc_remove":
        x = x - x.mean(axis=0)
    elif op == "resample":
        target = args.pop("sample_rate")
        x, sr = _resample(x, sr, target), target
    elif op == "channels":
        count = args.pop("count")
        if type(count) is not int or count not in (1, 2) or x.shape[1] > 2:
            raise ValueError("Explicit conversion supports only mono and stereo")
        if count != x.shape[1]:
            _size(len(x), count)
            x = x.mean(axis=1, keepdims=True) if count == 1 else np.repeat(x, 2, axis=1)
    elif op == "crossfade":
        y, rate = load(args.pop("path"))
        y = _resample(y, rate, sr)
        n = round(_number(args.pop("ms"), 0, 60000, "ms") * sr / 1000)
        if not 2 <= n <= min(len(x), len(y)) or y.shape[1] != x.shape[1]:
            raise ValueError("Need equal channels and overlap fitting both clips")
        _size(len(x) + len(y) - n, x.shape[1])
        overlap = _blend(x[-n:], y[:n], args.pop("curve", "linear"))
        x = np.concatenate((x[:-n], overlap, y[n:]))
    else:
        raise ValueError(f"Unsupported op {op}")
    if args:
        raise ValueError(f"Unknown parameters for {op}: {', '.join(args)}")
    return x, sr


def audio_process(
    path: str, chain: list[dict], fmt: str = "wav24", dither: bool = False
) -> dict:
    """Render ordered steps, e.g. [{"op":"gain","db":-6},{"op":"highpass","hz":30}]."""
    x, sr = _chain(*load(path), chain)
    return _render(x, sr, fmt, "processed", dither)


def audio_export(
    path: str, fmt: str = "wav24", sample_rate: int = 48000, dither: bool = False
) -> dict:
    """Export wav16, wav24, float WAV, flac or mp3 (320 kbps) without normalization."""
    x, sr = load(path)
    return _render(_resample(x, sr, sample_rate), sample_rate, fmt, "export", dither)


def audio_trim(
    path: str,
    start: float = 0,
    end: float | None = None,
    unit: str = "seconds",
    zero_crossing: bool = False,
    fade_in_ms: float = 0,
    fade_out_ms: float = 0,
    fmt: str = "wav24",
) -> dict:
    """Extract [start,end) in seconds, milliseconds or samples. Optionally snap ±5 ms."""
    with sf.SoundFile(source(path)) as f:
        check(f)
        sr, frames = f.samplerate, f.frames
    scale = {"seconds": sr, "milliseconds": sr / 1000, "samples": 1}.get(unit)
    if not scale:
        raise ValueError("Expected seconds, milliseconds or samples")

    def index(t):
        t = _number(t, 0, frames / scale, "boundary")
        if unit == "samples" and int(t) != t:
            raise ValueError("Sample indices must be integers")
        i = round(t * scale)
        if zero_crossing and 0 < i < frames:
            lo, hi = max(1, i - sr // 200), min(frames, i + sr // 200 + 1)
            local, _ = load(path, (lo - 1) / sr, hi / sr)
            channel = np.argmax(np.sum(local**2, axis=0))
            y = local[:, channel]
            where = np.flatnonzero(y[:-1] * y[1:] <= 0) + lo
            if len(where):
                return int(where[np.argmin(abs(where - i))])
        return i

    a, b = index(start), frames if end is None else index(end)
    if b <= a:
        raise ValueError("End must follow start")
    segment, _ = load(path, a / sr, b / sr)
    y = _fades(segment, sr, fade_in_ms, fade_out_ms)
    return dict(start_frame=a, end_frame=b, **_render(y, sr, fmt, "trim"))


def audio_layer(
    layers: list[dict],
    sample_rate: int = 48000,
    headroom_db: float = 1,
    fmt: str = "wav24",
) -> dict:
    """Mix 1–16 layers with path, offset_ms, gain_db, chain, mute, invert, phase_deg and fades."""
    sr = _rate(sample_rate)
    ceiling = 10 ** (-_number(headroom_db, 0, 60, "headroom_db") / 20)
    if not 1 <= len(layers) <= 16:
        raise ValueError("Expected 1..16 layers")
    mix, reports = None, []
    fields = {
        "path",
        "offset_ms",
        "gain_db",
        "chain",
        "mute",
        "invert",
        "phase_deg",
        "fade_in_ms",
        "fade_out_ms",
    }
    for layer in layers:
        if "path" not in layer or layer.keys() - fields:
            raise ValueError("Invalid layer fields or missing path")
        for key in ("mute", "invert"):
            if type(layer.get(key, False)) is not bool:
                raise ValueError(f"{key} must be boolean")
        if layer.get("mute"):
            reports.append({"muted": True})
            continue
        x, rate = _chain(*load(layer["path"]), layer.get("chain", []))
        x = _resample(x, rate, sr)
        offset = round(
            _number(layer.get("offset_ms", 0), 0, 600000, "offset_ms") * sr / 1000
        )
        frames, channels = x.shape
        _size(offset + frames, channels)
        if mix is not None and channels != mix.shape[1]:
            raise ValueError("Match layer channels explicitly with the channels step")
        phase = np.deg2rad(_number(layer.get("phase_deg", 0), -360, 360, "phase_deg"))
        if phase:
            if x.size > 4_000_000:
                raise ValueError("Phase rotation supports <=4M scalar samples")
            x = np.cos(phase) * x - np.sin(phase) * np.imag(signal.hilbert(x, axis=0))
        gain = 10 ** (_number(layer.get("gain_db", 0), -120, 60, "gain_db") / 20)
        x *= -gain if layer.get("invert") else gain
        _fades(x, sr, layer.get("fade_in_ms", 0), layer.get("fade_out_ms", 0))
        reports.append(dict(offset_frames=offset, **_metrics(x, sr)))
        if mix is None:
            mix = np.zeros((offset + frames, channels))
        elif len(mix) < offset + frames:
            mix = np.pad(mix, ((0, offset + frames - len(mix)), (0, 0)))
        mix[offset : offset + frames] += x
    if mix is None:
        raise ValueError("At least one layer must be audible")
    attenuation = ceiling / max(ceiling, np.max(np.abs(mix)))
    mix *= attenuation
    return dict(
        layers=reports,
        mix_gain_db=db(float(attenuation)),
        **_render(mix, sr, fmt, "mix"),
    )
