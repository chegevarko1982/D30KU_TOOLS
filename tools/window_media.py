"""Author the independent mono source layers for the WINDOW-01 A paths."""

from dataclasses import dataclass
from pathlib import Path
import xml.etree.ElementTree as ET

import numpy as np
from scipy import signal
from scipy.io import wavfile

import window01 as window
import window_sources as sources
import wwise02_build as b
from leaf_bus import MIXER, MixerBuses, window_bus


TAS = "D30KU_WINDOW_TAS"
GPU_ACTIVE = "D30KU_GPU_ACTIVE"
WINDOW_GPS = ("D30KU_WINDOW_LEFT", "D30KU_WINDOW_RIGHT")
WIND_CAP_KT = 12 * 2 ** (1 / 1.6)
MUTE = -200.0
GUID_START = 0xD100
MEDIA_LIMIT = 200
ORIGINALS = Path("Originals/SFX")


@dataclass
class Layer:
    key: str
    wav: Path
    phase: float
    volume: float
    pitch: float
    lowpass: float
    curves: list


def _db(gain):
    return max(MUTE, 20 * np.log10(gain)) if gain > 0 else MUTE


def _legacy_curve(sound, tag):
    return [(float(p.get("SimValue")), float(p.get("Output")))
            for p in sound.findall(f"./{tag}/Point")]


def _volume_curve(points):
    """Approximate the source's linear amplitude segments with linear dB segments."""
    knots = {}
    for (x0, a0), (x1, a1) in zip(points, points[1:]):
        lo, hi = sorted((a0, a1))
        lo = max(lo, .02)
        if hi > lo:
            count = int(np.ceil((_db(hi) - _db(lo)) / 2))
            for amp in np.geomspace(lo, hi, count + 1):
                if min(a0, a1) < amp < hi:
                    x = x0 + (x1 - x0) * (amp - a0) / (a1 - a0)
                    knots[float(f"{x:g}")] = _db(amp / 100)
    knots.update((x, _db(amp / 100)) for x, amp in points)
    return b.extend_curve_to_range(sorted(knots.items()))


def _pitch_curve(points):
    knots = {}
    for (x0, y0), (x1, y1) in zip(points, points[1:]):
        for weight in np.linspace(0, 1, 9):
            x = x0 + (x1 - x0) * weight
            knots[float(f"{x:g}")] = b.legacy_pitch_to_cents(y0 + (y1 - y0) * weight)
    return b.extend_curve_to_range(sorted(knots.items()))


def _layers(engines, apu, gpu):
    if len(engines) != 29 or len(gpu) != 3:
        raise ValueError(f"Expected 29 engine and 3 GPU layers, found {len(engines)} and {len(gpu)}")
    layers = []
    for sound in [*engines, apu]:
        idx = sound.get("EngineIndex")
        key = f"e{idx}" if idx else "apu"
        gp = f"SIMVAR_TURB_ENG_N2_{idx}" if idx else "D30KU_APU_RPM"
        phase = sources.ENGINE_PHASE_OFFSET[int(idx)] if idx else .17 * window.FS
        volume = _legacy_curve(sound, "VolumeCurve")
        pitch = _legacy_curve(sound, "PitchCurve")
        if not volume or volume[0] != (0, 0) or not pitch:
            raise ValueError(f"Incomplete RPM curves for {sound.get('FileName')}")
        curves = [("Volume", gp, _volume_curve(volume)), ("Pitch", gp, _pitch_curve(pitch))]
        wav = sources.SDK_AUDIO / (sound.get("FileName") + ".wav")
        layers.append(Layer(key, wav, phase, 0., 0., 0., curves))
    for leaf in gpu:
        curves = [(c.prop, c.gp_name, list(zip(c.xp, c.yp))) for c in leaf.rtpcs
                  if c.gp_name != "D30KU_T154SND_MASTER_CUT"]
        curves.append(("Volume", GPU_ACTIVE, [(0., MUTE), (.499, MUTE), (.5, 0.), (1., 0.)]))
        layers.append(Layer("gpu", leaf.wav_path, 0., leaf.base_vol, leaf.base_pitch, leaf.base_lpf, curves))
    return layers


