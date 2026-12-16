"""Audit CAL02 producer routes and emit a sandbox-only control prototype."""
import csv
import hashlib
import io
import json
from pathlib import Path
import re
import uuid
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[2] / "Wwise03-CAL02"
KEY = "D30KU_GSH_MODE"
PREFIX = "Play_D30KU_Tu154M_"
UNIT = "AIRCRAFTS/AIRCRAFT_WWISEDATA/AIRCRAFT_PLAYER/D30KU_Tu154M.wwu"
FILES = {
    "stage": "Stage/sound.xml",
    "events": f"Events/{UNIT}",
    "actors": f"Actor-Mixer Hierarchy/{UNIT}",
    "parameters": "Game Parameters/D30KU_Tu154M.wwu",
}
EXCLUDED = re.compile(r"(?:warn|tcas|taws|voice|speech|efb|outside|announc)", re.I)
PARAMETER_ID = "{" + str(uuid.uuid5(uuid.NAMESPACE_URL, f"Wwise03-CAL02/{KEY}")).upper() + "}"


def require(condition, detail):
    if not condition:
        raise ValueError(detail)


def read_routes(stage):
    approved_hash = json.loads((HERE.parent / "results.json").read_text())["stage"]
    require(hashlib.sha256(stage).hexdigest() == approved_hash, "Unexpected CAL02 Stage SHA256")
    with (HERE.parent / "routes.csv").open(newline="", encoding="utf-8-sig") as file:
        rows = list(csv.DictReader(file, delimiter=";"))
    names = {row["event"] for row in rows}
    require(len(rows) == len(names) == 45, "Route count or duplicate")
    for row in rows:
        require(row["view"] == "Inside" and row["source"] == row["rtpc"] == KEY
                and not EXCLUDED.search(row["event"]), row)
    return names


def audit(stage, events, actors, names):
    actor_index = {node.get("ID"): node for node in actors.iter() if node.get("ID")}
    actor_unit = actors.find(".//WorkUnit").get("ID")
    parents = {child: parent for parent in actors.iter() for child in parent}
    stage_views = {}
    for sound in stage.iter("Sound"):
        if sound.get("WwiseData") == "true":
            stage_views.setdefault(sound.get("WwiseEvent"), set()).add(sound.get("ViewPoint"))
    require(all(stage_views.get(name) == {"Inside"} for name in names), "Outside or mixed views")

    records = []
    other_sources = {}
    selected_sources = {}
    for event in events.iter("Event"):
        full_name = event.get("Name")
        name = full_name.removeprefix(PREFIX)
        selected = name in names
        targets = set()
        for action in event.findall("./ChildrenList/Action"):
            ref = action.find("./ReferenceList/Reference[@Name='Target']/ObjectRef")
            kind = action.find("./PropertyList/Property[@Name='ActionType']")
            if not selected and (ref is None or ref.get("ID") not in actor_index):
                continue
            require(ref is not None and ref.get("WorkUnitID") == actor_unit
                    and ref.get("ID") in actor_index, f"Unresolved actor: {name}")
            require(not selected or kind is None or kind.get("Value") == "1", f"Non-play: {name}")
            target = actor_index[ref.get("ID")]
            sounds = [node for node in target.iter("Sound")]
            require(not selected or sounds, f"No terminal sounds: {name}")
            for sound in sounds:
                if selected:
                    targets.add(target.get("ID"))
                    lineage = [sound]
                    while lineage[-1] in parents:
                        lineage.append(parents[lineage[-1]])
                    path = "/".join(node.get("Name", "") for node in reversed(lineage) if node.get("Name"))
                    require(not EXCLUDED.search(path), f"Excluded actor: {path}")
                    output = next((out.get("Name") for node in lineage
                                   if (out := node.find("./ReferenceList/Reference[@Name='OutputBus']/ObjectRef")) is not None), "")
                    records.append({
                        "event": name,
                        "target_id": target.get("ID"),
                        "target": target.get("Name"),
                        "sound_id": sound.get("ID"),
                        "actor_path": path,
                        "output_bus": output,
                    })
                owners = selected_sources if selected else other_sources
                owners.setdefault(sound.get("ID"), set()).add(name)
        require(not selected or targets, f"Event contains no play targets: {name}")

    require({row["event"] for row in records} == names, "Missing event")
    overlaps = {
        sound_id: {"selected_events": sorted(selected_sources[sound_id]),
                   "other_events": sorted(other_sources[sound_id])}
        for sound_id in sorted(selected_sources.keys() & other_sources.keys())
    }
    return records, overlaps


