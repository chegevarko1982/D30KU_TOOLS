"""Extract SPACE-04 acoustic landmarks and document uncertain station estimates."""

import json
import re
import xml.etree.ElementTree as ET
from itertools import product
from pathlib import Path

import numpy as np
from scipy.sparse import coo_array
from scipy.sparse.csgraph import connected_components

from panel06_map import COMMON, Scene, digest

ROOT = Path(__file__).resolve().parent
OUTPUT = ROOT / ".astra/space04/geometry.json"
AXIS = np.array([-1, 1, 1])
INSTRUMENT = "XP_tu154b2_custom_gauges_ahz_"
VENT = "XP_tu154b2_custom_anim_cockpit_vent_"
PITCH_M = (0.4, 0.6)


def rounded(values, precision=3):
    return np.round(values, precision).tolist()


class MeshScene(Scene):
    def __init__(self, path):
        super().__init__(path)
        uri = self.data["buffers"][0]["uri"]
        self.bin_path = path.with_name(uri)
        self.binary = self.bin_path.read_bytes()

    def accessor(self, index, dimension, dtype):
        a = self.data["accessors"][index]
        view = self.data["bufferViews"][a["bufferView"]]
        dtype = np.dtype(dtype)
        step = dtype.itemsize
        if view["buffer"] != 0:
            raise ValueError("Unexpected additional buffer")
        return np.ndarray(
            (a["count"], dimension), dtype=dtype, buffer=self.binary,
            offset=view.get("byteOffset", 0) + a.get("byteOffset", 0),
            strides=(view.get("byteStride", dimension * step), step),
        )

    def mesh(self, index):
        node = self.nodes[index]
        primitive, = self.data["meshes"][node["mesh"]]["primitives"]
        position = primitive["attributes"]["POSITION"]
        points = self.accessor(position, 3, "<f4")
        ref = self.data["accessors"][position]
        np.testing.assert_allclose(points.min(axis=0), ref["min"], atol=1e-6)
        np.testing.assert_allclose(points.max(axis=0), ref["max"], atol=1e-6)
        component = self.data["accessors"][primitive["indices"]]["componentType"]
        triangles = self.accessor(primitive["indices"], 1, {5123: "<u2", 5125: "<u4"}[component])
        tr = self.world[index]
        return (points @ tr[:3, :3].T + tr[:3, 3]) * AXIS, triangles.reshape(-1, 3)

    def pivot(self, index):
        return self.world[index][:3, 3] * AXIS

    def extent(self, index):
        low, high = self.bounds(index, subtree=True)
        ends = np.array([low, high]) * AXIS
        return ends.min(axis=0), ends.max(axis=0)


def cameras(path):
    text = path.read_text(encoding="utf-8-sig")
    eye = re.search(r"^eyepoint\s*=\s*(.+)$", text, re.MULTILINE)[1].split(",")
    base = np.asarray([float(value) for value in (eye[1], eye[2], eye[0])]) * 0.3048
    result = {}
    for section in re.split(r"^\[.*\]$", text, flags=re.MULTILINE):
        if 'Origin = "Virtual Cockpit"' not in section:
            continue
        title = re.search(r'^Title\s*=\s*"([^"]+)"', section, re.MULTILINE)[1]
        offset = re.search(r"^InitialXyz\s*=\s*(.+)$", section, re.MULTILINE)[1]
        attitude = re.search(r"^InitialPbh\s*=\s*(.+)$", section, re.MULTILINE)[1]
        result[title] = {
            "xyz_m": rounded(base + np.array([float(v) for v in offset.split(",")]), 6),
            "pitch_bank_heading_deg": [float(v) for v in attitude.split(",")],
        }
    return result


