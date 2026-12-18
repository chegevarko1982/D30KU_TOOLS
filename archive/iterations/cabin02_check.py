"""Compare CABIN-02 WWU renders against the approved A/B and WINDOW-02."""

import argparse
import hashlib
from pathlib import Path

import numpy as np
from scipy.io import wavfile

import door01_demo as door


ROOT = Path(__file__).resolve().parent
APPROVED_WAV = ROOT / '.astra' / 'cabin02' / 'CABIN-02-AB.wav'
EMITTERS = ('e1', 'e2', 'e3', 'apu')
MAX_ERROR = 5


def render_emitters(project, xyz, n_samples, ctrl_t, door_value):
    rtpcs = door.make_rtpcs(len(ctrl_t), door_value, 'idle_low')
    return {
        emitter: project.render_emitter(
            emitter, xyz, rtpcs, n_samples, ctrl_t, apply_ramping=False,
        )
        for emitter in EMITTERS
    }


def to_pcm_units(stereo, gain):
    if not np.isfinite(stereo).all():
        raise ValueError('Render contains non-finite samples')
    # Keep a wider integer so the subtraction cannot overflow PCM16.
    return np.rint(stereo * gain * 32768.0).astype(np.int64)


def compare(label, actual, expected):
    error = int(np.max(np.abs(actual - expected)))
    passed = error <= MAX_ERROR
    print(f'{label}: max error {error} PCM16 (limit {MAX_ERROR}) '
          f'{"PASS" if passed else "FAIL"}')
    return passed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('candidate', type=Path, nargs='?', default=ROOT / 'Wwise03-CABIN02')
    args = parser.parse_args()
    if not args.candidate.is_dir():
        parser.error(f'Candidate project directory not found: {args.candidate}')

    baseline = door.DoorWwiseProject(ROOT / 'Wwise03-WINDOW02')
    candidate = door.DoorWwiseProject(args.candidate)

    # Reconstruct the camera path, controls and fades from the approved preview.
    n_samples, ctrl_t = door.make_ctrl_grid(13.0)
    z = np.interp(ctrl_t, [0, 2, 6, 7, 11, 13], [13, 13, 1, 1, -11.5, -11.5])
    xyz = np.column_stack((np.zeros_like(z), np.full_like(z, door.Y_CABIN), z))
    a = door.fade_edges(sum(render_emitters(baseline, xyz, n_samples, ctrl_t, 0.1).values()))
    b = door.fade_edges(sum(render_emitters(candidate, xyz, n_samples, ctrl_t, 0.1).values()))
    gain = min(0.8 / max(np.max(np.abs(a)), np.max(np.abs(b))),
               10 ** ((-21 - door.measure_lufs(a)) / 20))

    if hashlib.sha256(APPROVED_WAV.read_bytes()).hexdigest() != (
        '8c1b7f57f9c78e46939104b4832da99c302f9448d0c3678d7516bc571d52f9af'
    ):
        raise ValueError('CABIN-02 approved A/B reference hash mismatch')
    rate, approved = wavfile.read(APPROVED_WAV)
    b_start = n_samples + door.FS
    if rate != door.FS or approved.dtype != np.int16 or approved.shape != (b_start + n_samples, 2):
        raise ValueError(f'Unexpected format or duration in {APPROVED_WAV}')
    if np.any(approved[n_samples:b_start]):
        raise ValueError(f'Expected one second of silence between A and B in {APPROVED_WAV}')
    print(f'Preview shared gain: {gain:.9f}')
    results = [
        compare('A / WINDOW-02', to_pcm_units(a, gain), approved[:n_samples]),
        compare('B / CABIN-02', to_pcm_units(b, gain), approved[b_start:]),
    ]

    n_samples, ctrl_t = door.make_ctrl_grid(3.0)
    xyz = np.tile([0.0, door.Y_CABIN, door.Z_CAPTAIN], (len(ctrl_t), 1))
    for state, door_value in (('closed', 0.1), ('open', 1.0)):
        old = render_emitters(baseline, xyz, n_samples, ctrl_t, door_value)
        new = render_emitters(candidate, xyz, n_samples, ctrl_t, door_value)
        old['mix'] = sum(old.values())
        new['mix'] = sum(new.values())
        for emitter in old:
            results.append(compare(f'Captain {state} / {emitter}',
                                   to_pcm_units(new[emitter], gain),
                                   to_pcm_units(old[emitter], gain)))

    return 0 if all(results) else 1


if __name__ == '__main__':
    raise SystemExit(main())
