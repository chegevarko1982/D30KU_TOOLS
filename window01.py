"""WINDOW-01. Offline cockpit apertures, using the accepted DOOR-01 mix as the sealed cabin."""
from pathlib import Path
import json
import math
import numpy as np
from scipy import signal
from scipy.io import wavfile

import door01_check as check
import door01_demo as demo

FS = demo.FS
CAPTAIN = np.array([-1.610, 2.400, 63.592]) * 0.3048
# Sound frame: right, up, forward. Centre of each closed glass panel.
PORTS = np.array([[-.835, .725, 19.956], [.835, .725, 19.956]])
LVARS = ("T154_anim_cockpit_window_left", "T154_anim_cockpit_window_right")
DURATION = 22
SCENES = (("stand", ("apu", "gpu"), 0.), ("taxi", ("e1", "e2", "e3"), 12.))
# Each window operates independently. Times mark the start of handle travel.
MOVES = ((0, 2., True), (1, 7., True), (0, 12., False), (1, 17., False))
STATES = {"closed": (0.45, 1.85), "left": (4.8, 6.8), "both": (9.8, 11.8),
          "right": (14.8, 16.8), "sealed": (19.8, 21.8)}


def amplitude(db):
    return 10 ** (db / 20)


def rms(x):
    return np.sqrt(np.mean(np.square(x)))


def normalized(x):
    level = rms(x)
    if not np.isfinite(level) or level < 1e-10:
        raise ValueError("Invalid source level")
    return x / level


def band(x, lo, hi):
    return signal.sosfilt(signal.butter(2, (lo, hi), btype="bandpass", fs=FS, output="sos"), x, axis=0)


def aperture(value):
    """Effective area fraction, not the percentage of handle travel."""
    return np.interp(value, [.2, .4, 1.], [0., .08, 1.])


def motion(t):
    values = np.zeros((2, len(t)))
    for index, start, opening in MOVES:
        progress = demo.smoothstep((t - start) / 2.1)
        values[index] += progress if opening else -progress
    return values


def delay(x, seconds):
    offset = int(round(seconds * FS))
    if not offset:
        return x
    y = np.zeros_like(x)
    y[offset:] = x[:-offset]
    return y


def spatial(x, port, listener):
    """Near-field lateral cue with a softer low-frequency shadow at the far ear."""
    dx, dy, dz = port - listener
    distance = np.linalg.norm(port - listener)
    pan = dx / max(.1, math.hypot(dx, dz))
    gain = (.65 / max(.35, distance)) ** .65
    # The preview uses a closed cockpit door. No extra path in the rear cabin.
    gain *= np.interp(listener[2], [15., demo.Z_DOOR, 18., 20.], [0., .14, .7, 1.])
    low = signal.sosfilt(signal.butter(2, 850, fs=FS, output="sos"), x)
    channels = []
    for side in (-1, 1):
        shadow = max(0., -side * pan)
        ear = x * amplitude(-10 * shadow) + low * (amplitude(-2 * shadow) - amplitude(-10 * shadow))
        channels.append(delay(ear, distance / 343 + shadow * .00056))
    return gain * np.column_stack(channels)


def airflow(n, speed_kt, index):
    """Local fluctuation at the opening. No extra wind in still air."""
    if speed_kt <= 0:
        return np.zeros(n)
    rng = np.random.default_rng(15400 + index)
    broadband = normalized(band(rng.standard_normal(n), 190, 3100))
    buffeting = normalized(band(rng.standard_normal(n), 33, 155))
    t = np.arange(n) / FS
    knots = np.arange(0, t[-1]+1, .32)
    gust = np.interp(t, knots, rng.uniform(.65, 1.25, len(knots)))
    return normalized((.72 * broadband + buffeting) * gust) * min(2., (speed_kt / 12.) ** 1.6)


def through_window(index, raw, sources, positions, speed_kt, dry_level, listener=CAPTAIN):
    """sources are calibrated mono feeds. Only the added exterior path is gated."""
    port = PORTS[index]
    area = aperture(raw)
    incoming = np.zeros_like(area)
    for name, audio in sources.items():
        pos = positions[name]
        # Opposite nacelle or GPU is shadowed by the fuselage.
        far = pos[0] * port[0] < 0
        shade = (-10 if name == "gpu" else -5) if far else 0
        cutoff = (3200 if far else 11000) if name != "apu" else 6800
        filtered = band(audio, 72, cutoff)
        incoming += amplitude(shade) * delay(filtered, np.linalg.norm(port - pos) / 343.)
    # Power proportional to open area. A narrow opening passes relatively less bass.
    bass = signal.sosfilt(signal.butter(1, 340, fs=FS, output="sos"), incoming)
    pressure = np.sqrt(area)
    incoming = pressure * (incoming - .78 * (1 - pressure) * bass)
    incoming += area * dry_level * amplitude(-7) * airflow(len(raw), speed_kt, index)
    return spatial(incoming, port, listener)


