"""Generate the ELEC-04 sound-routing component for the aircraft model."""

import re
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape

COMPONENT = "D30KU_ELEC04"
PREFIX = "D30KU_E04"
LOOPS = ("V1", "V2", "LOW", "F1", "F2", "F3")
RELAYS = (("R1", 5), ("R2", 6), ("RR", 7))
# At 30 Hz this is three intervals after the first observation of an edge.
DEBOUNCE = "0.099999999"
MAX_UPDATE_GAP = "0.200000001"


def _read(name):
    return f"(L:{name}, number)"


def _get(suffix):
    return _read(f"{PREFIX}_{suffix}")


def _put(suffix):
    return f"(>L:{PREFIX}_{suffix}, number)"


def _loop(name, register):
    return f"{_read(name)} s{register} 0.5 >= l{register} 1.5 <= and sp{register}"


def _prime(relay, register):
    return [
        f"l{register} {_put(relay + '_STABLE')} l{register} {_put(relay + '_RAW')}",
        f"l0 {_put(relay + '_SINCE')}",
    ]


def _relay(relay, register):
    stable = relay + "_STABLE"
    raw = relay + "_RAW"
    since = relay + "_SINCE"
    on = relay + "_ON"
    off = relay + "_OFF"
    return [
        f"l{register} {_get(raw)} != if{{",
        f"l{register} {_put(raw)} l0 {_put(since)}",
        "} els{",
        f"l{register} {_get(stable)} != l0 {_get(since)} - {DEBOUNCE} >= and if{{",
        f"l{register} {_put(stable)}",
        f"l{register} if{{ {_get(on)} 1 + {_put(on)} }}",
        f"els{{ {_get(off)} 1 + {_put(off)} }}",
        "}",
        "}",
    ]


def _code():
    # Registers 5–7 are confirmed relay states. The audio fallback only
    # feeds the spatial loop outputs, so it cannot produce a relay event.
    commands = [
        ("T154_switchers_eng_bus27_vu1", 3),
        ("T154_switchers_eng_bus27_vu2", 4),
        ("T154_switchers_ovhd_vent_1", 9),
        ("T154_switchers_ovhd_vent_2", 10),
        ("T154_switchers_ovhd_vent_3", 11),
    ]
    return "\n".join(
        [
            "(L:T154_HOST_READY, bool) (L:T154SND_master_cut, bool) ! and if{",
            "(E:SIMULATION TIME, seconds) sp0",
            f"l0 {_get('TIME')} - sp1",
            _loop("T154SND_inverters_LP", 2),
            _loop("T154SND_inverters_res_LP", 7),
            _loop("T154SND_cockpit_fan_LP", 8),
            *(f"{_read(name)} 1 == sp{register}" for name, register in commands),
            "l2 l3 and sp5",
            "l2 l4 and sp6",
            # During run-down the shared LP can outlast the switch commands.
            # Keep the existing route until the common loop ends.
            "l2 if{",
            "l3 l4 or if{",
            f"l3 {_put('V1')} l4 {_put('V2')}",
            "} els{",
            f"{_get('V1')} {_get('V2')} or ! if{{ 1 {_put('V1')} 1 {_put('V2')} }}",
            "}",
            "} els{",
            f"0 {_put('V1')} 0 {_put('V2')}",
            "}",
            f"l2 {_put('LOW')}",
            # Shared transport for both upper bands. Smooth side changes over 0.2 s.
            "l2 if{",
            *(
                f"{_get(side + '_GAIN')} {_get(side)} {_get(side + '_GAIN')} - l1 0 max 0.05 min 5 * s13 min 0 l13 - max + 0 max 1 min {_put(side + '_GAIN')}"
                for side in ("V1", "V2")
            ),
            "} els{",
            *(f"0 {_put(side + '_GAIN')}" for side in ("V1", "V2")),
            "}",
            "l8 if{",
            "l9 l10 or l11 or if{",
            f"l9 {_put('F1')} l10 {_put('F2')} l11 {_put('F3')}",
            "} els{",
            f"{_get('F1')} {_get('F2')} or {_get('F3')} or ! if{{ 1 {_put('F3')} }}",
            "}",
            "} els{",
            f"0 {_put('F1')} 0 {_put('F2')} 0 {_put('F3')}",
            "}",
            # A stopped clock cancels pending edges and forces another baseline
            # sample on resume. A discontinuity also uses the current baseline.
            f"l1 0 > l1 {MAX_UPDATE_GAP} <= and",
            f"{_get('ACTIVE')} and {_get('PAUSED')} ! and if{{",
            *(line for relay, register in RELAYS for line in _relay(relay, register)),
            "} els{",
            *(line for relay, register in RELAYS for line in _prime(relay, register)),
            "}",
            f"{_get('ACTIVE')} l1 0 == and {_put('PAUSED')}",
            f"1 {_put('ACTIVE')}",
            f"l0 {_put('TIME')}",
            "} els{",
            f"0 {_put('ACTIVE')}",
            f"0 {_put('PAUSED')}",
            *(f"0 {_put(loop)}" for loop in (*LOOPS, "V1_GAIN", "V2_GAIN")),
            "}",
        ]
    )


def patch(raw: bytes) -> bytes:
    """Insert one direct child into Behaviors and preserve all original bytes."""
    root = ET.fromstring(raw)
    if (
        len(root.findall("Behaviors")) != 1
        or root.find(f".//Component[@ID='{COMPONENT}']") is not None
    ):
        raise ValueError("Expected one Behaviors element and no ELEC-04 component")
    closing = b"</Behaviors>"
    if raw.count(closing) != 1:
        raise ValueError("Expected one Behaviors closing tag")

    block = (
        f'<Component ID="{COMPONENT}">\n'
        '  <UseTemplate Name="ASOBO_GT_Update">\n'
        "    <FREQUENCY>30</FREQUENCY>\n"
        "    <UPDATE_CODE>\n"
        + "\n".join(f"      {line}" for line in escape(_code()).splitlines())
        + "\n    </UPDATE_CODE>\n"
        "  </UseTemplate>\n"
        "</Component>\n"
    )
    newline_match = re.search(rb"\r?\n", raw)
    newline = newline_match.group() if newline_match else b"\n"
    index = raw.index(closing)
    result = raw[:index] + block.encode("ascii").replace(b"\n", newline) + raw[index:]
    if ET.fromstring(result).find(f"Behaviors/Component[@ID='{COMPONENT}']") is None:
        raise ValueError("The closing tag does not belong to Behaviors")
    return result
