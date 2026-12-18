"""Author the accepted GPU05 B start without compiling a bank or changing DEV."""

import copy
import shutil
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
from scipy.io import wavfile
from scipy.signal import fftconvolve, resample_poly

import door01_check as chk
import door01_demo as d
import gpu05_logic
import wwise02_build as b

root = chk.ROOT
PROJECT = root / "Wwise03-DOOR02"
OUT = root / ".astra/gpu05"
BACKUP = OUT / "before-B"
MODEL = Path(chk.DEV_EXT_XML.name)
SOUND = Path("Stage/sound.xml")
IDS = Path("FlightSim.mediaid")
FILES = [MODEL, SOUND, IDS, chk.AM_REL, chk.EV_REL]
PREFIX = "Play_D30KU_Tu154M_"
FS = d.FS


def rms(y):
    return np.mean(y * y) ** 0.5


def preview_parts(h, project):
    p = d.DoorWwiseProject(project)
    fs = d.FS
    n, t = d.make_ctrl_grid(len(h) / 20)
    controls = d.make_rtpcs(len(t), 0)
    for k in ("IDLE_GAIN", "RUN_GAIN", "LOAD", "DIP"):
        key = "D30KU_GPU_" + k
        controls[key] = np.interp(t, np.arange(len(h)) / 20, [x["L:" + key] for x in h])

    def pos(t):
        return np.tile([0, d.Y_CABIN, d.Z_FE], (len(t), 1))

    bed = p.render_emitter("gpu", pos(t), controls, n, t, True)
    ev = "gpu_v4_ramp_up_inside"
    node = p._find_event_root(ev, ())
    leaves = []
    p._collect_leaves(node, 0.0, 0.0, 0.0, [], None, 0, leaves)
    p.emitters["up"] = d.EmitterDef(
        event_name=ev,
        root_name=node.get("Name"),
        position=p.positions[ev],
        leaves=leaves,
        phase_offset=0.0,
    )
    nr, tr = d.make_ctrl_grid(4.5)
    ramp = p.render_emitter(
        "up",
        pos(tr),
        {**d.make_rtpcs(len(tr), 0), "D30KU_GPU_RAMP_UP_GAIN": 1.0},
        nr,
        tr,
        False,
    )
    start = (
        next(i for i, v in enumerate(h) if v.get("L:D30KU_GPU_RAMP_UP_TRIG")) * fs // 20
    )
    bed[start : start + nr] += ramp
    assert start == round(10.25 * fs)
    rate, raw = wavfile.read(chk.DEV_AUDIO_DIR / "t154_s_gpu_start_out.wav")
    exterior = y = resample_poly(raw / 32768.0, 160, 147)
    assert rate == 44100
    curve = np.loadtxt(
        root / "Tu154M-v0.5.5-Full/Research/GPU-Acoustic/GPU_V3_transfer.csv",
        delimiter=",",
        skiprows=1,
    )
    hz = np.fft.rfftfreq(32768, 1 / fs)
    gain = 10 ** (
        np.interp(np.log(np.maximum(1, hz)), np.log(curve[:, 0]), curve[:, -1]) / 20
    ) * np.sqrt(hz**4 / (hz**4 + 12**4))
    cep = np.fft.irfft(np.log(np.maximum(gain, 1e-8)))
    cep[1:16384] *= 2
    cep[16385:] = 0
    ir = np.fft.irfft(np.exp(np.fft.rfft(cep)))[:8192]
    ir[-1024:] *= np.linspace(1, 0, 1024)
    y = fftconvolve(y, ir)[: len(y)]
    y *= rms(bed[6 * fs : 9 * fs]) / rms(y[-fs // 2 :])
    u = np.arange(len(y)) / fs
    fade = np.sin(np.clip(u / 0.025, 0, 1) * np.pi / 2) * np.cos(
        np.clip((u - 3.45) / (0.645), 0, 1) * np.pi / 2
    )
    start = (
        next(i for i, v in enumerate(h) if v.get("L:D30KU_GPU_START_COUNT", 0))
        * fs
        // 20
    )
    boost = 10 ** (7 * np.interp(u, [0, 1.8, 3.55], [1, 1, 0]) / 20)
    idle = p.read_wav(project / chk.ORIG_REL / "gpu_v3_out_idle_loop.wav")
    # Existing exterior idle level: -5.5 dB bus offset and +9.5 dB at idle.
    ext = exterior * (rms(idle) / rms(exterior[-fs // 2 :])) * 10 ** (4 / 20)
    return (
        bed,
        start,
        {
            "inside": np.repeat((y * fade * boost)[:, None], 2, axis=1),
            "outside": ext * fade * boost,
        },
    )


def event_name(side):
    return "gpu05_start_" + side


def author(src, dst):
    model = gpu05_logic.patch((src / MODEL).read_bytes())
    (dst / MODEL).write_bytes(model)
    hist = gpu05_logic.demo_history(model)
    _, _, samples = preview_parts(hist, PROJECT)
    add_pair(src, dst, samples, event_name, "D30KU_GPU_START_COUNT", 0xD750)


def add_pair(src, dst, samples, name_for, counter, guid_base):
    """Clone the two established GPU one-shot routes with independent media."""
    am, ev, ids, xml = [ET.parse(src / f) for f in (chk.AM_REL, chk.EV_REL, IDS, SOUND)]
    mixer = am.find(".//ActorMixer/ChildrenList")
    events = ev.find(".//ChildrenList")
    sim = xml.find("SimVarSounds")
    lang = ids.find(".//MediaIDs/Language[@Name='SFX']")
    used = {e.get("ShortID") for tree in (am, ev) for e in tree.iter()}
    used.update(e.get("ID") for e in ids.iter("MediaID"))
    for f in ("structureIDs.txt", "mediaIDs.txt"):
        used.update((PROJECT / f).read_text().split())
    alloc = b.IdAllocator(used)
    alloc.next_short = 137000001
    originals = {x.get("ID") for tree in (am, ev, ids) for x in tree.iter()}
    for index, (side, signal) in enumerate(samples.items()):
        name = name_for(side)
        template = "gpu_v4_ramp_up_" + side
        event = copy.deepcopy(events.find(f"Event[@Name='{PREFIX + template}']"))
        target = event.find(".//Reference[@Name='Target']/ObjectRef")
        snd = copy.deepcopy(mixer.find(f"Sound[@Name='{target.get('Name')}']"))
        assert (
            snd is not None and events.find(f"Event[@Name='{PREFIX + name}']") is None
        )
        remap = {}
        for tree in (snd, event):
            for obj in tree.iter():
                if obj.tag == "ObjectRef":
                    continue
                if obj.get("ShortID"):
                    obj.set("ShortID", alloc.alloc_short_id())
                if obj.get("ID"):
                    guid = remap.setdefault(
                        obj.get("ID"), b.guid_seq(guid_base + index, len(remap) + 1)
                    )
                    assert guid not in originals
                    obj.set("ID", guid)
        target.attrib.update(Name=name, ID=snd.get("ID"))
        event.set("Name", PREFIX + name)
        event.find(".//Property[@Name='FadeTime']").set("Value", "0")
        source = snd.find(".//AudioFileSource")
        for obj in (snd, source, snd.find("ActiveSourceList/ActiveSource")):
            obj.set("Name", name)
        filename = name + ".wav"
        source.find("AudioFile").text = filename
        f = ET.SubElement(lang, "File", Name=filename)
        ET.SubElement(
            ET.SubElement(f, "WObject", ID=source.get("ID")),
            "MediaID",
            ID=alloc.alloc_short_id(),
        )
        # Preserve headroom in the source and restore its calibrated level in Wwise.
        peak = np.max(np.abs(signal))
        factor = 0.85 / peak
        snd.find("./PropertyList/Property[@Name='Volume']/ValueList/Value").text = str(
            -20 * np.log10(factor)
        )
        wavfile.write(
            dst / chk.ORIG_REL / filename,
            FS,
            np.rint(signal * factor * 32768).astype("<i2"),
        )
        mixer.append(snd)
        events.append(event)
        binding = copy.deepcopy(sim.find(f"Sound[@WwiseEvent='{template}']"))
        binding.attrib.update(WwiseEvent=name, LocalVar=counter)
        binding.remove(binding.find("Range"))
        sim.append(binding)
    for rel, tree in [(chk.AM_REL, am), (chk.EV_REL, ev)]:
        b.write_wwise_xml(dst / rel, tree.getroot())
    ET.indent(ids, space="  ")
    ids.write(dst / IDS, encoding="utf-8", xml_declaration=True)
    # Insert only the two new bindings; keep existing comments and formatting.
    raw = (src / SOUND).read_bytes()
    assert raw.count(b"</SimVarSounds>") == 1
    extra = b""
    for binding in list(sim)[-2:]:
        ET.indent(binding, space="  ", level=2)
        extra += (
            b"  "
            + ET.tostring(binding, encoding="utf-8").strip().replace(b"\n", b"\r\n")
            + b"\r\n  "
        )
    (dst / SOUND).write_bytes(
        raw.replace(b"</SimVarSounds>", extra + b"</SimVarSounds>")
    )


def prepare():
    assert __debug__ and chk.sha256_file(PROJECT / MODEL) == chk.DEV_EXT_XML_SHA256
    assert chk.sha256_file(PROJECT / SOUND).startswith("ba71bc80760e")
    assert (
        chk.sha256_file(chk.DEV_AUDIO_DIR / "t154_s_gpu_start_out.wav")
        == "1112a6a97197e45160f5ffb493f03d6b2cf8e2caea22e37566238af0b3bbdc9d"
    )
    assert not (PROJECT / "GeneratedPCK").exists()
    dst = OUT / "candidate"
    for rel in FILES:
        (dst / rel).parent.mkdir(parents=True, exist_ok=True)
        (BACKUP / rel).parent.mkdir(parents=True, exist_ok=True)
        if not (BACKUP / rel).exists():
            shutil.copy2(PROJECT / rel, BACKUP / rel)
        assert chk.sha256_file(PROJECT / rel) == chk.sha256_file(BACKUP / rel)
    (dst / chk.ORIG_REL).mkdir(parents=True, exist_ok=True)
    author(BACKUP, dst)
    for rel in FILES:
        ET.parse(dst / rel)
    return dst


def verify(dst, *, media_root=None):
    reference = OUT / "GPU05-B.wav"
    assert (
        chk.sha256_file(reference)
        == "a382d91cd2cb55fdd1eb9879960fa946c6f5154f12b68df3dac4cd64dfd1a8fe"
    )
    model = (dst / MODEL).read_bytes()
    assert model == gpu05_logic.patch((BACKUP / MODEL).read_bytes())
    bed, start, signals = preview_parts(gpu05_logic.demo_history(model), PROJECT)
    xml, am, ev, ids = [ET.parse(dst / f) for f in (SOUND, chk.AM_REL, chk.EV_REL, IDS)]
    for side, signal in signals.items():
        name = event_name(side)
        (route,) = xml.findall(f".//Sound[@WwiseEvent='{name}']")
        assert (
            route.get("LocalVar") == "D30KU_GPU_START_COUNT"
            and route.get("Continuous") == "false"
        )
        assert route.find("Range") is None and route.get("ViewPoint") == side.title()
        (event,) = ev.findall(f".//Event[@Name='{PREFIX + name}']")
        target = event.find(".//Reference[@Name='Target']/ObjectRef")
        (node,) = am.findall(f".//Sound[@Name='{name}']")
        assert target.get("ID") == node.get("ID")
        src = node.find(".//AudioFileSource")
        (obj,) = ids.findall(f".//File[@Name='{name}.wav']/WObject")
        assert (
            src.get("ID")
            == obj.get("ID")
            == node.find("ActiveSourceList/ActiveSource").get("ID")
        )
        assert src.findtext("AudioFile") == name + ".wav"
        level = float(
            node.findtext("./PropertyList/Property[@Name='Volume']/ValueList/Value")
        )
        fs, x = wavfile.read((media_root or dst) / chk.ORIG_REL / (name + ".wav"))
        assert fs == FS and np.max(np.abs(x.astype(float))) < 32767
        actual = x / 32768.0 * 10 ** (level / 20)
        assert np.max(np.abs(signal - actual)) < 1e-5
        if side == "inside":
            bed[start : start + len(actual)] += actual
        for binding in (route, event, node, ids.find(f".//File[@Name='{name}.wav']")):
            tree = {"Sound": xml if binding is route else am, "Event": ev, "File": ids}[
                binding.tag
            ]
            parent = next(e for e in tree.iter() if binding in e)
            parent.remove(binding)
    for tree, rel in [(xml, SOUND), (am, chk.AM_REL), (ev, chk.EV_REL), (ids, IDS)]:

        def normalized(t):
            return ET.canonicalize(ET.tostring(t.getroot()), strip_text=True)

        assert normalized(tree) == normalized(ET.parse(BACKUP / rel)), rel
    fs, ref = wavfile.read(reference)
    assert fs == FS
    x = d.fade_edges(bed)
    scale = np.sum(x * ref) / np.sum(x * x)
    err = np.max(abs(x * scale - ref))
    print("B source mix error before 3D panning (PCM16 LSB)", err)
    assert err < 2


if __name__ == "__main__":
    if not __debug__:
        raise ValueError("Verification requires assertions")
    installed = b"D30KU_GPU_START_COUNT" in (PROJECT / MODEL).read_bytes()
    if b"D30KU_GPU_STOP_COUNT" in (PROJECT / MODEL).read_bytes():
        verify(root / ".astra/gpu06/before-B", media_root=PROJECT)
    else:
        verify(PROJECT if installed else prepare())
