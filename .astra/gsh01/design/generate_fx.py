"""Produce a Wwise Parametric EQ and a separate slot-0 bypass reference."""
import copy
import hashlib
import xml.etree.ElementTree as ET
import uuid

from generate import HERE, KEY, PARAMETER_ID, PROJECT, UNIT, require

EFFECT_FILE = PROJECT / "Effects/eq.wwu"
MIXER_FILE = PROJECT / "Master-Mixer Hierarchy/Default Work Unit.wwu"
PARAMETER_FILE = HERE / "D30KU_Tu154M.game_parameters.sandbox.wwu"
SHAPE = {
    "GainBand1": [(0, 0), (1, 1.5)],
    "GainBand2": [(0, 0), (1, -15)],
    "GainBand3": [(0, 0), (1, -7)],
    "OutputLevel": [(0, 0), (1, -4)],
}
BYPASS = [(0, 1), (0.002, 0), (1, 0)]


def guid(key):
    return "{" + str(uuid.uuid5(uuid.NAMESPACE_URL, f"Wwise03-CAL02/{KEY}/{key}")).upper() + "}"


def rtpc_template(node, property_name):
    return next(rtpc for rtpc in node.iter("RTPC")
                if rtpc.find(f"./PropertyList/Property[@Value='{property_name}']") is not None)


def create_rtpc(template, property_name, points, unit_id):
    node = copy.deepcopy(template)
    short_id = int(hashlib.sha256(guid(property_name).encode()).hexdigest()[:8], 16) & 0x3FFFFFFF
    node.attrib.update(ID=guid(property_name), ShortID=str(short_id))
    node.find("./PropertyList/Property[@Name='PropertyName']").set("Value", property_name)
    ref = node.find("./ReferenceList/Reference[@Name='ControlInput']/ObjectRef")
    ref.attrib.update(Name=KEY, ID=PARAMETER_ID, WorkUnitID=unit_id)
    curve = node.find(".//Curve")
    curve.set("ID", guid(f"{property_name}/curve"))
    point_list = curve.find("PointList")
    point_list.clear()
    flags = ["5", *(["0"] * (len(points) - 2)), "37"]
    for (x, y), flag in zip(points, flags):
        point = ET.SubElement(point_list, "Point")
        ET.SubElement(point, "XPos").text = str(x)
        ET.SubElement(point, "YPos").text = str(y)
        ET.SubElement(point, "Flags").text = flag
    return node


def check_rtpc(node, expected, unit_id):
    name = node.find("./PropertyList/Property[@Name='PropertyName']").get("Value")
    ref = node.find("./ReferenceList/Reference[@Name='ControlInput']/ObjectRef")
    require(ref.attrib == {"Name": KEY, "ID": PARAMETER_ID, "WorkUnitID": unit_id}, name)
    require([(float(point.findtext("XPos")), float(point.findtext("YPos")))
             for point in node.findall(".//PointList/Point")] == expected[name], name)
    return name


def as_bytes(node):
    ET.indent(node, space="\t")
    return ET.tostring(node, encoding="utf-8", xml_declaration=True) + b"\n"


def main():
    source = {path: path.read_bytes() for path in (EFFECT_FILE, MIXER_FILE, PARAMETER_FILE)}
    eq, mixer, params = (ET.fromstring(raw) for raw in source.values())
    param = params.find(f".//GameParameter[@Name='{KEY}']")
    require(param is not None and param.get("ID") == PARAMETER_ID, "Run generate.py first")
    param_unit = params.find(".//WorkUnit").get("ID")

    name = "D30KU_GSH_EQ"
    unit_id = guid("effect_work_unit")
    root = ET.Element("WwiseDocument", Type="WorkUnit", ID=unit_id, SchemaVersion=eq.get("SchemaVersion"))
    unit = ET.SubElement(ET.SubElement(root, "Effects"), "WorkUnit", Name=name,
                         ID=unit_id, PersistMode="Standalone")
    template = eq.find(".//Effect[@Name='eq_sc_vo']")
    plugin = {k: template.get(k) for k in ("PluginName", "CompanyID", "PluginID", "PluginType")}
    effect = ET.SubElement(ET.SubElement(unit, "ChildrenList"), "Effect", Name=name, ID=guid("effect"), **plugin)
    properties = ET.SubElement(effect, "PropertyList")
    # AkParametricEQ.xml: Peaking 6, High Shelf 5. Q is disabled for shelves.
    for band, (kind, frequency, q) in enumerate([(6, 180, 1.2), (5, 550, 0.6), (6, 2800, 0.8)], 1):
        for key, typ, value in [("OnOff", "bool", "True"), ("FilterType", "int32", kind),
                                ("Frequency", "Real32", frequency), ("QFactor", "Real32", q),
                                ("Gain", "Real32", 0)]:
            if kind==5 and key=="QFactor":continue
            ET.SubElement(properties, "Property", Name=f"{key}Band{band}", Type=typ, Value=str(value))
    ET.SubElement(properties, "Property", Name="OutputLevel", Type="Real32", Value="0")
    slots = ET.SubElement(ET.SubElement(effect, "ObjectLists"), "ObjectList", Name="RTPC")
    for prop, points in SHAPE.items():
        local = ET.SubElement(ET.SubElement(slots, "Reference"), "Local")
        template_prop = "OutputLevel" if prop == "OutputLevel" else "GainBand2"
        local.append(create_rtpc(rtpc_template(template, template_prop), prop, points, param_unit))

    fragment = create_rtpc(rtpc_template(mixer, "BypassEffect0"), "BypassEffect0", BYPASS, param_unit)
    effect_bytes = as_bytes(root)
    bypass_bytes = as_bytes(fragment)
    parsed = ET.fromstring(effect_bytes)
    require({check_rtpc(node, SHAPE, param_unit) for node in parsed.iter("RTPC")} == SHAPE.keys(),
            "Missing EQ RTPC")
    require(check_rtpc(ET.fromstring(bypass_bytes), {"BypassEffect0": BYPASS}, param_unit)
            == "BypassEffect0", "Missing bypass RTPC")
    generated_nodes = list(parsed.iter()) + list(fragment.iter())
    ids = [node.get("ID") for node in generated_nodes
           if node.tag not in {"ObjectRef", "WwiseDocument"} and node.get("ID")]
    short_ids = [node.get("ShortID") for node in generated_nodes if node.get("ShortID")]
    existing = [ET.fromstring((PROJECT / file).read_bytes())
                for file in (f"Events/{UNIT}",
                             f"Actor-Mixer Hierarchy/{UNIT}")]
    for field, values in (("ID", ids), ("ShortID", short_ids)):
        require(len(values) == len(set(values)), f"Duplicate generated {field}")
        for tree in (eq, mixer, params, *existing):
            require(not (set(values) & {node.get(field) for node in tree.iter()}), f"Collision: {field}")
    for path, raw in source.items():
        require(path.read_bytes() == raw, f"Source changed: {path}")
    (HERE / "D30KU_GSH_EQ.sandbox.wwu").write_bytes(effect_bytes)
    (HERE / "bypass_effect0.sandbox.xml").write_bytes(bypass_bytes)
    print("PASS Parametric EQ 0/0/0/0 -> +1.5/-15/-7/-4 dB and slot-0 bypass reference")


if __name__ == "__main__":
    main()

