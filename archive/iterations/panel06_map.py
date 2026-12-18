"""Build the offline PANEL-06 map from the installed aircraft and native row inventory."""

import argparse
import csv
import hashlib
import json
import re
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from dataclasses import dataclass
from functools import cached_property
from itertools import product
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent
COMMON = Path(
    r"F:\MSFS2024_ADDONS\tu154m-fs-native\SimObjects\Airplanes\TU154M_NATIVE\common"
)
NATIVE = ROOT / ".astra/switch01/signals.json"
OUTPUT = ROOT / ".astra/panel06"
FAMILIES = ("cap", "metal", "metal2", "rot")
WRITE = re.compile(r"\(>L:([^,)]+)")
READ = re.compile(r"\(L:([^,)]+)")
FIELDS = (
    "control", "lvar", "family", "clk", "node", "node_index", "x_m", "y_m", "z_m",
    "evidence", "mode", "native_rows", "source", "swanim", "click_nodes", "geometry_nodes",
    "width_m",
)

# Native electrical paths documented in .astra/panel02/wasm-nine.md.
EXTRA_CAPS = (
    ("tu154b2/custom/switchers/eng/emerg_inv115_cap", "T154_switchers_eng_emerg_inv115_cap", "0x687c73"),
    ("tu154b2/custom/switchers/eng/pts250_on_cap", "T154_switchers_eng_pts250_on_cap", "0x687c73"),
    ("tu154b2/custom/switchers/eng/pts250_mode_cap", "T154_switchers_eng_pts250_mode_cap", "0x687c73"),
    ("tu154b2/custom/switchers/eng/bus27_connect_cap", "T154_switchers_eng_bus27_connect_cap", "0x687c73"),
    ("sim/custom/gauges/elec/vu_res_test_cap", "", "0x687c73"),
    ("tu154b2/custom/lights/landing_light_off_cap", "T154_lights_landing_light_off_cap", "0x687df2"),
    ("tu154b2/custom/switchers/airbleed/skv_faster_work_cap", "", "0x687df2"),
    ("tu154b2/custom/switchers/airbleed/ground_cond_on_cap", "T154_switchers_airbleed_ground_cond_on_cap", "0x687df2"),
    ("tu154b2/custom/lights/ovhd_panel_int_set", "T154_lights_ovhd_panel_int_set", "0x687df2_dim_sum"),
    ("tu154b2/custom/lights/mid_left_panel_int_set", "T154_lights_mid_left_panel_int_set", "0x687df2_dim_sum"),
)


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def local_matrix(node):
    """Convert the glTF column-major matrix, or compose Translation × Rotation × Scale."""
    if "matrix" in node:
        return np.asarray(node["matrix"], dtype=float).reshape((4, 4), order="F")
    quaternion = np.asarray(node.get("rotation", [0, 0, 0, 1]), dtype=float)
    x, y, z, w = quaternion / np.linalg.norm(quaternion)
    rotation = np.array([
        [1 - 2 * (y*y + z*z), 2 * (x*y - z*w), 2 * (x*z + y*w)],
        [2 * (x*y + z*w), 1 - 2 * (x*x + z*z), 2 * (y*z - x*w)],
        [2 * (x*z - y*w), 2 * (y*z + x*w), 1 - 2 * (x*x + y*y)],
    ])
    matrix = np.eye(4)
    matrix[:3, :3] = rotation * np.asarray(node.get("scale", [1, 1, 1]))
    matrix[:3, 3] = node.get("translation", [0, 0, 0])
    return matrix


class Scene:
    def __init__(self, path):
        self.data = json.loads(path.read_bytes())
        self.nodes = self.data["nodes"]
        self.names = defaultdict(list)
        self.children = {}
        self.world = {}
        roots = self.data["scenes"][self.data.get("scene", 0)].get("nodes", [])
        stack = [(index, np.eye(4)) for index in reversed(roots)]
        while stack:
            index, parent = stack.pop()
            if index in self.world:
                raise ValueError(f"Node {index} is repeated in the scene")
            node = self.nodes[index]
            transform = parent @ local_matrix(node)
            self.world[index] = transform
            self.names[node.get("name", "")].append(index)
            children = node.get("children", [])
            self.children[index] = children
            stack.extend((child, transform) for child in reversed(children))

    @cached_property
    def animation_targets(self):
        targets = defaultdict(set)
        for animation in self.data["animations"]:
            targets[animation["name"]].update(
                channel["target"]["node"] for channel in animation["channels"]
                if "node" in channel["target"]
            )
        return targets

    def bounds(self, index, subtree=False):
        meshes = []
        stack = [index]
        while stack:
            current = stack.pop()
            node = self.nodes[current]
            if subtree:
                stack.extend(self.children[current])
            if "mesh" not in node:
                continue
            for primitive in self.data["meshes"][node["mesh"]]["primitives"]:
                accessor = self.data["accessors"][primitive["attributes"]["POSITION"]]
                corners = np.asarray(list(product(*zip(accessor["min"], accessor["max"]))))
                transform = self.world[current]
                meshes.extend(corners @ transform[:3, :3].T + transform[:3, 3])
        if not meshes:
            raise ValueError(f"No POSITION geometry at node {index}")
        return np.min(meshes, axis=0), np.max(meshes, axis=0)


