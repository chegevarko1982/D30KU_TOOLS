"""Individual ELEC-03 B2 audio sources at 48 kHz."""

import numpy as np

from elec03_preview import FS, db, fade, hp, legacy


def media() -> dict[str, np.ndarray]:
    """Return float PCM with B2 gain and one-shot fades baked in.

    The contactor includes its 26 ms delay from the switch. Apply playback
    envelopes to the loops externally. The inverter phase starts 1.5 s early.
    """
    contact = fade(hp(legacy("bat_click"), 63), 0.002, 0.095) * db(11)
    return {
        "bat_click": np.pad(contact, (round(0.026 * FS), 0)),
        "po_start": fade(hp(legacy("po_start"), 36), 0.008, 0.075) * db(7),
        "po_stop": fade(hp(legacy("po_stop"), 36), 0.065, 0.16) * db(7),
        "pts_start": fade(hp(legacy("pts_start"), 36), 0.008, 0.075) * db(8),
        "po_run_LP": hp(legacy("po_run_LP"), 36) * db(7),
        "pts_run_LP": hp(legacy("pts_run_LP"), 36) * db(8),
        "inverters_LP": np.roll(legacy("inverters_LP"), round(1.50 * FS), axis=0),
    }
