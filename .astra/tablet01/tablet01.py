"""Render TABLET-01 offline using the six stock WAVs. Run with python -B."""

import difflib
import hashlib
import json
import math
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from scipy import signal
from scipy.io import wavfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(ROOT))
import bleed01_preview as bleed
import cal01
import door01_demo as audio
from cal01_flight import Flight

STAGE = ROOT / "Wwise03-CAL02/Stage/sound.xml"
STAGE_SHA = "892d79247b4dea2556f41890dfe19256fccff04fdc42d15bda24cb432d7cda61"
SDK = bleed.SDK
BUILT = SDK.parents[1] / "Packages/zz-tu154m-d30ku-sound-dev"
STOCK = Path("F:/MSFS2024_ADDONS/tu154m-fs-native")
SOUND = Path("SimObjects/Airplanes/TU154M_NATIVE/common/sound")
SLIDER = "T154M_ST_EFB_VOL"
MASTER = "T154SND_master_cut"
SLOTS = {"startup": 4, "shutdown": 3, "tap": 5, "key": 2, "notify": 1, "error": 1}
TIMES = [
    (0.50, "startup"), (3.60, "tap"),
    *((t, "tap") for t in (4.05, 4.23, 4.42)),
    *((t, "key") for t in (4.90, 5.02, 5.12, 5.23, 5.34)),
    (5.70, "notify"), (6.90, "error"), (7.95, "shutdown"),
]
WARN_TIME = 7.08
WARN_NAME = "t154_s_taws_rus_alt_50"
RATE = audio.FS
SECONDS = 11
GAP = 1
POINTS = ((0, 0), (1, 100))
BLOCKS = [
    ("A-50", 0.5, 0, False),
    ("B-50", 0.5, 0, True),
    ("B-0", 0, 0, True),
    ("B-100", 1, 0, True),
]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def db(amplitude):
    return round(20 * np.log10(max(amplitude, 1e-12)), 3)


def rms(x):
    return np.sqrt(np.mean(np.square(x)))


def metrics(x, rate):
    peak = np.max(abs(x))
    active = np.flatnonzero(abs(x) >= 0.01 * peak)
    window = x[active[0]:active[-1] + 1]
    spectrum = abs(np.fft.rfft(window * np.hanning(len(window))))
    peaks = sorted(signal.find_peaks(spectrum)[0], key=lambda k: spectrum[k], reverse=True)
    return {
        "duration_ms": round(len(x) / rate * 1000, 3),
        "attack_to_minus40dB_ms": round(active[0] / rate * 1000, 3),
        "last_above_minus40dB_ms": round(active[-1] / rate * 1000, 3),
        "post_active_ms": round((len(x) - 1 - active[-1]) / rate * 1000, 3),
        "tail_20ms_rms_dbfs": db(rms(x[-round(.020 * rate):])),
        "peak_dbfs": db(peak),
        "active_rms_dbfs": db(rms(window)),
        "active_energy_fs2_seconds": float(np.dot(window, window) / rate),
        "edge_step_dbfs_first_last": [db(abs(x[0])), db(abs(x[-1]))],
        "full_scale_samples": int(np.count_nonzero((x >= 32767 / 32768) | (x <= -1))),
        "fft_peaks_hz": [round(k * rate / len(window), 1) for k in peaks[:4]],
    }


def read_mono(path):
    rate, pcm = wavfile.read(path)
    assert pcm.dtype == np.int16 and pcm.ndim == 1
    return rate, pcm.astype(float) / 32768