@dataclass(frozen=True)
class Click:
    node: str
    tooltip: str
    writes: frozenset
    reads: frozenset
    code: str


def interaction_index(model):
    clicks = defaultdict(list)
    for component in model.findall(".//Component[@Node]"):
        mouse = component.find("MouseRect")
        if mouse is None:
            continue
        code = " ".join(mouse.find("CallbackCode").itertext())
        tooltip = mouse.findtext(".//TooltipID", "")
        click = Click(component.get("Node"), tooltip, frozenset(WRITE.findall(code)),
                      frozenset(READ.findall(code)), code)
        for name in sorted(click.writes):
            clicks[name].append(click)
    animations = defaultdict(set)
    for template in model.findall(".//UseTemplate[ANIM_CODE]"):
        names = READ.findall(template.findtext("ANIM_CODE"))
        if len(set(names)) == 1 and template.find("ANIM_NAME") is not None:
            animations[names[0]].add(template.findtext("ANIM_NAME"))
    return clicks, animations


def combined_bounds(bounds):
    return np.min([low for low, _ in bounds], axis=0), np.max([high for _, high in bounds], axis=0)


def resolve(scene, candidates, anim_names, lvar, family):
    if family == "cap" and lvar.endswith("_cap"):
        # A guarded switch may open its cap before toggling. The physical cap has
        # its own callback that reads and writes just the cap.
        candidates = [
            click for click in candidates
            if lvar in click.reads
            and all(name == lvar or name.startswith("T154_cw_") for name in click.writes)
            and "guard shut" not in click.tooltip.lower()
        ]
    by_name = {click.node: click.tooltip for click in candidates}
    if not by_name:
        raise ValueError("no direct click writer")
    if any(len(scene.names[name]) != 1 for name in by_name):
        raise ValueError("missing or duplicate click node")
    indices = sorted(scene.names[name][0] for name in by_name)
    click_bounds = [scene.bounds(zone) for zone in indices]
    geometry_indices = indices
    if len(indices) == 1:
        low, high = click_bounds[0]
        geometry = "click_mesh"
    else:
        zones = [sum(bounds) / 2 for bounds in click_bounds]
        if max(np.linalg.norm(a - b) for a, b in product(zones, repeat=2)) > 0.05:
            raise ValueError("physically separated click nodes")
        # Split regions of a single control have the same base tooltip.
        if len({tooltip.split(":")[0] for tooltip in by_name.values()}) != 1:
            raise ValueError("different functions share the raw LVar")
        targets = sorted(set().union(*(scene.animation_targets[name] for name in anim_names)))
        if targets:
            anim_bounds = [scene.bounds(target, subtree=True) for target in targets]
            centers = [sum(bounds) / 2 for bounds in anim_bounds]
            if max(np.linalg.norm(a - b) for a, b in product(centers, repeat=2)) > 0.002:
                raise ValueError("animation drives multiple physical nodes")
            if max(np.linalg.norm(a - b) for a, b in product(zones, centers)) > 0.05:
                raise ValueError("click and animation meshes are separated")
            low, high = combined_bounds(anim_bounds)
            geometry_indices = targets
            geometry = "animation_mesh"
        else:
            direction = re.compile(r"(?<!\S)(-?1)\s+\(>L:" + re.escape(lvar) + r"[,)]")
            directions = [
                direction.findall(click.code.split("'LeftRelease'", 1)[0])
                for click in candidates
            ]
            if sorted(directions) != [["-1"], ["1"]]:
                raise ValueError("click zones do not have opposite press commands")
            low, high = combined_bounds(click_bounds)
            geometry = "click_mesh_cluster"
    center = (low + high) / 2
    width = np.linalg.norm(high - low)
    if not np.all(np.isfinite(center)) or not 0 < width <= 0.30:
        raise ValueError("invalid or oversized control geometry")
    tooltip = next(iter(by_name.values())).split(":")[0]
    return geometry_indices, center, width, geometry, tooltip, "|".join(sorted(by_name))


