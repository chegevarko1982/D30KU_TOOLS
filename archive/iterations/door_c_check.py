"""Verify the accepted door variant C against the authored Wwise WWU offline."""

import argparse
from pathlib import Path

import numpy as np
from scipy.io import wavfile

import door01_demo as demo


ROOT = Path(__file__).resolve().parent
REFERENCES = ROOT / ".astra" / "door-dip"
MODES = ("apu", "idle_low", "mid")
LEVEL_TOLERANCE_DB = 1e-4
PCM_TOLERANCE_LSB = 1


def render(project, z, t, n, mode):
    xyz = np.column_stack((np.zeros_like(z), np.full_like(z, demo.Y_CABIN), z))
    controls = demo.make_rtpcs(len(t), 1, "idle_low" if mode == "apu" else mode)
    if mode == "apu":
        controls["D30KU_APU_CYCLE_MIX"] = np.zeros_like(t)
        return project.render_emitter("apu", xyz, controls, n, t, False)
    return sum(
        project.render_emitter(key, xyz, controls, n, t, False)
        for key in ("e1", "e2", "e3")
    )


def check_levels(project, full):
    reference = np.loadtxt(REFERENCES / "C-levels.csv", delimiter=",")
    if reference.shape != (141, 4) or not np.isfinite(reference).all():
        raise ValueError("Invalid C-levels.csv grid")
    if not np.all(np.diff(reference[:, 0]) < 0):
        raise ValueError("C-levels.csv Z must decrease from flight engineer to tail")
    if not full:
        anchor_rows = np.flatnonzero(np.isin(reference[:, 0], [demo.Z_DOOR, 16.9]))
        rows = np.unique(np.r_[np.arange(0, len(reference), 15), anchor_rows, len(reference) - 1])
        reference = reference[rows]

    n, t = demo.make_ctrl_grid(0.95)
    for column, mode in enumerate(MODES, start=1):
        actual = np.array([
            demo.rms_db(render(project, np.full_like(t, z), t, n, mode))
            for z in reference[:, 0]
        ])
        np.testing.assert_allclose(
            actual, reference[:, column], rtol=0, atol=LEVEL_TOLERANCE_DB, err_msg=mode
        )
        if not np.all(np.diff(actual) > 0):
            raise AssertionError(f"{mode}: RMS must increase from flight engineer to tail")
        print(
            f"{mode}: {len(actual)} points, max difference "
            f"{np.max(np.abs(actual - reference[:, column])):.6f} dB",
            flush=True,
        )


def read_audition(path):
    fs, pcm = wavfile.read(path)
    if fs != demo.FS or pcm.dtype != np.int16 or pcm.shape != (49 * demo.FS, 2):
        raise ValueError(f"{path.name}: expected 49 s of stereo PCM16 at {demo.FS} Hz")
    if np.any(pcm[24 * fs:25 * fs]):
        raise ValueError(f"{path.name}: expected a silent one-second pause")
    return pcm[25 * fs:]


def check_wavs(project, baseline):
    n, t = demo.make_ctrl_grid(24)
    z = np.interp(t, [0, 2, 4, 6, 8, 22, 24], [demo.Z_FE, demo.Z_FE, demo.Z_DOOR,
                                                16.9, 15, demo.Z_REAR, demo.Z_REAR])
    for mode, name in (("apu", "apu-AC.wav"), ("idle_low", "idle_low-BC.wav")):
        if mode == "apu":
            first = demo.fade_edges(render(baseline, z, t, n, mode))
        else:
            # Recover B from the original audition using its recorded shared gain.
            first = read_audition(REFERENCES / "MOTOR06-door-AB.wav").astype(float) / 32767 / 0.144543977
        second = demo.fade_edges(render(project, z, t, n, mode))
        gain = min(
            0.8 / max(np.max(np.abs(first)), np.max(np.abs(second))),
            10 ** ((-22 - demo.measure_lufs(first)) / 20),
        )
        actual = np.rint(second * gain * 32767).astype(np.int32)
        expected = read_audition(REFERENCES / name)
        max_error = int(np.max(np.abs(actual - expected)))
        if max_error > PCM_TOLERANCE_LSB:
            raise AssertionError(f"{name}: max C error {max_error} PCM LSB (shared gain {gain:.12g})")
        print(f"{name}: max C error {max_error} PCM LSB (shared gain {gain:.12g})", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--full", action="store_true", help="check all 141 RMS points per mode")
    args = parser.parse_args()
    project = demo.DoorWwiseProject(ROOT / "Wwise03-DOOR02")
    check_levels(project, args.full)
    check_wavs(project, demo.DoorWwiseProject(ROOT / "Wwise03-MOTOR06"))


if __name__ == "__main__":
    main()
