"""Author the EXT-02 D exterior engine loops from the START20 SoundInfo."""

import math
import xml.etree.ElementTree as ET


ENGINES = (1, 2, 3)
SIDES = ("left", "center", "right")
PARAMS = {}  # The three engine N2 parameters are already present in START20.
MUTE_DB = -96.0
FLOOR = 10 ** (MUTE_DB / 20)

# Source engines for E1, E2 and E3. Preserve the three EXT-02 D body WAVs
# and the distinct E3 auxiliary whines and mid-power roar.
SOURCES = {
    "compressor_whine_low": (3, 3, 3),
    "compressor_whine_mid": (1, 1, 1),
    "compressor_whine_high": (2, 2, 2),
    "compressor_whine_takeoff": (1, 1, 1),
    "compressor_whine_low_aux": (1, 1, 3),
    "compressor_whine_mid_aux": (2, 2, 3),
    "exhaust_broadband_bed": (1, None, 1),
    "exhaust_roar_mid": (1, 1, 3),
    "exhaust_roar_high": (2, 2, 2),
    "exhaust_body_d": (1, 2, 3),
    "exhaust_turbulent_rasp": (1, 1, 1),
}

# Static pitch offsets separate shared waveforms. Preserve the entire N2
# modulation range on each voice, including the flat 1.0x body endpoints.
PITCH_CENTS = {
    "compressor_whine_low": (-4, 0, 4),
    "compressor_whine_mid": (0, -4, 4),
    "compressor_whine_high": (5, -3, 2),
    "compressor_whine_takeoff": (0, -4, 4),
    "compressor_whine_low_aux": (-3, 3, 0),
    "compressor_whine_mid_aux": (-3, 3, 0),
    "exhaust_broadband_bed": (-3, 0, 5),
    "exhaust_roar_mid": (-3, 3, 0),
    "exhaust_roar_high": (-4, 0, 4),
    "exhaust_body_d": (0, 0, 0),
    "exhaust_turbulent_rasp": (0, -6, 5),
}

# Differences in full-period RMS after the 20 ms seam correction. Values
# below 0.02 dB need no compensation.
GAIN_DB = {("compressor_whine_mid_aux", 1): -0.499}


def source_name(role, engine):
    if role == "exhaust_body_d":
        return f"d30_e{engine}_outside_{role}"
    return f"d30_e{engine}_{SIDES[engine - 1]}_outside_{role}"


def rtpc_name(engine):
    return f"SIMVAR_TURB_ENG_N2_{engine}"


def event_name(engine, suffix):
    return f"eng{engine}_combustion_{suffix}"


def exterior_combustion(node):
    return (
        node.get("WwiseEvent") == "Combustion"
        and node.get("ViewPoint") == "Outside"
        and node.get("Continuous", "true") == "true"
    )


def original_layers(root):
    parent = root.find("EngineSoundPresets")
    if parent is None:
        raise ValueError("Missing EngineSoundPresets")
    nodes = [node for node in parent.findall("Sound") if exterior_combustion(node)]
    expected = {
        (str(engine), source_name(role, engine))
        for role, sources in SOURCES.items()
        for engine, source in zip(ENGINES, sources)
        if source is not None
    }
    found = {(node.get("EngineIndex"), node.get("FileName")) for node in nodes}
    if len(nodes) != 32 or found != expected or any(n.get("WwiseData") != "false" for n in nodes):
        raise ValueError("Expected the 32 START20 exterior Combustion WAV definitions")
    return parent, nodes


def convert_curve(node, tag, transform, log_step, floor):
    """Approximate a linear legacy curve in the logarithmic Wwise domain."""
    points = [
        (float(point.attrib["SimValue"]), float(point.attrib["Output"]))
        for point in node.findall(f"{tag}/Point")
    ]
    if len(points) < 2 or any(a[0] >= b[0] for a, b in zip(points, points[1:])):
        raise ValueError(f"Invalid {tag} in {node.get('FileName')}")
    result = []
    for (x0, y0), (x1, y1) in zip(points, points[1:]):
        result.append((x0, transform(max(y0, floor))))
        lo, hi = sorted((max(y0, floor), max(y1, floor)))
        steps = max(1, math.ceil(math.log(hi / lo) / log_step))
        intermediate = [lo * (hi / lo) ** (i / steps) for i in range(1, steps)]
        if min(y0, y1) < floor < max(y0, y1):
            intermediate.insert(0, floor)
        for y in (intermediate if y0 <= y1 else reversed(intermediate)):
            x = x0 + (x1 - x0) * (y - y0) / (y1 - y0)
            result.append((x, transform(y)))
    x, y = points[-1]
    result.append((x, transform(max(y, floor))))
    return result


