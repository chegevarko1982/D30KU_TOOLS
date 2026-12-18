"""Verify the exterior MOTOR-01 start on disk and model its light-off overlap."""

import argparse
from pathlib import Path
import xml.etree.ElementTree as ET

import numpy as np
from scipy.io import wavfile

import door01_check as wwu
import exterior_pass as ext
import motor_start


ROOT = Path(__file__).resolve().parent
BASELINE = ROOT / "Wwise03-START20" / "Stage" / "sound.xml"
DEFAULT_PROJECT = ROOT / "Wwise03-MOTOR01"
START = "motor_c_starter.wav"
BURN = "motor_c_lightoff.wav"
LOOP_BEGIN, LOOP_END = 16.5, 20.0
FADE = 1.2
POSITIONS = ((-3.0, 0.5, -13.6), (0.0, 0.5, -18.2), (3.0, 0.5, -13.6))
MIX = "D30KU_T154SND_ENG_MIX"
MASTER = "D30KU_T154SND_MASTER_CUT"
N2_CURVE = [(0, -200), (4, -200), (10, -30), (15, 0), (37, 0), (40, -.7),
            (43, -1.7), (45, -3), (47, -5), (48, -7), (49, -11), (50, -22),
            (51, -60), (52, -200), (120, -200)]
ENGINES = (1, 2, 3)
INITIAL_N2 = (20.0, 21.0, 22.0)
RATES = (0.98, 0.99, 1.0)
RECEIVERS = {"front": (0, 35), "right": (35, 0), "rear": (0, -35)}
START_RELEASE = 19.968
WINDOW = 0.25


def require(condition, message):
    if not condition:
        raise ValueError(message)


def one(root, path):
    elements = root.findall(path)
    require(len(elements) == 1, f"Expected one {path}, found {len(elements)}")
    return elements[0]


def attrs(element, **expected):
    for key, value in expected.items():
        require(element.get(key) == value, f"{element.tag} {key}: expected {value}, got {element.get(key)}")


def binding(sound, name, **expected):
    attrs(one(sound, f"WwiseRTPC[@RTPCName='{name}']"), **expected)


def read_pcm(path):
    rate, pcm = wavfile.read(path)
    require(rate == ext.FS and pcm.dtype == np.int16, f"{path}: expected 48 kHz PCM16")
    return pcm


