"""Compare the START-20 Stage and Wwise source audio with preview C offline."""

import argparse
import hashlib
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
from scipy.io import wavfile

import door01_demo as door


ROOT = Path(__file__).resolve().parent
REFERENCE = ROOT / '.astra' / 'start20' / 'START20-C.wav'
REFERENCE_SHA256 = '129c64d5fcc7d20c6f75a56a5a9aa38546543bac0591457bdd04541ffb020fe4'
# Preview C shares the gain 0.64 / peak(B), as measured by smooth.py.
PREVIEW_GAIN = 0.7863661371959685
FS = door.FS
START_S, COMBUSTION_S, END_S = 16, 22, 25
WINDOW_S = 0.25
TOLERANCE_DB = 0.1
TRANSITION_TOLERANCE_DB = 1.0
CAPTAIN = np.array([-0.49, 0.73, 19.38])
STARTER_EVENT = 'eng1_starter_inside'
IGNITION_EVENT = 'eng1_combustion_start_inside'


def load_voice(project, event, suffix):
    name = f'd30_e1_left_inside_{suffix}'
    sound = project.am_root.find(f".//Sound[@Name='{name}']")
    if sound is None:
        raise ValueError(f'Voice missing in Actor-Mixer WWU: {name}')
    if project.event_targets.get(f'Play_D30KU_Tu154M_{event}') != (name, sound.get('ID')):
        raise ValueError(f'Event {event} does not target {name} in Events WWU')
    leaves = []
    project._collect_leaves(sound, 0.0, 0.0, 0.0, [], None, 0, leaves)
    if len(leaves) != 1 or leaves[0].wav_name != f'{name}.wav':
        raise ValueError(f'Expected the original WAV name {name}.wav')
    leaf = leaves[0]
    pcm = project.read_wav(leaf.wav_path)
    if pcm.ndim != 1:
        raise ValueError(f'Expected mono PCM16: {leaf.wav_path}')
    return sound, leaf, pcm


def starter_loop(sound, pcm):
    source = sound.find('./ChildrenList/AudioFileSource')
    if source is None or not (
        door._prop_bool(sound, 'IsLoopingEnabled') and door._prop_bool(source, 'OverrideWavLoop')
    ):
        raise ValueError('Expected looping enabled with authored loop points')
    begin_s = float(door._prop_text(source, 'LoopBegin', 'nan'))
    end_s = float(door._prop_text(source, 'LoopEnd', 'nan'))
    if (begin_s, end_s) != (17.90, 19.90) or float(door._prop_text(source, 'CrossfadeDuration', 0)) != 0:
        raise ValueError('Expected a baked seam with loop points [17.90, 19.90) s')
    begin, end = round(begin_s * FS), round(end_s * FS)
    if end > len(pcm):
        raise ValueError('Loop exceeds the starter WAV length')
    frames = np.arange(END_S * FS)
    indices = np.where(frames < end, frames, begin + (frames - begin) % (end - begin))
    return pcm[indices]


def load_stage(project):
    stage = ET.parse(project.sxml_path)
    starter = stage.find(f".//Sound[@WwiseEvent='{STARTER_EVENT}'][@ViewPoint='Inside']")
    if starter is None or any(starter.get(key) != value for key, value in {
        'WwiseData': 'true', 'Continuous': 'true', 'SimVar': 'GENERAL ENG STARTER',
        'Units': 'Bool', 'Index': '1', 'FadeOutType': '2',
    }.items()):
        raise ValueError('Expected continuous engine 1 starter and a sine fade-out in Stage/sound.xml')
    requirement = starter.find("./Requires[@SimVar='GENERAL ENG COMBUSTION'][@Units='Bool'][@Index='1']")
    if requirement is None:
        raise ValueError('Expected the starter to require engine 1 combustion off')
    for node, expected in ((starter, (0.5, 1.5)), (requirement, (-0.5, 0.5))):
        bounds = node.find('./Range')
        if bounds is None or tuple(float(bounds.get(key, 'nan')) for key in ('LowerBound', 'UpperBound')) != expected:
            raise ValueError(f'Unexpected activation range for {node.get("SimVar")}')
    duration = float(starter.get('FadeOutTime', 'nan'))
    if duration != 1.2:
        raise ValueError(f'Expected 1.2 s starter fade-out, got {duration}')
    ignition = stage.find(f".//Sound[@WwiseEvent='{IGNITION_EVENT}'][@ViewPoint='Inside']")
    if ignition is None or any(ignition.get(key) != value for key, value in {
        'WwiseData': 'true', 'Continuous': 'false', 'EngineIndex': '1',
        'StateFrom': 'Start', 'StateTo': 'On',
    }.items()):
        raise ValueError('Expected one-shot engine 1 ignition on Start → On in Stage/sound.xml')

    starter_position = np.array([float(starter.get(f'Position{axis}', 'nan')) for axis in 'XYZ'])
    # Preview C uses the engine emitter position for ignition.
    ignition_position = project.emitters['e1'].position
    return duration, np.linalg.norm(starter_position - CAPTAIN), np.linalg.norm(ignition_position - CAPTAIN)


