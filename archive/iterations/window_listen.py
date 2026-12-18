"""Compare a WINDOW-01 Wwise candidate with the accepted A audition at the captain seat."""

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
from scipy.io import wavfile

import door01_demo as demo
import window01 as window


REFERENCE = demo.ROOT / '.astra/previews/WINDOW-01/WINDOW-01-A.wav'
SIDES = ('left', 'right')
WINDOW_PARAMS = ('D30KU_WINDOW_LEFT', 'D30KU_WINDOW_RIGHT')
SILENCE = 0.5 / 32768  # Below half of one 16-bit PCM step at the reference listening gain.
MASTER_CUT = 'D30KU_T154SND_MASTER_CUT'
TAS = 'D30KU_WINDOW_TAS'
GPU_ACTIVE = 'D30KU_GPU_ACTIVE'


class WindowWwiseProject(demo.DoorWwiseProject):
    def _build_emitters(self):
        emitters = super()._build_emitters()
        for side, param in zip(SIDES, WINDOW_PARAMS):
            event = f'window_{side}'
            full_event = f'Play_D30KU_Tu154M_{event}'
            if full_event not in self.event_targets:
                raise ValueError(f'Missing WWU event {full_event}')
            root = self._find_event_root(event, ())
            if root.tag != 'BlendContainer' or root.get('Name') != f'd30ku_{event}':
                raise ValueError(f'Unexpected WWU target for {full_event}')
            position = self.positions.get(event)
            if position is None:
                raise ValueError(f'Missing Stage XYZ for {event}')
            leaves = []
            self._collect_leaves(root, 0., 0., 0., [], None, 0, leaves)
            if not leaves or any(leaf.spatial_3d != 2 for leaf in leaves):
                raise ValueError(f'Missing positioned Sound leaves for {event}')
            for leaf in leaves:
                if leaf.attenuation_name not in self.attenuations:
                    raise ValueError(f'Missing attenuation for {leaf.name}')
                volume = {curve.gp_name for curve in leaf.rtpcs if curve.prop == 'Volume'}
                if param not in volume or volume.intersection(WINDOW_PARAMS) != {param}:
                    raise ValueError(f'Unexpected window volume control for {leaf.name}')
            emitters[side] = demo.EmitterDef(event, root.get('Name'), position, leaves, 0.)
        return emitters


def state_slice(state):
    a, b = window.STATES[state]
    return slice(round(a * demo.FS), round(b * demo.FS))


def controls_for(timeline, scene, speed):
    controls = demo.make_rtpcs(len(timeline), .1, 'idle_low')
    controls.update(zip(WINDOW_PARAMS, window.motion(timeline)))
    controls[TAS] = np.full_like(timeline, speed)
    controls[GPU_ACTIVE] = np.full_like(timeline, float(scene == 'stand'))
    for key in controls:
        if scene == 'stand' and (key.startswith('SIMVAR_TURB_ENG_') or key.endswith('_INT_G')):
            controls[key] = np.zeros_like(timeline)
        if scene == 'taxi' and (key == 'D30KU_APU_RPM' or key.startswith('D30KU_GPU_')):
            controls[key] = np.zeros_like(timeline)
    return controls


def render_dry(project, keys, listener, controls, n, timeline):
    return sum(project.render_emitter(key, listener, controls, n, timeline) for key in keys)


def reference_gain(dry, reference):
    region = state_slice('closed')
    x, y = dry[region].ravel(), reference[region].ravel()
    gain = float(np.dot(x, y) / np.dot(x, x))
    if not np.isfinite(gain) or gain <= 0 or np.max(np.abs(gain * x - y)) > 2 * SILENCE:
        raise ValueError('Accepted A and the active DOOR-01 sealed cabin disagree')
    return gain


def level(audio):
    return dict(rms_db=round(demo.rms_db(audio), 2), peak_db=round(demo.peak_db(audio), 2),
                silent=bool(np.max(np.abs(audio)) < SILENCE))


def compare_scene(candidate, baseline, reference, scene, keys, speed, n, timeline):
    listener = np.broadcast_to(window.CAPTAIN, (len(timeline), 3))
    old_controls = demo.make_rtpcs(len(timeline), .1, 'idle_low')
    dry_reference = render_dry(baseline, keys, listener, old_controls, n, timeline)
    gain = reference_gain(dry_reference, reference)
    controls = controls_for(timeline, scene, speed)
    dry = render_dry(candidate, keys, listener, controls, n, timeline)
    sides = {side: candidate.render_emitter(side, listener, controls, n, timeline) for side in SIDES}
    raw_mix = dry + window.mechanics(n, window.rms(dry)) + sum(sides.values())
    audio = demo.fade_edges(raw_mix) * gain
    expected, actual = window.measurements(reference), window.measurements(audio)
    delta = {state: {key: round(value - expected[state][key], 2) for key, value in item.items()}
             for state, item in actual.items()}
    gates = {state: {side: level(track[state_slice(state)] * gain) for side, track in sides.items()}
             for state in window.STATES}
    opposite_closed = {'left': ('right',), 'right': ('left',), 'closed': SIDES, 'sealed': SIDES}
    gates_pass = all(gates[state][side]['silent'] for state, closed in opposite_closed.items() for side in closed)
    sealed_difference = {state: level((audio - reference)[state_slice(state)]) for state in ('closed', 'sealed')}
    return audio, gain, dict(reference=expected, candidate=actual, delta_db=delta, window_stems=gates,
                             closed_window_gates_pass=gates_pass, sealed_difference=sealed_difference)


