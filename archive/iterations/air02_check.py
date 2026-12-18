"""Reconstruct the approved AIR-02 B preview from candidate WWU and packed PCM."""

import argparse
import hashlib
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
from scipy.io import wavfile

from door01_demo import _prop_bool, _prop_text


ROOT = Path(__file__).resolve().parent
REFERENCE = ROOT / ".astra" / "previews" / "AIR-02" / "AIR-02-B.wav"
REFERENCE_SHA256 = "e0e26900084d55cbc555170049bc36e1a06761b9ce9df3b9419012bb435e5fb8"
EVENT = "air02_inside"
BANDS = ("air02_low", "air02_mid", "air02_high")
SEATS = np.array([(-0.49, 0.73, 19.38), (-1.4, 0.76, 13), (-1.4, 0.76, -3), (-1.4, 0.76, -11.5)])
RATE = 48000
CLIP_FRAMES = 6 * RATE
MAX_PCM16_ERROR = 5


def require(condition, message):
    if not condition:
        raise ValueError(message)


def only(items, label):
    items = list(items)
    require(len(items) == 1, f"{label}: expected one, found {len(items)}")
    return items[0]


def work_unit_objects(project, category, tag, **attrs):
    for path in sorted((project / category).rglob("*.wwu")):
        for element in ET.parse(path).iter(tag):
            if all(element.get(key) == value for key, value in attrs.items()):
                yield element


def reference(element, name):
    return only(element.findall(f"./ReferenceList/Reference[@Name='{name}']/ObjectRef"), name)


def curve_points(points, label):
    require(len(points) >= 2, f"{label}: missing curve points")
    require(all(p.findtext("SegmentShape", "Linear") == "Linear" for p in points[:-1]),
            f"{label}: expected linear segments")
    xy = np.array([(float(p.findtext("XPos")), float(p.findtext("YPos"))) for p in points])
    require(np.isfinite(xy).all() and (np.diff(xy[:, 0]) > 0).all(), f"{label}: invalid curve points")
    return xy.T


def stage_source(project):
    stage = ET.parse(project / "Stage" / "sound.xml")
    source = only(stage.findall(f".//*[@WwiseEvent='{EVENT}']"), EVENT)
    require(source in stage.findall("./SimVarSounds/Sound"), f"{EVENT}: expected SimVarSounds/Sound")
    require(source.get("WwiseData", "").lower() == "true"
            and source.get("Continuous", "").lower() == "true"
            and source.get("ViewPoint") == "Inside", f"{EVENT}: expected continuous Wwise inside sound")
    require(source.get("SimVar") == "AIRSPEED TRUE" and source.get("Units", "").lower() == "knots",
            f"{EVENT}: expected TAS activation in knots")
    position = np.array([float(source.attrib[f"Position{axis}"]) for axis in "XYZ"])
    require(np.isfinite(position).all(), f"{EVENT}: invalid source position")
    rtpcs = source.findall("WwiseRTPC")
    tas = only((r for r in rtpcs if r.get("SimVar") == "AIRSPEED TRUE"
                and r.get("Units", "").lower() == "knots"), "Stage TAS RTPC")
    master = only((r for r in rtpcs if r.get("LocalVar", "").lower() == "t154snd_master_cut"),
                  "Stage master RTPC")
    controls = tas.attrib["RTPCName"], master.attrib["RTPCName"]
    require(len(rtpcs) == len(set(controls)) == 2, f"{EVENT}: expected TAS and master RTPCs only")
    return position, controls, source


def event_parent(project):
    play_name = f"Play_D30KU_Tu154M_{EVENT}"
    event = only(work_unit_objects(project, "Events", "Event", Name=play_name), play_name)
    action = only(event.findall("./ChildrenList/Action"), f"{play_name} action")
    require(_prop_text(action, "ActionType") == "1", f"{play_name}: expected Play action")
    target = reference(action, "Target")
    parent = only(work_unit_objects(project, "Actor-Mixer Hierarchy", "BlendContainer",
                                    ID=target.attrib["ID"], Name=target.attrib["Name"]), "Play target")
    children = parent.findall("./ChildrenList/*")
    require(len(children) == len(BANDS) and all(child.tag == "Sound" for child in children)
            and {child.get("Name") for child in children} == set(BANDS),
            f"{play_name}: expected exactly three direct AIR-02 Sound objects")
    require(not parent.findall("./ReferenceList/Reference[@Name='Attenuation']"),
            f"{play_name}: attenuation belongs on each Sound")
    return parent, {child.attrib["Name"]: child for child in children}


