"""Generate the PANEL-06 MSFS behavior component from the accepted route map."""

import hashlib
import re
import xml.etree.ElementTree as ET
from collections import defaultdict
from xml.sax.saxutils import escape

FAMILIES = ("metal", "metal2", "rot")
PREFIX = "D30KU_PANEL06"
PREVIOUS = "D30KU_PANEL04"
VALID_NAME = re.compile(r"[A-Za-z0-9_]+")
OLD_COMPONENT = re.compile(
    rb'<Component\s+ID="D30KU_PANEL04"\s*>.*?</Component>', re.DOTALL
)

# Scratch registers shared by the generated code. The evaluator's registers
# start at zero on each update, but candidate accumulators are initialized explicitly.
TIME = 0
RAW = 4
PRIOR = 5
EDGE_MODE = 6
MATCHES = 7
DELTA = dict(zip(FAMILIES, range(1, 4), strict=True))
COUNT = dict(zip(FAMILIES, range(8, 11), strict=True))
MATCH = dict(zip(FAMILIES, range(11, 14), strict=True))
CANDIDATE = dict(zip(FAMILIES, range(14, 17), strict=True))
EDGE_INVALID = "-1000000000"
# Avoid dropping a boundary event because simulation seconds round when
# converted to a millisecond difference.
EDGE_WINDOW = "35.000001"
MAX_UPDATE_GAP = "500.000001"


def fallback(family: str) -> str:
    if family not in FAMILIES:
        raise ValueError(f"Unknown PANEL-06 family {family!r}")
    return f"{PREFIX}_{family.upper()}_FALLBACK"


def output(row: dict) -> str:
    family = row["family"]
    fallback(family)
    name = row["lvar"]
    if not VALID_NAME.fullmatch(name):
        raise ValueError(f"Invalid control LVar {name!r}")
    digest = hashlib.sha256(name.encode("ascii")).hexdigest()[:12].upper()
    return f"{PREFIX}_{family.upper()}_{digest}"


def _read(name, unit="number"):
    return f"(L:{name}, {unit})"


def _write(name, unit="number"):
    return f"(>L:{name}, {unit})"


def _increment(name):
    return f"{_read(name)} 1 + {_write(name)}"


def _route_map(rows):
    by_raw = defaultdict(dict)
    outputs = set()
    for row in rows:
        name, family, mode = row["lvar"], row["family"], int(row["mode"])
        event = output(row)
        if mode not in (0, 6, 7):
            raise ValueError(f"Unsupported mode {mode} for {name}")
        if family in by_raw[name] or event in outputs:
            raise ValueError(f"Duplicate PANEL-06 route for {name}/{family}")
        by_raw[name][family] = mode
        outputs.add(event)
    if not by_raw:
        raise ValueError("PANEL-06 route map is empty")
    return sorted(by_raw.items())


def _capture(name, stamp, previous, mode_var, track_mode):
    lines = [
        f"{_read(name)} sp{RAW} {_read(previous)} sp{PRIOR}",
        f"l{RAW} l{PRIOR} != if{{",
        f"l{RAW} {_write(previous)} l{TIME} {_write(stamp)}",
    ]
    if track_mode:
        # Native mode 6 touches value 1. Mode 7 excludes it on both ends.
        lines.append(f"7 l{RAW} 1 == l{PRIOR} 1 == or - {_write(mode_var)}")
    lines.append("}")
    return lines


def _condition(family, mode, mode_var):
    condition = f"l{DELTA[family]} 0 !="
    if mode:
        condition += f" {_read(mode_var)} {mode} == and"
    return condition


def _mark_candidate(index, family, candidate):
    return [
        f"l{COUNT[family]} 1 + sp{COUNT[family]}",
        f"{index} {candidate} * sp{CANDIDATE[family]}",
    ]


def _collect(index, routes, stamp, mode_var):
    fresh = f"l{TIME} {_read(stamp)} - {EDGE_WINDOW} <="
    clear = f"{EDGE_INVALID} {_write(stamp)}"
    if len(routes) == 1:
        ((family, mode),) = routes.items()
        return [
            f"{_condition(family, mode, mode_var)} {fresh} and if{{",
            *_mark_candidate(index, family, "1"),
            clear,
            "}",
        ]
    # One edge can match more than one fired family. Count it for each family,
    # consume it once, and disqualify spatial routing whenever it is shared.
    lines = [fresh + " if{"]
    lines.extend(
        f"{_condition(family, mode, mode_var)} sp{MATCH[family]}"
        for family, mode in routes.items()
    )
    match_count = " ".join(f"l{MATCH[family]}" for family in routes)
    match_count += " +" * (len(routes) - 1)
    lines.extend([f"{match_count} sp{MATCHES}", f"l{MATCHES} 0 != if{{", clear])
    for family in routes:
        lines.extend([
            f"l{MATCH[family]} if{{",
            *_mark_candidate(index, family, f"l{MATCHES} 1 =="),
            "}",
        ])
    lines.extend(["}", "}"])
    return lines


