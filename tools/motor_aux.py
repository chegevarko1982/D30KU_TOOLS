"""Migrate auxiliary D-30KU sounds from legacy wave playback to Wwise."""

import math
import xml.etree.ElementTree as ET
from dataclasses import dataclass

from leaf_bus import HOWL_BUS, HOWL_VIEW


PRESETS = "EngineSoundPresets"
TRANSITIONS = "EngineSoundTransitions"
SIMVARS = "SimVarSounds"
OUTSIDE = "combustion_outside_generic"
INSIDE = "combustion_inside_generic"

PARAMS = {
    "D30KU_MOTOR_AUX_HOWL_GAIN": (0, 1, 0),
    "D30KU_MOTOR_AUX_TAS": (0, 600, 0),
    "D30KU_MOTOR_AUX_N1_1": (0, 120, 0),
    "D30KU_MOTOR_AUX_N1_3": (0, 120, 0),
}

# Separate from the smoothed main-engine N1 and wind TAS controls.
CONTROLS = {
    "T154SND_howl_G": ("D30KU_MOTOR_AUX_HOWL_GAIN", 0, 1),
    "AIRSPEED TRUE": ("D30KU_MOTOR_AUX_TAS", 0, 600),
    "TURB ENG N1:1": ("D30KU_MOTOR_AUX_N1_1", 0, 120),
    "TURB ENG N1:3": ("D30KU_MOTOR_AUX_N1_3", 0, 120),
    "T154SND_master_cut": ("D30KU_T154SND_MASTER_CUT", 0, 1),
    "T154SND_eng_mix": ("D30KU_T154SND_ENG_MIX", 0, 1),
}

LEFT = (-3.0, 0.5, -13.6)
RIGHT = (3.0, 0.5, -13.6)
STARTER = (0.0, 0.5, -14.5)


@dataclass(frozen=True)
class Layer:
    section: str
    event: str
    legacy_file: str
    bus: str
    distance: float
    view: str | None = None
    engine: str | None = None
    position: tuple[float, float, float] | None = None
    shared_file: str | None = None

    @property
    def xml_event(self):
        return "NonCombustion" if self.section == PRESETS else self.event


LAYERS = (
    *(Layer(PRESETS, f"eng{engine}_non_combustion",
            "t154_s_new_snds_engine_howl", HOWL_BUS, 45, HOWL_VIEW, engine=str(engine))
      for engine in range(1, 4)),
    Layer(SIMVARS, "eng1_fan_rattle", "t154_s_engines_fan_rattle_l",
          OUTSIDE, 30, "Outside", position=LEFT),
    Layer(SIMVARS, "eng1_reverse_outside", "t154_s_engines_out_reverse_left",
          OUTSIDE, 55, "Outside", position=LEFT),
    Layer(SIMVARS, "eng3_reverse_outside", "t154_s_engines_out_reverse_right",
          OUTSIDE, 55, "Outside", position=RIGHT),
    Layer(SIMVARS, "eng1_reverse_inside", "t154_s_engines_inn_reverse",
          INSIDE, 35, "Inside", position=LEFT),
    Layer(SIMVARS, "starter_cutout_outside", "t154_ce_out_starter_cutout_l",
          "jetwhine_outside_generic", 35, "Outside", position=STARTER),
    Layer(SIMVARS, "starter_cutout_inside", "t154_ce_inn_starter_cutout_l",
          "jetwhine_inside_generic", 35, "Inside", position=STARTER),
    Layer(TRANSITIONS, "eng1_shutdown", "d30_e1_left_outside_shutdown",
          OUTSIDE, 60, "Outside", "1"),
    Layer(TRANSITIONS, "eng2_shutdown", "d30_e2_center_outside_shutdown",
          OUTSIDE, 60, "Outside", "2"),
    Layer(TRANSITIONS, "eng3_shutdown", "d30_e3_right_outside_shutdown",
          OUTSIDE, 60, "Outside", "3", shared_file="d30_e2_center_outside_shutdown"),
)