def heading_suffix(heading):
    return {0: "motor_intake", 180: "motor_exhaust"}[heading]


def voice_spec(node):
    name = node.attrib["FileName"]
    engine = int(node.attrib["EngineIndex"])
    role = name.split("_outside_", 1)[1]
    source = SOURCES[role][engine - 1]
    sample = source_name(role, source) + ".wav"
    heading = int(node.attrib["ConeHeading"])
    suffix = heading_suffix(heading)
    bus = "jetwhine_outside_generic" if heading == 0 else "combustion_outside_generic"
    floor = (float(node.attrib["OutsideConeVolume"]) - 10000) / 100
    cone = (float(node.attrib["InsideConeAngle"]), float(node.attrib["OutsideConeAngle"]), floor)
    volume = convert_curve(node, "VolumeCurve", lambda y: 20 * math.log10(y / 100), 0.23, 100 * FLOOR)
    pitch = convert_curve(node, "PitchCurve", lambda y: 1200 * math.log2(y), 0.06, 0.001)
    gp = rtpc_name(engine)
    return dict(
        event=event_name(engine, suffix),
        name=f"motor_{name}",
        filename=sample,
        bus=bus,
        loop=True,
        volume=GAIN_DB.get((role, engine), 0.0),
        curves=[("Volume", gp, volume), ("Pitch", gp, pitch)],
        distance=float(node.attrib["FullScaleDistance"]),
        cone=cone,
        pitch=PITCH_CENTS[role][engine - 1],
    )


def engine_event(engine, heading):
    """Combustion uses the native On state gate and the engines.cfg emitter."""
    sound = ET.Element(
        "Sound",
        WwiseEvent="Combustion",
        WwiseData="true",
        EngineIndex=str(engine),
        CustomSuffix=heading_suffix(heading),
        Continuous="true",
        ViewPoint="Outside",
        ConeHeading=str(heading),
        FadeOutType="1",
        FadeOutTime="0.25",
    )
    ET.SubElement(sound, "WwiseRTPC", SimVar="TURB ENG N2", Units="PERCENT",
                  Index=str(engine), RTPCName=rtpc_name(engine))
    return sound


def author(root, add):
    """Register 32 Wwise voices and replace only their 32 legacy XML triggers."""
    parent, nodes = original_layers(root)
    specs = [voice_spec(node) for node in nodes]
    if len({spec["filename"] for spec in specs}) != 16:
        raise ValueError("Expected 16 shared and retained exterior WAVs")
    for spec in specs:
        add(**spec)
    events = {(int(node.attrib["EngineIndex"]), int(node.attrib["ConeHeading"])) for node in nodes}
    for engine, heading in sorted(events):
        index = next(i for i, node in enumerate(parent)
                     if node in nodes and node.get("EngineIndex") == str(engine)
                     and node.get("ConeHeading") == str(heading))
        parent.insert(index, engine_event(engine, heading))
    for node in nodes:
        parent.remove(node)
    check(root)


def check(root):
    """Verify each of the six native engine triggers and its N2 route."""
    nodes = [node for node in root.iter("Sound") if exterior_combustion(node)]
    presets = root.find("EngineSoundPresets")
    expected = [engine_event(engine, heading) for engine in ENGINES for heading in (0, 180)]
    if presets is None or any(node not in presets for node in nodes) or len(nodes) != len(expected):
        raise ValueError("Exterior Combustion must have exactly six Wwise presets with N2 RTPC")
    by_engine_and_heading = {(node.get("EngineIndex"), node.get("ConeHeading")): node for node in nodes}
    for wanted in expected:
        actual = by_engine_and_heading.get((wanted.get("EngineIndex"), wanted.get("ConeHeading")))
        if actual is None or actual.attrib != wanted.attrib or len(actual) != 1:
            raise ValueError(f"Invalid exterior Combustion trigger: {wanted.attrib}")
        if actual[0].tag != wanted[0].tag or actual[0].attrib != wanted[0].attrib:
            raise ValueError(f"Invalid exterior N2 routing: {wanted.attrib}")


