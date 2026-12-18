"""AIR-03 offline audition. A = current, B = Neon, C = Hydrogen."""

import hashlib
import json
from pathlib import Path

import numpy as np
from scipy.io import wavfile
from scipy.ndimage import map_coordinates

import air02_check as ref

OUT = Path(__file__).parent / ".astra/air03"
PROJECT = ref.ROOT / "Wwise03-DOOR02"
K = np.array([40, 80, 120, 150, 200, 227.143, 250, 300, 350, 400, 450])
BASE = np.interp(K, [40, 150, 300, 450], [0, 0.35, 0.60, 0.75])
FS = 48000


def check(arr):
    assert arr.shape == (3, len(K)) and np.max(abs(arr)) <= 4 and not arr[:, 5].any()
    # Minimum continuous slope per interval is at its upper end.
    slope = (
        np.diff(arr) / np.diff(K)
        + 20 / np.log(10) * np.diff(BASE) / np.diff(K) / BASE[1:]
    )
    print("min analytic dB/kt", slope.min(axis=1).round(6))
    return slope


def read_controls():
    pos, controls, _ = ref.stage_source(PROJECT)
    parent, children = ref.event_parent(PROJECT)
    for name in ref.BANDS:
        obj = children[name]
        link = ref.reference(obj, "Attenuation")
        att = ref.only(
            ref.work_unit_objects(
                PROJECT,
                "Attenuations",
                "Attenuation",
                ID=link.get("ID"),
                Name=link.get("Name"),
            ),
            name,
        )
        gains = float(ref._prop_text(obj, "Volume", 0)) + np.interp(
            np.linalg.norm(ref.SEATS - pos, axis=1),
            *ref.attenuation_curve(att, "VolumeDry"),
        )
        print(name, gains.round(2))
        assert abs(gains[0] + 30) < 0.01
    ref.parent_values(PROJECT, parent, controls)
    result = {}
    for rtpc in parent.findall("./ObjectLists//RTPC"):
        if ref.reference(rtpc, "ControlInput").get("Name") == controls[0]:
            result[ref._prop_text(rtpc, "PropertyName")] = ref.curve_points(
                rtpc.findall(".//PointList/Point"), "TAS"
            )
    return result


def audio():
    result = []
    for stem, h in zip(ref.BANDS, ["7a61cc4cce7b", "7c8fd5e38ac1", "418f9dd7b6fb"]):
        path = PROJECT / "Originals/SFX" / (stem + ".wav")
        assert hashlib.sha256(path.read_bytes()).hexdigest().startswith(h)
        r, y = wavfile.read(path)
        assert r == FS and y.shape == (473117, 2)
        result.append(y / 32768.0)
    return np.array(result)


def save(label, x):
    assert np.max(abs(x)) < 1
    f = OUT / ("AIR03-" + label + ".wav")
    q = np.rint(x * 32767).astype("<i2")
    wavfile.write(f, FS, q)
    assert np.array_equal(wavfile.read(f)[1], q)
    print(label, len(x) / FS, hashlib.sha256(f.read_bytes()).hexdigest()[:12])


def render(variants, *, verify_only=False):
    ctrl = read_controls()
    bands = audio()
    # Check full-loop power including inter-band correlation at all four seats.
    flat = bands.reshape(3, -1)
    cov = flat @ flat.T / flat.shape[1]
    seats = np.array([[0, 0, 0], [-2, -3, -5], [2, 3.5, -1], [-2, -4, -7]])
    grid = np.arange(40, 450.01, 0.1)
    t = np.arange(24 * FS) / FS
    tas = np.interp(t, [0, 2, 10, 12, 21, 24], [40, 80, 227.143, 227.143, 450, 450])
    rate = 2 ** (np.interp(tas, *ctrl["Pitch"]) / 1200)
    phase = (FS + np.cumsum(rate) - rate) % bands.shape[1]
    samples = np.array(
        [
            np.stack(
                [map_coordinates(c, [phase], mode="grid-wrap", order=3) for c in y.T],
                axis=1,
            )
            for y in bands
        ]
    )
    level = np.interp(tas, *ctrl["Volume"])
    edge = np.sin(np.clip(np.minimum(t, 24 - t) / 0.15, 0, 1) * np.pi / 2) ** 2
    mixes = []
    for label, arr in variants.items():
        print(label)
        assert np.min(check(arr)) >= -1e-8
        knots = np.unique(np.r_[K, ctrl["Volume"][0]])
        knots = knots[(knots >= 40) & (knots <= 450)]
        gain = np.interp(knots, *ctrl["Volume"]) + np.array(
            [np.interp(knots, K, row) for row in arr]
        )
        print(
            "min actual dB/kt", np.min(np.diff(gain) / np.diff(knots), axis=1).round(6)
        )
        assert np.min(np.diff(gain)) >= -1e-7
        weight = 10 ** (
            (
                np.stack([np.interp(grid, knots, v) for v in gain], axis=1)[:, None, :]
                + seats
            )
            / 20
        )
        power = np.einsum("tsi,ij,tsj->ts", weight, cov, weight)
        assert np.all(np.diff(power, axis=0) > 0)
        env = 10 ** ((level + np.array([np.interp(tas, K, row) for row in arr])) / 20)
        mixes.append(np.sum(samples * env[:, :, None], axis=0) * edge[:, None])
    mixes = np.array(mixes)
    mixes *= 0.84 / np.max(abs(mixes))
    if verify_only:
        return mixes
    for label, x in zip(variants, mixes):
        assert np.array_equal(x[10 * FS : 12 * FS], mixes[0, 10 * FS : 12 * FS])
        save(label, x)
        print(
            "cruise RMS delta",
            round(
                float(
                    20
                    * np.log10(
                        np.std(x[21 * FS : 23 * FS])
                        / np.std(mixes[0, 21 * FS : 23 * FS])
                    )
                ),
                2,
            ),
        )
    save("ABC", np.vstack(mixes))
    excerpts = mixes[:, 18 * FS :].copy()
    excerpts[:, :7200] *= np.sin(np.linspace(0, np.pi / 2, 7200))[None, :, None] ** 2
    save("fast-ABC", np.vstack(excerpts))


def proposal(model):
    raw = json.loads((OUT / f"gemini-4-{model}.json").read_text(encoding="utf-8-sig"))
    text = raw["response"].strip().removeprefix("```json").removesuffix("```")
    params = json.loads(text)
    return np.array([params[key] for key in ("low", "mid", "high")], dtype=float)


if __name__ == "__main__":
    render(
        {
            "A": np.zeros((3, 11)),
            "B": proposal("neon-high"),
            "C": proposal("hydrogen-medium"),
        }
    )
