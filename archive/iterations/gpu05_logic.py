"""Install and replay the GPU-05 B startup logic in the DOOR-02 model."""

import re
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape

PRESENT = "L:T154M_ST_GPU"
RAP_ON = "L:T154_switchers_eng_gpu_on"
HOST_READY = "L:T154_HOST_READY"
MASTER_CUT = "L:T154SND_master_cut"
LAMP = "L:T154X_sim_custom_lights_small_apu_gen_on_new2"
LAMP_TEST = "L:T154_buttons_lamp_test_apu"
CONSUMERS = {
    "L:T154X_sim_custom_lights_small_bus_connected_new": 1,
    "L:T154SND_vu6_run_LP": 1,
    "L:T154SND_inverters_LP": 1,
    "L:T154SND_po_run_LP": 1,
    "L:T154SND_air_cond_LP": 1,
    "L:T154_switchers_console_buster_on_1": 1,
}

_COMPONENT = ".//Component[@ID='D30KU_GPU_V4_LOGIC']/UseTemplate[@Name='ASOBO_GT_Update']"
_UPDATE = re.compile(
    rb'<Component\s+ID="D30KU_GPU_V4_LOGIC">\s*'
    rb'<UseTemplate\s+Name="ASOBO_GT_Update">\s*'
    rb'<FREQUENCY>20</FREQUENCY>\s*<UPDATE_CODE>(.*?)</UPDATE_CODE>',
    re.DOTALL,
)
_OLD_GATE = re.compile(
    rb"^(?P<indent>[ \t]+)l1 \(L:T154_switchers_eng_gpu_on, number\) 0.5 &gt; and sp2\r?\n"
    rb"[ \t\r\n]*\(L:D30KU_GPU_INIT, number\).*?"
    rb"(?=^[ \t]+\(L:D30KU_GPU_UP_TMR, number\) 0 &gt; if\{)",
    re.MULTILINE | re.DOTALL,
)

# Advance the startup clock after unmute. Once started, master cut affects
# playback only and the electrical state machine keeps following the aircraft.
_GATE = f"""\
l1 ({HOST_READY}, bool) and sp1
l1 ! if{{
    0 (>L:D30KU_GPU_AGE, seconds)
    0 (>L:D30KU_GPU_CONFIRMED, bool)
    0 (>L:D30KU_GPU_OK_T, seconds)
}} els{{
    (L:D30KU_GPU_STARTED, bool) ({MASTER_CUT}, bool) ! or if{{
        (L:D30KU_GPU_AGE, seconds) l0 + 10 min (>L:D30KU_GPU_AGE, seconds)
    }}
}}
(L:D30KU_GPU_AGE, seconds) 0.3 >= ({MASTER_CUT}, bool) ! and
(L:D30KU_GPU_STARTED, bool) or l1 and sp6
l6 (L:D30KU_GPU_STARTED, bool) ! and if{{
    (L:D30KU_GPU_START_COUNT, number) 1 + (>L:D30KU_GPU_START_COUNT, number)
}}
l6 (>L:D30KU_GPU_STARTED, bool)
(L:D30KU_GPU_AGE, seconds) 3.65 >= l1 and sp1
l1 ({RAP_ON}, number) 0.5 > and if{{
    ({LAMP_TEST}, number) 0 > if{{
        0.7 (>L:D30KU_GPU_TEST_HOLD, seconds)
        0 (>L:D30KU_GPU_OK_T, seconds)
    }} els{{
        (L:D30KU_GPU_TEST_HOLD, seconds) l0 - 0 max (>L:D30KU_GPU_TEST_HOLD, seconds)
        (L:D30KU_GPU_TEST_HOLD, seconds) 0 <= if{{
            ({LAMP}, number) 0.2 > if{{
                (L:D30KU_GPU_OK_T, seconds) l0 + 1 min (>L:D30KU_GPU_OK_T, seconds)
                (L:D30KU_GPU_OK_T, seconds) 0.25 >= if{{ 1 (>L:D30KU_GPU_CONFIRMED, bool) }}
            }} els{{
                0 (>L:D30KU_GPU_OK_T, seconds)
                ({LAMP}, number) 0.1 < if{{ 0 (>L:D30KU_GPU_CONFIRMED, bool) }}
            }}
        }}
    }}
}} els{{
    0 (>L:D30KU_GPU_CONFIRMED, bool)
    0 (>L:D30KU_GPU_OK_T, seconds)
}}
l1 (L:D30KU_GPU_CONFIRMED, bool) and (L:D30KU_GPU_AGE, seconds) 5.5 >= and sp2
"""


def patch(data: bytes) -> bytes:
    """Replace the original GPU V4 gate while preserving other XML bytes."""
    updates = list(_UPDATE.finditer(data))
    if len(updates) != 1:
        raise ValueError("Expected one GPU V4 UPDATE_CODE at 20 Hz")
    update = updates[0]
    original = update.group(1)
    if b"L:D30KU_GPU_START_COUNT" in original:
        raise ValueError("GPU startup gate is already present")
    gate = _OLD_GATE.search(original)
    if gate is None:
        raise ValueError("Original GPU V4 gate was not found")
    newline = b"\r\n" if b"\r\n" in original else b"\n"
    indent = gate.group("indent")
    lines = [indent + escape(line).encode("ascii") for line in _GATE.splitlines()]
    replacement = newline.join([*lines, b"", b""])
    start = update.start(1) + gate.start()
    end = update.start(1) + gate.end()
    return data[:start] + replacement + data[end:]


def demo_history(data: bytes) -> list[dict[str, float]]:
    """Replay the accepted demo B's first 26 seconds on the patched XML."""
    from test_gpu_v4_rpn import run_steps, tokenize_rpn

    template = ET.fromstring(data).find(_COMPONENT)
    if template is None or template.findtext("FREQUENCY") != "20":
        raise ValueError("Expected one GPU V4 UPDATE_CODE at 20 Hz")
    code = template.findtext("UPDATE_CODE") or ""
    if "L:D30KU_GPU_START_COUNT" not in code:
        raise ValueError("GPU startup gate has not been installed")
    tokens = tokenize_rpn(code)
    state = {
        "E:ABSOLUTE TIME": 1000.0,
        PRESENT: 1,
        RAP_ON: 1,
        HOST_READY: 1,
        **CONSUMERS,
    }
    history = run_steps(tokens, state, 7)
    state.update({LAMP_TEST: 1, LAMP: 1})
    history.extend(run_steps(tokens, state, 1))
    state[LAMP_TEST] = -77
    history.extend(run_steps(tokens, state, 0.45))
    state[LAMP] = 0
    history.extend(run_steps(tokens, state, 1.55))
    state[LAMP] = 0.83
    history.extend(run_steps(tokens, state, 16))
    return history