def verify():
    """Compare authored RTPCs and source reuse with the approved exterior model."""
    from functools import cache

    import numpy as np

    import exterior_check as approved
    import exterior_pass as ext

    stage = ext.ROOT / "Wwise03-START20" / "Stage"
    root = ET.parse(stage / "sound.xml").getroot()
    original = approved.read_layers(stage)
    specs = []
    author(root, lambda **spec: specs.append(spec))
    approved.check(stage)

    @cache
    def period(filename):
        is_body = filename.endswith("_exhaust_body_d.wav")
        path = (stage if is_body else ext.SDK_AUDIO) / filename
        pcm = approved.read_pcm(path, 1) / 32768.0
        if is_body:
            return pcm
        return ext._loop(pcm, np.arange(len(pcm) - round(0.020 * ext.FS)), 1.0, 0.0)

    # 500 ms frames centred every 250 ms throughout the 6.5–13.5 s pass.
    section = slice(round(6.25 * ext.FS), round(13.75 * ext.FS))
    frame_size = ext.FS // 2
    stride = ext.FS // 4
    geometry = {}
    for engine in ENGINES:
        clock, distance, angle, pan = (values[section] for values in ext.trajectory(engine))
        stereo = np.sqrt(0.5 * np.stack([1.0 - 0.85 * pan, 1.0 + 0.85 * pan], axis=1))
        geometry[engine] = clock, distance, angle, stereo

    def value_at(points, n2):
        return np.interp(n2, *zip(*points))

    n2_axis = np.linspace(0.0, 100.0, 10001)
    volume_error_db = 0.0
    pitch_error_cents = 0.0
    for node, spec in zip(original, specs):
        source = ext.volume(node, n2_axis)
        active = source >= 0.001
        volume = value_at(spec["curves"][0][2], n2_axis)
        volume_error_db = max(volume_error_db, np.max(abs(volume[active] - 20 * np.log10(source[active]))))
        target = 1200 * np.log2(ext._xml_curve(node, "PitchCurve", n2_axis, 1.0))
        pitch = value_at(spec["curves"][1][2], n2_axis)
        pitch_error_cents = max(pitch_error_cents, np.max(abs(pitch - target)))
    if volume_error_db > 0.06 or pitch_error_cents > 0.9:
        raise ValueError("Wwise RTPC approximation drifted from legacy N2 curves")
    print(f"RTPC interpolation error: {volume_error_db:.3f} dB, {pitch_error_cents:.3f} cents")

    def render(n2, phase):
        legacy = np.zeros((section.stop - section.start, 2))
        candidate = np.zeros_like(legacy)
        for node, spec in zip(original, specs):
            engine = int(node.attrib["EngineIndex"])
            clock, distance, angle, stereo = geometry[engine]
            name = node.attrib["FileName"] + ".wav"
            body = name.endswith("_exhaust_body_d.wav")
            directivity = ext.cone(node, angle, "amp")
            if body:
                off_axis = abs(angle - float(node.attrib["ConeHeading"]))
                directivity[off_axis >= spec["cone"][1] / 2.0] = 0.0
            positional = directivity * np.minimum(1.0, spec["distance"] / distance)
            legacy_level = ext.volume(node, n2)
            legacy_rate = ext._xml_curve(node, "PitchCurve", n2, 1.0)
            new_level = ext.gain(value_at(spec["curves"][0][2], n2) + spec["volume"])
            if legacy_level:
                old = approved.baked_loop(period(name), clock, legacy_rate, phase[engine])
                legacy += (old * positional * legacy_level)[:, None] * stereo
            if new_level > FLOOR:
                new_pitch = value_at(spec["curves"][1][2], n2) + spec["pitch"]
                new_rate = 2 ** (new_pitch / 1200.0)
                new = approved.baked_loop(period(spec["filename"]), clock, new_rate, phase[engine])
                candidate += (new * positional * new_level)[:, None] * stereo
        return legacy, candidate

    def measurements(track):
        rows = []
        window = np.hanning(frame_size)[:, None]
        for start in range(0, len(track) - frame_size + 1, stride):
            block = track[start:start + frame_size]
            power = np.mean(abs(np.fft.rfft(block * window, axis=0)) ** 2, axis=1)
            rows.append([ext.db(np.mean(block ** 2)), ext.db(power[20:125].sum() / power.sum()),
                         ext.db(power[900:1500].sum() / power.sum())])
        return np.array(rows)

    centres = 6.5 + np.arange(29) / 4.0
    broadside = (centres >= 8.5) & (centres <= 9.5)
    for label, phase in (("EXT-02 phase", ext.ENGINE_PHASE_OFFSET), ("same start", dict.fromkeys(ENGINES, 0))):
        for n2 in (55, 72, 80, 88, 95, 100):
            legacy, candidate = render(n2, phase)
            old, new = (measurements(track) for track in (legacy, candidate))
            delta = new[:, 0] - old[:, 0]
            band_delta = new[:, 1:] - old[:, 1:]
            broadside_delta = delta[broadside].mean()
            print(f"{label:12} N2={n2:3}%  RMS mean {delta.mean():+.2f},"
                  f" max {max(abs(delta)):.2f}, abeam {broadside_delta:+.2f};"
                  f" band MAE {abs(band_delta[:, 0]).mean():.2f}/{abs(band_delta[:, 1]).mean():.2f} dB")


if __name__ == "__main__":
    verify()
