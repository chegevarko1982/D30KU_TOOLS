"""Configurable image-source approximation and accepted GPU V3 transfer replay."""

import hashlib

import numpy as np
from scipy import signal

from .audio_io import PROJECT, db, load, save

_FIELDS = {
    "source_m",
    "listener_m",
    "ground_y_m",
    "ground_rho",
    "extra_paths",
    "speed_m_s",
    "coherent",
    "include_delay",
    "directivity_db",
    "air_db_m",
    "shielding_db",
    "fuselage_db",
    "window_db",
    "door_db",
    "structural_db",
    "window_fraction",
    "door_fraction",
    "structural_fraction",
    "eq_db",
    "provenance",
}


def _number(value, lo, hi):
    val = float(value)
    if not lo <= val <= hi:
        raise ValueError(f"Value outside {lo}..{hi}")
    return val


def _curve(f, values, lo=0.0, hi=200.0):
    if isinstance(values, (int, float)):
        return np.full_like(f, _number(values, lo, hi))
    if not isinstance(values, list) or not 1 <= len(values) <= 256:
        raise ValueError("Provide scalar or 1 to 256 ordered [Hz,value] pairs")
    rows = np.asarray(values, float)
    if rows.shape != (len(values), 2) or not np.isfinite(rows).all():
        raise ValueError("Invalid frequency table")
    hz, y = rows.T
    if np.any(np.diff(hz) <= 0) or hz[0] <= 0 or y.min() < lo or y.max() > hi:
        raise ValueError(
            f"Expect increasing positive frequencies with values in {lo}..{hi}"
        )
    return np.interp(np.log(np.maximum(f, hz[0])), np.log(hz), y)


def _paths(f, distance, reference, model):
    if model.keys() - _FIELDS:
        raise ValueError("Unknown parameter; see docs/ACOUSTICS.md")
    if model.get("provenance", "estimated") not in {
        "estimated",
        "documented",
        "measured",
        "artistic",
    }:
        raise ValueError("Invalid parameter provenance")
    for key in ("include_delay", "coherent"):
        if key in model and not isinstance(model[key], bool):
            raise ValueError(f"{key} must be a boolean")
    c = _number(model.get("speed_m_s", 343), 250, 450)
    r = _number(reference, 0.05, 5000)
    if "source_m" in model or "listener_m" in model:
        src, listener = [
            np.asarray(model.get(k), float) for k in ("source_m", "listener_m")
        ]
        if src.shape != (3,) or listener.shape != (3,):
            raise ValueError(
                "Specify source_m and listener_m as [x,y,z] metres with +Y up"
            )
        distance = np.linalg.norm(src - listener)
    distance = _number(distance, 0.05, 5000)
    paths = [(distance, 1, "direct")]
    if "ground_rho" in model or "ground_y_m" in model:
        if not {"source_m", "ground_y_m", "ground_rho"} <= model.keys():
            raise ValueError("Ground requires XYZ positions, ground_y_m and ground_rho")
        ground = _number(model["ground_y_m"], -10000, 10000)
        if min(src[1], listener[1]) < ground:
            raise ValueError("Point below ground")
        image = src.copy()
        image[1] = 2 * ground - src[1]
        paths.append(
            (
                _number(np.linalg.norm(image - listener), 0.05, 5000),
                _curve(f, model["ground_rho"], -1, 1),
                "ground",
            )
        )
    extra = model.get("extra_paths", [])
    if not isinstance(extra, list) or len(extra) > 6:
        raise ValueError("Expected up to six extra paths")
    for p in extra:
        if not isinstance(p, dict) or set(p) != {"length_m", "rho"}:
            raise ValueError("Extra paths require length_m and rho")
        paths.append(
            (
                _number(p["length_m"], distance, 5000),
                _curve(f, p["rho"], -1, 1),
                "extra",
            )
        )
    air = _curve(f, model.get("air_db_m", 0), 0, 1)
    directivity = _curve(f, model.get("directivity_db", 0), -100, 30)
    shielding = _curve(f, model.get("shielding_db", 0))
    eq = _curve(f, model.get("eq_db", 0), -100, 30)
    # Parallel, area-weighted energy paths. Structural share is an effective coupling.
    transmission = np.zeros_like(f)
    share = 0.0
    for k in ("window", "door", "structural"):
        fraction = _number(model.get(k + "_fraction", 0.0), 0, 1)
        if fraction and k + "_db" not in model:
            raise ValueError("Supply loss curve for each active share")
        share += fraction
        transmission += fraction * 10 ** (-_curve(f, model.get(k + "_db", 0)) / 10)
    if share > 1 + 1e-10:
        raise ValueError("Transmission fractions must sum to at most one")
    transmission += max(0.0, 1 - share) * 10 ** (
        -_curve(f, model.get("fuselage_db", 0)) / 10
    )
    for d, reflect, kind in paths:
        loss = air * (d - r) + shielding - directivity - eq
        if loss.min() < -100:
            raise ValueError(
                "Reference correction exceeds +100 dB. Check distances and absorption"
            )
        amplitude = reflect * (r / d) * np.sqrt(transmission) * 10 ** (-loss / 20)
        yield (kind, d, d / c if model.get("include_delay", True) else 0.0, amplitude)


