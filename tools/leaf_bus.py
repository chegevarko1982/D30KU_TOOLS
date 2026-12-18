"""Migrate and validate D30KU's Wwise output routes."""

import argparse
from pathlib import Path
import xml.etree.ElementTree as ET


ACTOR = Path("Actor-Mixer Hierarchy/AIRCRAFTS/AIRCRAFT_WWISEDATA/AIRCRAFT_PLAYER/D30KU_Tu154M.wwu")
MIXER = Path("Master-Mixer Hierarchy/Default Work Unit.wwu")
BUS_TAGS = {"Bus", "AuxBus"}
VOICE_TAGS = {"Sound", "BlendContainer", "RandomSequenceContainer"}
OUTPUT = "./ReferenceList/Reference[@Name='OutputBus']"
OVERRIDE = "./PropertyList/Property[@Name='OverrideOutput']"
WINDS = "winds_inside_generic"
HOWL_VIEW = "Inside"
HOWL_BUS = "jetwhine_inside_generic"


def window_bus(name):
    """Map a WINDOW-01/02 source name to its inside leaf."""
    if name.endswith("_wind"):
        return WINDS
    if "_apu_" in name or "_gpu_" in name:
        return "miscellaneous_inside_generic"
    if "_compressor_whine_" in name:
        return "jetwhine_inside_generic"
    if "_exhaust_" in name:
        return "combustion_inside_generic"
    raise ValueError(f"No WINDOW routing rule for {name}")


class MixerBuses:
    """Index the SDK mixer by GUID and resolve the selected leaves by name."""

    def __init__(self, root):
        self.buses = {}
        self.by_name = {}
        parents = {child: node for node in root.iter() for child in node}
        for node in root.iter():
            if node.tag not in BUS_TAGS:
                continue
            owner = parents[node]
            while owner.tag != "WorkUnit":
                owner = parents[owner]
            route = (node.get("Name"), node.get("ID"), owner.get("ID"))
            name, guid, _ = route
            leaf = not any(child is not node and child.tag in BUS_TAGS for child in node.iter())
            if guid.lower() in self.buses:
                raise ValueError(f"Duplicate mixer bus ID {guid}")
            self.buses[guid.lower()] = (route, leaf)
            self.by_name.setdefault(name, []).append((route, leaf))

    def route(self, name):
        matches = self.by_name.get(name, [])
        if len(matches) != 1 or not matches[0][1]:
            raise ValueError(f"Expected a unique leaf mixer bus named {name}")
        return matches[0][0]

    def resolve(self, reference):
        route, leaf = self.buses.get(reference.get("ID", "").lower(), (None, False))
        if route is None:
            raise ValueError(f"unknown output bus {reference.attrib}")
        name, _, workunit = route
        if reference.get("Name") != name or reference.get("WorkUnitID", "").lower() != workunit.lower():
            raise ValueError(f"inconsistent output bus reference {reference.attrib}")
        return name, leaf


def _output_routes(node, inherited=None):
    overrides = node.findall(OVERRIDE)
    if overrides:
        if len(overrides) != 1:
            raise ValueError(f"{node.get('Name')}: multiple OverrideOutput properties")
        value = overrides[0].get("Value", "").lower()
        if value not in {"false", "true"}:
            raise ValueError(f"{node.get('Name')}: unsupported OverrideOutput value")
        if value == "true":
            refs = node.findall(f"{OUTPUT}/ObjectRef")
            if len(node.findall(OUTPUT)) != 1 or len(refs) != 1:
                raise ValueError(f"{node.get('Name')}: expected one OutputBus reference")
            inherited = refs[0]
    if node.tag in VOICE_TAGS:
        yield node, inherited
    for child in node:
        yield from _output_routes(child, inherited)


def _list(node, tag, before):
    result = node.find(tag)
    if result is None:
        result = ET.Element(tag)
        index = next((i for i, child in enumerate(node) if child.tag in before), len(node))
        node.insert(index, result)
    return result


def set_output_bus(node, bus):
    """Enable an explicit output override with an existing mixer bus tuple."""
    props = _list(node, "PropertyList", {"ReferenceList", "ChildrenList", "ObjectLists"})
    override = node.find(OVERRIDE)
    if override is None:
        override = ET.SubElement(props, "Property")
    override.attrib.update(Name="OverrideOutput", Type="bool", Value="True")
    refs = _list(node, "ReferenceList", {"ChildrenList", "ObjectLists"})
    ref = node.find(OUTPUT)
    if ref is None:
        ref = ET.SubElement(refs, "Reference", Name="OutputBus")
    target = ref.find("ObjectRef")
    if target is None:
        target = ET.SubElement(ref, "ObjectRef")
    name, guid, workunit = bus
    target.attrib.update(Name=name, ID=guid, WorkUnitID=workunit)