def mechanics(n, level):
    """Audition existing aircraft one-shots once. No new in-sim event bindings."""
    out = np.zeros((n, 2))
    for index, start, opening in MOVES:
        for action, offset, db in (("open" if opening else "close", 0 if opening else 1.35, -8),
                                   ("slide", .38 if opening else -.28, -10)):
            path = check.DEV_AUDIO_DIR / f"t154_s_new_snds_window_{action}.wav"
            rate, x = wavfile.read(path)
            assert x.dtype == np.int16 and x.ndim == 1
            g = math.gcd(rate, FS)
            audio = signal.resample_poly(x / 32768., FS // g, rate // g)
            audio = demo.fade_edges(normalized(audio)[:, None], .01)[:, 0]
            clip = spatial(audio * level * amplitude(db), PORTS[index], CAPTAIN)
            first = round((start + offset) * FS)
            out[first:first+len(clip)] += clip
    return out


def scene(project, controls, outside, timeline, keys, speed):
    n = DURATION * FS
    xyz = np.broadcast_to(CAPTAIN, (len(timeline), 3))
    stems = {k: project.render_emitter(k, xyz, controls, n, timeline) for k in keys}
    dry = sum(stems.values())
    # One fixed reference per source at the captain seat, independent of opening.
    sources = {k: normalized(outside[k]) * rms(v) * amplitude(4 if k == "gpu" else 2)
               for k, v in stems.items()}
    positions = {k: project.emitters[k].position for k in keys}
    raw = motion(np.arange(n) / FS)
    level = rms(dry)
    extra = sum(through_window(i, raw[i], sources, positions, speed, level) for i in range(2))
    base = dry + mechanics(n, level)
    for a, b in (STATES["closed"], STATES["sealed"]):
        sl = slice(round(a*FS), round(b*FS))
        np.testing.assert_array_equal(base[sl] + extra[sl], dry[sl])
    gain = amplitude(-24 - demo.measure_lufs(dry))
    return demo.fade_edges(base) * gain, demo.fade_edges(extra) * gain


def measurements(stereo):
    result = {}
    for state, (a, b) in STATES.items():
        x = stereo[round(a*FS):round(b*FS)]
        result[state] = dict(rms_db=round(float(demo.rms_db(x)), 2),
                             lr_db=round(float(demo.rms_db(x[:,0]) - demo.rms_db(x[:,1])), 2),
                             high_db=round(float(demo.rms_db(band(x, 1800, 8000))), 2))
    return result


def render(folder):
    from window_sources import outside
    report = check.CheckReport()
    for path in (check.ACTIVE_DIR / "Stage", check.DEV_AUDIO_DIR):
        check.check_bank_files(path, path.name, report, current=path == check.DEV_AUDIO_DIR)
    if not report.ok:
        raise ValueError(report.errors)
    project = demo.DoorWwiseProject(check.ACTIVE_DIR)
    n, timeline = demo.make_ctrl_grid(DURATION)
    controls = demo.make_rtpcs(len(timeline), .1, "idle_low")
    exterior = outside(n, controls)
    mixes = []
    for label, keys, speed in SCENES:
        print("Rendering", label, flush=True)
        mixes.append(scene(project, controls, exterior, timeline, keys, speed))
    peak = max(np.max(np.abs(base + amplitude(3)*extra)) for base, extra in mixes)
    master = min(1., demo.PEAK_CEIL / peak)
    folder.mkdir(parents=True, exist_ok=False)
    info = {"listener_m": CAPTAIN.tolist(), "windows_m": PORTS.tolist(), "states_s": STATES,
            "controls": LVARS, "master": float(master), "files": {}}
    for variant, db in (("A", 0), ("B", 3)):
        parts = [master * (base + amplitude(db)*extra) for base, extra in mixes]
        output = np.concatenate((parts[0], np.zeros((FS, 2)), parts[1]))
        stats = demo.save_stereo_wav(folder / f"WINDOW-01-{variant}.wav", output)
        stats["exterior_trim_db"] = db
        stats["scenes"] = {s[0]: measurements(x) for s, x in zip(SCENES, parts)}
        info["files"][variant] = stats
        print(variant, stats["peak_dbfs"], "dBFS", stats["sha256"], flush=True)
    (folder / "measurements.json").write_text(json.dumps(info, indent=2), encoding="utf-8")


if __name__ == "__main__":
    import argparse
    if not __debug__:
        raise RuntimeError("Assertions required")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="New folder under .astra/previews")
    destination = parser.parse_args().folder.resolve()
    if not destination.is_relative_to((check.ROOT / ".astra/previews").resolve()):
        parser.error("Use .astra/previews/<new directory>")
    render(destination)
