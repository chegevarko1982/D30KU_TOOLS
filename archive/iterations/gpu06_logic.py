"""Install the GPU-06 physical removal gate on the GPU-05 B model."""

import re
from xml.sax.saxutils import escape

from gpu05_logic import _UPDATE, HOST_READY, MASTER_CUT

PRESENCE_SAMPLES = 6
LOOP_FADE_SECONDS = 0.45
STOP_FADE_SECONDS = 0.15
STOP_SECONDS = 8.20

# Registers 7 and 9–12 are local to GPU-06. The old state machine is held during
# short presence dropouts, including one where RAP_ON and the lamp also fall.
_REMOVAL = f"""\
l1 sp7
({HOST_READY}, bool) ({MASTER_CUT}, bool) ! and sp9
0 sp10 0 sp12
(L:D30KU_GPU_STOP_LEFT, seconds) l0 - 0 max (>L:D30KU_GPU_STOP_LEFT, seconds)
({HOST_READY}, bool) if{{
    l7 if{{
        0 (>L:D30KU_GPU_ABSENT_N, number)
        0 (>L:D30KU_GPU_STOP_ARMED, bool)
        (L:D30KU_GPU_REMOVED, bool) if{{
            (L:D30KU_GPU_RETURN_N, number) 1 + {PRESENCE_SAMPLES} min (>L:D30KU_GPU_RETURN_N, number)
            (L:D30KU_GPU_RETURN_N, number) {PRESENCE_SAMPLES} >= if{{
                0 (>L:D30KU_GPU_REMOVED, bool)
                1 (>L:D30KU_GPU_PRESENT_SEEN, bool)
                0 (>L:D30KU_GPU_STOP_LEFT, seconds)
            }}
        }} els{{
            1 (>L:D30KU_GPU_PRESENT_SEEN, bool)
        }}
    }} els{{
        0 (>L:D30KU_GPU_RETURN_N, number)
        (L:D30KU_GPU_PRESENT_SEEN, bool) if{{
            (L:D30KU_GPU_ABSENT_N, number) 0 == if{{
                (L:D30KU_GPU_STARTED, bool) (L:D30KU_GPU_AGE, seconds) 3.65 >= and l9 and
                (>L:D30KU_GPU_STOP_ARMED, bool)
            }}
            l9 ! if{{ 0 (>L:D30KU_GPU_STOP_ARMED, bool) }}
            (L:D30KU_GPU_ABSENT_N, number) 1 + {PRESENCE_SAMPLES} min (>L:D30KU_GPU_ABSENT_N, number)
            (L:D30KU_GPU_ABSENT_N, number) {PRESENCE_SAMPLES} >= if{{
                0 (>L:D30KU_GPU_PRESENT_SEEN, bool)
                1 (>L:D30KU_GPU_REMOVED, bool)
                0 (>L:D30KU_GPU_UP_TMR, number)
                0 (>L:D30KU_GPU_DN_TMR, number)
                0 (>L:D30KU_GPU_START_VOICE, bool)
                0 (>L:D30KU_GPU_RAMP_UP_VOICE, bool)
                0 (>L:D30KU_GPU_RAMP_DN_VOICE, bool)
                (L:D30KU_GPU_STOP_ARMED, bool) if{{
                    {STOP_SECONDS} (>L:D30KU_GPU_STOP_LEFT, seconds)
                    1 (>L:D30KU_GPU_STOP_GAIN, number)
                    (L:D30KU_GPU_STOP_COUNT, number) 1 + (>L:D30KU_GPU_STOP_COUNT, number)
                    1 sp12
                }}
                0 (>L:D30KU_GPU_STOP_ARMED, bool)
            }} els{{
                1 sp10
            }}
        }}
    }}
}} els{{
    0 (>L:D30KU_GPU_PRESENT_SEEN, bool)
    0 (>L:D30KU_GPU_ABSENT_N, number)
    0 (>L:D30KU_GPU_RETURN_N, number)
    0 (>L:D30KU_GPU_STOP_ARMED, bool)
    0 (>L:D30KU_GPU_START_VOICE, bool)
    0 (>L:D30KU_GPU_RAMP_UP_VOICE, bool)
    0 (>L:D30KU_GPU_RAMP_DN_VOICE, bool)
    0 (>L:D30KU_GPU_UP_TMR, number)
    0 (>L:D30KU_GPU_DN_TMR, number)
}}
l9 if{{
    (L:D30KU_GPU_STOP_LEFT, seconds) 0 <= if{{
        (L:D30KU_GPU_STOP_GAIN, number) l0 {STOP_FADE_SECONDS} / - 0 max (>L:D30KU_GPU_STOP_GAIN, number)
    }}
}} els{{
    0 (>L:D30KU_GPU_STOP_LEFT, seconds)
    0 (>L:D30KU_GPU_STOP_GAIN, number)
}}
(L:D30KU_GPU_PRESENT_SEEN, bool) sp1
l10 ! if{{
"""

