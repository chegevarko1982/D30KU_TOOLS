"""Rebase the DevMode sound.xml overrides onto an updated aircraft sound.xml."""

import argparse
from collections import Counter, defaultdict, deque
from copy import deepcopy
import json
from pathlib import Path, PureWindowsPath
import sys
import xml.etree.ElementTree as ET


ROOT = Path(__file__).resolve().parents[1]
BASELINE = ROOT / "Tu154M-v0.5.5-Full/SDK-Dev/SDKProject/Baseline/sound.xml"
PATCH = ROOT / "DevMode/PackageSources/Audio/sound.xml"
BANK = ROOT / "WwiseProject/GeneratedSoundBanks/Windows/D30KU_Tu154M.xml"
ROUTE_KEYS = (
    "WwiseEvent", "EngineIndex", "StateFrom", "StateTo", "ViewPoint",
    "CustomSuffix", "LocalVar", "SimVar", "Index",
)


def parse(path):
    parser = ET.XMLParser(target=ET.TreeBuilder(insert_comments=True, insert_pis=True))
    return ET.parse(path, parser=parser).getroot()


def signature(node, omit=()):
    if node is None:
        return None
    return (
        node.tag, tuple(sorted((k, v) for k, v in node.attrib.items() if k not in omit)),
        (node.text or "").strip(), tuple(signature(child) for child in node),
    )


def route(node, keys):
    if node.tag != "Sound":
        return signature(node)
    return node.tag, tuple(node.get(key) for key in keys)


def align(before, after):
    """Match unchanged occurrences first, then unambiguous routing keys and renames."""
    matches = {}
    unpaired = set(after)
    exact = defaultdict(deque)
    for node in after:
        exact[signature(node)].append(node)
    for node in before:
        equivalents = exact[signature(node)]
        if equivalents:
            matches[node] = equivalents.popleft()
            unpaired.remove(matches[node])

    def match_unique(key):
        left = defaultdict(list)
        right = defaultdict(list)
        for node in before:
            if node not in matches:
                left[key(node)].append(node)
        for node in after:
            if node in unpaired:
                right[key(node)].append(node)
        for identity in left.keys() & right.keys():
            if len(left[identity]) == len(right[identity]) == 1:
                matches[left[identity][0]] = right[identity][0]
                unpaired.remove(right[identity][0])

    match_unique(lambda node: route(node, ROUTE_KEYS + ("FileName",)))
    match_unique(lambda node: route(node, ROUTE_KEYS))
    # A renamed key still has the same surrounding XML. LocalVar and SimVar
    # are considered together because a trigger can switch between the two.
    for keys in (("WwiseEvent",), ("LocalVar", "SimVar"), ("CustomSuffix",),
                 ("ViewPoint",), ("EngineIndex",), ("StateFrom", "StateTo"), ("Index",)):
        match_unique(lambda node: signature(node, omit=keys))
        remaining = tuple(k for k in ROUTE_KEYS if k not in keys) + ("FileName",)
        match_unique(lambda node: (
            route(node, remaining) if node.get("FileName") else signature(node)
        ))
    return matches, [node for node in after if node in unpaired]


def describe(node):
    keys = ROUTE_KEYS + ("FileName",)
    attrs = ", ".join(f"{key}={node.get(key)!r}" for key in keys if key in node.attrib)
    return f"<{node.tag}> {attrs}".rstrip()


def choose(before, upstream, patch, label, conflicts):
    if upstream == before:
        return patch
    if patch in (before, upstream):
        return upstream
    conflicts.append(f"{label}: upstream and DevMode changed the same value")
    return patch