def native_inputs(data):
    for family in FAMILIES:
        for entry in data[family]:
            yield family, entry, "native_row"
    for source, lvar, offset in EXTRA_CAPS:
        yield "cap", {
            "source": source, "raw_lvar": lvar, "swanim_lvar": "",
            "native_rows": [],
        }, "native_electrical_" + offset


def write_csv(path, fields, records):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(records)


def build(common):
    gltf = common / "model/x0_TU154M_2024_interior.gltf"
    model = common / "model/TU154M_2024_interior.xml"
    sound = common / "sound/sound.xml"
    wasm = common / "panel/tu154_native.wasm"
    native = json.loads(NATIVE.read_bytes())
    hashes = {path.name: digest(path) for path in (gltf, model, sound, wasm, NATIVE)}
    if hashes[wasm.name] != native["wasm_sha256"]:
        raise ValueError("Installed WASM and native row inventory do not match")
    scene = Scene(gltf)
    clicks, animations = interaction_index(ET.parse(model))
    stock_clks = {
        element.get("LocalVar") for element in ET.parse(sound).findall(".//Sound")
        if element.get("LocalVar", "").startswith("T154SND_clk_")
    }
    mapped, unresolved = [], []
    for family, entry, origin in native_inputs(native):
        lvar = entry["raw_lvar"] or ""
        swanim = entry["swanim_lvar"] or ""
        clk = "T154SND_clk_" + family
        if clk not in stock_clks:
            raise ValueError(f"{clk} is missing from stock Sound XML")
        rows = entry["native_rows"]
        item = {
            "source": entry["source"], "lvar": lvar, "family": family, "clk": clk,
            "swanim": swanim,
            "mode": "|".join(str(mode) for mode in sorted({row["mode"] for row in rows})),
            "native_rows": "|".join(f"{row['index']}:{row['mode']}" for row in rows),
        }
        try:
            if not lvar:
                raise ValueError("individual raw LVar absent")
            nodes, center, width, geometry, tooltip, click_nodes = resolve(
                scene, clicks[lvar], animations[swanim], lvar, family
            )
        except ValueError as error:
            unresolved.append({**item, "reason": str(error)})
            continue
        mapped.append({
            **item, "node_index": nodes[0], "node": scene.nodes[nodes[0]]["name"],
            "geometry_nodes": "|".join(map(str, nodes)),
            "control": tooltip, "evidence": origin + "+" + geometry,
            "click_nodes": click_nodes, "width_m": f"{width:.6f}",
            **{axis: f"{value:.6f}" for axis, value in zip(("x_m", "y_m", "z_m"), center)},
        })
    for clk in sorted(stock_clks - {item["clk"] for item in mapped}):
        unresolved.append({
            "clk": clk, "family": clk.removeprefix("T154SND_clk_"),
            "reason": "no individual native source inventory",
        })
    mapped.sort(key=lambda item: (item["family"], item["lvar"]))
    if len({(row["lvar"], row["family"]) for row in mapped}) != len(mapped):
        raise ValueError("Duplicate LVar/family pair")
    if not mapped:
        raise ValueError("Empty map")
    return mapped, unresolved, hashes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--common", type=Path, default=COMMON, help="stock aircraft common folder")
    args = parser.parse_args()
    mapped, unresolved, hashes = build(args.common)
    OUTPUT.mkdir(parents=True, exist_ok=True)
    write_csv(OUTPUT / "map.csv", FIELDS, mapped)
    write_csv(OUTPUT / "map-unresolved.csv", (
        "source", "lvar", "family", "clk", "swanim", "mode", "native_rows", "reason",
    ), unresolved)
    summary = {
        "status": "VERIFIED ON DISK; NOT TESTED IN SIM",
        "coordinates": (
            "Default glTF scene, rest transforms, meters; +X left, +Y up, +Z forward. "
            "For sound.xml negate X. Coordinates are transformed POSITION bounds centers."
        ),
        "family_note": "Native dataref-to-LVar aliases and click nodes are verified statically.",
        "key": ["lvar", "family"],
        "source_sha256": hashes,
        "rows": len(mapped),
        "individual_lvars": len({row["lvar"] for row in mapped}),
        "by_family": dict(Counter(row["family"] for row in mapped)),
        "unresolved": dict(Counter(row["reason"] for row in unresolved)),
    }
    (OUTPUT / "map-report.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
