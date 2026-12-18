"""Reproduce the original DOOR-01 audition or the promoted +3 dB path walk."""
import argparse
import numpy as np

import accel02_demo as accel
import door01_check as check
import door01_demo as demo


ENGINES = ("e1", "e2", "e3")
POWER = ("gpu", "apu")
OUT = demo.DEFAULT_OUT / "DOOR-01-listening-check.wav"
POWER_OUT = demo.DEFAULT_OUT / "DOOR-01-power-detail.wav"


def scene(project, seconds, sources, z, door, *, runup=False):
    n, t = demo.make_ctrl_grid(seconds)
    xyz = np.column_stack((np.zeros_like(t), np.full_like(t, demo.Y_CABIN), z(t)))
    controls = demo.make_rtpcs(len(t), door(t))
    if runup:
        controls.update(accel.make_rtpc_dict(*accel.build_async_trajectories(t), len(t)))
    mix = np.zeros((n, 2))
    for key in sources:
        print(f"Rendering {seconds}s {key}", flush=True)
        mix += project.render_emitter(key, xyz, controls, n, t, apply_ramping=True)
    return demo.fade_edges(mix)


def fixed(z):
    return lambda t: np.full_like(t, z)


def door_cycle(t):
    # Hold the handle at the end of its dead zone between transitions.
    return 0.1 + 0.9 * (demo.smoothstep((t - 3) / 2) - demo.smoothstep((t - 8) / 2))


def walk(t):
    return (demo.Z_FE + (demo.Z_FWD - demo.Z_FE) * demo.smoothstep((t - 8) / 3)
            + (demo.Z_REAR - demo.Z_FWD) * demo.smoothstep((t - 11) / 13))


def walk_door(t):
    return 0.1 + 0.9 * (demo.smoothstep((t - 3) / 2) - demo.smoothstep((t - 27) / 2))


def measure(audio):
    for name, start, end in (
        ("idle", 0.5, 1.8), ("takeoff", 22, 25.5),
        ("FE power closed", 27.5, 30), ("FE power open", 32.5, 35),
        ("FE engines closed", 40.5, 43), ("FE engines open", 45.5, 48),
        ("rear open", 64.5, 67), ("rear closed", 69.5, 71.8),
        ("forward power closed", 73.5, 76), ("forward power open", 78.5, 81),
    ):
        segment = audio[round(start * demo.FS):round(end * demo.FS)]
        high = demo.band_rms_db(segment, 1800, 8000)
        low = demo.band_rms_db(segment, 60, 500)
        print(f"{name:22s} RMS {demo.rms_db(segment):6.2f} dBFS   HF/LF {high-low:6.2f} dB")


def power_detail(pcm):
    """Isolate the two quiet scenes with the same additional gain for both seats."""
    fs = demo.FS
    pair = np.concatenate((pcm[27*fs:40*fs], pcm[73*fs:85*fs])).astype(float) / 32768
    gain = min(10 ** ((demo.TARGET_LUFS - demo.measure_lufs(pair)) / 20),
               demo.PEAK_CEIL / np.max(np.abs(pair)))
    print(f"Power detail gain {demo.db(gain):.2f} dB")
    print(demo.save_stereo_wav(POWER_OUT, pair * gain))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--path-walk", action="store_true", help="Render the archived +3 dB passage through the cabin")
    args = parser.parse_args()
    report = check.CheckReport()
    check.check_bank_files(check.ACTIVE_DIR / "Stage", "Stage", report)
    check.check_bank_files(check.DEV_AUDIO_DIR, "DEV", report, current=True)
    if not report.ok:
        raise RuntimeError(report.errors)
    if args.path_walk:
        project = demo.DoorWwiseProject(check.ROLLBACK_PATH, fallback_proj_dir=check.ACTIVE_DIR)
        audio = scene(project, 32, ENGINES, walk, walk_door)
        gain = min(10 ** ((demo.TARGET_LUFS - demo.measure_lufs(audio)) / 20),
                   demo.PEAK_CEIL / np.max(np.abs(audio)))
        print(demo.save_stereo_wav(demo.DEFAULT_OUT / "DOOR-01-path-walk.wav", audio * gain))
        return
    project = demo.DoorWwiseProject(check.ROLLBACK_DOOR01, fallback_proj_dir=check.ACTIVE_DIR)
    gap = np.zeros((demo.FS, 2))
    mix = np.concatenate([
        scene(project, 26, ENGINES, fixed(demo.Z_FE), fixed(-0.8), runup=True),
        gap, scene(project, 12, POWER, fixed(demo.Z_FE), door_cycle),
        gap, scene(project, 32, ENGINES, walk, walk_door),
        gap, scene(project, 12, POWER, fixed(demo.Z_FWD), door_cycle),
    ])
    # No per-scene normalization, compressor or limiter.
    gain = min(10 ** ((demo.TARGET_LUFS - demo.measure_lufs(mix)) / 20),
               demo.PEAK_CEIL / np.max(np.abs(mix)))
    print(f"Common gain {demo.db(gain):.2f} dB")
    print(demo.save_stereo_wav(OUT, mix * gain))
    sr, pcm = demo.wavfile.read(OUT)
    assert sr == demo.FS and pcm.shape == (85 * sr, 2)
    measure(pcm.astype(float) / 32768)
    power_detail(pcm)


if __name__ == "__main__":
    main()