def _reference(project):
    count, timeline = window.demo.make_ctrl_grid(window.DURATION)
    controls = window.demo.make_rtpcs(len(timeline), .1, "idle_low")
    controls[GPU_ACTIVE] = np.ones(len(timeline))
    exterior = sources.outside(count, controls)
    listener = np.broadcast_to(window.CAPTAIN, (len(timeline), 3))
    dry = {key: project.render_emitter(key, listener, controls, count, timeline) for key in exterior}
    trims = {key: _db(window.rms(dry[key]) / window.rms(audio)) + (4 if key == "gpu" else 2)
             for key, audio in exterior.items()}
    wind_gain = _db(window.rms(sum(dry[key] for key in ("e1", "e2", "e3")))) - 7
    if min(trims.values()) <= MUTE or wind_gain <= MUTE or not all(np.isfinite(list(trims.values()))):
        raise ValueError("Invalid WINDOW-01 calibration")
    return trims, wind_gain, {key: float(value[0]) for key, value in controls.items()}


def _period(pcm):
    count = len(pcm) - min(round(.020 * window.FS), len(pcm) // 4)
    return sources._loop(pcm, np.arange(count, dtype=np.float64), 1., 0.)


def _transfer(layer, period, position, port, values):
    far = position[0] * port[0] < 0
    shade = (-10 if layer.key == "gpu" else -5) if far else 0
    cutoff = 6800 if layer.key == "apu" else (3200 if far else 11000)
    pitch = layer.pitch
    for prop, gp, points in layer.curves:
        if prop == "Pitch":
            x, y = zip(*points)
            pitch += np.interp(values[gp], x, y)
    rate = 2 ** (pitch / 1200)
    # Compensate for playback pitch at the audition snapshot. A section copied
    # from the tail settles the causal filter before the first loop sample.
    history = min(len(period), 4096)
    shifted = window.band(np.concatenate((period[-history:], period)), 72 / rate, cutoff / rate)[history:]
    # Equal-power mono panning lacks the extra low-end energy at the far ear
    # in the A binaural approximation. Restore it below the head-shadow band.
    shelf = signal.butter(1, 750 / rate, fs=window.FS, output="sos")
    low = signal.sosfilt(shelf, np.concatenate((shifted[-history:], shifted)))[history:]
    shifted += (window.amplitude(1.5) - 1.) * low
    # Wwise positions the mono emitter but does not model flight time. Align the
    # first arrival at the reference seat, keeping the near/far phase difference.
    frames = sum(round(np.linalg.norm(port - point) * window.FS / 343)
                 for point in (position, window.CAPTAIN))
    offset = int(round(layer.phase - (frames + 1) * rate))
    return np.roll(shifted, -offset), shade


def _pcm16(pcm):
    peak = float(np.max(np.abs(pcm)))
    if not np.isfinite(peak) or peak <= 1e-10:
        raise ValueError("Invalid WINDOW-01 loop peak")
    gain = min(1., .9 / peak)
    return np.rint(pcm * (gain * 32768)).astype("<i2"), -_db(gain)


def _wind_curves(index):
    speeds = np.sort(np.r_[0, np.geomspace(.01, WIND_CAP_KT, 55), 12, 600])
    wind = [_db(min(2, (speed / 12) ** 1.6)) for speed in speeds]
    window_positions = np.r_[-1, .2, .2 + np.geomspace(.00001, .2, 48), np.linspace(.425, 1, 24), 3]
    apertures = [_db(np.sqrt(area)) for area in window.aperture(window_positions)]
    return [("Volume", TAS, list(zip(speeds, wind))),
            ("Volume", WINDOW_GPS[index], list(zip(window_positions, apertures)))]


def _sound(alloc, gps, name, prefix, volume, curves, bus, pitch=0., lowpass=0.):
    specs = [(prop if prop != "Lowpass" else "Pitch", gp, gps[gp], points)
             for prop, gp, points in curves]
    sound = b.make_sound_element(
        alloc, name, name + ".wav", b.guid_seq(prefix, 1), alloc.alloc_short_id(),
        b.guid_seq(prefix, 2), volume, bus, True, specs, prefix,
        override_positioning=False, override_conversion=True,
    )
    props = sound.find("PropertyList")
    for prop, value in (("Pitch", pitch), ("Lowpass", lowpass)):
        if value:
            ET.SubElement(props, "Property", Name=prop, Type="Real64", Value=f"{value:g}")
    for (prop, _, _), node in zip(curves, sound.findall(".//RTPC")):
        if prop == "Lowpass":
            # Use the same XML layout as Pitch with the GPU source's LPF flags.
            node.find("./PropertyList/Property").set("Value", "Lowpass")
            node.find(".//Curve/PropertyList/Property").set("Value", "1")
    return sound


def author(dst: Path, alloc: b.IdAllocator, gps: dict[str, str]) -> tuple[list[ET.Element], list[ET.Element]]:
    """Write media into a candidate copy and return the left and right Sound lists."""
    dst = dst.resolve()
    project, engines, apu, gpu = sources._project()
    if dst == project.proj_dir.resolve():
        raise ValueError("WINDOW-01 target must be a copy of the active project")
    manifest_path = dst / "FlightSim.mediaid"
    manifest = ET.parse(manifest_path)
    buses = MixerBuses(ET.parse(dst / MIXER).getroot())
    sfx, = manifest.getroot().findall('.//MediaIDs/Language[@ID="393239870"][@Name="SFX"]')
    layers = _layers(engines, apu, gpu)
    wind_curves = [_wind_curves(index) for index in range(2)]
    needed = {gp for layer in layers for _, gp, _ in layer.curves}
    needed.update(gp for curves in wind_curves for _, gp, _ in curves)
    if missing := needed.difference(gps):
        raise ValueError(f"Missing WINDOW-01 Game Parameters: {sorted(missing)}")
    if len(sfx.findall("File")) + 2 * (len(layers) + 1) > MEDIA_LIMIT:
        raise ValueError("WINDOW-01 exceeds the media limit")
    if any(entry.get("Name", "").startswith("win01_") for entry in sfx):
        raise ValueError("WINDOW-01 media already present in the candidate")
    existing_ids = {node.get("ID") for node in manifest.iter("MediaID")}
    if alloc.used & existing_ids:
        raise ValueError("Allocated WINDOW-01 ShortID collides with existing media")
    alloc.forbidden.update(existing_ids)

    trims, wind_gain, reference = _reference(project)
    branches = ([], [])
    entries = []
    for index, port in enumerate(window.PORTS):
        side = ("left", "right")[index]
        for layer in layers:
            period = _period(project.read_wav(layer.wav))
            audio, shade = _transfer(layer, period, project.emitters[layer.key].position, port, reference)
            pcm, restore = _pcm16(audio)
            name = f"win01_{side}_{layer.wav.stem}"
            volume = layer.volume + trims[layer.key] + shade + restore
            sound = _sound(alloc, gps, name, GUID_START + len(entries), volume,
                           layer.curves, buses.route(window_bus(name)), layer.pitch, layer.lowpass)
            entries.append((sound, pcm))
            branches[index].append(sound)
        wind = _period(window.airflow(window.DURATION * window.FS, 12, index))
        pcm, restore = _pcm16(wind)
        name = f"win01_{side}_wind"
        sound = _sound(alloc, gps, name, GUID_START + len(entries),
                       wind_gain + restore, wind_curves[index], buses.route(window_bus(name)))
        entries.append((sound, pcm))
        branches[index].append(sound)

    for sound, pcm in entries:
        source = sound.find("./ChildrenList/AudioFileSource")
        filename = source.findtext("AudioFile")
        file_node = ET.SubElement(sfx, "File", Name=filename)
        wobject = ET.SubElement(file_node, "WObject", ID=source.get("ID"))
        ET.SubElement(wobject, "MediaID", ID=alloc.alloc_short_id())
        wavfile.write(dst / ORIGINALS / filename, window.FS, pcm)
    ET.indent(manifest.getroot(), space="  ")
    manifest.write(manifest_path, encoding="utf-8", xml_declaration=True)
    return branches