def check_routes(actor, buses):
    errors = []
    count = 0
    for node, ref in _output_routes(actor):
        count += 1
        try:
            if ref is None:
                raise ValueError("no effective OutputBus")
            name, leaf = buses.resolve(ref)
            if not leaf:
                raise ValueError(f"routes to non-leaf bus {name}")
        except ValueError as exc:
            errors.append(f"{node.tag} {node.get('Name')}: {exc}")
    if not count:
        raise ValueError("Actor-Mixer work unit contains no Sound or BlendContainer")
    if errors:
        raise ValueError(f"{len(errors)} invalid output routes\n" + "\n".join(errors[:12]))
    return count


def _destination(node, current, leaf):
    name = node.get("Name", "")
    if node.tag == "RandomSequenceContainer" and name.startswith("panel"):
        return "instrument_inside_generic"
    if name.startswith("win01_"):
        return window_bus(name)
    if name in {"d30ku_window_left", "d30ku_window_right", "air02_inside"}:
        return WINDS
    if name in {f"motor_aux_eng{i}_non_combustion" for i in range(1, 4)}:
        return HOWL_BUS
    if name == "motor_aux_starter_cutout_inside":
        return "jetwhine_inside_generic"
    if name == "motor_aux_starter_cutout_outside":
        return "jetwhine_outside_generic"
    if leaf:
        return current
    return {
        "engine_outside": "combustion_outside_generic",
        "engine_inside": "combustion_inside_generic",
        "jetwhine_outside": "jetwhine_outside_generic",
        "combustion_outside": "combustion_outside_generic",
    }.get(current)


def apply_routes(actor, buses):
    """Update authored routes in place and verify the resulting actor tree."""
    changes = []
    for node, ref in _output_routes(actor):
        current, leaf = buses.resolve(ref) if ref is not None else (None, False)
        name = _destination(node, current, leaf)
        if name is None:
            raise ValueError(f"No migration rule for {node.get('Name')} on {current}")
        if name != current or node.find(OUTPUT) is None:
            changes.append((node, buses.route(name)))
    for node, route in changes:
        set_output_bus(node, route)
    check_routes(actor, buses)
    return len(changes)


def _howl_bindings(root):
    for engine in ("1", "2", "3"):
        path = f"./EngineSoundPresets/Sound[@WwiseEvent='NonCombustion'][@EngineIndex='{engine}']"
        sounds = root.findall(path)
        if len(sounds) != 1 or sounds[0].get("WwiseData") != "true":
            raise ValueError(f"Expected one Wwise NonCombustion binding for engine {engine}")
        yield sounds[0]


def _parse(path):
    return ET.parse(path, parser=ET.XMLParser(target=ET.TreeBuilder(insert_comments=True)))


def check(project, sound_xml=None):
    """Validate all effective Sound and BlendContainer output routes."""
    count = check_routes(_parse(project / ACTOR).getroot(),
                         MixerBuses(_parse(project / MIXER).getroot()))
    if sound_xml is not None:
        for sound in _howl_bindings(_parse(sound_xml).getroot()):
            if sound.get("ViewPoint") != HOWL_VIEW:
                raise ValueError(f"NonCombustion engine {sound.get('EngineIndex')} must use {HOWL_VIEW}")
    return count


def apply(project, sound_xml=None):
    """Migrate an isolated authoring project and optionally its paired sound.xml."""
    actor = _parse(project / ACTOR)
    buses = MixerBuses(_parse(project / MIXER).getroot())
    routes = apply_routes(actor.getroot(), buses)
    bindings = 0
    if sound_xml is not None:
        doc = _parse(sound_xml)
        for sound in _howl_bindings(doc.getroot()):
            if sound.get("ViewPoint") != HOWL_VIEW:
                sound.set("ViewPoint", HOWL_VIEW)
                bindings += 1
        if bindings:
            sound_xml.write_bytes(ET.tostring(doc.getroot(), encoding="utf-8", xml_declaration=True))
    if routes:
        ET.indent(actor, space="\t")
        (project / ACTOR).write_bytes(ET.tostring(actor.getroot(), encoding="utf-8", xml_declaration=True))
    return routes, bindings


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("apply", "check"))
    parser.add_argument("project", type=Path)
    parser.add_argument("--sound-xml", type=Path)
    args = parser.parse_args()
    try:
        if args.command == "apply":
            routes, bindings = apply(args.project, args.sound_xml)
            print(f"Updated {routes} routes and {bindings} howl bindings")
        count = check(args.project, args.sound_xml)
    except (ValueError, OSError, ET.ParseError) as exc:
        parser.exit(1, f"{exc}\n")
    print(f"PASS leaf routes for {count} sounds and blend containers")


if __name__ == "__main__":
    main()