def azs_panels(scene):
    index, = scene.names["azs_panels_m000"]
    points, triangles = scene.mesh(index)
    # Weld coincident coordinates across UV/normal seams before splitting surfaces.
    vertices, remap = np.unique(points.round(4), axis=0, return_inverse=True)
    triangles = remap[triangles]
    starts = triangles.ravel()
    ends = np.roll(triangles, 1, axis=1).ravel()
    links = coo_array((np.ones(len(starts)), (starts, ends)), shape=(len(vertices), len(vertices)))
    count, labels = connected_components(links.tocsr(), directed=False)
    assert count == 2
    panels = {}
    for label in range(count):
        panel = points[labels[remap] == label]
        low, high = panel.min(axis=0), panel.max(axis=0)
        center = (low + high) / 2
        side = "left" if center[0] < 0 else "right"
        panels[side] = {
            "node": index, "xyz_m": rounded(center), "bounds_m": rounded([low, high]),
            "vertices": len(panel), "confidence": "high for panel plane; device position unknown",
        }
    return panels


def lower_skin(triangles, x, z):
    projected = triangles[:, :, [0, 2]]
    query = np.array([x, z])
    envelope = (
        (projected.min(axis=1) <= query).all(axis=1)
        & (projected.max(axis=1) >= query).all(axis=1)
    )
    intersections = []
    for triangle in triangles[envelope]:
        origin, second, third = triangle
        a, b = second - origin, third - origin
        system = np.stack((a, b), axis=1)[[0, 2], :]
        if abs(np.linalg.det(system)) < 1e-10:
            continue
        u, v = np.linalg.solve(system, query - origin[[0, 2]])
        if min(u, v, 1 - u - v) >= -1e-8:
            intersections.append(origin[1] + u*a[1] + v*b[1])
    if not intersections:
        raise ValueError(f"No airframe intersection at X={x}, Z={z}")
    return min(intersections)


def station_proxy(station_range, x, bulkhead_z, floor_y, triangles, confidence):
    # The local documentation places the cockpit limit around stations 10–11.
    # Inter-frame spacing is a sensitivity assumption pending a dimensioned drawing.
    reference = (10, 11)
    distance = np.mean(reference) - np.mean(station_range)
    z = bulkhead_z + distance * np.mean(PITCH_M)
    z_scenarios = [
        bulkhead_z + (anchor - station) * pitch + depth
        for anchor, station, pitch, depth in product(reference, station_range, PITCH_M, (-0.07, 0.07))
    ]
    bottom = lower_skin(triangles, x, z)
    assert bottom < floor_y
    proxy_y = round(round(((bottom + floor_y) / 2) / 0.05) * 0.05, 2)
    return {
        "station_range": list(station_range),
        "xyz_m": [x, proxy_y, round(z, 1)],
        "z_sensitivity_m": rounded([min(z_scenarios), max(z_scenarios)], 1),
        "skin_y_at_proxy_xz_m": round(bottom, 2),
        "confidence": confidence,
    }