def stereo(rate, x):
    divisor = math.gcd(rate, RATE)
    y = signal.resample_poly(x, RATE // divisor, rate // divisor)
    return np.repeat(y[:, None], 2, axis=1) / np.sqrt(2)


def stage_diff(raw, line_end):
    tree = ET.fromstring(raw)
    old_tree = ET.fromstring(raw)
    updated = raw
    old = (
        f'<VolumeCurve LocalVar="{MASTER}">\n'
        '        <Point SimValue="0" Output="100" />\n'
        '        <Point SimValue="1" Output="0" />\n'
        '      </VolumeCurve>'
    )
    points = "\n".join(f'        <Point SimValue="{v}" Output="{g}" />' for v, g in POINTS)
    new = (
        f'<Requires LocalVar="{MASTER}">\n'
        '        <Range UpperBound="0.5" />\n'
        '      </Requires>\n'
        f'      <VolumeCurve LocalVar="{SLIDER}">\n'
        f'{points}\n'
        '      </VolumeCurve>'
    )
    for action, slot in SLOTS.items():
        var = f"T154SND_efb_{action}"
        node, = tree.findall(f".//SimVarSounds/Sound[@LocalVar='{var}']")
        assert node.attrib == {
            "WwiseData": "false", "WwiseEvent": f"custom_warning_headset_sound_{slot:02}",
            "FileName": f"t154_e_{action}", "LocalVar": var, "Continuous": "false", "ViewPoint": "Inside",
        }
        source = re.compile(r'(<Sound [^>]+LocalVar="' + var + r'"[^>]*>\s+)' + re.escape(old))
        updated, count = source.subn(lambda m: m[1] + new, updated)
        assert count == 1
    candidate = ET.fromstring(updated)
    for action in SLOTS:
        var = f"T154SND_efb_{action}"
        updated_node, = candidate.findall(f".//Sound[@LocalVar='{var}']")
        original_node, = old_tree.findall(f".//Sound[@LocalVar='{var}']")
        assert updated_node.attrib == original_node.attrib and len(updated_node) == 2
        assert updated_node.find(f"./Requires[@LocalVar='{MASTER}']/Range").attrib == {
            "UpperBound": "0.5",
        }
        updated_curve, = updated_node.findall(f"./VolumeCurve[@LocalVar='{SLIDER}']")
        assert tuple((int(p.get("SimValue")), int(p.get("Output"))) for p in updated_curve) == POINTS
    assert updated.count(new) == len(SLOTS) and updated.replace(new, old) == raw
    relative = STAGE.relative_to(ROOT).as_posix()
    lines = difflib.unified_diff(
        raw.splitlines(keepends=True), updated.splitlines(keepends=True),
        f"a/{relative}", f"b/{relative}",
    )
    headers = [next(lines), next(lines)]
    return "".join(headers + [line if line.startswith("@@") else line.removesuffix("\n") + line_end
                              for line in lines])


def model_gain(value, master, candidate):
    if not candidate:
        return 1 - np.clip(master, 0, 1)
    inputs, outputs = zip(*POINTS)
    return np.interp(value, inputs, outputs) / 100 if master <= .5 else 0


def bed_tracks():
    eye = bleed.CAM["Captain"]["xyz_m"]
    flight = Flight()
    engines, wind = flight.render(eye, SECONDS + 1)
    # Match the accepted CAL-02D B2 cockpit layer balance. Ground is a powered
    # stand scenario with ECS/ventilation, without main engines, APU or GPU.
    cal01.SEC = SECONDS
    electric, _, ventilation = cal01.systems(eye, bleed.air_recording())
    park = electric + ventilation
    cruise = engines[RATE:] * 10**(-8 / 20) + (wind[RATE:] + electric + ventilation)
    return {"DRY": np.zeros_like(park), "PARK": park, "CRUISE": cruise}


def add(track, start, sample):
    index = round(start * RATE)
    stop = index + len(sample)
    assert stop < len(track) - round(.12 * RATE)
    track[index:stop] += sample
    return slice(index, stop)


def band_powers(x):
    centers = 1000 * 2 ** (np.arange(-6, 10) / 3)
    f, p = signal.periodogram(x, RATE, nfft=1 << (len(x) - 1).bit_length(), axis=0)
    power = p.mean(axis=1)
    return centers, np.array([power[(f >= c / 2**(1/6)) & (f < c * 2**(1/6))].sum()
                              for c in centers])


def contrast(foreground, background):
    centers, fg = band_powers(foreground)
    _, bg = band_powers(background)
    k = fg.argmax()
    return {"band_hz": round(centers[k]), "band_delta_db": db(np.sqrt(fg[k] / max(bg[k], 1e-20)))}


def peak4(x):
    return np.max(abs(signal.resample_poly(x, 4, 1, axis=0)))


def output(path, x, gain):
    pcm = np.rint(x * gain * 32768)
    assert np.max(abs(pcm)) < 32767
    wavfile.write(path, RATE, pcm.astype("<i2"))
    process = subprocess.run(
        ["ffmpeg", "-hide_banner", "-nostats", "-i", str(path),
         "-af", "ebur128=peak=true", "-f", "null", "-"],
        capture_output=True, check=True,
    )
    summary = process.stderr.decode(errors="replace").rsplit("Summary:", 1)[-1]
    true_peak = float(re.search(r"Peak:\s+(-?[\d.]+) dBFS", summary)[1])
    assert true_peak <= -2.9
    return {"sha256": sha(path), "true_peak_dbtp": true_peak, "seconds": len(x) / RATE}


def main():
    layout = BUILT / "layout.json"
    entries = {item["path"].casefold(): item["size"] for item in json.loads(layout.read_bytes())["content"]}
    built_xml = BUILT / SOUND / "sound.xml"
    stock_xml = STOCK / SOUND / "sound.xml"
    watched = [STAGE, layout, built_xml, stock_xml, SDK / (WARN_NAME + ".wav")]
    for action in SLOTS:
        f = f"t154_e_{action}.wav"
        watched.extend((SDK / f, BUILT / SOUND / f, STOCK / SOUND / f))
    before = {p: sha(p) for p in watched}
    assert before[STAGE] == STAGE_SHA
    original = STAGE.read_bytes().decode("utf-8")
    line_end = "\r\n" if "\r\n" in original else "\n"
    raw = original.replace("\r\n", "\n")
    assert raw.replace("\n", line_end) == original
    draft = stage_diff(raw, line_end)
    source_info = {}
    samples = {}
    deployed = [ET.fromstring(path.read_bytes()) for path in (built_xml, stock_xml)]
    stage_tree = ET.fromstring(raw)
    warning_node, = stage_tree.findall(f".//Sound[@FileName='{WARN_NAME}']")
    assert warning_node.get("WwiseEvent") == "custom_warning_headset_sound_01"
    assert warning_node.get("WwiseData") == "false" and warning_node.get("ViewPoint") == "Inside"
    for action, slot in SLOTS.items():
        file = f"t154_e_{action}.wav"
        path = SDK / file
        rate, samples_mono = read_mono(path)
        samples[action] = stereo(rate, samples_mono)
        expected, = stage_tree.findall(f".//Sound[@LocalVar='T154SND_efb_{action}']")
        for root in deployed:
            actual, = root.findall(f".//Sound[@LocalVar='T154SND_efb_{action}']")
            assert [(item.tag, item.attrib) for item in actual.iter()] == [
                (item.tag, item.attrib) for item in expected.iter()
            ]
        built = BUILT / SOUND / file
        stock = STOCK / SOUND / file
        assert entries[(SOUND / file).as_posix().casefold()] == built.stat().st_size
        source_info[action] = {
            "file": file, "local_var": f"T154SND_efb_{action}", "slot": f"{slot:02}",
            "sample_rate_hz": rate, "channels": 1, "encoding": "PCM16",
            "sha256": before[path], "built_matches_sdk": before[built] == before[path],
            "stock_matches_sdk": before[stock] == before[path], **metrics(samples_mono, rate),
        }

    assert model_gain(.5, 0, True) == .5 and model_gain(1, 0, True) == 1
    assert model_gain(0, 0, True) == 0 and model_gain(1, 1, True) == 0
    warning = stereo(*read_mono(SDK / (WARN_NAME + ".wav")))
    renders = {}
    diagnostics = {}
    for label, bed in bed_tracks().items():
        bed = audio.fade_edges(bed.copy(), .12)
        ref = bed.copy()
        efb = np.zeros_like(bed)
        for start, action in TIMES:
            add(efb, start, samples[action])
        if label == "CRUISE":
            interval = add(ref, WARN_TIME, warning)
            diagnostics["cruise_taws"] = {
                name: contrast(warning, bed[interval] + value * efb[interval])
                for name, value in (("A-50", 1), ("B-50", .5), ("B-0", 0))
            }
        if label != "DRY":
            diagnostics[label] = {}
            for action, sample in samples.items():
                start = round(next(t for t, key in TIMES if key == action) * RATE)
                background = bed[start:start + len(sample)]
                diagnostics[label][action] = {name: contrast(sample * value, background)
                                              for name, value in (("A-50", 1), ("B-50", .5))}
        blocks = [ref + model_gain(value, master, candidate) * efb
                  for _, value, master, candidate in BLOCKS]
        assert np.array_equal(blocks[0], blocks[3])
        assert np.array_equal(blocks[2], ref)
        assert np.allclose(blocks[1] - ref, .5 * efb, atol=1e-15, rtol=0)
        assert all(not np.any(x[[0, -1]]) for x in blocks)
        gap = np.zeros((GAP * RATE, 2))
        renders[label] = np.concatenate([x for block in blocks[:-1] for x in (block, gap)] + blocks[-1:])
    gain = min(1.0, 10**(-3.2 / 20) / max(peak4(x) for x in renders.values()))
    folder = HERE / datetime.now(timezone.utc).strftime("run-%Y%m%dT%H%M%S-%fZ")
    folder.mkdir()
    patch = folder / "volume-fix.draft.diff"
    patch.write_bytes(draft.encode("utf-8"))
    subprocess.run(["git", "apply", "--check", str(patch)], cwd=ROOT, check=True)
    outputs = {name: output(folder / f"TABLET-01-{name}.wav", x, gain) for name, x in renders.items()}
    assert {p: sha(p) for p in before} == before
    manifest = {
        "mode": "offline", "warning_test_value": 0, "warning": [WARN_NAME, WARN_TIME],
        "sdk_git_head": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
        "source_sha256_before_and_after": {str(p): h for p, h in before.items()},
        "draft_sha256": sha(patch),
        "sources": source_info, "dominant_third_octave_relative_energy": diagnostics,
        "shared_output_gain_db": db(gain), "outputs": outputs, "events": TIMES,
        "blocks": [{"id": name, "time_s": i * (SECONDS + GAP), "efb_slider": value,
                    "master_cut": master, "gain": float(model_gain(value, master, candidate))}
                   for i, (name, value, master, candidate) in enumerate(BLOCKS)],
    }
    (folder / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(folder)


if __name__ == "__main__":
    main()