def merge_sound(before, upstream, patch, label, conflicts):
    identities = [signature(node) for node in (before, upstream, patch)]
    if identities[0] == identities[1]:
        return deepcopy(patch)
    if identities[2] in identities[:2]:
        return deepcopy(upstream)
    if upstream is None or patch is None or before.tag != "Sound":
        conflicts.append(f"{label}: incompatible edits or removal")
        return deepcopy(patch)

    merged = deepcopy(patch)
    for name in dict.fromkeys((*patch.attrib, *upstream.attrib, *before.attrib)):
        value = choose(before.get(name), upstream.get(name), patch.get(name),
                       f"{label} @{name}", conflicts)
        if value is None:
            merged.attrib.pop(name, None)
        else:
            merged.set(name, value)
    merged.text = choose(
        (before.text or "").strip(), (upstream.text or "").strip(),
        (patch.text or "").strip(), f"{label} text", conflicts,
    )
    child_signatures = [tuple(signature(child) for child in node)
                        for node in (before, upstream, patch)]
    children = choose(*child_signatures, f"{label} children", conflicts)
    if children == child_signatures[1]:
        merged[:] = deepcopy(list(upstream))
    return merged


def insert_missing(primary, secondary):
    """Insert secondary-only nodes before their next shared anchor, if any."""
    shared = set(primary) & set(secondary)
    additions = defaultdict(list)
    next_anchor = None
    for node in reversed(secondary):
        if node in shared:
            next_anchor = node
        else:
            additions[next_anchor].append(node)
    ordered = []
    for node in primary:
        ordered.extend(reversed(additions[node]))
        ordered.append(node)
    ordered.extend(reversed(additions[None]))
    return ordered


def merge_section(before, upstream, patch, conflicts):
    fingerprints = [signature(node) for node in (before, upstream, patch)]
    if fingerprints[0] == fingerprints[1]:
        return deepcopy(patch)
    if fingerprints[2] in fingerprints[:2]:
        return deepcopy(upstream)
    label = before.tag if before is not None else patch.tag
    if upstream is None or patch is None or label == "WwisePackages" or not isinstance(label, str):
        conflicts.append(f"<{label}>: incompatible section edits or removal")
        return deepcopy(patch)
    if before is None:
        before = ET.Element(label)

    left_map, upstream_added = align(list(before), list(upstream))
    right_map, patch_added = align(list(before), list(patch))
    upstream_keys = {new: old for old, new in left_map.items()}
    patch_keys = {new: old for old, new in right_map.items()}
    entries = {}
    for number, old in enumerate(before, start=1):
        context = f"{label} #{number} {describe(old)}"
        result = merge_sound(old, left_map.get(old), right_map.get(old), context, conflicts)
        if result is not None:
            entries[old] = result

    # Collapse identical concurrent additions and flag distinct definitions of
    # a shared Wwise route or of the same legacy route and WAV.
    upstream_signatures = defaultdict(deque)
    for remote in upstream_added:
        upstream_signatures[signature(remote)].append(remote)
    for local in patch_added:
        entries[local] = deepcopy(local)
        duplicates = upstream_signatures[signature(local)]
        if duplicates:
            upstream_keys[duplicates.popleft()] = local
    shared_additions = set(upstream_keys.values())
    local_addition_routes = {
        route(node, ROUTE_KEYS + ("FileName",)) for node in patch_added
        if node not in shared_additions
    }
    for remote in upstream_added:
        if remote not in upstream_keys:
            entries[remote] = deepcopy(remote)
            if route(remote, ROUTE_KEYS + ("FileName",)) in local_addition_routes:
                conflicts.append(f"{label} {describe(remote)}: conflicting additions")

    def surviving(order, keys):
        return [keys.get(node, node) for node in order if keys.get(node, node) in entries]

    old_order = [node for node in before if node in entries]
    local_order = surviving(patch, patch_keys)
    new_order = surviving(upstream, upstream_keys)
    local_common = [node for node in local_order if node in left_map]
    new_common = [node for node in new_order if node in right_map]
    common = [node for node in old_order if node in left_map and node in right_map]
    if new_common != common and local_common not in (common, new_common):
        conflicts.append(f"{label}: upstream and DevMode reordered the same sounds")
    order = (insert_missing(new_order, local_order)
             if local_common == common and new_common != common
             else insert_missing(local_order, new_order))

    merged = ET.Element(label)
    for name in dict.fromkeys((*patch.attrib, *upstream.attrib, *before.attrib)):
        value = choose(before.get(name), upstream.get(name), patch.get(name),
                       f"{label} @{name}", conflicts)
        if value is not None:
            merged.set(name, value)
    merged.extend(entries[node] for node in order)
    return merged