def parent_values(project, parent, controls):
    tas, master = controls
    expected = {(tas, "Pitch"), (tas, "Volume"), (master, "Volume")}
    curves = {}
    parameters = {}
    for rtpc in parent.findall("./ObjectLists//RTPC"):
        ref = reference(rtpc, "ControlInput")
        name = ref.attrib["Name"]
        key = name, _prop_text(rtpc, "PropertyName")
        require(key in expected and key not in curves, f"Unexpected or duplicate parent RTPC {key}")
        parameters[name] = only(work_unit_objects(project, "Game Parameters", "GameParameter",
                                                 ID=ref.attrib["ID"], Name=name), name)
        curves[key] = curve_points(rtpc.findall(".//PointList/Point"), name)
    require(set(curves) == expected, "Parent must contain TAS Pitch/Volume and master Volume RTPCs")

    x, rtpc_pitch = curves[tas, "Pitch"]
    pitch = rtpc_pitch + float(_prop_text(parent, "Pitch", 0))
    crossings = np.flatnonzero(pitch[:-1] * pitch[1:] < 0)
    roots = list(x[pitch == 0])
    roots.extend(x[i] - pitch[i] * (x[i + 1] - x[i]) / (pitch[i + 1] - pitch[i]) for i in crossings)
    speed = only(roots, "Unity-pitch TAS")
    require(float(_prop_text(parameters[tas], "Min", 0)) <= speed
            <= float(_prop_text(parameters[tas], "Max", 100)), "Unity-pitch TAS outside game parameter range")

    volume = float(_prop_text(parent, "Volume", 0))
    volume += np.interp(speed, *curves[tas, "Volume"])
    volume += np.interp(0, *curves[master, "Volume"])
    require(np.isfinite(volume), "Invalid parent Volume")
    return speed, volume


def attenuation_curve(element, usage):
    curve = only(element.findall(f"./CurveUsageInfoList/{usage}Usage/CurveUsageInfo"), usage)
    require(curve.get("CurveToUse") == "Custom", f"{element.get('Name')}: {usage} must be custom")
    return curve_points(curve.findall(".//PointList/Point"), usage)


def read_band(project, sound, packed):
    name = sound.attrib["Name"]
    require(_prop_bool(sound, "OverridePositioning") and _prop_text(sound, "3DSpatialization") == "2",
            f"{name}: expected local 3DSpatialization=2")
    require(not sound.findall("./ObjectLists//RTPC"), f"{name}: RTPCs belong on the shared parent")
    require(float(_prop_text(sound, "Pitch", 0)) == 0, f"{name}: expected zero pitch")
    source = only(sound.findall("./ChildrenList/AudioFileSource"), f"{name} source")
    active = only(sound.findall("./ActiveSourceList/ActiveSource"), f"{name} active source")
    require(active.attrib["ID"] == source.attrib["ID"] and source.findtext("Language") == "SFX",
            f"{name}: incorrect active SFX source")
    filename = source.findtext("AudioFile")
    require(filename and Path(filename).name == filename, f"{name}: invalid SFX filename")
    rate, pcm = wavfile.read(project / "Originals" / "SFX" / filename)
    require(rate == RATE and pcm.ndim == 2 and pcm.shape[1] == 2 and len(pcm) >= RATE + CLIP_FRAMES
            and pcm.dtype in (np.int16, np.int32), f"{name}: expected at least 7 s of stereo 48 kHz PCM")
    require(packed[filename].shape == pcm.shape and
            np.max(np.abs(packed[filename].astype(float) - pcm)) <= 1, "Packed PCM mismatch")
    return packed[filename][RATE:RATE + CLIP_FRAMES].astype(np.float64) / (1 << (pcm.dtype.itemsize * 8 - 1))


def check_filters(element):
    for prop in ("Lowpass", "Highpass"):
        require(float(_prop_text(element, prop, 0)) == 0, f"{element.get('Name')}: nonzero {prop}")


