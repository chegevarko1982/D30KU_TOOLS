"""GPU06 B authoring delta. No WwiseConsole invocation, deployment or packaging."""

import os
import shutil
import xml.etree.ElementTree as ET

import numpy as np
from scipy.io import wavfile

import gpu05_author as prev
import gpu06_logic as logic
import gpu06_preview as demo
from gpu05_author import FS, IDS, MODEL, PREFIX, PROJECT, SOUND, b, chk

SRC = demo.OUT / "before-B"
DST = demo.OUT / "candidate"
SIDES = ("inside", "outside")
EVENTS = {
    "gpu05_start": "START",
    "gpu_v4_ramp_up": "RAMP_UP",
    "gpu_v4_ramp_down": "RAMP_DN",
    "gpu06_stop": "STOP",
}
LIMITS = {
    "IgnoreParentMaxSoundInstance": "True",
    "UseMaxSoundPerInstance": "True",
    "MaxSoundPerInstance": "1",
    "MaxReachedBehavior": "0",
    "OverLimitBehavior": "0",
    "IsGlobalLimit": "0",
}
FILES = [*prev.FILES, chk.GP_REL]
NEW = [chk.ORIG_REL / f"gpu06_stop_{s}.wav" for s in SIDES]
REFS = (
    "050a5bc858b1f9528b2c234b508d2e7d4f1e4daf22193d2432a94df60f415afb",
    "1782fbccefc8f3d5224c99a1ca08da05b1c2bac19e9b1b61dc8e700e46fbef61",
)


def limit(sound):
    props = sound.find("PropertyList")
    for key, value in LIMITS.items():
        assert props.find(f"Property[@Name='{key}']") is None
        node = ET.SubElement(
            props, "Property", Name=key, Type="bool" if value == "True" else "int16"
        )
        if key in ("UseMaxSoundPerInstance", "MaxSoundPerInstance"):
            ET.SubElement(ET.SubElement(node, "ValueList"), "Value").text = value
        else:
            node.set("Value", value)


def routes(am, ev):
    for base, control in EVENTS.items():
        for side in SIDES:
            name = base + "_" + side
            (event,) = ev.findall(f".//Event[@Name='{PREFIX + name}']")
            (target,) = event.findall(".//Reference[@Name='Target']/ObjectRef")
            (node,) = am.findall(f".//Sound[@ID='{target.get('ID')}']")
            assert node.get("Name") == target.get("Name")
            yield name, node, "D30KU_GPU_" + control + "_GAIN"


def author(samples):
    for rel in FILES + NEW:
        (DST / rel).parent.mkdir(parents=True, exist_ok=True)
    (DST / MODEL).write_bytes(logic.patch((SRC / MODEL).read_bytes()))
    prev.add_pair(
        SRC, DST, samples, lambda s: "gpu06_stop_" + s, "D30KU_GPU_STOP_COUNT", 0xD760
    )
    am, ev, ids = [ET.parse(DST / f) for f in (chk.AM_REL, chk.EV_REL, IDS)]
    gp = ET.parse(SRC / chk.GP_REL)
    assert gp.find(".//WorkUnit").get("ID") == b.GP_WU_ID
    raw = (DST / SOUND).read_bytes()
    alloc = b.IdAllocator(
        {n.get("ShortID") for tree in (am, ev) for n in tree.iter()}
        | {n.get("ID") for n in ids.iter("MediaID")}
        | set((PROJECT / "structureIDs.txt").read_text().split())
        | set((PROJECT / "mediaIDs.txt").read_text().split())
    )
    alloc.next_short = 138000001
    params = {}
    for i, (event, sound, key) in enumerate(routes(am, ev)):
        if key not in params:
            assert gp.find(f".//GameParameter[@Name='{key}']") is None
            params[key] = b.guid_seq(0xD770, i + 1)
            obj = ET.SubElement(
                gp.find(".//ChildrenList"), "GameParameter", Name=key, ID=params[key]
            )
            props = ET.SubElement(obj, "PropertyList")
            for k, v in [("InitialValue", "0"), ("Max", "1"), ("Min", "0")]:
                ET.SubElement(props, "Property", Name=k, Type="Real64", Value=v)
        limit(sound)
        rtpcs = sound.find("./ObjectLists/ObjectList[@Name='RTPC']")
        local = ET.SubElement(ET.SubElement(rtpcs, "Reference"), "Local")
        local.append(
            b.make_rtpc_element(
                b.guid_seq(0xD771, i + 1),
                alloc.alloc_short_id(),
                "Volume",
                key,
                params[key],
                b.guid_seq(0xD772, i + 1),
                [
                    (0, -200),
                    (0.005, -46),
                    (0.02, -34),
                    (0.05, -26.02),
                    (0.1, -20),
                    (0.25, -12.04),
                    (0.5, -6.02),
                    (0.75, -2.5),
                    (1, 0),
                ],
            )
        )
        marker = f'WwiseEvent="{event}"'.encode()
        assert raw.count(marker) == 1
        pos = raw.index(b"</Sound>", raw.index(marker))
        raw = (
            raw[:pos]
            + f'  <WwiseRTPC LocalVar="{key}" RTPCName="{key}" />\r\n    '.encode()
            + raw[pos:]
        )
    (DST / SOUND).write_bytes(raw)
    for f, tree in [(chk.AM_REL, am), (chk.GP_REL, gp)]:
        b.write_wwise_xml(DST / f, tree.getroot())


