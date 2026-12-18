"""Offline DOOR-01 listening tests at fixed seats. Never write Wwise, DEV or SDK files."""
import argparse
import copy
from pathlib import Path

import numpy as np

import door01_check as check
import door01_demo as demo


# Extra dB on the open path only, relative to the accepted A mix. These are
# fixed-seat listening probes, not distance curves for a deployable bank.
PROBES = {
    "A": {},
    "B": {"body": 3, "air": 5, "apu": 11, "gpu": 3},
    "C": {"body": 6, "air": 10, "apu": 17, "gpu": 6},
}
FS = demo.FS
N, T = demo.make_ctrl_grid(9)
DOOR = 0.1 + 0.9 * (demo.smoothstep(T - 2) - demo.smoothstep(T - 6))
BASE = check.ROOT / "Long2x-Rollback/Wwise03-R1B-Long2x-DOOR01"


def verify_path(project_dir):
    """Re-render the three approved scenes directly from the project, without probe offsets."""
    project = demo.DoorWwiseProject(project_dir, fallback_proj_dir=check.ACTIVE_DIR)
    sample = demo.DEFAULT_OUT / "DOOR-01-plus3dB-path.wav"
    assert check.sha256_file(sample) == "77ab4c6b9198932166141b592df033226a7838c8e893f87f3c1ef37bccdff93f"
    sr, pcm = demo.wavfile.read(sample)
    assert sr == FS and pcm.shape == (29 * FS, 2)
    for start, z, keys in [(0, demo.Z_FE, ("e1", "e2", "e3")), (10, demo.Z_FE, ("apu", "gpu")),
                           (20, demo.Z_FWD, ("apu", "gpu"))]:
        xyz = np.tile([0, demo.Y_CABIN, z], (len(T), 1))
        def render(position):
            rtpcs = demo.make_rtpcs(len(T), position)
            return sum(project.render_emitter(k, xyz, rtpcs, N, T) for k in keys)
        closed = render(0.1)
        gain = 10 ** ((-24 - demo.measure_lufs(closed)) / 20)
        audio = render(DOOR)
        hold = slice(4*FS, 6*FS)
        output = np.rint(demo.fade_edges(audio) * gain * 32768)
        # Reordering branch trim and attenuation may round a half-LSB differently.
        error = np.abs(output - pcm[start*FS:(start+9)*FS])
        assert error.max() <= 1 and np.count_nonzero(error) <= 2
        print(f"PASS {start}s: {np.count_nonzero(error)} PCM values off by 1 LSB, "
              f"{demo.rms_db(audio[hold])-demo.rms_db(closed[hold]):+.3f} dB")


def audition(base, label, z, keys, paths, *, plus3=False):
    xyz = np.tile([0, demo.Y_CABIN, z], (len(T), 1))
    project = copy.deepcopy(base)
    initial = {name: att.vol_yp.copy() for name, att in project.attenuations.items()
               if "_open_45m" in name and att.vol_yp is not None}

    def render(position):
        controls = demo.make_rtpcs(len(T), position)
        return sum(project.render_emitter(k, xyz, controls, N, T, apply_ramping=True) for k in keys)

    reference = render(0.1)
    if plus3:
        return compare_three_db(label, paths, initial, project, render, reference)
    segments = []
    for variant, offsets in PROBES.items():
        for name, curve in initial.items():
            path = next((p for p in paths if f"_{p}_open_45m" in name), None)
            project.attenuations[name].vol_yp = curve + offsets.get(path, 0)
        signal = render(DOOR)
        # Compare exactly the same samples and phases with the door held shut.
        hold = slice(4 * FS, 6 * FS)
        change = demo.rms_db(signal[hold]) - demo.rms_db(reference[hold])
        delta = np.max(np.abs(signal[:2*FS] - reference[:2*FS]))
        assert delta < 1e-8, (variant, delta)
        assert np.max(np.abs(signal[8*FS:] - reference[8*FS:])) < 1e-7
        print(f"{label} {variant}: open {change:+.2f} dB, closed max error {delta:.3g}", flush=True)
        if segments:
            segments.append(np.zeros((FS, 2)))
        segments.append(demo.fade_edges(signal))

    combined = np.concatenate(segments)
    gain = min(10 ** ((demo.TARGET_LUFS - demo.measure_lufs(combined)) / 20),
               demo.PEAK_CEIL / np.max(np.abs(combined)))
    output = demo.DEFAULT_OUT / f"DOOR-01-ABC-{label}.wav"
    print(demo.save_stereo_wav(output, combined * gain), flush=True)
    sr, audio = demo.wavfile.read(output)
    assert sr == FS and audio.shape == (29 * FS, 2)
    for start in (10, 20):
        assert np.array_equal(audio[:2*FS], audio[start*FS:(start+2)*FS])
        assert np.array_equal(audio[8*FS:9*FS], audio[(start+8)*FS:(start+9)*FS])