def audio_acoustic_transfer(
    distance_m: float = 2.0,
    reference_m: float = 1.0,
    frequencies_hz: list[float] | None = None,
    model: dict | None = None,
) -> dict:
    """Relative pressure response. See ACOUSTICS.md for geometry, reflection and loss curves."""
    m = model or {}
    f = np.asarray(
        frequencies_hz
        if frequencies_hz is not None
        else [31.5, 63, 125, 250, 500, 1000, 2000, 4000, 8000, 16000],
        float,
    )
    if not 1 <= len(f) <= 256 or not np.all((f > 0) & (f <= 96000)):
        raise ValueError("Supply 1 to 256 positive frequencies up to 96 kHz")
    paths = []
    total = np.zeros_like(f, dtype=complex)
    energy = np.zeros_like(f)
    coherent = m.get("coherent", True)
    for kind, d, delay, a in _paths(f, distance_m, reference_m, m):
        response = a * np.exp(-2j * np.pi * f * delay)
        total += response
        energy += a**2
        paths.append(
            {
                "kind": kind,
                "length_m": d,
                "delay_ms": delay * 1000,
                "gain_db": [db(v) for v in abs(a)],
                "phase_deg": np.angle(response, deg=True).tolist(),
            }
        )
    magnitude = abs(total) if coherent else np.sqrt(energy)
    return {
        "frequencies_hz": f.tolist(),
        "gain_db": [db(v) for v in magnitude],
        "phase_deg": np.angle(total, deg=True).tolist() if coherent else None,
        "paths": paths,
        "coherent": coherent,
        "reference_m": reference_m,
        "spreading_db": db(reference_m / paths[0]["length_m"]),
        "parameter_source": m.get("provenance", "estimated"),
        "assumptions": m,
        "result": "Calculated relative to a free-field reference; no SPL calibration",
    }