def parts():
    h, down, stop = demo.timeline()
    result = {}
    for side in SIDES:
        bed, x, seat = demo.render(side, h, down, stop, sources=True)
        # The reference listener is 2 m away, centered on the outside emitter.
        # Remove the offline renderer's distance and equal-power pan from the source.
        if side == "outside":
            p = demo.d.DoorWwiseProject(PROJECT)
            att = p.attenuations["aircraft_player_outside_100m"]
            distance = np.linalg.norm(seat - p.positions["gpu_v4_outside"])
            gain = 10 ** (att.eval_vol_db(np.array([distance]))[0] / 20) / np.sqrt(2)
            signal = x / gain
        else:
            signal = np.repeat(x[:, None], 2, axis=1)
            gain = 1
        result[side] = bed, signal, gain, stop
    return result


def verify(folder, items):
    am, ev, xml, gp, ids = [
        ET.parse(folder / f) for f in (chk.AM_REL, chk.EV_REL, SOUND, chk.GP_REL, IDS)
    ]
    expected = logic.patch((SRC / MODEL).read_bytes())
    if b'D30KU_ELEC03_LOGIC' in (folder / MODEL).read_bytes():
        from elec03_author import patch_model
        expected = patch_model(expected)
    if b"D30KU_PANEL04" in (folder / MODEL).read_bytes():
        from panel04_author import patch_model as sleeves
        expected = sleeves(expected)
    assert (folder / MODEL).read_bytes() == expected
    for name, obj, key in routes(am, ev):
        (binding,) = xml.findall(f".//Sound[@WwiseEvent='{name}']")
        assert binding.get("Continuous") == "false"
        assert binding.find(f"WwiseRTPC[@RTPCName='{key}']").get("LocalVar") == key
        (param,) = gp.findall(f".//GameParameter[@Name='{key}']")
        (ctrl,) = obj.findall(
            f".//Reference[@Name='ControlInput']/ObjectRef[@Name='{key}']"
        )
        assert ctrl.get("ID") == param.get("ID")
        for k, v in LIMITS.items():
            n = obj.find(f"PropertyList/Property[@Name='{k}']")
            assert (n.get("Value") or n.findtext("ValueList/Value")) == v
        if not name.startswith("gpu06_stop_"):
            continue
        side = name.split("_")[-1]
        assert (
            binding.get("LocalVar") == "D30KU_GPU_STOP_COUNT"
            and binding.find("Range") is None
        )
        assert binding.get("ViewPoint") == side.title()
        src = obj.find(".//AudioFileSource")
        file = src.findtext("AudioFile")
        (media,) = ids.findall(f".//File[@Name='{file}']/WObject")
        assert (
            media.get("ID")
            == src.get("ID")
            == obj.find("ActiveSourceList/ActiveSource").get("ID")
        )
        level = float(
            obj.findtext("PropertyList/Property[@Name='Volume']/ValueList/Value")
        )
        fs, x = wavfile.read(folder / chk.ORIG_REL / file)
        bed, signal, gain, stop = items[side]
        actual = x / 32768.0 * 10 ** (level / 20)
        assert fs == FS and np.max(np.abs(actual - signal)) < 1e-5
        mix = bed.copy()
        mix[stop : stop + len(x)] += actual.reshape(len(x), -1) * gain
        mix = demo.d.fade_edges(mix)
        ref = demo.OUT / f"GPU06-{side}-B.wav"
        assert chk.sha256_file(ref) == REFS[SIDES.index(side)]
        pcm = wavfile.read(ref)[1]
        scale = np.sum(mix * pcm) / np.sum(mix**2)
        err = np.max(abs(mix * scale - pcm))
        print(side, "pre-spatial reference error LSB", err)
        assert err < 2


def install():
    assert __debug__ and all(
        (SRC / f).read_bytes() == (PROJECT / f).read_bytes() for f in FILES
    )
    assert all(not (PROJECT / f).exists() for f in NEW)
    items = parts()
    author({k: v[1] for k, v in items.items()})
    verify(DST, items)
    done = []
    try:
        for f in NEW + FILES:
            target = PROJECT / f
            tmp = target.with_suffix(target.suffix + ".gpu06tmp")
            assert not tmp.exists()
            shutil.copyfile(DST / f, tmp)
            os.replace(tmp, target)
            done.append(f)
            assert target.read_bytes() == (DST / f).read_bytes()
            print(f, chk.sha256_file(target)[:12])
        verify(PROJECT, items)
    except BaseException:
        for f in reversed(done):
            if f in FILES:
                shutil.copy2(SRC / f, PROJECT / f)
            elif (PROJECT / f).read_bytes() == (DST / f).read_bytes():
                (PROJECT / f).unlink()
        raise


if __name__ == "__main__":
    if not __debug__:
        raise ValueError("Assertions required")
    if b"D30KU_GPU_STOP_COUNT" in (PROJECT / MODEL).read_bytes():
        verify(PROJECT, parts())
    else:
        install()