def bind_stage(raw, names):
    require(KEY.encode() not in raw, "Stage already contains a GSH binding")
    new_line = b"\r\n" if b"\r\n" in raw else b"\n"
    sound_element = rb"(?ms)^([ \t]*)<Sound(?=[ \t])[\s\S]*?(?:/>|>)"
    # Anchoring at each opening tag preserves every original byte.
    insertion = new_line + b'      <WwiseRTPC LocalVar="' + KEY.encode()
    insertion += b'" RTPCName="' + KEY.encode() + b'" />'

    def bind(match):
        tag = match.group()
        event = re.search(rb'\bWwiseEvent="([^"]+)"', tag)
        if event is None or event[1].decode() not in names:
            return tag
        require(not tag.endswith(b"/>"), f"Unexpected self-closing event: {event[1]}")
        return tag + insertion

    result = re.sub(sound_element, bind, raw)
    require(result.count(insertion) == len(names) and result.replace(insertion, b"") == raw,
            "Bindings changed unrelated Stage bytes")
    bindings = []
    for sound in ET.fromstring(result).iter("Sound"):
        matches = sound.findall(f"WwiseRTPC[@RTPCName='{KEY}']")
        if matches:
            require(len(matches) == 1 and matches[0].get("LocalVar") == KEY
                    and sound.get("ViewPoint") == "Inside" and sound.get("WwiseData") == "true",
                    sound.attrib)
            bindings.append(sound.get("WwiseEvent"))
    require(len(bindings) == len(names) and set(bindings) == names, "Wrong binding parents")
    return result


def create_parameter(raw):
    require(KEY.encode() not in raw and PARAMETER_ID.encode() not in raw, "Parameter collision")
    template = ET.fromstring(raw).find(".//GameParameter[@Name='D30KU_WINDOW_TAS']")
    require(template is not None, "Missing ramping template")
    template.attrib.update(Name=KEY, ID=PARAMETER_ID)
    values = {"Min": "0", "Max": "1", "InitialValue": "0",
              "RTPCRamping": "2", "FilterTimeUp": "0.18", "FilterTimeDown": "0.18"}
    properties = template.findall("./PropertyList/Property")
    require({prop.get("Name") for prop in properties} == values.keys(), "Unexpected template properties")
    for prop in properties:
        prop.set("Value", values[prop.get("Name")])
    ET.indent(template, space="\t", level=4)
    newline = b"\r\n" if b"\r\n" in raw else b"\n"
    insertion = b"\t" * 4 + ET.tostring(template, encoding="utf-8").replace(b"\n", newline) + newline
    closing = b"\t" * 3 + b"</ChildrenList>"
    require(raw.count(closing) == 1, "Ambiguous Game Parameter insertion")
    result = raw.replace(closing, insertion + closing)
    require(result.replace(insertion, b"") == raw, "Unrelated Game Parameter bytes changed")
    generated = ET.fromstring(result).find(f".//GameParameter[@Name='{KEY}']")
    require(generated is not None and generated.get("ID") == PARAMETER_ID, "Wrong Game Parameter")
    require({p.get("Name"): p.get("Value") for p in generated.findall("./PropertyList/Property")}
            == values, "Wrong Game Parameter values")
    return result


def main():
    raw = {name: (PROJECT / file).read_bytes() for name, file in FILES.items()}
    names = read_routes(raw["stage"])
    records, overlaps = audit(*(ET.fromstring(raw[name]) for name in ("stage", "events", "actors")), names)
    stage = bind_stage(raw["stage"], names)
    parameter = create_parameter(raw["parameters"])
    report = {
        "event_count": len(names),
        "play_routes": len(records),
        "distinct_targets": len({row["target_id"] for row in records}),
        "distinct_terminal_sounds": len({row["sound_id"] for row in records}),
        "shared_with_other_events": overlaps,
        "inputs_sha256": {name: hashlib.sha256(data).hexdigest() for name, data in raw.items()},
    }
    for name, original in raw.items():
        require((PROJECT / FILES[name]).read_bytes() == original, f"Source changed: {name}")
    table = io.StringIO(newline="")
    writer = csv.DictWriter(table, fieldnames=records[0].keys(), lineterminator="\n")
    writer.writeheader()
    writer.writerows(sorted(records, key=lambda row: (row["event"], row["actor_path"])))
    (HERE / "actor_routes.csv").write_text(table.getvalue(), encoding="utf-8")
    (HERE / "sound.sandbox.xml").write_bytes(stage)
    (HERE / "D30KU_Tu154M.game_parameters.sandbox.wwu").write_bytes(parameter)
    (HERE / "verification.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
