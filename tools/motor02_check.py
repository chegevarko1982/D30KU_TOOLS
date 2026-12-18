"""Validate MOTOR-02 WWU controls against the approved offline audition passes."""

import argparse
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import xml.etree.ElementTree as ET

import numpy as np
from scipy.io import wavfile

from door01_check import AM_REL, ATT_REL, EV_REL, ORIG_REL
from exterior_check import read_pcm
from motor02_preview import (
    ENGINE_PHASE_OFFSET, FS, OUT, PROJECT as BASE, ROOT, SCENES,
    baked_loop, gain, geometry, levels, measure_lufs,
)


PROJECT = ROOT / 'Wwise03-MOTOR02'
CHECK = OUT / 'check'
PREFIX = 'Play_D30KU_Tu154M_eng'
BASELINES = {
    'taxi': ('A', '4048642a445a21a87b488d16298196fb80acd5fdd499cb7239b88658693e4596'),
    'takeoff': ('A', '4e4adc79972cc4c4426af8cd61c33f6b29aa4dff18abb6882b7959799c1b5f6c'),
}
APPROVED = {
    'taxi': ('B', 'e8ec0cb6ca444059a8548c075fe32f67879c5d639d5b45673546c91904b2f4bf'),
    'takeoff': ('C', '7b0bc1bcc84d42f712da18ca0ed07733ca71583c2b249eb93e77e9fd3630608d'),
}
BANDS = ('rms', '80–250 Hz', '250–2000 Hz', '2000–6000 Hz')
TARGET_RAW_LUFS = {'taxi': -18.9, 'takeoff': -23.8}
MAX_PEAK_ERROR_PCM16 = 2
MAX_RELATIVE_RMS_ERROR_DB = -70
MAX_WINDOW_DELTA_DB = 0.01


def property_value(node, name, default=None):
    prop = node.find(f"./PropertyList/Property[@Name='{name}']")
    return default if prop is None else prop.get('Value', prop.findtext('ValueList/Value'))


def ref(node, name):
    obj = node.find(f"./ReferenceList/Reference[@Name='{name}']/ObjectRef")
    if obj is None or obj.get('ID') is None:
        raise ValueError(f"{node.tag} {node.get('Name')!r} lacks {name} GUID")
    return obj


def curve_points(curve):
    points = curve.findall('./PointList/Point')
    if len(points) < 2 or any(p.findtext('SegmentShape') != 'Linear' for p in points[:-1]):
        raise ValueError(f"Expected piecewise linear curve {curve.get('ID')}")
    values = np.array([(float(p.findtext('XPos')), float(p.findtext('YPos'))) for p in points])
    if not np.isfinite(values).all() or not (np.diff(values[:, 0].astype('float32')) > 0).all():
        raise ValueError(f"Invalid curve points in {curve.get('ID')}")
    return values.T


def attenuation(node):
    curve = node.find('./CurveUsageInfoList/VolumeDryUsage/CurveUsageInfo/Curve')
    distance, db = curve_points(curve)
    full_scale = distance[db == 0].max()
    # The audition uses the underlying 1/r law on the scene's near-field range.
    # Verify that the authored points describe that law before using it.
    near = distance <= 2200.01
    expected = 20 * np.log10(full_scale / np.maximum(full_scale, distance[near]))
    if full_scale <= 0 or np.max(np.abs(db[near] - expected)) > 0.001:
        raise ValueError(f"Unexpected VolumeDry law in {node.get('Name')}")
    if property_value(node, 'ConeUse', 'False').lower() != 'true':
        return full_scale, None
    cone = tuple(float(property_value(node, k)) for k in (
        'ConeInnerAngle', 'ConeOuterAngle', 'ConeAttenuation'
    ))
    inner, outer, floor = cone
    if not (0 <= inner < outer <= 360 and -200 <= floor <= 0):
        raise ValueError(f"Invalid cone in {node.get('Name')}: {cone}")
    return full_scale, cone


