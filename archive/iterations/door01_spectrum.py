"""DOOR-01 octave-band checks and sealed single-panel mass-law sensitivity.

The assumed surface masses are illustrative. No gaps or measured Tu-154
material properties are inferred from the visual geometry.
"""
import argparse
import copy
from pathlib import Path

import numpy as np
from scipy.signal import welch

import door01_demo as demo


CENTRES = np.array([125, 250, 500, 1000, 2000, 4000, 8000])
BANDS = [(f / np.sqrt(2), f * np.sqrt(2)) for f in CENTRES] + [(1800, 8000), (8000, 16000)]


def band_levels(audio):
    f, p = welch(audio[demo.FS//2:-demo.FS//2], fs=demo.FS, window="hann",
                 nperseg=16384, noverlap=8192, axis=0)
    power = p.mean(axis=1) * (f[1] - f[0])
    return 10 * np.log10([power[(f >= lo) & (f < hi)].sum() for lo, hi in BANDS])


def calculate(project):
    print("Hz:", *CENTRES, "1800-8000 8000-16000")
    # Field-incidence mass law in the mass-controlled range. ASHRAE Handbook
    # Fundamentals 2021, ch. 8. Bypass is a share of open-state sound power.
    for mass in (5, 10, 20):
        tl = 20 * np.log10(mass * CENTRES) - 47
        print(f"Panel {mass} kg/m2 ({mass * .545 * 1.7504:.2f} kg):", np.round(tl, 2))
        if mass == 10:
            for bypass in (0.25, 0.5, 0.75):
                ratio = bypass + (1 - bypass) * 10 ** (-tl / 10)
                print(f"  Bypass {bypass:.0%}:", np.round(-10 * np.log10(ratio), 2))

    p = demo.DoorWwiseProject(project)
    neutral = copy.deepcopy(p)
    for name, att in neutral.attenuations.items():
        if "_closed_45m" in name:
            opened = p.attenuations[name.replace("_closed_", "_open_")]
            att.lpf_xp, att.lpf_yp = opened.lpf_xp, opened.lpf_yp
    for z, sources in [(demo.Z_FE, ("e1", "e2", "e3")), (demo.Z_FE, ("apu",)),
                       (demo.Z_FE, ("apu", "gpu")), (demo.Z_FWD, ("gpu",))]:
        n, t = demo.make_ctrl_grid(6)
        xyz = np.tile([0, demo.Y_CABIN, z], (len(t), 1))
        def render(proj, door):
            rtpcs = demo.make_rtpcs(len(t), door)
            return sum(proj.render_emitter(k, xyz, rtpcs, n, t, apply_ramping=False) for k in sources)
        shut = render(p, 0)
        opened = render(p, 1)
        control = render(neutral, 0)
        print(f"{sources} Z={z} m")
        for label, other in [("Open - shut", opened), ("Only LPF loss", control)]:
            print(label, np.round(band_levels(other) - band_levels(shut), 4))
        print("Closed band levels (raw, dBFS)", np.round(band_levels(shut), 1))
        print("Total open - shut (dB)", round(demo.rms_db(opened) - demo.rms_db(shut), 3))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, default=demo.DEFAULT_SPACE02)
    calculate(parser.parse_args().project)