def compare_three_db(label, paths, initial, project, render, reference):
    """Compare +3 dB on the transmitted signal with +3 dB on the measured mix."""
    hold = slice(4 * FS, 6 * FS)
    original = render(DOOR)

    def render_offset(offset_db):
        for name, curve in initial.items():
            if any(f"_{p}_open_45m" in name for p in paths):
                project.attenuations[name].vol_yp = curve + offset_db
        return render(DOOR)

    louder = render_offset(3.0)

    # Isolate the open branch from two phase-identical renders. Leave the local
    # source and the fading closed branch alone, including during the transition.
    factor = 10 ** (3 / 20)
    transmitted = (louder - original) / (factor - 1)
    other = original - transmitted
    x, y = transmitted[hold], other[hold]
    a = np.mean(x * x)
    b = np.mean(x * y)
    c = np.mean(y * y) - factor**2 * np.mean(reference[hold] ** 2)
    assert a > 0 and b*b > a*c, "Unreachable mix level"
    scale = (np.sqrt(b*b - a*c) - b) / a
    assert scale > 0
    matched = render_offset(demo.db(scale))
    np.testing.assert_allclose(matched, other + scale * transmitted, atol=1e-8)
    print(f"{label}: +3 dB mix needs {demo.db(scale):+.2f} dB on the transmitted path")

    # Use one playback level for both versions of this scene.
    gain = min(10 ** ((-24 - demo.measure_lufs(reference)) / 20),
               demo.PEAK_CEIL / max(np.max(np.abs(s)) for s in (louder, matched)))
    closed = np.rint(demo.fade_edges(reference) * gain * 32768)
    scenes = []
    for tag, signal in (("A", original), ("path", louder), ("mix", matched)):
        scene = demo.fade_edges(signal) * gain
        pcm = np.rint(scene * 32768)
        assert np.array_equal(pcm[:2*FS], closed[:2*FS])
        assert np.array_equal(pcm[8*FS:], closed[8*FS:])
        delta = demo.rms_db(pcm[hold]) - demo.rms_db(closed[hold])
        print(f"{label} {tag}: open vs closed {delta:+.3f} dB", flush=True)
        if tag == "mix":
            assert abs(delta - 3) < 0.001
        elif tag == "path" and label == "engines-FE":
            assert abs(demo.rms_db(signal[hold]) - demo.rms_db(original[hold]) - 3) < 0.001
        if tag != "A":
            scenes.append(scene)
    return scenes


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--plus3", action="store_true", help="Render the two +3 dB fixed-seat previews")
    mode.add_argument("--verify-path", type=Path, nargs="?", const=check.ROLLBACK_PATH,
                      help="Compare project audio against the approved path preview")
    args = parser.parse_args()
    if not __debug__:
        raise RuntimeError("Assertions required")
    if args.verify_path:
        verify_path(args.verify_path)
        raise SystemExit(0)
    report = check.CheckReport()
    check.check_bank_files(check.ACTIVE_DIR / "Stage", "Stage", report)
    check.check_bank_files(check.DEV_AUDIO_DIR, "DEV", report, current=True)
    if not report.ok:
        raise RuntimeError(report.errors)
    # Keep historical probes relative to A after promotion. Never add +3 dB twice.
    base = demo.DoorWwiseProject(BASE, fallback_proj_dir=check.ACTIVE_DIR)
    scenes = [
        audition(base, "engines-FE", demo.Z_FE, ("e1", "e2", "e3"), ("air", "body"), plus3=args.plus3),
        audition(base, "power-FE", demo.Z_FE, ("apu", "gpu"), ("apu",), plus3=args.plus3),
        audition(base, "power-cabin", demo.Z_FWD, ("apu", "gpu"), ("gpu",), plus3=args.plus3),
    ]
    if args.plus3:
        gap = np.zeros((FS, 2))
        for tag, (engines, power, cabin) in zip(("path", "mix"), zip(*scenes)):
            audio = np.concatenate((engines, gap, power, gap, cabin))
            output = demo.DEFAULT_OUT / f"DOOR-01-plus3dB-{tag}.wav"
            print(demo.save_stereo_wav(output, audio))