def sections(root):
    if root.tag != "SoundInfo":
        raise ValueError(f"Expected <SoundInfo>, found <{root.tag}>")
    by_tag = {}
    metadata = 0
    for node in root:
        tag = node.tag
        if not isinstance(tag, str):
            metadata += 1
            tag = (tag, metadata)
        if tag in by_tag:
            raise ValueError(f"Duplicate top-level section <{tag}>")
        by_tag[tag] = node
    return by_tag


def rebase(baseline, new_base, patch):
    old, upstream, local = map(sections, (baseline, new_base, patch))
    conflicts = []
    merged = ET.Element("SoundInfo")
    for name in dict.fromkeys((*patch.attrib, *new_base.attrib, *baseline.attrib)):
        value = choose(baseline.get(name), new_base.get(name), patch.get(name),
                       f"SoundInfo @{name}", conflicts)
        if value is not None:
            merged.set(name, value)
    for tag in insert_missing(list(local), list(upstream)):
        section = merge_section(old.get(tag), upstream.get(tag), local.get(tag), conflicts)
        if section is not None:
            merged.append(section)
    return merged, conflicts


def references(root, attrs):
    return Counter(f"{key}={node.get(key)}" for node in root.iter()
                   for key in attrs if node.get(key))


def diff(baseline, new_base):
    old, new = map(sections, (baseline, new_base))
    report = {"added": [], "removed": [], "changed": []}
    for tag in dict.fromkeys((*old, *new)):
        before = old[tag].findall("Sound") if tag in old else []
        after = new[tag].findall("Sound") if tag in new else []
        matches, added = align(before, after)
        report["added"].extend(f"{tag}: {describe(node)}" for node in added)
        for previous in before:
            current = matches.get(previous)
            if current is None:
                report["removed"].append(f"{tag}: {describe(previous)}")
            elif signature(previous) != signature(current):
                report["changed"].append({
                    "section": tag, "before": describe(previous), "after": describe(current),
                    "attributes": {key: [previous.get(key), current.get(key)]
                                   for key in dict.fromkeys((*previous.attrib, *current.attrib))
                                   if previous.get(key) != current.get(key)},
                    "children_changed": tuple(map(signature, previous)) != tuple(map(signature, current)),
                })
    for name, attrs in (("wav", ("FileName",)), ("variables", ("LocalVar", "SimVar"))):
        before, after = references(baseline, attrs), references(new_base, attrs)
        report[name] = {"added": dict(after - before), "removed": dict(before - after)}
    return report


def wav_path(filename):
    path = PureWindowsPath(filename)
    if path.anchor or ".." in path.parts or not path.name:
        raise ValueError(f"invalid relative WAV path {filename!r}")
    if path.suffix.casefold() != ".wav":
        path = path.with_name(path.name + ".wav")
    return Path(*path.parts)


