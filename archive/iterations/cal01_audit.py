"""Read-only inventory of attenuation, sound leaves and Stage links in Wwise."""

import argparse
from collections import Counter, defaultdict
import csv
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import xml.etree.ElementTree as ET


ROOT = Path(__file__).resolve().parent
PROJECT = ROOT / "Wwise03-DOOR02"
REPORT = ROOT / ".astra" / "cal01" / "att" / "audit"
POSITIONING_TYPES = {
    "ActorMixer", "Sound", "BlendContainer", "RandomSequenceContainer",
    "SwitchContainer", "MusicSegment", "MusicTrack",
}


@dataclass
class Entry:
    node: ET.Element
    file: str
    unit: str
    path: tuple
    parents: tuple

    @property
    def id(self):
        return self.node.get("ID", "").upper()

    @property
    def name(self):
        return self.node.get("Name", "")


def read_units(project, category):
    files = sorted((project / category).rglob("*.wwu"))
    if not files:
        raise ValueError(f"No work units under {project / category}")
    entries = []
    for file in files:
        relative = file.relative_to(project).as_posix()
        root = ET.parse(file).getroot()
        for work_unit in root.findall(".//WorkUnit"):
            if work_unit.find("./ChildrenList") is not None:
                scan_tree(work_unit, relative, work_unit.get("ID", "").upper(), (), (), entries)
    return entries, [file.relative_to(project).as_posix() for file in files]


def scan_tree(node, file, unit, path, parents, entries):
    path = (*path, node.get("Name", node.tag))
    entry = Entry(node, file, unit, path, parents)
    entries.append(entry)
    for child in node.findall("./ChildrenList/*"):
        scan_tree(child, file, unit, path, (*parents, entry), entries)


def properties(node):
    return {element.get("Name"): element.get("Value", element.findtext("./ValueList/Value", ""))
            for element in node.findall("./PropertyList/Property")}


def value_is_true(value):
    return value.lower() in {"true", "1"}


