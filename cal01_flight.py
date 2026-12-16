"""Offline CAL-01 cruise rendering from the current DOOR02 Wwise project.

The steady scenario uses 440 KTAS, N2 90%, assumed N1 78% and assumed
T154SND_e*_int_G 0.90. Door and windows are closed. Positions use Stage
coordinates in metres and the listener faces forward. The renderer reuses
the DOOR-01 approximations for Wwise panning, pitch interpolation and
low-pass filtering. It does not simulate the Wwise mixer or MSFS runtime,
nor include APU, ground equipment, systems, or open-window noise.
"""

from numbers import Integral

import numpy as np

import air02_check as air
import door01_demo as door

FS = door.FS
TAS = 440.0
N2 = 90.0
N1 = 78.0
ENGINE_GAIN = 0.90
ENGINE_KEYS = ("e1", "e2", "e3")
FILTER_PREROLL_SECONDS = 0.25
PROJECT = door.ROOT / "Wwise03-DOOR02"


class Flight:
    """Render separate, time-aligned engine and AIR-03 stereo stems."""

    def __init__(self):
        self._project = door.DoorWwiseProject(PROJECT)
        position, (tas_rtpc, master_rtpc), source = air.stage_source(PROJECT)
        air.require(
            any(
                float(active.attrib["LowerBound"]) <= TAS <= float(active.attrib["UpperBound"])
                for active in source.findall("Range")
            ),
            "Cruise TAS is outside the AIR-03 activation range",
        )

        target = self._project._find_event_root(air.EVENT, ())
        leaves = []
        self._project._collect_leaves(target, 0.0, 0.0, 0.0, [], None, 0, leaves)
        air.require(
            len(leaves) == len(air.BANDS) and {leaf.name for leaf in leaves} == set(air.BANDS),
            "AIR-03 event does not resolve to the three expected frequency bands",
        )
        self._project.emitters["air"] = door.EmitterDef(
            event_name=air.EVENT,
            root_name=target.attrib["Name"],
            position=position,
            leaves=leaves,
            phase_offset=FS,
        )
        self._controls = {master_rtpc: 0.0, tas_rtpc: TAS, "D30KU_COCKPIT_DOOR": 0.0}
        for index in range(1, 4):
            self._controls[f"SIMVAR_TURB_ENG_N1_{index}"] = N1
            self._controls[f"SIMVAR_TURB_ENG_N2_{index}"] = N2
            self._controls[f"D30KU_T154SND_E{index}_INT_G"] = ENGINE_GAIN

    def render(self, xyz, seconds):
        """Return (engines, air), both float64 arrays of shape (seconds * FS, 2).

        Initial loop phases are fixed across seats. A discarded pre-roll settles
        the engine filters. Samples have project gain and no fade or normalization.
        """
        position = np.asarray(xyz, dtype=np.float64)
        if position.shape != (3,) or not np.isfinite(position).all():
            raise ValueError("xyz must contain three finite coordinates")
        if isinstance(seconds, bool) or not isinstance(seconds, Integral) or seconds < 1:
            raise ValueError("seconds must be a positive integer")

        frames, control_time = door.make_ctrl_grid(int(seconds) + FILTER_PREROLL_SECONDS)
        listeners = np.broadcast_to(position, (len(control_time), 3))
        preroll_frames = round(FILTER_PREROLL_SECONDS * FS)
        controls = self._controls
        engines = sum(
            self._project.render_emitter(key, listeners, controls, frames, control_time)
            for key in ENGINE_KEYS
        )
        airflow = self._project.render_emitter("air", listeners, controls, frames, control_time)
        return engines[preroll_frames:], airflow[preroll_frames:]