def validate(root, bank, wav_dirs):
    errors = set()
    seen_wavs = set()
    package = root.find("./WwisePackages/MainPackage")
    bank_name = package.get("Name") if package is not None else None
    banks = list(bank.iter("SoundBank"))
    selected = [item for item in banks if item.findtext("ShortName") == bank_name]
    if bank_name and not selected:
        errors.add(f"MainPackage {bank_name!r} absent from bank metadata")
    if not bank_name and len(banks) == 1:
        selected = banks
        bank_name = banks[0].findtext("ShortName")
    events = {node.get("Name") for item in selected for node in item.iter("Event")}
    rtpcs = {node.get("Name") for item in selected for node in item.iter("GameParameter")}
    for sound in root.iter("Sound"):
        if sound.get("WwiseData", "").casefold() == "true":
            name = sound.get("WwiseEvent")
            index = sound.get("EngineIndex")
            suffix = sound.get("CustomSuffix")
            label = describe(sound)
            if name in {"Combustion", "NonCombustion"}:
                if not index or (name == "Combustion" and not suffix):
                    errors.add(f"{label}: incomplete engine Wwise event route")
                    continue
                name = (f"eng{index}_combustion_{suffix}" if name == "Combustion"
                        else f"eng{index}_non_combustion")
            if not name or (name not in events and f"Play_{bank_name}_{name}" not in events):
                errors.add(f"{label}: missing Wwise event {name!r}")
        filename = sound.get("FileName")
        if not filename and sound.get("WwiseData", "").casefold() == "false":
            errors.add(f"{describe(sound)}: missing legacy FileName")
        for item in filename.split(",") if filename is not None else ():
            item = item.strip()
            if item in seen_wavs:
                continue
            seen_wavs.add(item)
            try:
                path = wav_path(item)
            except ValueError as exc:
                errors.add(str(exc))
            else:
                if not any((directory / path).is_file() for directory in wav_dirs):
                    errors.add(f"missing WAV {path}")
    for rtpc in root.iter("WwiseRTPC"):
        name = rtpc.get("RTPCName")
        if not name or name not in rtpcs:
            errors.add(f"{describe(rtpc)}: missing Wwise RTPC {name!r}")
    return sorted(errors)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("new_base", type=Path, help="sound.xml from the updated aircraft")
    parser.add_argument("--baseline", type=Path, default=BASELINE)
    parser.add_argument("--patch", type=Path, default=PATCH, help="current DevMode sound.xml")
    parser.add_argument("--bank", type=Path, default=BANK, help="generated SoundBank XML")
    parser.add_argument("--wav-dir", type=Path, action="append", default=[],
                        help="additional loose WAV source directory, repeatable")
    parser.add_argument("--output", type=Path, help="new candidate XML path, must not exist")
    parser.add_argument("--json", action="store_true", help="print a detailed JSON report")
    args = parser.parse_args(argv)
    try:
        baseline, upstream, patch = (parse(path) for path in
                                     (args.baseline, args.new_base, args.patch))
        report = diff(baseline, upstream)
        merged, conflicts = rebase(baseline, upstream, patch)
        wav_dirs = [args.new_base.parent, args.patch.parent, *args.wav_dir]
        errors = validate(merged, parse(args.bank), wav_dirs)
        report.update(conflicts=conflicts, validation_errors=errors)
        if args.json:
            print(json.dumps(report, indent=2))
        else:
            for name in ("added", "removed", "changed"):
                for entry in report[name]:
                    print(f"{name}: {entry}")
            print(f"Upstream sounds: {len(report['added'])} added, "
                  f"{len(report['removed'])} removed, {len(report['changed'])} changed")
            for name in ("wav", "variables"):
                for change, counts in report[name].items():
                    for reference, count in sorted(counts.items()):
                        print(f"{name} {change}: {reference} ({count})")
            for problem in (*conflicts, *errors):
                print(problem, file=sys.stderr)
        if conflicts or errors:
            return 1
        if args.output is not None:
            ET.indent(merged, space="  ")
            data = ET.tostring(merged, encoding="utf-8", xml_declaration=True) + b"\n"
            candidate = args.output.open("xb")
            try:
                with candidate:
                    candidate.write(data)
            except OSError:
                args.output.unlink()
                raise
        if not args.json:
            print(f"Validated candidate{f' written to {args.output}' if args.output else ''}")
    except (OSError, ValueError, ET.ParseError) as exc:
        print(f"sound.xml sync: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
