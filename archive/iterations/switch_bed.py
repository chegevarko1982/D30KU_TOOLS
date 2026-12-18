"""Render the steady APU bed for the SWITCH-01 offline comparison."""

import operator

import numpy as np

import door01_demo as demo
from window_listen import WINDOW_PARAMS, WindowWwiseProject


PROJECT = demo.ROOT / 'Wwise03-WINDOW01'
ENGINEER_SEAT_M = (0.0, demo.Y_CABIN, demo.Z_FE)
APU_RPM_PERCENT = 100.0


def render_bed(n: int) -> tuple[np.ndarray, dict]:
    """Return n stereo samples at 48 kHz and JSON-serializable render metadata."""
    n = operator.index(n)
    if n < 1:
        raise ValueError('n must be a positive sample count')

    project = WindowWwiseProject(PROJECT)
    _, control_time = demo.make_ctrl_grid(n / demo.FS)
    listener = np.broadcast_to(ENGINEER_SEAT_M, (len(control_time), 3))
    controls = {
        'D30KU_APU_RPM': APU_RPM_PERCENT,
        'D30KU_COCKPIT_DOOR': 0.0,
        **dict.fromkeys(WINDOW_PARAMS, 0.0),
    }
    audio = project.render_emitter('apu', listener, controls, n, control_time, apply_ramping=False)
    rms = float(np.sqrt(np.mean(np.square(audio))))
    if not np.isfinite(rms) or rms <= 0.0:
        raise ValueError('The APU bed must contain finite, nonzero audio')

    emitter = project.emitters['apu']
    metadata = {
        'sample_rate_hz': demo.FS,
        'sample_count': n,
        'project': PROJECT.name,
        'event': emitter.event_name,
        'emitter_xyz_m': emitter.position.tolist(),
        'listener_xyz_m': list(ENGINEER_SEAT_M),
        'listener_reference': 'DOOR-01 calibrated flight engineer seat in Stage sound axes',
        'camera_initial_xyz_m': [0.478, 0.028, -1.194],
        'camera_initial_pbh_deg': [0.2, 0.0, 90.0],
        'controls': controls,
        'rms_before_normalization': rms,
        'approximations': [
            'DOOR-01 listener position and aircraft-axis stereo panning. Camera heading is not applied.',
            'Offline Wwise approximation uses WWU RTPC, attenuation, spread and low-pass curves.',
            'Steady interior APU alone. Closed windows contribute no separate aperture stem.',
            'MSFS audio output and absolute playback level are not modeled.',
        ],
    }
    return audio / rms, metadata