def config_signature(element, *, ignore_root_identity=True):
    """Ignore top-level object identity and generated Curve IDs only."""

    def content(node):
        ignored = {"ID", "ShortID", "Name"} if node is element and ignore_root_identity else set()
        if node.tag == "Curve":
            ignored = {"ID", "ShortID"}
        attributes = sorted((key, val) for key, val in node.attrib.items() if key not in ignored)
        return node.tag, attributes, (node.text or "").strip(), [content(child) for child in node]

    payload = json.dumps(content(element), ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(payload.encode()).hexdigest()


def index(entries, field):
    grouped = defaultdict(list)
    for entry in entries:
        grouped[getattr(entry, field)].append(entry)
    return grouped


def route_name(package, section, sound):
    event = sound.get("WwiseEvent", "")
    if section == "EngineSoundPresets":
        engine = sound.get("EngineIndex", "")
        aliases = {"Combustion": "combustion", "NonCombustion": "non_combustion",
                   "Starter": "starter"}
        if engine and event in aliases:
            event = f"eng{engine}_{aliases[event]}"
    suffix = sound.get("CustomSuffix")
    if suffix:
        event = f"{event}_{suffix.lstrip('_')}"
    return f"Play_{package}_{event}" if package and event else ""


def stage_links(project, events):
    root = ET.parse(project / "Stage" / "sound.xml").getroot()
    packages = [item.get("Name") for item in root.findall("./WwisePackages/MainPackage")]
    package = packages[0] if len(packages) == 1 else ""
    rows = []
    for section in root:
        for sound in section.iter("Sound"):
            if not value_is_true(sound.get("WwiseData", "")):
                continue
            name = route_name(package, section.tag, sound)
            matches = events.get(name, [])
            rows.append(dict(
                section=section.tag, slot=len(rows) + 1, wwise_event=sound.get("WwiseEvent", ""),
                engine_index=sound.get("EngineIndex", ""), suffix=sound.get("CustomSuffix", ""),
                view=sound.get("ViewPoint", ""),
                xyz=" ".join(sound.get(f"Position{axis}", "") for axis in "XYZ").strip(),
                event=name, status="bound" if len(matches) == 1 else "missing" if not matches else "ambiguous",
            ))
    return rows, packages


def audit(project):
    raw_attenuations, att_files = read_units(project, "Attenuations")
    hierarchy, am_files = read_units(project, "Actor-Mixer Hierarchy")
    raw_events, event_files = read_units(project, "Events")
    attenuations = [entry for entry in raw_attenuations if entry.node.tag == "Attenuation"]
    objects = [entry for entry in hierarchy if entry.node.tag in POSITIONING_TYPES]
    events = [entry for entry in raw_events if entry.node.tag == "Event"]
    att_ids = index(attenuations, "id")
    obj_ids = index(objects, "id")
    event_names = index(events, "name")
    stage, packages = stage_links(project, event_names)
    stage_count = Counter(row["event"] for row in stage if row["status"] == "bound")
    issues = []

    for label, grouped in (("attenuation_id", att_ids), ("attenuation_name", index(attenuations, "name")),
                           ("hierarchy_id", obj_ids), ("event_name", event_names)):
        for value, matches in grouped.items():
            if len(matches) > 1 or not value:
                issues.append((f"duplicate_or_empty_{label}", value, " | ".join(x.file for x in matches)))

    references = []
    by_object = defaultdict(list)
    direct_count = Counter()
    for entry in objects:
        for ref in entry.node.findall("./ReferenceList/Reference[@Name='Attenuation']"):
            target = ref.find("ObjectRef")
            ident = target.get("ID", "").upper() if target is not None else ""
            label = target.get("Name", "") if target is not None else ""
            unit = target.get("WorkUnitID", "").upper() if target is not None else ""
            matches = att_ids.get(ident, []) if ident else []
            status = "resolved" if len(matches) == 1 else "unresolved" if not matches else "ambiguous"
            resolved = matches[0] if status == "resolved" else None
            if resolved:
                direct_count[ident] += 1
                if unit != resolved.unit or label != resolved.name:
                    issues.append(("attenuation_ref_metadata", entry.name, f"{label} {ident} {unit}"))
            else:
                issues.append((f"attenuation_ref_{status}", entry.name, f"{label} {ident}"))
            row = dict(object_id=entry.id, object_name=entry.name, object_type=entry.node.tag,
                       file=entry.file, workunit=entry.unit, attenuation_id=ident, attenuation_name=label,
                       attenuation_workunit=unit, override=properties(entry.node).get("OverridePositioning", ""),
                       status=status)
            references.append(row)
            by_object[entry.id].append(row)

    plays = []
    events_by_target = defaultdict(set)
    for entry in events:
        for action in entry.node.findall("./ChildrenList/Action"):
            if properties(action).get("ActionType", "1") != "1":
                continue
            target = action.find("./ReferenceList/Reference[@Name='Target']/ObjectRef")
            ident = target.get("ID", "").upper() if target is not None else ""
            label = target.get("Name", "") if target is not None else ""
            matches = obj_ids.get(ident, []) if ident else []
            status = "resolved" if len(matches) == 1 else "unresolved" if not matches else "ambiguous"
            if status == "resolved":
                events_by_target[ident].add(entry.name)
                unit = target.get("WorkUnitID", "").upper()
                if unit != matches[0].unit or label != matches[0].name:
                    issues.append(("event_target_metadata", entry.name, f"{label} {ident} {unit}"))
            else:
                issues.append((f"event_target_{status}", entry.name, f"{label} {ident}"))
            plays.append(dict(event=entry.name, event_id=entry.id, event_file=entry.file,
                              target_id=ident, target_name=label, stage_routes=stage_count[entry.name],
                              status=status))

    effective_count = Counter()
    staged_count = Counter()
    leaves = []
    position_props = {entry.id: properties(entry.node) for entry in objects}
    for entry in objects:
        if entry.node.tag != "Sound":
            continue
        chain = [ancestor for ancestor in (*entry.parents, entry) if ancestor.node.tag in POSITIONING_TYPES]
        play_events = set().union(*(events_by_target[o.id] for o in chain))
        stage_events = {event for event in play_events if stage_count[event]}
        owner = next((o for o in reversed(chain)
                      if value_is_true(position_props[o.id].get("OverridePositioning", ""))), None)
        props = position_props[owner.id] if owner else {}
        mode = props.get("3DSpatialization", "0")
        status = "not_spatial" if mode == "0" else "no_attenuation"
        sources = by_object.get(owner.id, []) if owner else []
        ident, label = "", ""
        if mode != "0":
            if sources:
                source = sources[0]
                ident, label = source["attenuation_id"], source["attenuation_name"]
                status = source["status"] if len(sources) == 1 else "multiple_refs"
            if status == "resolved":
                effective_count[ident] += 1
                if stage_events:
                    staged_count[ident] += 1
            else:
                issues.append((f"spatial_sound_{status}", entry.name, ident))
        leaves.append(dict(
            sound=entry.name, sound_id=entry.id, file=entry.file, path="/".join(entry.path),
            positioning_owner=owner.name if owner else "", positioning_owner_id=owner.id if owner else "",
            spatialization=mode, inheritance="default" if not owner else "local" if owner.id == entry.id else "inherited",
            attenuation_id=ident, attenuation_name=label, attenuation_status=status,
            events=" | ".join(sorted(play_events)), stage_events=" | ".join(sorted(stage_events)),
            stage_routes=sum(stage_count[event] for event in stage_events),
        ))

    duplicate_groups = defaultdict(list)
    dry_groups = defaultdict(list)
    signatures = {}
    for entry in attenuations:
        signature = config_signature(entry.node)
        signatures[id(entry)] = signature
        duplicate_groups[signature].append(entry)
        dry = entry.node.find("./CurveUsageInfoList/VolumeDryUsage")
        if dry is not None and dry.findall(".//PointList/Point"):
            dry_groups[config_signature(dry, ignore_root_identity=False)].append(entry)
    rows = []
    duplicates = []
    for scope, groups in (("attenuation", duplicate_groups), ("volume_dry", dry_groups)):
        for signature, matches in sorted(groups.items()):
            if len(matches) > 1:
                duplicates.append(dict(scope=scope, signature=signature, objects=" | ".join(e.name for e in matches),
                                       ids=" | ".join(e.id for e in matches),
                                       files=" | ".join(e.file for e in matches)))
    for entry in attenuations:
        curves = [f"{usage.tag}:{info.get('Platform', '')}:{info.get('CurveToUse', '')}"
                  f":{len(info.findall('.//Point'))}"
                  for usage in entry.node.findall("./CurveUsageInfoList/*")
                  for info in usage.findall("./CurveUsageInfo")]
        rows.append(dict(
            name=entry.name, id=entry.id, short_id=entry.node.get("ShortID", ""), file=entry.file,
            workunit=entry.unit, path="/".join(entry.path),
            radius=properties(entry.node).get("RadiusMax", ""), curves=" | ".join(curves),
            direct_refs=direct_count[entry.id], spatial_leaves=effective_count[entry.id],
            stage_leaves=staged_count[entry.id], signature=signatures[id(entry)],
            duplicates=len(duplicate_groups[signatures[id(entry)]]) - 1,
        ))
    for route in stage:
        if route["status"] != "bound":
            issues.append(("stage_event_" + route["status"], route["event"], str(route["slot"])))

    return (rows, references, leaves, plays, stage, duplicates, issues,
            att_files, am_files, event_files, packages)


def write_csv(name, rows, columns):
    with (REPORT / name).open("w", encoding="utf-8-sig", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=columns.split())
        writer.writeheader()
        writer.writerows(rows)


def write_report(project, result):
    (attenuations, references, leaves, plays, stage, duplicates, issues,
     att_files, am_files, event_files, packages) = result
    REPORT.mkdir(parents=True, exist_ok=True)
    write_csv("attenuations.csv", attenuations,
              "name id short_id file workunit path radius curves direct_refs spatial_leaves stage_leaves signature duplicates")
    write_csv("references.csv", references,
              "object_id object_name object_type file workunit attenuation_id attenuation_name attenuation_workunit override status")
    write_csv("sounds.csv", leaves,
              "sound sound_id file path positioning_owner positioning_owner_id spatialization inheritance attenuation_id attenuation_name attenuation_status events stage_events stage_routes")
    write_csv("plays.csv", plays, "event event_id event_file target_id target_name stage_routes status")
    write_csv("stage.csv", stage, "section slot wwise_event engine_index suffix view xyz event status")
    write_csv("duplicates.csv", duplicates, "scope signature objects ids files")
    write_csv("issues.csv", [dict(zip(("type", "object", "detail"), issue)) for issue in issues],
              "type object detail")

    styles = Counter(row["attenuation_status"] for row in leaves)
    ref_status = Counter(row["status"] for row in references)
    play_status = Counter(row["status"] for row in plays)
    stage_status = Counter(row["status"] for row in stage)
    inheritance = Counter(row["inheritance"] for row in leaves if row["spatialization"] != "0")
    count_by_file = Counter(row["file"] for row in attenuations)
    direct = sum(bool(row["direct_refs"]) for row in attenuations)
    effective = sum(bool(row["spatial_leaves"]) for row in attenuations)
    stage_used = sum(bool(row["stage_leaves"]) for row in attenuations)
    duplicate_count = Counter(row["scope"] for row in duplicates)
    report = [
        "# CAL-01 — инвентаризация затухания",
        "",
        f"Проект `{project}`. MainPackage {', '.join(packages) or 'не определён'}.",
        "",
        "| Показатель | Значение |",
        "|---|---:|",
        f"| WWU Attenuations / Actor-Mixer / Events | {len(att_files)} / {len(am_files)} / {len(event_files)} |",
        f"| Attenuation всего / с прямыми ссылками / с эффективными Sound / со звуками Stage | {len(attenuations)} / {direct} / {effective} / {stage_used} |",
        f"| Attenuation без прямых ссылок / без эффективных Sound | {len(attenuations) - direct} / {len(attenuations) - effective} |",
        f"| Прямые ссылки AM всего / разрешены / не разрешены однозначно | {len(references)} / {ref_status['resolved']} / {len(references) - ref_status['resolved']} |",
        f"| Sound всего / 2D / пространственные | {len(leaves)} / {styles['not_spatial']} / {len(leaves) - styles['not_spatial']} |",
        f"| Пространственные Sound с локальной настройкой / наследованием | {inheritance['local']} / {inheritance['inherited']} |",
        f"| Пространственные Sound без однозначного Attenuation | {len(leaves) - styles['not_spatial'] - styles['resolved']} |",
        f"| Play actions всего / разрешены / не разрешены однозначно | {len(plays)} / {play_status['resolved']} / {len(plays) - play_status['resolved']} |",
        f"| Строки Stage Wwise всего / связаны / не связаны однозначно | {len(stage)} / {stage_status['bound']} / {len(stage) - stage_status['bound']} |",
        f"| Sound со связью Stage / без связи | {sum(bool(r['stage_routes']) for r in leaves)} / {sum(not r['stage_routes'] for r in leaves)} |",
        f"| Группы точных совпадений Attenuation / отдельно VolumeDry | {duplicate_count['attenuation']} / {duplicate_count['volume_dry']} |",
        f"| Диагностические записи | {len(issues)} |",
        "",
        "## WWU Attenuations",
        "",
        *(f"- `{file}` — {count_by_file[file]} объектов." for file in att_files),
        "",
        "## Точные совпадения настроек",
        "",
        *(f"- `{row['scope']}` — {row['objects']}." for row in duplicates),
        *([] if duplicates else ["Совпадений по указанному критерию нет."]),
        "",
        "## Sound без связи с Stage",
        "",
        *(f"- `{row['sound']}` — {row['events'] or 'Play отсутствует'}."
          for row in leaves if not row["stage_routes"]),
        "",
        "## Границы проверки",
        "",
        "- Прямые ссылки разрешаются по GUID и сверяются с именем и GUID WorkUnit. "
        "Эффективное позиционирование Sound берётся из ближайшего объекта с OverridePositioning.",
        "- Совпадение означает одинаковое XML-содержимое с сохранением всех кривых, "
        "платформ, флагов, свойств и порядка дочерних узлов. Имена и идентификаторы "
        "Attenuation, а также идентификаторы Curve исключены из хеша. Совпадение отдельной "
        "VolumeDry не учитывает остальные кривые или свойства Attenuation.",
        "- Сопоставление Stage использует MainPackage и имена Play, включая индекс двигателя "
        "и суффикс известных EngineSoundPresets. Учитываются прямые Play actions и их цели "
        "в дереве. Активность ветвей, условные ограничения, шины и фактический выбор звуков проверяет MSFS.",
        "- Метки отсутствия ссылок относятся к проверенным AM и Stage. "
        "Использование общих объектов другими проектами, банками и динамическими вызовами "
        "с этой выборкой не проверяется. Перед объединением затуханий нужны проверка владельцев "
        "ссылок и A/B с учётом всех разделов, использующих общий GUID.",
    ]
    (REPORT / "inventory.md").write_text("\n".join(report) + "\n", encoding="utf-8")
    print(f"{len(attenuations)} Attenuation, {len(leaves)} Sound, {stage_status['bound']}/{len(stage)} Stage, "
          f"{len(duplicates)} групп совпадений, {len(issues)} диагностик")
    print(REPORT / "inventory.md")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", nargs="?", type=Path, default=PROJECT)
    args = parser.parse_args()
    project = args.project.resolve()
    write_report(project, audit(project))


if __name__ == "__main__":
    main()
