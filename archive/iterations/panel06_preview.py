"""PANEL-06: compare identical takes at three cockpit camera positions."""

import csv
import re
from math import cos, log10, pi, sin, sqrt
from pathlib import Path

import numpy as np
from scipy.io import wavfile

from panel04_author import KEYS, P, d
from panel06_map import COMMON
from panel06_route import Router, verify

OUT = Path(__file__).resolve().parent / ".astra/panel06"
FS = 48000
# glTF +X left, +Y up, +Z forward. Engineer faces aircraft right.
RIGHT = {
    "Captain": (-1, 0, 0),
    "First_Officer": (-1, 0, 0),
    "Flight_Engineer": (0, 0, -1),
}
# Keep some opposite-ear energy even for sources directly to the side.
PROFILES = {"A": (0, 0), "B": (0.60, 0.60), "C": (0.25, 0.60)}
TAKES = [
    ("metal", "ovhd_tcas_on"),
    ("metal2", "ovhd_pitot_heat_3"),
    ("metal", "console_absu_nav_on"),
    ("metal", "eng_apu_main_switch"),
    ("metal", "fuel_fuel_level"),
    ("rot", "eng_msrp_date_one"),
]


def gains(delta, right, profile):
    distance = np.linalg.norm(delta)
    k, width = PROFILES[profile]
    pan = width * np.dot(delta, right) / distance
    theta = pi * (1 + pan) / 4
    a = 0.6 / (0.6 + k * max(0, distance - 0.6))
    g = sqrt(2) * a * np.array([cos(theta), sin(theta)])
    assert np.isclose(g @ g, 2 * a**2)
    return g


def camera_positions():
    cfg = (COMMON / "config/cameras.cfg").read_text(encoding="utf-8-sig")

    def vector(section, key):
        value = re.search(rf"(?im)^{key}\s*=([^;\r\n]+)", section)[1]
        return np.array([float(x) for x in value.split(",")])

    forward, right, up = vector(cfg, "eyepoint") * 0.3048
    eyes = {}
    for section in cfg.split("[CAMERADEFINITION.")[1:]:
        title = re.search(r'(?im)^Title\s*=\s*"([^"]+)"', section)
        if title and (seat := title[1].replace(" ", "_")) in RIGHT:
            _pitch, bank, yaw = vector(section, "InitialPbh")
            assert bank == 0 and yaw == (90 if seat == "Flight_Engineer" else 0)
            eyes[seat] = np.array([-right, up, forward]) + vector(
                section, "InitialXyz"
            ) * [-1, 1, 1]
    assert eyes.keys() == RIGHT.keys()
    return eyes


def main():
    with (OUT / "map.csv").open(encoding="utf-8-sig") as file:
        rows = list(csv.DictReader(file))
    print("routing traces", verify(rows))
    geo = camera_positions()
    tracks, metrics = {}, []
    takes = []
    router = Router(rows)
    counters = dict.fromkeys(("metal", "metal2", "rot"), 0)
    state = dict.fromkeys(router.mapping, 0)
    assert not router.frame(0, state, counters)
    for i, (family, suffix) in enumerate(TAKES):
        (r,) = [
            r
            for r in rows
            if r["family"] == family and r["lvar"].endswith("_" + suffix)
        ]
        # Exercise the actual selected transition and count exactly one emission.
        state[r["lvar"]] = -1 if r["mode"] == "7" else 1
        counters[family] += 1
        assert router.frame(20 * (i + 1), state, counters) == {family: r["lvar"]}
        pos = np.array([float(r[k + "_m"]) for k in "xyz"])
        assert abs(pos[0]) < 1.8 and 16 < pos[2] < 21
        name = {
            "metal": f"panel_toggle_{i + 1}_1",
            "rot": "panel_rot_1",
            "metal2": "panel05_metal2_0",
        }[family]
        if r["lvar"] in KEYS:
            name = f"panel_sleeve_c_{i % 4 + 1}"
        rate, pcm = wavfile.read(P / d.ORIG_REL / (name + ".wav"))
        assert (
            rate == FS
            and pcm.dtype == np.int16
            and pcm.ndim == 1
            and len(pcm) < FS * 0.6
        )
        takes.append((r["lvar"], pos, name, pcm.astype(float)))
    for profile in PROFILES:
        track = np.zeros((15 * FS, 2))
        for j, (seat, right) in enumerate(RIGHT.items()):
            for i, (key, pos, name, x) in enumerate(takes):
                t = 5 * j + 0.4 + i * 0.7
                n = round(t * FS)
                delta = pos - geo[seat]
                g = gains(delta, right, profile)
                if profile != "A" and i in (0, 5):
                    # TCAS and MSRP are both right of captain. FE looks sideways.
                    expect_right = j == 0 or i == 5
                    assert bool(g[1] > g[0]) == expect_right
                track[n : n + len(x)] = x[:, None] * g
                metrics.append(
                    [
                        profile,
                        seat,
                        round(t, 2),
                        key,
                        name,
                        round(np.linalg.norm(delta), 3),
                        *np.round(20 * np.log10(g), 3),
                    ]
                )
        tracks[profile] = track
    scale = 10 ** (-1 / 20) * 32767 / max(np.abs(t).max() for t in tracks.values())
    for key, track in tracks.items():
        pcm = np.rint(track * scale).astype(np.int16)
        dest = OUT / f"PANEL06-{key}.wav"
        wavfile.write(dest, FS, pcm)
        rate, check = wavfile.read(dest)
        assert rate == FS and np.array_equal(check, pcm)
        assert (np.array_equal(check[:, 0], check[:, 1])) == (key == "A")
        print(key, "peak dBFS", round(20 * log10(np.abs(check).max() / 32768), 2))
    with (OUT / "demo.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(
            [
                "profile",
                "seat",
                "time_s",
                "lvar",
                "take",
                "distance_m",
                "left_db",
                "right_db",
            ]
        )
        writer.writerows(metrics)


if __name__ == "__main__":
    main()