def build():
    model = COMMON / "model"
    interior = model / "x0_TU154M_2024_interior.gltf"
    exterior = model / "x0_TU154M_2024_ext.gltf"
    behavior = model / "TU154M_2024_interior.xml"
    cfg = COMMON / "config/cameras.cfg"
    sound_path = COMMON / "sound/sound.xml"
    g, hull = MeshScene(interior), MeshScene(exterior)
    xml = ET.parse(behavior)
    animation_xml = {
        entry.findtext("ANIM_NAME"): entry.findtext("ANIM_CODE")
        for entry in xml.findall(".//UseTemplate[ANIM_NAME]")
    }
    stock = ET.parse(sound_path)
    result = {"frame": "sound.xml meters; +X right, +Y up, +Z forward"}
    result["cameras"] = cam = cameras(cfg)
    captain = cam["Captain"]["xyz_m"]
    officer = cam["First Officer"]["xyz_m"]
    for i, camera in enumerate((captain, officer)):
        pilot_index, = g.names[f"PILOT_{i}"]
        np.testing.assert_allclose(g.pivot(pilot_index)[0], camera[0], atol=0.001)
        np.testing.assert_allclose(g.pivot(pilot_index)[2], camera[2], atol=0.051)
    assert cam["Flight Engineer"]["pitch_bank_heading_deg"][2] == 90

    fans = []
    for i in range(1, 4):
        anim = VENT + str(i)
        assert f"T154_anim_cockpit_vent_{i}" in animation_xml[anim]
        indices = sorted(g.animation_targets[anim])
        pivots = [g.pivot(index) for index in indices]
        assert max(np.linalg.norm(pivots[0] - candidate) for candidate in pivots) < 0.001
        fans.append({"number": i, "nodes": indices, "xyz_m": rounded(np.mean(pivots, axis=0))})
    assert fans[0]["xyz_m"][0] < captain[0] + 0.2
    assert fans[1]["xyz_m"][0] > officer[0] - 0.2
    assert fans[2]["xyz_m"][2] < fans[0]["xyz_m"][2]

    agr_centers = []
    agr_nodes = []
    for mode in ("roll", "pitch"):
        anim = f"{INSTRUMENT}{mode}_C"
        assert f"T154_gauges_ahz_{mode}_C" in animation_xml[anim]
        index, = g.animation_targets[anim]
        agr_nodes.append(index)
        agr_centers.append(sum(g.extent(index)) / 2)
    np.testing.assert_allclose(agr_centers[0], agr_centers[1], atol=0.001)
    result["cockpit_fans"] = fans
    result["one_emitter_fan_proxy_m"] = rounded(np.mean([fan["xyz_m"] for fan in fans], axis=0), 2)
    result["agr72_candidate"] = {
        "nodes": agr_nodes, "xyz_m": rounded(agr_centers[0]),
        "confidence": "same bearing for central backup horizon pitch/roll; label inferred",
    }
    for signal in ("T154SND_gyro_agr72_LP", "T154SND_cockpit_fan_LP"):
        (entry,) = stock.findall(f".//Sound[@LocalVar='{signal}']")
        assert entry.get("PositionXYZ") is None

    result["azs_panels"] = azs_panels(g)
    for name in ("T154G_pts250_mode_sw", "T154G_pts250_on_sw", "azs_panels_m001"):
        index, = g.names[name]
        result.setdefault("panel_controls", {})[name] = {
            "node": index, "xyz_m": rounded(sum(g.extent(index)) / 2),
        }
    (agr_switch,) = g.animation_targets["XP_swanim_tu154b2_custom_switchers_ovhd_agr_on"]
    result["panel_controls"]["ovhd_agr_on"] = {
        "node": agr_switch, "xyz_m": rounded(sum(g.extent(agr_switch)) / 2),
    }

    floor_index, = hull.names["cab_floor"]
    floor_low, floor_high = hull.extent(floor_index)
    floor_y = floor_low[1]
    door_index, = g.names["cockpit_2_a0013"]
    bulkhead_z = (sum(g.extent(door_index)) / 2)[2]
    assert abs(bulkhead_z - floor_high[2]) < 0.02
    fuselage_index, = hull.names["fuselage_m001"]
    vertices, indices = hull.mesh(fuselage_index)
    result["landmarks"] = {
        "cockpit_bulkhead_z_m": round(bulkhead_z, 3),
        "exterior_cabin_floor_forward_z_m": round(floor_high[2], 3),
        "exterior_cabin_floor_y_m": round(floor_y, 3),
        "nose_tip_z_m": round(vertices[:, 2].max(), 3),
    }
    result["station_proxies"] = {}
    for key, station, x, confidence in (
        ("vu_1_and_reserve_left", (8, 9), -0.65, "low exact XYZ; documented side and station range"),
        ("vu_2_right", (7, 8), 0.65, "low exact XYZ; documented side and station range"),
        ("pts_250", (19, 19), 0.0, "low; station extrapolation and neutral side"),
        ("pos_125", (15, 15), 0.0, "low; Tu-154M station hypothesis and neutral side"),
    ):
        args = station, x, bulkhead_z, floor_y, vertices[indices], confidence
        result["station_proxies"][key] = station_proxy(*args)
    result["station_model"] = {
        "reference_station_range": [10, 11], "assumed_interval_m": list(PITCH_M),
        "source": ".astra/elec03/signals.md",
        "note": "Station numbers, actual mounting height and cabinet offsets are not modeled.",
    }
    result["sha256"] = {
        path.name: digest(path) for path in (interior, g.bin_path, exterior, hull.bin_path, behavior, cfg, sound_path)
    }
    return result


def main():
    record = build()
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    print(OUTPUT)


if __name__ == "__main__":
    main()