def negative_checks(project, gains):
    n, timeline = demo.make_ctrl_grid(0.5)
    listener = np.broadcast_to(window.CAPTAIN, (len(timeline), 3))
    stand = controls_for(timeline, 'stand', 0.)
    taxi = controls_for(timeline, 'taxi', 12.)
    no_power = {**stand, 'D30KU_APU_RPM': 0., GPU_ACTIVE: 0.}
    cases = (
        ('all_sources_off_tas0', 'stand', no_power, True),
        ('all_sources_off_tas12', 'taxi', {**no_power, TAS: 12.}, False),
        ('gpu_only', 'stand', {**no_power, GPU_ACTIVE: 1.}, False),
        ('master_cut_stand', 'stand', {**stand, MASTER_CUT: 1.}, True),
        ('master_cut_taxi', 'taxi', {**taxi, MASTER_CUT: 1.}, True),
    )
    results = {}
    for label, scene, controls, expect_silence in cases:
        controls = {**controls, **dict.fromkeys(WINDOW_PARAMS, 1.)}
        sides = {side: level(project.render_emitter(side, listener, controls, n, timeline) * gains[scene])
                 for side in SIDES}
        results[label] = dict(expect_silence=expect_silence,
                              passed=all(item['silent'] == expect_silence for item in sides.values()), sides=sides)
    return results


def compare(proj_dir, out):
    n, timeline = demo.make_ctrl_grid(window.DURATION)
    if not REFERENCE.exists() and not REFERENCE.parent.exists():
        window.render(REFERENCE.parent)
    if hashlib.sha256(REFERENCE.read_bytes()).hexdigest() != '5f3d727353683b471907cc4d85d4fcc9f092efd368ad16640a1e79bb2b08a258':
        raise ValueError("Unexpected WINDOW-01 A listening reference")
    rate, pcm = wavfile.read(REFERENCE)
    if rate != demo.FS or pcm.dtype != np.int16 or pcm.shape != (2 * n + demo.FS, 2):
        raise ValueError(f'Unexpected reference WAV format: {REFERENCE}')
    reference = pcm.astype(np.float64) / 32768.
    baseline = demo.DoorWwiseProject(demo.DEFAULT_SPACE02)
    candidate = WindowWwiseProject(proj_dir)
    tracks, metrics, gains = [], {}, {}
    for i, (scene, keys, speed) in enumerate(window.SCENES):
        print(f'Rendering {scene}', flush=True)
        start = i * (n + demo.FS)
        track, gains[scene], metrics[scene] = compare_scene(
            candidate, baseline, reference[start:start + n], scene, keys, speed, n, timeline)
        tracks.append(track)
    candidate_audio = np.concatenate((tracks[0], np.zeros((demo.FS, 2)), tracks[1]))
    negatives = negative_checks(candidate, gains)
    peak = max(np.max(np.abs(candidate_audio)), np.max(np.abs(reference)))
    common_headroom = float(min(1., demo.PEAK_CEIL / peak))
    out.mkdir(parents=True, exist_ok=False)
    stats = {name: demo.save_stereo_wav(out / f'WINDOW-01-{name}.wav', common_headroom * audio)
             for name, audio in (('A-reference', reference), ('Wwise-candidate', candidate_audio))}
    report = dict(project=str(proj_dir), reference_gain_by_scene=gains, wav_common_headroom=common_headroom,
                  listener_m=window.CAPTAIN.tolist(), positions_m={side: candidate.emitters[side].position.tolist()
                                                                   for side in SIDES}, states_s=window.STATES,
                  scenes=metrics, negative_checks=negatives, files=stats,
                  scope='WWU originals and Stage XYZ; rendering uses the DOOR-01 model (linear curves, '
                        'offline stereo panning and LPF; no HPF, Wwise bus rendering or bank playback).')
    (out / 'measurements.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(out / 'measurements.json')
    for scene, values in metrics.items():
        if not values['closed_window_gates_pass']:
            raise ValueError(f"{scene}: window gate leaked")
        if any(state['peak_db'] > -90 for state in values['sealed_difference'].values()):
            raise ValueError(f"{scene}: sealed cabin differs from A by more than one PCM step")
        for state, delta in values['delta_db'].items():
            if abs(delta['rms_db']) > .5 or abs(delta['high_db']) > 2 or abs(delta['lr_db']) > 1.5:
                raise ValueError(f"{scene}/{state}: outside A listening tolerances: {delta}")
    return all(x['passed'] for x in negatives.values())


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('project', type=Path, help='Wwise project with Originals and Stage/sound.xml')
    parser.add_argument('output', type=Path, help='New output directory under .astra')
    args = parser.parse_args()
    destination = args.output.resolve()
    root = demo.ROOT / '.astra'
    if destination == root or not destination.is_relative_to(root) or destination.exists():
        parser.error('Use a new output directory under .astra')
    raise SystemExit(0 if compare(args.project.resolve(), destination) else 1)