_VOICE_GAINS = f"""\
}}
1 (L:D30KU_GPU_ABSENT_N, number) 3 - 0 max {PRESENCE_SAMPLES - 3} / -
(L:D30KU_GPU_PRESENT_SEEN, bool) * sp11
l11 (L:D30KU_GPU_START_VOICE, bool) * (>L:D30KU_GPU_START_GAIN, number)
l11 (L:D30KU_GPU_RAMP_UP_VOICE, bool) * (>L:D30KU_GPU_RAMP_UP_GAIN, number)
l11 (L:D30KU_GPU_RAMP_DN_VOICE, bool) * (>L:D30KU_GPU_RAMP_DN_GAIN, number)
"""

_HOST_GATE = f"l1 ({HOST_READY}, bool) and sp1"
_START_EDGE = "(L:D30KU_GPU_START_COUNT, number) 1 + (>L:D30KU_GPU_START_COUNT, number)"
_FADE = "(L:D30KU_GPU_FADE, number) l0 2.0 / - 0 max (>L:D30KU_GPU_FADE, number)"
_REMOVAL_FADE = (
    "(L:D30KU_GPU_FADE, number) l0 l12 ! * "
    f"(L:D30KU_GPU_REMOVED, bool) if{{ {LOOP_FADE_SECONDS} }} els{{ 2.0 }} "
    "/ - 0 max (>L:D30KU_GPU_FADE, number)"
)
_LAST_LINE = (
    "(L:D30KU_GPU_LOAD_SLOW, number) (L:D30KU_GPU_LOAD_FAST, number) - "
    "3.2 * -1 max 0.5 min (>L:D30KU_GPU_DIP, number)"
)


def patch(data: bytes) -> bytes:
    """Return GPU-06 XML, preserving the bytes outside the GPU update."""
    updates = list(_UPDATE.finditer(data))
    if len(updates) != 1:
        raise ValueError("Expected one GPU V4 UPDATE_CODE at 20 Hz")
    update = updates[0]
    original = update.group(1)
    if b"L:D30KU_GPU_STOP_COUNT" in original:
        raise ValueError("GPU removal gate is already present")
    if b"L:D30KU_GPU_START_COUNT" not in original:
        raise ValueError("Expected the GPU-05 B startup gate")

    newline = b"\r\n" if b"\r\n" in original else b"\n"
    code = original

    def replace(old: str, new: str) -> None:
        nonlocal code
        marker = escape(old).encode("ascii")
        anchors = list(re.finditer(rb"^([ \t]+)" + re.escape(marker) + rb"(?=\r?$)",
                                   code, re.MULTILINE))
        if len(anchors) != 1:
            raise ValueError(f"Expected one GPU-05 anchor: {old}")
        anchor = anchors[0]
        indent = anchor.group(1)
        replacement = newline.join(indent + escape(line).encode("ascii")
                                    for line in new.splitlines())
        code = code[:anchor.start()] + replacement + code[anchor.end():]

    replace(_HOST_GATE, _REMOVAL)
    replace(_FADE, _REMOVAL_FADE)
    replace(_START_EDGE, f"1 (>L:D30KU_GPU_START_VOICE, bool)\n{_START_EDGE}")
    for direction in ("UP", "DN"):
        edge = f"1 (>L:D30KU_GPU_RAMP_{direction}_TRIG, number)"
        replace(edge, f"1 (>L:D30KU_GPU_RAMP_{direction}_VOICE, bool)\n{edge}")
    replace(_LAST_LINE, f"{_LAST_LINE}\n{_VOICE_GAINS}")
    return data[:update.start(1)] + code + data[update.end(1):]
