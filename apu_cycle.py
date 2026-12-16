"""Add RPM-driven APU sound gates to the Tu-154M exterior behavior XML."""

import re
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape


COMPONENT_ID = "D30KU_APU_CYCLE_LOGIC"
FREQUENCY = 20
RPM = "T154X_sim_custom_gauges_eng_apu_rpm_new"
START_TRIG = "D30KU_APU_START_TRIG"
STOP_TRIG = "D30KU_APU_STOP_TRIG"
START_MIX = "D30KU_APU_START_MIX"
STOP_MIX = "D30KU_APU_STOP_MIX"
CYCLE_MIX = "D30KU_APU_CYCLE_MIX"
RUN_RPM = "D30KU_APU_RUN_RPM"

# Registers: RPM (0), previous state/extremum (1/2), next state/extremum (3/4),
# elapsed time (5), remaining playback times (6/7), current time (8), and
# consecutive near-zero samples (9). States are observe=0, off=1, starting=2,
# running=3, stopping=4. State transitions and playback expiration are separate.
UPDATE_CODE = """\
(L:T154X_sim_custom_gauges_eng_apu_rpm_new, number) 0 max sp0
(E:SIMULATION TIME, seconds) sp8
l8 (L:D30KU_APU_LAST_TIME, seconds) - sp5
0 sp3 0 sp4 0 sp6 0 sp7 0 sp9
0 sp10 0 sp11
(L:T154_HOST_READY, bool) l5 0 >= and if{
    (L:D30KU_APU_STATE, number) sp1
    (L:D30KU_APU_RPM_EXTREMUM, number) sp2
    l1 sp3 l2 sp4
    (L:D30KU_APU_START_LEFT, seconds) l5 - 0 max sp6
    (L:D30KU_APU_STOP_LEFT, seconds) l5 - 0 max sp7
    l0 1 <= if{ (L:D30KU_APU_QUIET_SAMPLES, number) 1 + 10 min sp9 }

    l1 0 == l0 95 >= and if{ 3 sp3 }

    l1 1 == if{
        l0 l2 min sp4
        l0 l4 - 1 >= if{ 0 sp7 }
        l0 95 >= if{ 3 sp3 } els{
            l0 15 > if{ 0 sp3 } els{
                l0 2 >= l0 l4 - 1 >= and if{ 2 sp3 27 sp6 }
            }
        }
    }

    l1 2 == if{
        l0 l2 max sp4
        l0 95 >= if{ 3 sp3 0 sp6 } els{
            l4 l0 - 1 >= if{
                0 sp3 0 sp6
                l4 5 >= l0 1 > and if{ 4 sp3 11 sp7 }
            }
        }
    }

    l1 3 == if{
        l0 l2 max sp4
        l0 95 < l4 l0 - 2 >= and if{
            0 sp3
            l0 1 > if{ 4 sp3 11 sp7 }
        }
    }

    l1 4 == if{
        l0 l2 min sp4
        l0 l4 - 1 >= if{
            0 sp7
            l0 95 >= if{ 3 sp3 } els{ 0 sp3 }
        }
    }

    l9 10 >= if{ 1 sp3 0 sp6 }
    l3 l1 != if{ l0 sp4 }

    (L:D30KU_APU_START_MIX, number)
    l6 0 > if{ l5 0.6 / + 1 min l6 min } els{ l5 0.6 / - 0 max }
    l6 27 == if{ pop 0 } sp10
    (L:D30KU_APU_STOP_MIX, number)
    l7 0 > if{ l5 0.6 / + 1 min l7 min } els{ l5 0.6 / - 0 max }
    l7 11 == if{ pop 0 } sp11
}
l3 (>L:D30KU_APU_STATE, number)
l4 (>L:D30KU_APU_RPM_EXTREMUM, number)
l6 (>L:D30KU_APU_START_LEFT, seconds)
l7 (>L:D30KU_APU_STOP_LEFT, seconds)
l8 (>L:D30KU_APU_LAST_TIME, seconds)
l9 (>L:D30KU_APU_QUIET_SAMPLES, number)
l6 0 > (>L:D30KU_APU_START_TRIG, number)
l7 0 > (>L:D30KU_APU_STOP_TRIG, number)
l10 (>L:D30KU_APU_START_MIX, number)
l11 (>L:D30KU_APU_STOP_MIX, number)
l10 l11 max s12 (>L:D30KU_APU_CYCLE_MIX, number)
l0 100 min 1 l12 l12 * 0.96 * - * (>L:D30KU_APU_RUN_RPM, number)"""


def patch(raw: bytes) -> bytes:
    """Insert the cycle logic into the exterior Behaviors without reserializing it."""
    root = ET.fromstring(raw)
    behaviors = root.findall("Behaviors")
    if root.tag != "ModelInfo" or len(behaviors) != 1:
        raise ValueError("Expected one top-level Behaviors in ModelInfo")

    closing_tags = list(re.finditer(rb"(?m)^([ \t]*)</Behaviors>[ \t]*\r?$", raw))
    if len(closing_tags) != 1:
        raise ValueError("Expected a unique Behaviors closing tag on its own line")
    closing_tag = closing_tags[0]
    indent = closing_tag[1] + b"\t"
    newline = b"\r\n" if closing_tag[0].endswith(b"\r") else b"\n"

    lines = [
        f'<Component ID="{COMPONENT_ID}">',
        '\t<UseTemplate Name="ASOBO_GT_Update">',
        f"\t\t<FREQUENCY>{FREQUENCY}</FREQUENCY>",
        "\t\t<UPDATE_CODE>",
        *("\t\t\t" + escape(line) if line else "" for line in UPDATE_CODE.splitlines()),
        "\t\t</UPDATE_CODE>",
        "\t</UseTemplate>",
        "</Component>",
    ]
    component = newline.join(indent + line.encode("ascii") if line else b"" for line in lines)
    existing = root.findall(f".//Component[@ID='{COMPONENT_ID}']")
    if existing:
        if len(existing) == 1 and existing[0] in behaviors[0] and raw.count(component) == 1:
            return raw
        raise ValueError(f"Conflicting component {COMPONENT_ID}")
    return raw[:closing_tag.start()] + component + newline + raw[closing_tag.start():]
