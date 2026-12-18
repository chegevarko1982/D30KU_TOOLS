"""Dry, mono exterior sources for the offline cockpit-window audition."""

import xml.etree.ElementTree as ET
from functools import lru_cache

import numpy as np

from door01_demo import (
    DEFAULT_SPACE02,
    ENGINE_PHASE_OFFSET,
    FS,
    ROOT,
    DoorWwiseProject,
    apply_time_varying_lpf,
)


SDK_AUDIO = ROOT / 'Tu154M-v0.5.5-Full' / 'SDK-Dev' / 'SDKProject' / 'PackageSources' / 'Audio'
APU_WAV = 'd30_apu_run_outside_rpm'


@lru_cache(maxsize=1)
def _project():
    project = DoorWwiseProject(DEFAULT_SPACE02)
    exterior = [
        sound for sound in ET.parse(project.sxml_path).iter('Sound')
        if sound.get('ViewPoint') == 'Outside' and sound.get('Continuous') == 'true'
    ]
    engines = [sound for sound in exterior if sound.get('WwiseEvent') == 'Combustion']
    apu = next(sound for sound in exterior if sound.get('FileName') == APU_WAV)
    gpu = []
    root = project._find_event_root('gpu_v4_outside', ('d30_gpu_v4_outside',))
    project._collect_leaves(root, 0.0, 0.0, 0.0, [], None, 0, gpu)
    return project, engines, apu, gpu


def _static_control(controls, name):
    return float(np.asarray(controls[name]).flat[0])


def _xml_curve(sound, tag, value, default):
    points = sound.findall(f'./{tag}/Point')
    if not points:
        return default
    axis = [float(point.get('SimValue')) for point in points]
    outputs = [float(point.get('Output')) for point in points]
    return np.interp(value, axis, outputs)


def _loop(pcm, clock, rate, offset):
    if pcm.ndim == 2:
        pcm = pcm.mean(axis=1)
    # Overlap the last 20 ms with the first 20 ms before sampling the period.
    # Zero-slope weights at both ends preserve the local waveform at the joins.
    overlap = min(round(0.020 * FS), len(pcm) // 4)
    if overlap:
        period = pcm[:-overlap].copy()
        weight = np.sin(np.linspace(0.0, np.pi / 2, overlap)) ** 2
        period[:overlap] = pcm[-overlap:] * (1.0 - weight) + pcm[:overlap] * weight
    else:
        period = pcm
    positions = (clock * rate + offset) % len(period)
    left = positions.astype(np.intp)
    fraction = positions - left
    return period[left] * (1.0 - fraction) + period[(left + 1) % len(period)] * fraction


def _add_legacy(track, project, sound, value, clock, offset):
    gain = _xml_curve(sound, 'VolumeCurve', value, 100.0) / 100.0
    if gain <= 0.0:
        return
    rate = _xml_curve(sound, 'PitchCurve', value, 1.0)
    pcm = project.read_wav(SDK_AUDIO / (sound.get('FileName') + '.wav'))
    track += gain * _loop(pcm, clock, rate, offset)


def outside(n: int, controls: dict) -> dict[str, np.ndarray]:
    """Render e1/e2/e3, apu and gpu at 48 kHz using a static RTPC snapshot.

    The first value in each control is used. Returned arrays are full-scale
    floats with source gain and pitch. The caller applies window transfer,
    spatial gain, and the audition's overall envelope.
    """
    tracks = {key: np.zeros(n, dtype=np.float64) for key in ('e1', 'e2', 'e3', 'apu', 'gpu')}
    if n == 0:
        return tracks

    project, engines, apu, gpu_leaves = _project()
    clock = np.arange(n, dtype=np.float64)
    n2 = {index: _static_control(controls, f'SIMVAR_TURB_ENG_N2_{index}') for index in (1, 2, 3)}
    for sound in engines:
        index = int(sound.get('EngineIndex'))
        _add_legacy(tracks[f'e{index}'], project, sound, n2[index], clock, ENGINE_PHASE_OFFSET[index])
    _add_legacy(tracks['apu'], project, apu, _static_control(controls, 'D30KU_APU_RPM'), clock, 0.17 * FS)

    needed = {curve.gp_name for leaf in gpu_leaves for curve in leaf.rtpcs}
    values = {name: np.array([_static_control(controls, name)]) for name in needed}
    for leaf in gpu_leaves:
        volume = leaf.base_vol + project._eval_curves(leaf.rtpcs, 'Volume', values, 1)[0]
        if volume <= -190.0:
            continue
        pitch = leaf.base_pitch + project._eval_curves(leaf.rtpcs, 'Pitch', values, 1)[0]
        lowpass = leaf.base_lpf + project._eval_curves(leaf.rtpcs, 'Lowpass', values, 1)[0]
        pcm = project.read_wav(leaf.wav_path)
        audio = _loop(pcm, clock, 2 ** (pitch / 1200.0), 0.0)
        if lowpass > 0.0:
            audio = apply_time_varying_lpf(audio, np.full(1, np.clip(lowpass, 0.0, 100.0)), hop=n)
        tracks['gpu'] += 10 ** (volume / 20.0) * audio
    return tracks