def _curve(points, prop, minimum, maximum):
    """Interpolate legacy output in its original units and convert to Wwise units."""
    fractions = (0, .125, .25, .375, .5, .625, .75, .875)
    silence_fractions = (.00001, .0001, .001, .003, .01, .025, .05)
    samples = []
    for (x0, y0), (x1, y1) in zip(points, points[1:]):
        steps = fractions
        if y0 == 0:
            steps = tuple(sorted((*fractions, *silence_fractions)))
        if y1 == 0:
            steps = tuple(sorted((*fractions, *(1 - s for s in silence_fractions))))
        samples.extend((round(x0 + f * (x1 - x0), 8), y0 + f * (y1 - y0)) for f in steps)
    samples.append(points[-1])
    if minimum < samples[0][0]:
        samples.insert(0, (minimum, samples[0][1]))
    if maximum > samples[-1][0]:
        samples.append((maximum, samples[-1][1]))
    if prop == "Volume":
        # MSFS legacy VolumeCurve uses linear power (50% is -3 dB).
        return [(x, round(10 * math.log10(y / 100), 3) if y > 0 else -200) for x, y in samples]
    return [(x, round(1200 * math.log2(y), 3)) for x, y in samples]


def _move_curves(sound):
    curves = []
    for child in list(sound):
        if child.tag not in ("VolumeCurve", "PitchCurve"):
            continue
        prop = child.tag.removesuffix("Curve")
        control = child.get("LocalVar") or child.get("SimVar")
        name, minimum, maximum = CONTROLS[control]
        attrs = {**child.attrib, "RTPCName": name}
        if "SimVar" in attrs:
            simvar, _, index = attrs["SimVar"].partition(":")
            attrs.update(SimVar=simvar, Index=index or "0")
        points = [(float(point.get("SimValue")), float(point.get("Output"))) for point in child]
        curves.append((prop, name, _curve(points, prop, minimum, maximum)))
        sound.remove(child)
        ET.SubElement(sound, "WwiseRTPC", attrs)
    return curves


def author(root, add):
    """Replace the legacy triggers in place and register the corresponding voices."""
    matches = []
    for layer in LAYERS:
        sounds = [
            sound for sound in root.findall(f"{layer.section}/Sound")
            if sound.get("FileName") == layer.legacy_file and sound.get("EngineIndex") == layer.engine
        ]
        if len(sounds) != 1:
            raise ValueError(f"{layer.event}: expected one legacy sound, found {len(sounds)}")
        matches.append((layer, sounds[0]))

    for layer, sound in matches:
        curves = _move_curves(sound)
        sound.set("WwiseData", "true")
        sound.set("WwiseEvent", layer.xml_event)
        sound.set("ViewPoint", layer.view)
        sound.attrib.pop("FileName")
        sound.attrib.pop("CustomSuffix", None)
        sound.attrib.pop("FullScaleDistance", None)
        if layer.position is not None:
            sound.attrib.update({
                f"Position{axis}": str(value)
                for axis, value in zip("XYZ", layer.position)
            })
        filename = f"{layer.shared_file or layer.legacy_file}.wav"
        add(layer.event, f"motor_aux_{layer.event}", filename, layer.bus,
            sound.get("Continuous") == "true", 0.0, curves, distance=layer.distance)
    check(root, allow_legacy_howl_view=False)


def check(root, *, allow_legacy_howl_view=True):
    """Check that the migrated entries have unique Wwise bindings and no legacy routes."""
    legacy = {layer.legacy_file for layer in LAYERS}
    for sound in root.iter("Sound"):
        if sound.get("FileName") in legacy:
            raise ValueError(f"Legacy engine auxiliary sound remains: {sound.get('FileName')}")

    for layer in LAYERS:
        sounds = [
            sound for sound in root.findall(f"{layer.section}/Sound")
            if sound.get("WwiseEvent") == layer.xml_event and sound.get("EngineIndex") == layer.engine
        ]
        if len(sounds) != 1:
            raise ValueError(f"{layer.event}: expected one Wwise binding, found {len(sounds)}")
        sound = sounds[0]
        view = sound.get("ViewPoint")
        # MOTOR-01 archived its NonCombustion bindings without ViewPoint.
        legacy_view = allow_legacy_howl_view and layer.section == PRESETS and view is None
        if sound.get("WwiseData") != "true" or (view != layer.view and not legacy_view):
            raise ValueError(f"{layer.event}: wrong WwiseData or ViewPoint")
        if sound.find("WwiseRTPC") is None or any(
            sound.find(tag) is not None for tag in ("VolumeCurve", "PitchCurve")
        ):
            raise ValueError(f"{layer.event}: missing Wwise RTPC or leftover legacy curve")