def _dispatch(routes, register):
    """Branch on the selected numeric index in logarithmic depth."""
    if len(routes) == 1:
        return [_increment(routes[0][1])]
    split = len(routes) // 2
    return [
        f"l{register} {routes[split][0]} < if{{",
        *_dispatch(routes[:split], register),
        "} els{",
        *_dispatch(routes[split:], register),
        "}",
    ]


def _code(rows):
    sample, collect, prime = [], [], []
    events = defaultdict(list)
    for index, (name, routes) in enumerate(_route_map(rows), start=1):
        stamp = f"{PREFIX}_EDGE_{index}"
        previous = f"{PREFIX}_RAW_{index}"
        mode_var = f"{PREFIX}_MODE_{index}"
        prime.extend([f"{_read(name)} {_write(previous)}", f"{EDGE_INVALID} {_write(stamp)}"])
        sample.extend(_capture(name, stamp, previous, mode_var, any(routes.values())))
        collect.extend(_collect(index, routes, stamp, mode_var))
        for family in routes:
            events[family].append((index, output({"family": family, "lvar": name})))

    active = f"{PREFIX}_ACTIVE"
    last_time = f"{PREFIX}_TIME"
    clocks = []
    for family, reg in DELTA.items():
        counter = _read(f"T154SND_clk_{family}")
        prior = f"{PREFIX}_LAST_{family.upper()}"
        clocks.append(f"{counter} s{RAW} {_read(prior)} - sp{reg} l{RAW} {_write(prior)}")
        prime.append(f"{counter} {_write(prior)}")

    route = []
    for family, reg in DELTA.items():
        route.append(f"l{reg} 0 != if{{")
        if events[family]:
            route.extend([
                f"l{reg} 1 == l{COUNT[family]} 1 == and l{CANDIDATE[family]} 0 > and if{{",
                *_dispatch(events[family], CANDIDATE[family]),
                "} els{",
                _increment(fallback(family)),
                "}",
            ])
        else:
            route.append(_increment(fallback(family)))
        route.append("}")

    return "\n".join([
        f"{_read('T154_HOST_READY', 'bool')} {_read('T154SND_master_cut', 'bool')} ! and if{{",
        f"(E:SIMULATION TIME, seconds) 1000 * sp{TIME}",
        f"{_read(active, 'bool')} l{TIME} {_read(last_time)} - s{PRIOR} 0 >= and",
        f"l{PRIOR} {MAX_UPDATE_GAP} <= and if{{",
        *clocks,
        *sample,
        "l1 0 != l2 0 != or l3 0 != or if{",
        *(f"0 sp{reg}" for reg in COUNT.values()),
        *(f"0 sp{reg}" for reg in CANDIDATE.values()),
        *collect,
        *route,
        "}",
        "} els{",
        *prime,
        f"1 {_write(active, 'bool')}",
        "}",
        f"l{TIME} {_write(last_time)}",
        "} els{",
        f"{_read(active, 'bool')} if{{ 0 {_write(active, 'bool')} }}",
        "}",
    ])


def patch_model(data: bytes, rows: list[dict]) -> bytes:
    """Replace the existing PANEL-04 component while retaining other model bytes."""
    root = ET.fromstring(data)
    old = root.findall(f".//Component[@ID='{PREVIOUS}']")
    matches = list(OLD_COMPONENT.finditer(data))
    if len(old) != 1 or len(matches) != 1 or PREFIX.encode() in data:
        raise ValueError("Expected one PANEL-04 component and no PANEL-06 component")
    match, = matches
    block = (
        f'<Component ID="{PREFIX}"><UseTemplate Name="ASOBO_GT_Update">'
        "<FREQUENCY>60</FREQUENCY><UPDATE_CODE>"
        + escape(_code(rows))
        + "</UPDATE_CODE></UseTemplate></Component>"
    )
    original_newline = re.search(rb"\r?\n", match.group()) or re.search(rb"\r?\n", data)
    newline = original_newline.group().decode("ascii") if original_newline else "\n"
    result = data[:match.start()] + block.replace("\n", newline).encode("ascii") + data[match.end():]
    ET.fromstring(result)
    return result