def verify_pcm(generated):
    reference = read_pcm(ROOT / ".astra" / "extstart" / "EXT-START-C.wav")
    fs = ext.FS
    require(reference.shape == (37 * fs, 2) and np.array_equal(reference[:, 0], reference[:, 1]),
            "C reference must be 37 seconds of dual mono")
    start, burn = generated[START], generated[BURN]
    require(start.shape == (20 * fs,) and burn.shape == (34 * fs,), "Expected 20 s starter and 34 s ignition")
    require(start.dtype == np.int16 and burn.dtype == np.int16, "Generated PCM must be int16")
    require(np.array_equal(start[:int(19.58 * fs)], reference[:int(19.58 * fs), 0]),
            "Starter differs from C before the loop seam")
    require(np.array_equal(burn[int(FADE * fs):15 * fs], reference[int((20 + FADE) * fs):35 * fs, 0]),
            "Ignition differs from C after its ramp and before the idle bridge")
    require(burn[0] == 0 and abs(int(burn[-1])) <= 1, "Ignition endpoints must reach silence")
    loop_start = round(LOOP_BEGIN * fs)
    seam_jump = abs(int(start[loop_start]) - int(start[-1]))
    near_seam = start[loop_start - fs // 50:loop_start + fs // 50].astype(float)
    p99 = float(np.quantile(np.abs(np.diff(near_seam)), .99))
    require(seam_jump <= p99 + 1, f"Starter seam step {seam_jump} LSB exceeds local 99th percentile {p99:.1f}")
    print(f"PCM 48 kHz mono | starter 20 s | loop 16.5-20.0 s ({loop_start}-{len(start)}, end exclusive)"
          f" | seam {seam_jump} LSB (local p99 {p99:.1f}) | ignition 34 s")
    return reference[:, 0].astype(float) / 32768


def verify_voice(actor, events, event_key, voice, file, bus, loop, expected_curves):
    sound = one(actor, f".//Sound[@Name='{voice}']")
    event = one(events, f".//Event[@Name='Play_D30KU_Tu154M_{event_key}']")
    action = one(event, ".//Action")
    target = one(action, "ReferenceList/Reference[@Name='Target']/ObjectRef")
    attrs(target, Name=voice, ID=sound.get("ID"))
    require(wwu.get_ref_name(sound, "OutputBus") == bus, f"{voice}: wrong output bus")
    require(wwu.get_volume_db(sound) == 0, f"{voice}: unexpected base volume")
    require(wwu.get_prop(sound, "IsLoopingEnabled") == str(loop), f"{voice}: wrong Wwise loop flag")
    source = one(sound, "ChildrenList/AudioFileSource")
    require(source.findtext("AudioFile") == file, f"{voice}: wrong WAV media")
    attrs(one(sound, "ActiveSourceList/ActiveSource"), ID=source.get("ID"))
    if loop:
        require(wwu.get_prop(source, "OverrideWavLoop") == "True", f"{voice}: need explicit loop override")
        for key, value in (("LoopBegin", LOOP_BEGIN), ("LoopEnd", LOOP_END)):
            require(float(wwu.get_prop(source, key)) == value, f"{voice}: wrong {key}")
    require(wwu.get_direct_rtpcs(sound) == expected_curves, f"{voice}: Wwise Volume curves differ")
    return source.get("ID")


def verify_project(project, generated):
    for file, samples in generated.items():
        pcm = read_pcm(project / wwu.ORIG_REL / file)
        require(np.array_equal(pcm, samples), f"{file}: Originals PCM differs from generate()")
    stage = ET.parse(project / "Stage" / "sound.xml").getroot()
    actor = ET.parse(project / wwu.AM_REL).getroot()
    events = ET.parse(project / wwu.EV_REL).getroot()
    media = ET.parse(project / "FlightSim.mediaid").getroot()
    bank = ET.parse(project / wwu.META_REL).getroot()
    files = one(media, ".//MediaIDs/Language[@Name='SFX']")
    source_ids = {START: set(), BURN: set()}
    for idx, position in zip(ENGINES, POSITIONS):
        require(stage.find(f"EngineSoundPresets/Sound[@WwiseEvent='Starter'][@EngineIndex='{idx}'][@ViewPoint='Outside']")
                is None, f"E{idx}: duplicate outside preset")
        require(stage.find(f"EngineSoundTransitions/Sound[@WwiseEvent='eng{idx}_combustion_start'][@ViewPoint='Outside']")
                is None, f"E{idx}: duplicate outside ignition")
        event = f"motor_e{idx}_outside_starter"
        start = one(stage, f"SimVarSounds/Sound[@WwiseEvent='{event}']")
        attrs(start, WwiseData="true", SimVar="GENERAL ENG STARTER", Units="Bool", Index=str(idx),
              Continuous="true", ViewPoint="Outside", FadeOutType="2", FadeOutTime="1.2")
        xyz = tuple(float(start.get(f"Position{axis}")) for axis in "XYZ")
        require(xyz == position, f"E{idx}: starter origin should be {position}")
        attrs(one(start, "Range"), LowerBound="0.5", UpperBound="1.5")
        requires = one(start, "Requires")
        attrs(requires, SimVar="GENERAL ENG COMBUSTION", Units="Bool", Index=str(idx))
        attrs(one(requires, "Range"), LowerBound="-0.5", UpperBound="0.5")
        binding(start, MIX, LocalVar="T154SND_eng_mix")
        source_ids[START].add(verify_voice(
            actor, events, event, event, START, "jetwhine_outside_generic", True,
            [("Volume", MIX, [(0, -200), (1, 0)])]))
        event = f"eng{idx}_combustion_start_outside"
        control = f"SIMVAR_TURB_ENG_N2_{idx}"
        burn = one(stage, f"EngineSoundTransitions/Sound[@WwiseEvent='{event}']")
        attrs(burn, WwiseData="true", EngineIndex=str(idx), StateFrom="Start", StateTo="On",
              Continuous="false", ViewPoint="Outside", FadeOutType="2", FadeOutTime="1.2")
        binding(burn, control, SimVar="TURB ENG N2", Units="PERCENT", Index=str(idx))
        binding(burn, MASTER, LocalVar="T154SND_master_cut")
        source_ids[BURN].add(verify_voice(
            actor, events, event, f"motor_e{idx}_outside_ignition", BURN, "combustion_outside_generic", False,
            [("Volume", MASTER, [(0, 0), (1, -200)]), ("Volume", control, N2_CURVE)]))
    compiled_ids = {}
    for name, ids in source_ids.items():
        file = one(files, f"File[@Name='{name}']")
        objects = file.findall("WObject")
        require(len(objects) == len(ids) == 3 and {item.get("ID") for item in objects} == ids,
                f"{name}: expected three distinct voice source IDs")
        media_ids = {one(item, "MediaID").get("ID") for item in objects}
        require(len(media_ids) == 1, f"{name}: three engine positions must share one media ID")
        compiled_ids[name], = media_ids
    require(len(set(compiled_ids.values())) == 2, "Starter and ignition must use separate media")
    for idx in ENGINES:
        for event, file, kind in ((f"motor_e{idx}_outside_starter", START, "Infinite"),
                                  (f"eng{idx}_combustion_start_outside", BURN, "OneShot")):
            compiled = one(bank, f".//Events/Event[@Name='Play_D30KU_Tu154M_{event}']")
            attrs(compiled, DurationType=kind)
            attrs(one(compiled, "MediaRefs/MediaRef"), Id=compiled_ids[file])
            if file == BURN:
                require(float(compiled.get("DurationMin")) == float(compiled.get("DurationMax")) == 34.,
                        f"{event}: compiled ignition duration should be 34 s")
    print(f"Project {project.name} | PCM equals generate() | three origins, six events, two compiled media verified")


def powers_at_receivers():
    """Reproduce exterior_pass volume, cone and distance at stationary receivers."""
    doc = ET.parse(BASELINE).getroot()
    layers = ext.layers(doc)
    require(len(layers) == 32, f"Expected 32 legacy exterior Combustion layers, found {len(layers)}")
    axis = np.arange(20., 52.01, .01)
    centered = ext.ENGINES - ext.ENGINES.mean(axis=0)
    sources = []
    for layer in layers:
        pcm = ext.read(layer)
        sources.append((int(layer.get("EngineIndex")), layer, np.mean(pcm**2)))
    curves = {}
    for receiver, position in RECEIVERS.items():
        for idx, origin in zip(ENGINES, centered):
            dx, dz = position - origin
            distance = np.hypot(dx, dz)
            angle = np.degrees(np.arccos(dz / distance))
            power = np.zeros_like(axis)
            for engine, layer, source_power in sources:
                if engine != idx:
                    continue
                amp = ext.volume(layer, axis) * ext.cone(layer, angle, "amp")
                amp *= min(1., float(layer.get("FullScaleDistance")) / distance)
                power += source_power * amp**2
            curves[(receiver, idx)] = power
    return axis, curves


def light_off_tracks(generated, initial_n2, rate, times):
    """Return starter and N2-shaped ignition at the requested sample times."""
    fs = ext.FS
    start_pcm, burn_pcm = (generated[name].astype(float) / 32768 for name in (START, BURN))
    loop_start = round(LOOP_BEGIN * fs)
    clock = np.maximum(0, np.rint((times + START_RELEASE) * fs)).astype(int)
    phase = np.where(clock < len(start_pcm), clock, loop_start + (clock - loop_start) % (len(start_pcm) - loop_start))
    fade = np.cos(np.clip(times / FADE, 0., 1.) * np.pi / 2)
    starter = start_pcm[phase] * fade
    burn_clock = np.clip(np.rint(times * fs).astype(int), 0, len(burn_pcm) - 1)
    x, y = zip(*N2_CURVE)
    n2 = initial_n2 + times * rate
    ignition = burn_pcm[burn_clock] * ext.gain(np.interp(n2, x, y))
    ignition[(times < 0) | (times >= len(burn_pcm) / fs)] = 0
    return starter, ignition, n2


def report_overlap(generated, reference):
    fs = ext.FS
    axis, curves = powers_at_receivers()
    sample_count = round(WINDOW * fs)
    time = np.arange(-fs, 33 * fs) / fs
    window_times = time.reshape(-1, sample_count).mean(axis=1)

    def power(x):
        return (x**2).reshape(-1, sample_count).mean(axis=1)

    def band(array, selection):
        return f"{array[selection].min():.1f}..{array[selection].max():.1f}"

    starter, burn, _ = light_off_tracks(generated, 21., .99, time)
    before, during, after = ((window_times >= lo) & (window_times < hi)
                             for lo, hi in ((-1., 0.), (0., FADE), (FADE, 5.)))
    envelope = ext.db(power(starter + burn))
    c_starter = reference[:fs]
    new_starter = generated[START][:fs].astype(float) / 32768
    print("First second of starter RMS, dBFS (0.25 s) "
          f"| C {band(ext.db(power(c_starter)), slice(None))}"
          f" | new {band(ext.db(power(new_starter)), slice(None))}")
    print(f"Light-off starter+ignition RMS, dBFS | before {band(envelope, before)}"
          f" | fade {band(envelope, during)} | after {band(envelope, after)}")
    comparison = (window_times >= -0.5) & (window_times < 1.5)
    reference_cut = reference[int(19.5 * fs):int(21.5 * fs)]
    ref_db = ext.db(power(reference_cut))
    new_db = envelope[comparison]
    print("Light-off RMS in matched 0.25 s windows, dBFS | C / model")
    for leading_edge, source, model in zip(time[::sample_count][comparison], ref_db, new_db):
        print(f"  {leading_edge:+.2f} s | {source:.1f} / {model:.1f} | {model - source:+.1f} dB")
    cases = {}
    for initial in INITIAL_N2:
        for rate in RATES:
            starter, burn, n2 = light_off_tracks(generated, initial, rate, time)
            n2_center = n2.reshape(-1, sample_count).mean(axis=1)
            cases[(initial, rate)] = n2_center, power(starter + burn)

    print("Combined RMS (dBFS), 0.25 s | front/right/rear at 35 m | one engine at a time, mix=1, master_cut=0")
    print("N2 at light-off: 20/21/22%; rise: 0.98/0.99/1.00 percentage points/s")
    print("Receiver engine | light-off 0..1.2 s | N2 20..37 | N2 37..45 | N2 45..52 | N2 49..52 | Combustion at 52")
    for (receiver, idx), combustion_power in curves.items():
        segments = [[] for _ in range(5)]
        for n2_center, aux_power in cases.values():
            combustion = np.interp(n2_center, axis, combustion_power)
            combustion[window_times < 0.] = 0
            total = ext.db(aux_power + combustion)
            masks = [(window_times >= 0.) & (window_times < FADE)]
            masks.extend((n2_center >= low) & (n2_center <= high)
                         for low, high in ((20, 37), (37, 45), (45, 52), (49, 52)))
            for bucket, mask in zip(segments, masks):
                bucket.extend(total[mask])
        bounds = [f"{min(segment):.1f}..{max(segment):.1f}" for segment in segments]
        print(f"{receiver:5s} E{idx}          | " + " | ".join([*bounds, f"{ext.db(combustion_power[-1]):.1f}"]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path, nargs="?", help="MOTOR01 Wwise project directory")
    args = parser.parse_args()
    generated = motor_start.generate()
    reference = verify_pcm(generated)
    project = args.project or DEFAULT_PROJECT
    if (project / "Stage" / "sound.xml").is_file() or args.project is not None:
        verify_project(project, generated)
    else:
        print(f"{project.name}/Stage/sound.xml absent | generated PCM and offline model only")
    report_overlap(generated, reference)


if __name__ == "__main__":
    main()
