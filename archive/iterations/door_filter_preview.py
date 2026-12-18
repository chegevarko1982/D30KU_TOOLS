"""Reproduce the closed-door preview or verify a Wwise project against both accepted WAVs."""
import argparse
import copy
from pathlib import Path

import numpy as np
from scipy.signal import welch

import door01_check as check
import door01_demo as demo
from door01_contrast import DOOR, FS, N, T


REFERENCE = demo.DEFAULT_OUT / "DOOR-01-plus3dB-path.wav"
SCENES = [
    ("engines-FE", demo.Z_FE, ("e1", "e2", "e3")),
    ("power-FE", demo.Z_FE, ("apu", "gpu")),
    ("power-cabin", demo.Z_FWD, ("apu", "gpu")),
]


def filter_closed(project, z, levels=(53, 55, 54)):
    """Fixed seats only. Leave body, local sources and all open branches intact."""
    engine, apu, gpu = levels
    settings = ({"eng13_air": engine, "eng2_air": engine, "apu": apu}
                if z == demo.Z_FE else {"gpu": gpu})
    for group, value in settings.items():
        att = project.attenuations[f"d30ku_inside_{group}_closed_45m"]
        att.lpf_yp = np.full_like(att.lpf_yp, value, dtype=float)


def bands(stereo):
    f, p = welch(stereo[FS//4:2*FS], fs=FS, nperseg=16384, axis=0)
    return 10 * np.log10([p[(f >= lo) & (f < hi)].sum()
                          for lo, hi in [(60, 250), (1000, 4000), (1800, 8000)]])


def join(parts):
    gap = np.zeros((FS, 2))
    return np.concatenate([piece for part in parts for piece in (part, gap)][:-1])


def main():
    if not __debug__:
        raise RuntimeError("Assertions required")
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--verify", nargs="?", type=Path, const=check.ACTIVE_DIR,
                      help="Read actual LPF curves and compare PCM without rewriting the approved audio")
    mode.add_argument("--out", type=Path, help="Render listening copies in a new directory")
    parser.add_argument("--lpf", type=int, nargs=3, metavar=("ENGINE", "APU", "GPU"),
                        help="Experimental closed-door LPF values at fixed seats (requires --out)")
    args = parser.parse_args()
    if args.lpf and (not args.out or not all(0 <= v <= 100 for v in args.lpf)):
        parser.error("--lpf requires --out and three values in 0..100")
    if args.out:
        args.out.mkdir(parents=True, exist_ok=False)
    report = check.CheckReport()
    if args.verify is None or args.verify.resolve() == check.ACTIVE_DIR.resolve():
        check.check_bank_files(check.ACTIVE_DIR / "Stage", "Stage", report)
        check.check_bank_files(check.DEV_AUDIO_DIR, "DEV", report, current=True)
    if not report.ok:
        raise RuntimeError(report.errors)
    assert check.sha256_file(REFERENCE) == "77ab4c6b9198932166141b592df033226a7838c8e893f87f3c1ef37bccdff93f"
    sr, reference = demo.wavfile.read(REFERENCE)
    assert sr == FS and reference.shape == (29*FS, 2)
    base = demo.DoorWwiseProject(check.ROLLBACK_PATH, fallback_proj_dir=check.ACTIVE_DIR)
    actual = demo.DoorWwiseProject(args.verify) if args.verify else None
    filtered, pairs = [], []
    for i, (label, z, keys) in enumerate(SCENES):
        project = actual or copy.deepcopy(base)
        if actual is None:
            filter_closed(project, z, args.lpf or (53, 55, 54))
        xyz = np.tile([0, demo.Y_CABIN, z], (len(T), 1))

        def render(source, position):
            controls = demo.make_rtpcs(len(T), position)
            return sum(source.render_emitter(k, xyz, controls, N, T) for k in keys)

        # Reuse the reference playback gain. No normalization between A and B.
        gain = 10 ** ((-24 - demo.measure_lufs(render(base, 0.1))) / 20)
        old_pcm = reference[i*10*FS:(i*10+9)*FS]
        old = old_pcm.astype(float) / 32768
        new = demo.fade_edges(render(project, DOOR)) * gain
        new_pcm = np.rint(new * 32768)
        steady = slice(4*FS, 6*FS)
        error = np.abs(new_pcm[steady] - old_pcm[steady])
        assert error.max() <= 1 and np.count_nonzero(error) <= 2
        delta = bands(new) - bands(old)
        assert abs(delta[0]) < 0.5
        if z == demo.Z_FWD:
            # The local APU dominates the upper bands. Check the transmitted
            # GPU independently rather than suppressing the APU to pass a mix test.
            controls = demo.make_rtpcs(len(T), DOOR)
            def gpu(source):
                return source.render_emitter("gpu", xyz, controls, N, T)
            isolated = bands(gpu(project)) - bands(gpu(base))
            print("Isolated cabin GPU dB", np.round(isolated, 3))
            if not args.lpf:
                assert abs(isolated[0]) < 0.5 and isolated[1] < -10
        elif not args.lpf:
            assert delta[1] < -1
        print(label, "closed dB (60-250, 1k-4k, 1.8k-8k)", np.round(delta, 3),
              "open PCM mismatches", np.count_nonzero(error), flush=True)
        filtered.append(new)
        pairs.extend((old, new))
    hashes = {
        "closed": "48edaa00e3fdc903332738c971dce239322494f3e695baf51fa4c6f5fa9ad721",
        "AB": "8c1efc3ce9942f7ba0ceaf8d86a65432aae92b1d05d32c911b79b3abed650af9",
    }
    for name, parts in (("closed", filtered), ("AB", pairs)):
        path = (args.out or demo.DEFAULT_OUT) / f"DOOR-filter-{name}.wav"
        audio = join(parts)
        if actual is None:
            result = demo.save_stereo_wav(path, audio)
            print(result)
            if args.out and not args.lpf:
                assert result["sha256"] == hashes[name]
        else:
            assert check.sha256_file(path) == hashes[name]
            sr, accepted = demo.wavfile.read(path)
            assert sr == FS
            np.testing.assert_array_equal(np.rint(audio * 32768), accepted)
            print(f"PASS {name}: identical PCM ({len(audio)} frames)")


if __name__ == "__main__":
    main()
