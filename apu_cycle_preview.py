"""Render the MOTOR06 outside APU voices at their authored source levels."""

import struct
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
from scipy.io import wavfile

from apu_cycle import FREQUENCY, RPM, RUN_RPM, START_MIX, START_TRIG, STOP_MIX, STOP_TRIG
from test_apu_cycle import Trace, load_update_code


ROOT = Path(__file__).resolve().parent
PROJECT = ROOT / "Wwise03-MOTOR06"
DEV_AUDIO = ROOT / "Tu154M-v0.5.5-Full/SDK-Dev/SDKProject/PackageSources/Audio"
OUTPUT = ROOT / ".astra/motor06/APU-cycle.wav"
LOOP = "d30_apu_run_outside_rpm"
FS = 48_000
RPM_TIMES = (0, 29, 35, 46, 47)
RPM_VALUES = (0, 98.87, 98.87, 0, 0)


def compiled_pcm(bank, voice):
    media, = (PROJECT / ".cache_norm/Windows/SFX").glob(f"{voice}_*.wem")
    raw = media.read_bytes()
    if raw not in bank or raw[:4] != b"RIFF" or raw[8:12] != b"WAVE":
        raise ValueError(f"Invalid or missing bank media {media.name}")
    chunks = {}
    offset = 12
    while offset + 8 <= len(raw):
        tag, size = struct.unpack_from("<4sI", raw, offset)
        chunks[tag] = raw[offset + 8 : offset + 8 + size]
        offset += 8 + size + size % 2
    code, channels, rate, _, block, bits = struct.unpack_from("<HHIIHH", chunks[b"fmt "])
    if (code, channels, rate, block, bits) != (0xFFFE, 1, FS, 2, 16):
        raise ValueError(f"Expected 48 kHz mono PCM in {media.name}")
    return np.frombuffer(chunks[b"data"], dtype="<i2").astype(float) / 32768


def render_loop(sounds, controls):
    node = sounds.find(f"./SimVarSounds/Sound[@FileName='{LOOP}']")
    rate, pcm = wavfile.read(DEV_AUDIO / f"{LOOP}.wav")
    if rate != FS or pcm.dtype != np.int16 or pcm.ndim != 1:
        raise ValueError("Expected the exterior loop in 48 kHz mono PCM16")
    volume_curve = node.find("VolumeCurve")
    pitch_curve = node.find("PitchCurve")
    if (volume_curve.get("LocalVar"), pitch_curve.get("LocalVar")) != (RUN_RPM, RPM):
        raise ValueError("Unexpected inputs to the exterior loop curves")
    volume_points = [(float(p.get("SimValue")), float(p.get("Output"))) for p in volume_curve]
    pitch_points = [(float(p.get("SimValue")), float(p.get("Output"))) for p in pitch_curve]
    gain = np.interp(controls[RUN_RPM], *zip(*volume_points)) / 100
    pitch = np.interp(controls[RPM], *zip(*pitch_points))
    phase = np.concatenate(([0.0], np.cumsum(pitch[:-1])))
    wave = np.interp(phase % len(pcm), np.arange(len(pcm) + 1), np.append(pcm, pcm[0]))
    return gain * wave / 32768


def render_one_shot(bank, sounds, mixer, voice, trigger, mix, trace, controls):
    event = sounds.find(f"./SimVarSounds/Sound[@WwiseEvent='{voice}']")
    if event.get("LocalVar") != trigger or event.find(f"WwiseRTPC[@LocalVar='{mix}']") is None:
        raise ValueError(f"Unexpected trigger or RTPC for {voice}")
    node = mixer.find(f".//Sound[@Name='{voice}']")
    base_db = float(node.findtext("./PropertyList/Property[@Name='Volume']/ValueList/Value"))
    curve, = [
        rtpc for rtpc in node.iter("RTPC")
        if rtpc.find("./ReferenceList/Reference[@Name='ControlInput']/ObjectRef").get("Name") == mix
    ]
    points = list(curve.iter("Point"))
    if any(point.findtext("SegmentShape") != "Linear" for point in points[:-1]):
        raise ValueError(f"Unexpected RTPC interpolation for {voice}")
    values, levels = zip(*[(float(p.findtext("XPos")), float(p.findtext("YPos"))) for p in points])
    active = np.flatnonzero(trace[trigger])
    offset = active[0] * FS // FREQUENCY
    clip = compiled_pcm(bank, voice)[: len(controls[mix]) - offset]
    gain_db = base_db + np.interp(controls[mix][offset : offset + len(clip)], values, levels)
    print(f"{voice}: gate {active[0]/FREQUENCY:.2f} to {(active[-1]+1)/FREQUENCY:.2f} s, "
          f"PCM {len(clip)/FS:.3f} s, volume {base_db:.3f} dB")
    return slice(offset, offset + len(clip)), clip * 10 ** (gain_db / 20)


def main():
    model = (PROJECT / "TU154M_2024_ext.xml").read_bytes()
    runner = Trace(load_update_code(model))
    runner.step(0, FREQUENCY)
    ticks = np.arange(RPM_TIMES[-1] * FREQUENCY + 1) / FREQUENCY
    trace = {name: [] for name in (RPM, RUN_RPM, START_TRIG, STOP_TRIG, START_MIX, STOP_MIX)}
    for rpm in np.interp(ticks, RPM_TIMES, RPM_VALUES):
        runner.step(rpm)
        trace[RPM].append(rpm)
        for name in (RUN_RPM, START_TRIG, STOP_TRIG, START_MIX, STOP_MIX):
            trace[name].append(runner[name])
    if runner.edges != {START_TRIG: 1, STOP_TRIG: 1}:
        raise ValueError(f"Expected one trigger per phase, got {runner.edges}")

    sample_times = np.arange(RPM_TIMES[-1] * FS) / FS
    controls = {name: np.interp(sample_times, ticks, curve) for name, curve in trace.items()}
    sounds = ET.parse(PROJECT / "Stage/sound.xml").getroot()
    mixer = ET.parse(next(PROJECT.glob("Actor-Mixer Hierarchy/**/D30KU_Tu154M.wwu")))
    bank = (PROJECT / "Stage/D30KU_Tu154M.PC.PCK").read_bytes()
    audio = render_loop(sounds, controls)
    for mode, trigger, mix in (("start", START_TRIG, START_MIX), ("stop", STOP_TRIG, STOP_MIX)):
        region, samples = render_one_shot(
            bank, sounds, mixer, f"m6_apu_{mode}_outside", trigger, mix, trace, controls
        )
        audio[region] += samples

    peak = np.max(np.abs(audio))
    if not np.all(np.isfinite(audio)) or peak >= 32767 / 32768:
        raise ValueError(f"Invalid mix or clipping: peak {peak:.6f}")
    wavfile.write(OUTPUT, FS, np.rint(audio * 32768).astype("<i2"))
    print(f"{OUTPUT}: {len(audio)/FS:.2f} s; peak {peak:.6f} ({20*np.log10(peak):.2f} dBFS)")


if __name__ == "__main__":
    main()