def render_voice(project, leaf, pcm, distance, controls):
    attenuation = project.attenuations[leaf.attenuation_name]
    lpf = leaf.base_lpf + attenuation.eval_lpf_pct(distance)
    lpf_pct = np.full(len(pcm) // door.CTRL_HOP + 2, lpf)
    filtered = door.apply_time_varying_lpf(pcm, lpf_pct, door.CTRL_HOP)
    volume_db = leaf.base_vol + attenuation.eval_vol_db(distance)
    for curve in leaf.rtpcs:
        if curve.prop != 'Volume':
            raise ValueError(f'Unexpected RTPC property on {leaf.name}: {curve.prop}')
        volume_db = volume_db + np.interp(controls[curve.gp_name], curve.xp, curve.yp)
    return filtered * 10 ** (volume_db / 20)


def render(project, fade_duration, starter_distance, ignition_distance):
    starter, starter_leaf, starter_pcm = load_voice(project, STARTER_EVENT, 'starter')
    ignition, ignition_leaf, ignition_pcm = load_voice(project, IGNITION_EVENT, 'ignition')
    if door._prop_bool(ignition, 'IsLoopingEnabled'):
        raise ValueError('Expected a one-shot ignition WAV')
    controls = {
        'D30KU_T154SND_ENG_MIX': 1.0,
        'D30KU_T154SND_MASTER_CUT': 0.0,
        'D30KU_COCKPIT_DOOR': 0.1,
        'SIMVAR_TURB_ENG_N2_1': 20.0,
    }
    looped = starter_loop(starter, starter_pcm)
    rendered = render_voice(project, starter_leaf, looped, starter_distance, controls)
    onset = COMBUSTION_S * FS
    time_into_fade = (np.arange(len(looped)) - onset) / (FS * fade_duration)
    rendered *= np.cos(np.pi / 2 * np.clip(time_into_fade, 0.0, 1.0))
    ignition_pcm = ignition_pcm[:len(rendered) - onset]
    rendered[onset:onset + len(ignition_pcm)] += render_voice(
        project, ignition_leaf, ignition_pcm, ignition_distance, controls,
    )
    excerpt = rendered[START_S * FS:]
    return door.fade_edges(np.column_stack((excerpt, excerpt))) * PREVIEW_GAIN


def window_levels(pcm):
    window_samples = round(WINDOW_S * FS)
    windows = (pcm.astype(np.float64) / 32768).reshape(-1, window_samples, 2)
    return 10 * np.log10(np.maximum(np.mean(windows ** 2, axis=(1, 2)), 1e-24))


def compare(rendered, fade_duration):
    digest = hashlib.sha256(REFERENCE.read_bytes()).hexdigest()
    if digest != REFERENCE_SHA256:
        raise ValueError(f'Reference hash mismatch: {digest}')
    rate, reference = wavfile.read(REFERENCE)
    if rate != FS or reference.dtype != np.int16 or reference.shape != rendered.shape:
        raise ValueError('Expected a matching stereo PCM16 reference at 48 kHz')
    units = rendered * 32768
    if not np.isfinite(units).all() or np.max(np.abs(units)) >= 32767.5:
        raise ValueError('Offline render contains non-finite samples or clips PCM16')
    pcm = np.rint(units).astype(np.int32)
    error = pcm - reference
    levels, target = window_levels(pcm), window_levels(reference)
    delta = levels - target
    onset_window = round((COMBUSTION_S - START_S) / WINDOW_S)
    transition_end = onset_window + int(np.ceil(fade_duration / WINDOW_S))
    transition_windows = np.arange(onset_window, transition_end)
    other_windows = np.r_[0:onset_window, transition_end:len(delta)]
    # Compare the transition floor with the preceding complete starter loop.
    pre_loop = levels[onset_window - round(2 / WINDOW_S):onset_window]
    transition = levels[transition_windows]
    dip_ok = transition.min() >= pre_loop.min() - TOLERANCE_DB
    print(f'Reference SHA-256: {digest}')
    rms_ok = True
    for label, windows, limit in (
        ('transition', transition_windows, TRANSITION_TOLERANCE_DB),
        ('outside transition', other_windows, TOLERANCE_DB),
    ):
        worst = windows[np.argmax(np.abs(delta[windows]))]
        time_s = START_S + worst * WINDOW_S
        passed = abs(delta[worst]) <= limit
        rms_ok &= passed
        print(f'250 ms RMS {label}: worst {delta[worst]:+.4f} dB at {time_s:.2f} s '
              f'(limit {limit} dB) {"PASS" if passed else "FAIL"}')
    print(f'Transition minimum {transition.min():.2f} dBFS, preceding loop minimum '
          f'{pre_loop.min():.2f} dBFS {"PASS" if dip_ok else "FAIL"}')
    rms_error = np.sqrt(np.mean(error.astype(float) ** 2))
    print(f'PCM16 error versus C: max {np.max(np.abs(error))}, RMS {rms_error:.3f} LSB. '
          f'Render rounding max {np.max(np.abs(pcm - units)):.3f} LSB.')
    return rms_ok and dip_ok


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('project', nargs='?', type=Path, default=ROOT / 'Wwise03-START20')
    args = parser.parse_args()
    try:
        project = door.DoorWwiseProject(args.project)
        fade_duration, starter_distance, ignition_distance = load_stage(project)
        rendered = render(project, fade_duration, starter_distance, ignition_distance)
        passed = compare(rendered, fade_duration)
    except (OSError, ValueError, KeyError, ET.ParseError) as error:
        parser.exit(2, f'START-20: {error}\n')
    return 0 if passed else 1


if __name__ == '__main__':
    raise SystemExit(main())