def sound_parameters(sound, idx):
    active = sound.find('./ActiveSourceList/ActiveSource')
    if active is None:
        raise ValueError(f"{sound.get('Name')} has no active source")
    source = sound.find(f"./ChildrenList/AudioFileSource[@ID='{active.get('ID')}']")
    file = source.findtext('AudioFile')
    if not file or Path(file).name != file or source.findtext('Language') != 'SFX':
        raise ValueError(f"{sound.get('Name')} has an invalid audio source")
    if property_value(sound, 'IsLoopingEnabled', 'False').lower() != 'true':
        raise ValueError(f"{sound.get('Name')} must loop")
    if property_value(source, 'OverrideWavLoop', 'False').lower() == 'true':
        raise ValueError(f"{file} must use the baked full-file loop")
    curves = {}
    for rtpc in sound.findall('./ObjectLists/ObjectList/Reference/Local/RTPC'):
        parameter = property_value(rtpc, 'PropertyName')
        control = ref(rtpc, 'ControlInput').get('Name')
        if parameter in curves or control != f'SIMVAR_TURB_ENG_N2_{idx}':
            raise ValueError(f"{sound.get('Name')} has unexpected RTPC {parameter}/{control}")
        curve = rtpc.find("./ReferenceList/Reference[@Name='Curve']/Custom/Curve")
        curves[parameter] = curve_points(curve)
    if curves.keys() != {'Volume', 'Pitch'}:
        raise ValueError(f"{sound.get('Name')} must have Volume and Pitch RTPC")
    return file, curves


def read_voices(project):
    sounds = {node.get('ID'): node for node in ET.parse(project / AM_REL).iter('Sound')}
    atts = {node.get('ID'): node for node in ET.parse(project / ATT_REL).iter('Attenuation')}
    events = {node.get('Name'): node for node in ET.parse(project / EV_REL).iter('Event')}
    voices = {}
    for idx in (1, 2, 3):
        for side in ('intake', 'exhaust'):
            event = events[f'{PREFIX}{idx}_combustion_motor_{side}']
            for action in event.findall('./ChildrenList/Action'):
                target = ref(action, 'Target')
                sound = sounds[target.get('ID')]
                name = sound.get('Name')
                if name in voices or target.get('Name') != name or property_value(action, 'ActionType') != '1':
                    raise ValueError(f'Unexpected play action for {name}')
                file, curves = sound_parameters(sound, idx)
                distance, cone = attenuation(atts[ref(sound, 'Attenuation').get('ID')])
                volume = float(property_value(sound, 'Volume', '0'))
                pitch = float(property_value(sound, 'Pitch', '0'))
                voices[name] = (idx, side, file, curves, distance, cone, volume, pitch)
    if len(voices) != 32 or len({voice[2] for voice in voices.values()}) != 16:
        raise ValueError('Expected 32 outside voices using 16 original WAVs')
    return voices


@lru_cache(maxsize=32)
def source_pcm(path):
    return read_pcm(path, 1) / 32768


