"""SPACE-03 rear window experiment. Read current Wwise source; modify curves in memory only."""

import copy
import hashlib
from pathlib import Path

import numpy as np
from scipy.io import wavfile

import door01_demo as d

ROOT = Path(__file__).resolve().parent
OUT = ROOT / ".astra/space03"
P = ROOT / "Wwise03-DOOR02"
FS = d.FS
LIMIT = 3.67
SEATS = [-1.4, 0, 1.4]


def tune(project, boost, spread):
    proj = copy.copy(project)
    proj.attenuations = copy.deepcopy(project.attenuations)
    names = {
        leaf.attenuation_name for k in ("e1", "e3") for leaf in proj.emitters[k].leaves
    }
    assert len(names) == 4 and all("eng13_" in s for s in names)
    for name in names:
        a = proj.attenuations[name]
        for key, delta in [("vol", boost), ("spread", -spread)]:
            x = getattr(a, key + "_xp")
            y = getattr(a, key + "_yp")
            grid = np.unique(np.r_[x, np.linspace(2.65, LIMIT, 13)])
            near = np.clip((LIMIT - grid) / (LIMIT - 2.65), 0, 1)
            weight = near + near**2 - near**3
            vals = np.interp(grid, x, y) + delta * weight
            if key == "spread":
                assert np.min(vals) >= 0
            setattr(a, key + "_xp", grid)
            setattr(a, key + "_yp", vals)
            dist = np.linspace(LIMIT, 45, 2049)
            assert np.allclose(
                np.interp(dist, grid, vals), np.interp(dist, x, y), atol=1e-8, rtol=0
            )
    return proj


def render(p, xyz, t, n, door, mode):
    controls = d.make_rtpcs(len(t), door, mode)
    return sum(
        p.render_emitter(k, xyz, controls, n, t, False) for k in ("e1", "e2", "e3")
    )


def balance(y):
    return [d.rms_db(y[:, 0]) - d.rms_db(y[:, 1]), d.rms_db(y)]


def sweep(p):
    n, t = d.make_ctrl_grid(12)
    # face forward. aisle, left, aisle, right, aisle
    x = np.zeros_like(t)
    for start, side in [(1, -1), (6.5, 1)]:
        x += (
            side
            * 1.4
            * (
                d.smoothstep((t - start) / 1.15)
                - d.smoothstep((t - start - 3.1) / 1.15)
            )
        )
    xyz = np.column_stack([x, np.full_like(t, d.Y_CABIN), np.full_like(t, d.Z_REAR)])
    return d.fade_edges(render(p, xyz, t, n, 1, "mid"))


def levels(projects):
    n, t = d.make_ctrl_grid(1.05)
    for mode in ("mid", "idle_low"):
        for door in (1, 0):
            result = []
            for p in projects:
                row = []
                for x in SEATS:
                    xyz = np.tile([x, d.Y_CABIN, d.Z_REAR], (len(t), 1))
                    row.append(balance(render(p, xyz, t, n, door, mode)))
                result.append(row)
            values = np.array(result)
            assert np.allclose(values[:, 1], values[0, 1], atol=1e-7)
            print(mode, door, "L-R at left/right, window gain vs A")
            print(
                np.column_stack(
                    [
                        values[:, 0, 0],
                        values[:, 2, 0],
                        values[:, 0, 1] - values[0, 0, 1],
                        values[:, 2, 1] - values[0, 2, 1],
                    ]
                ).round(2)
            )


def save(name, y):
    path = OUT / f"SPACE03-{name}.wav"
    wavfile.write(path, FS, y)
    assert np.array_equal(wavfile.read(path)[1], y)
    print(name, len(y) / FS, hashlib.sha256(path.read_bytes()).hexdigest()[:12])


def main():
    OUT.mkdir(exist_ok=True, parents=True)
    snapshot = OUT / "before-C"
    p = d.DoorWwiseProject(snapshot, P) if snapshot.is_dir() else d.DoorWwiseProject(P)
    projects = [p, tune(p, 4, 18), tune(p, 6, 26)]
    # Every axial position in the accepted open-door test stays outside the modified radius.
    line = np.loadtxt(ROOT / ".astra/door-dip/C-levels.csv", delimiter=",")
    assert line.shape == (141, 4)
    xyz = np.column_stack([np.zeros(141), np.full(141, d.Y_CABIN), line[:, 0]])
    for e in ("e1", "e3"):
        assert np.min(np.linalg.norm(xyz - p.emitters[e].position, axis=1)) >= LIMIT
    levels(projects)
    mixes = np.stack([sweep(q) for q in projects])
    assert np.isfinite(mixes).all()
    scale = 0.84 / np.max(np.abs(mixes))
    audio = np.rint(mixes * scale * 32767).astype("<i2")
    for name, y in zip("ABC", audio, strict=True):
        assert np.array_equal(audio[0, :FS], y[:FS])
        save(name, y)
        for start, end in [(2.2, 4), (7.7, 9.5)]:
            v = y[round(start * FS) : round(end * FS)].astype(float) / 32768
            print("window L-R/RMS", np.round(balance(v), 2))
    save("ABC", np.vstack(audio))
    print("common trim", 20 * np.log10(scale))


if __name__ == "__main__":
    main()