def _gpu(x, sr, seat):
    # Reuse the fixed, accepted CSV without executing the upstream renderer.
    seats = ["Captain", "First_Officer", "Flight_Engineer"]
    if seat not in seats:
        raise ValueError(f"Choose one of {seats}")
    csv = PROJECT / "Tu154M-v0.5.5-Full/Research/GPU-Acoustic/GPU_V3_transfer.csv"
    if (
        not csv.is_file()
        or csv.stat().st_size > 10000
        or hashlib.sha256(csv.read_bytes()).hexdigest()
        != ("341e96fcd8f0b2fe256016415efeeedc210163c3ad1c80c8cb2f07275ad8a0d5")
    ):
        raise ValueError("Accepted GPU V3 transfer table unavailable or modified")
    table = np.loadtxt(
        csv, delimiter=",", skiprows=1, usecols=(0, 3 + 2 * seats.index(seat))
    )
    n = 32768
    f = np.fft.rfftfreq(n, 1 / sr)
    gain = 10 ** (_curve(f, table.tolist(), -200, 30) / 20) * np.sqrt(
        f**4 / (f**4 + 12**4)
    )
    cep = np.fft.irfft(np.log(np.maximum(gain, 1e-8)))
    cep[1 : n // 2] *= 2
    cep[n // 2 + 1 :] = 0
    h = np.fft.irfft(np.exp(np.fft.rfft(cep)))[:8192]
    h[-1024:] *= np.linspace(1, 0, 1024)
    center = x.mean(axis=1, keepdims=True)
    narrowed = center + 0.22 * (x - center)
    return signal.oaconvolve(narrowed, h[:, None], axes=0)[: len(x)]


def audio_cabin_simulate(
    path: str,
    distance_m: float = 1.0,
    reference_m: float = 1.0,
    model: dict | None = None,
    ir_path: str | None = None,
    gpu_v3: str | None = None,
) -> dict:
    """Render a configured cabin or a GPU V3 seat approximation. No normalization."""
    m = model or {}
    if gpu_v3 is None and not m and not ir_path and distance_m == reference_m:
        raise ValueError("Supply a model, IR or GPU V3 seat")
    x, sr = load(path)
    if x.shape[1] > 2:
        raise ValueError("Use mono or stereo for cabin renders")
    stems = {}
    effective_distance = None
    if gpu_v3 is not None:
        if m or ir_path or distance_m != 1 or reference_m != 1:
            raise ValueError(
                "GPU V3 already contains distance, reflections and transmission"
            )
        y = _gpu(x, sr, gpu_v3)
        method = f"GPU V3 CSV {gpu_v3}: estimated composite; internal reflections inseparable"
    else:
        if not m.get("coherent", True):
            raise ValueError("Only coherent paths can be rendered as waveforms")
        ir = None
        if ir_path:
            ir, rate = load(ir_path)
            if rate != sr or ir.shape[1] not in {1, x.shape[1]} or len(ir) > 3 * sr:
                raise ValueError(
                    "IR must match sample rate, mono or matching channels, <=3 seconds"
                )
        taps = 8193
        f = np.fft.rfftfreq(taps, 1 / sr)
        parts = list(_paths(f, distance_m, reference_m, m))
        effective_distance = parts[0][1]
        direct = np.zeros_like(x)
        reflected = np.zeros_like(x)
        for kind, _, delay, a in parts:
            lag = round(sr * delay)
            if lag >= len(x):
                raise ValueError(
                    "Path delay exceeds clip duration. Extend recording or disable delay"
                )
            kernel = np.fft.fftshift(np.fft.irfft(a, n=taps)) * np.hanning(taps)
            part = signal.oaconvolve(
                x[: len(x) - lag], kernel[:, None], axes=0, mode="same"
            )
            if ir is not None:
                part = signal.oaconvolve(part, ir, axes=0)[: len(part)]
            target = direct if kind == "direct" else reflected
            target[lag:] += part
        y = direct + reflected
        if len(parts) > 1:
            stems = {
                k: save(v, sr, "float", k)
                for k, v in (("direct", direct), ("reflected", reflected))
            }
        method = "Configured transfer, compensated FIR and rounded path delays"
    peak = float(np.max(np.abs(y)))
    fmt = "wav24" if peak <= 1 else "float"
    return {
        "path": save(y, sr, fmt, "cabin"),
        "format": fmt,
        "sample_rate": sr,
        "frames": len(y),
        "peak_dbfs": db(peak),
        "stems": stems,
        "model": m,
        "method": method,
        "ir_applied": ir_path is not None,
        "distance_m": effective_distance,
        "reference_m": 2 if gpu_v3 else reference_m,
        "parameter_source": m.get("provenance", "estimated"),
        "warning": "Approximation only. Tail truncated. Do not reapply propagation in MSFS.",
    }