def render(project, voices, scene):
    n2, _, _, _, duration = SCENES[scene]
    stereo = np.zeros((duration * FS, 2))
    for idx in (1, 2, 3):
        clock, distance, angle, pan = geometry(idx, scene)
        for engine, side, file, curves, full_scale, cone, volume, pitch in voices.values():
            if engine != idx:
                continue
            volume += np.interp(n2, *curves['Volume'])
            if volume < -85:
                continue
            pitch += np.interp(n2, *curves['Pitch'])
            pcm = source_pcm(project / ORIG_REL / file)
            samples = baked_loop(pcm, clock, 2 ** (pitch / 1200), ENGINE_PHASE_OFFSET[idx])
            directivity = 1.0
            if cone is not None:
                inner, outer, floor = cone
                off_axis = angle if side == 'intake' else 180 - angle
                frac = np.clip((2 * off_axis - inner) / (outer - inner), 0, 1)
                directivity = 1 - frac * (1 - gain(floor))
            samples *= np.minimum(1, full_scale / distance) * directivity * gain(volume)
            stereo += pan * samples[:, None]
    fade = np.sin(np.linspace(0, np.pi / 2, FS // 2)) ** 2
    stereo[:len(fade)] *= fade[:, None]
    stereo[-len(fade):] *= fade[::-1, None]
    if not np.isfinite(stereo).all() or not np.any(stereo):
        raise ValueError(f'{scene}: silent or nonfinite render')
    return stereo


def compare(scene, stereo, label, sha256):
    path = OUT / f'{scene}-{label}.wav'
    if hashlib.sha256(path.read_bytes()).hexdigest() != sha256:
        raise ValueError(f'{path} does not match the saved audition')
    reference = read_pcm(path, 2, stereo.shape) / 32768
    raw_lufs, ref_lufs = measure_lufs(stereo), measure_lufs(reference)
    normalized = stereo * gain(ref_lufs - raw_lufs)
    error = normalized - reference
    power = np.mean(reference ** 2)
    differences = np.abs(levels(normalized) - levels(reference))
    peak_error = float(np.max(np.abs(error)))
    peak = float(np.max(np.abs(normalized)))
    metrics = dict(
        reference=path.name, reference_sha256=sha256,
        n2=SCENES[scene][0], raw_lufs=raw_lufs, reference_lufs=ref_lufs,
        raw_delta_vs_A_db=round(raw_lufs - TARGET_RAW_LUFS[scene], 2),
        relative_rms_error_db=float(10 * np.log10(np.mean(error ** 2) / power)),
        max_half_second_delta_db=dict(zip(BANDS, differences.max(axis=0).tolist())),
        peak_error_pcm16=peak_error * 32768, normalized_peak=peak,
    )
    return normalized, metrics


def check(project, baseline):
    voices = read_voices(project)
    if not baseline:
        base_voices = read_voices(BASE)
        if {k: v[:3] for k, v in voices.items()} != {k: v[:3] for k, v in base_voices.items()}:
            raise ValueError('MOTOR-02 changed the outside event/source roster')
    CHECK.mkdir(parents=True, exist_ok=True)
    metrics = {}
    failures = []
    tag = 'baseline' if baseline else 'candidate'
    for scene, (label, sha256) in (BASELINES if baseline else APPROVED).items():
        normalized, data = compare(scene, render(project, voices, scene), label, sha256)
        metrics[scene] = data
        if data['normalized_peak'] >= 1:
            failures.append(f'{scene}: normalized waveform clips')
        else:
            wavfile.write(CHECK / f'{tag}-{scene}.wav', FS, np.rint(normalized * 32767).astype('<i2'))
        if abs(data['raw_delta_vs_A_db']) > 0.2:
            failures.append(f'{scene}: raw level differs from A by more than 0.2 dB')
        if data['relative_rms_error_db'] > MAX_RELATIVE_RMS_ERROR_DB:
            failures.append(f'{scene}: RMS residual exceeds {MAX_RELATIVE_RMS_ERROR_DB} dB')
        if data['peak_error_pcm16'] > MAX_PEAK_ERROR_PCM16:
            failures.append(f'{scene}: peak waveform error exceeds {MAX_PEAK_ERROR_PCM16} PCM16 steps')
        if max(data['max_half_second_delta_db'].values()) > MAX_WINDOW_DELTA_DB:
            failures.append(f'{scene}: half-second RMS or spectral delta exceeds {MAX_WINDOW_DELTA_DB} dB')
        print(f"{scene}-{label}: raw {data['raw_lufs']:+.1f} LUFS, "
              f"residual {data['relative_rms_error_db']:+.2f} dB, "
              f"peak error {data['peak_error_pcm16']:.2f} PCM16, "
              f"max RMS/band delta {max(data['max_half_second_delta_db'].values()):.3f} dB")
    report = CHECK / f'{tag}.json'
    report.write_text(json.dumps(dict(project=str(project), passed=not failures, scenes=metrics,
                                      failures=failures), indent=2), encoding='utf-8')
    if failures:
        raise SystemExit('\n'.join(failures))
    print(f'MOTOR-02 {tag} PASS: {report}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('project', type=Path, nargs='?')
    parser.add_argument('--baseline', action='store_true', help='Verify MOTOR-01 audition A from APU03')
    args = parser.parse_args()
    check((args.project or (BASE if args.baseline else PROJECT)).resolve(), args.baseline)