def render(project):
    position, controls, source = stage_source(project)
    parent, children = event_parent(project)
    speed, shared_volume = parent_values(project, parent, controls)
    require(any(float(r.attrib["LowerBound"]) <= speed <= float(r.attrib["UpperBound"])
                for r in source.findall("Range")), "Unity-pitch TAS outside Stage activation range")
    check_filters(parent)
    distances = np.linalg.norm(SEATS - position, axis=1)
    audio = np.zeros((len(SEATS), CLIP_FRAMES, 2))
    from air02_build import packed_pcm
    packed = packed_pcm(project)
    attenuation_ids = set()
    for name in BANDS:
        sound = children[name]
        check_filters(sound)
        ref = reference(sound, "Attenuation")
        attenuation = only(work_unit_objects(project, "Attenuations", "Attenuation",
                                              ID=ref.attrib["ID"], Name=ref.attrib["Name"]), name)
        attenuation_ids.add(attenuation.attrib["ID"])
        _, spread = attenuation_curve(attenuation, "Spread")
        require((spread == 100).all(), f"{name}: expected 100% Spread")
        for usage in ("LowPassFilter", "HighPassFilter"):
            curve = attenuation.find(f"./CurveUsageInfoList/{usage}Usage/CurveUsageInfo")
            if curve is not None and curve.get("CurveToUse") != "None":
                _, cutoff = attenuation_curve(attenuation, usage)
                require((cutoff == 0).all(), f"{name}: nonzero attenuation {usage}")
        volume = float(_prop_text(sound, "Volume", 0)) + shared_volume
        volume += np.interp(distances, *attenuation_curve(attenuation, "VolumeDry"))
        audio += (10 ** (volume / 20))[:, None, None] * read_band(project, sound, packed)
    require(len(attenuation_ids) == len(BANDS), "Expected a distinct attenuation for each Sound")

    # Keep the six-second excerpts and 150 ms preview fades from the audition protocol.
    fade = np.sin(np.linspace(0, np.pi / 2, 7200)) ** 2
    audio[:, :len(fade)] *= fade[:, None]
    audio[:, -len(fade):] *= fade[::-1, None]
    return audio, position, distances, speed


def check(project, out):
    audio, position, distances, speed = render(project)
    require(hashlib.sha256(REFERENCE.read_bytes()).hexdigest() == REFERENCE_SHA256,
            "Approved AIR-02 B WAV hash mismatch")
    rate, expected = wavfile.read(REFERENCE)
    require(rate == RATE and expected.dtype == np.int16 and expected.shape == (len(SEATS) * CLIP_FRAMES, 2),
            "Invalid AIR-02 B reference format")
    flat = audio.reshape(expected.shape)
    require(np.isfinite(flat).all() and np.any(flat), "Silent or invalid candidate mix")
    gain = np.vdot(flat, expected) / np.vdot(flat, flat)
    pcm = np.rint(audio * gain)
    require(gain > 0 and np.abs(pcm).max() < 32768, "Invalid common gain or clipped candidate mix")
    errors = pcm - expected.reshape(audio.shape)
    peak_error = int(np.abs(errors).max())
    rms_db = 20 * np.log10(np.sqrt(np.mean(np.square(pcm / 32768), axis=(1, 2))))
    print(f"TAS={speed:.3f} kt, pitch=1, XYZ={tuple(position.tolist())}, common trim={20*np.log10(gain/32767):+.3f} dB")
    for seat, distance, level, error in zip(("Captain", "Front", "Wing", "Rear"), distances, rms_db, errors):
        relative = level - rms_db[0]
        print(f"{seat}: {distance:.3f} m, RMS {level:.2f} dBFS ({relative:+.2f} dB), "
              f"max error {np.abs(error).max():.0f} PCM16")
    passed = peak_error <= MAX_PCM16_ERROR
    if out is not None and passed:
        with out.open("xb") as file:
            wavfile.write(file, RATE, pcm.reshape(expected.shape).astype("<i2"))
        print(f"WAV: {out}")
    print(f"RESULT: {'PASS' if passed else 'FAIL'} (max {peak_error}, limit {MAX_PCM16_ERROR} PCM16)")
    return 0 if passed else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project_dir", type=Path)
    parser.add_argument("--out", type=Path, help="write the verified preview to a new WAV")
    args = parser.parse_args()
    try:
        return check(args.project_dir, args.out)
    except (OSError, ValueError, ET.ParseError, KeyError) as error:
        print(f"RESULT: FAIL ({error})")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
