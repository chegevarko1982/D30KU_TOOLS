"""PANEL-05 B. Offline Wwise authoring only, eight takes per original switch."""

import hashlib
import os
import shutil
import sys
import xml.etree.ElementTree as ET

import numpy as np
from scipy.io import wavfile

from panel03_author import AM, EV, FILES, IDS, PREFIX, XML, P, add_group
from panel05_preview import FS, OUT, ROUTES, d, read, variation

SRC = OUT / "before-B"
DST = OUT / "candidate-B"
GROUPS = ["panel05_" + row[0] for row in ROUTES]
NEW = [d.ORIG_REL / f"{name}_{n}.wav" for name in GROUPS for n in range(8)]
BASE = ["563f81767ce7", "680d56b85749", "e127e8f622fc", "a8a775cceaf2"]


def takes(raw, key, h, spread):
    (node,) = ET.fromstring(raw).findall(f".//Sound[@LocalVar='T154SND_clk_{key}']")
    assert node.get("WwiseData") == "false"
    x = read(d.DEV_AUDIO_DIR / (node.get("FileName") + ".wav"), h)
    variants = [variation(x, spread, i) for i in range(8)]
    assert max(np.max(abs(y)) for y in variants) < 1
    return [np.rint(y * 32767).astype("<i2") for y in variants]


def author():
    assert [d.sha256_file(SRC / f)[:12] for f in FILES] == BASE
    raw = (SRC / XML).read_bytes()
    marker = b'WwiseEvent="panel_rot"'
    start = raw.rindex(b"<Sound ", 0, raw.index(marker))
    template = raw[start : raw.index(b"</Sound>", raw.index(marker)) + 8]
    for i, (key, h, spread, _) in enumerate(ROUTES):
        clips = takes(raw, key, h, spread)
        name = GROUPS[i]
        add_group(
            SRC if not i else DST,
            DST,
            name,
            NEW[8 * i : 8 * i + 8],
            clips,
            143000001 + 100 * i,
            0xD7C0 + i,
        )
        token = f'LocalVar="T154SND_clk_{key}"'.encode()
        assert raw.count(token) == 1
        pos = raw.index(token)
        a = raw.rindex(b"<Sound ", 0, pos)
        z = raw.index(b"</Sound>", pos) + 8
        binding = template.replace(b"panel_rot", name.encode()).replace(
            b"clk_rot", ("clk_" + key).encode()
        )
        raw = raw[:a] + binding + raw[z:]
    (DST / XML).write_bytes(raw)


def verify(folder):
    am, ev, xml, ids = [ET.parse(folder / f) for f in FILES]
    ref = OUT / "PANEL05-B.wav"
    assert (
        d.sha256_file(ref)
        == "b576e2db4e134bd26e204347ae3184cf325349079b5dfd1fd1927b6a9cb92086"
    )
    rate, b = wavfile.read(ref)
    assert rate == FS
    mix = np.zeros_like(b)
    original = (SRC / XML).read_bytes()
    mids = [obj.get("ID") for obj in ids.iter("MediaID")]
    for j, (key, h, spread, times) in enumerate(ROUTES):
        name = GROUPS[j]
        (route,) = xml.findall(f".//Sound[@LocalVar='T154SND_clk_{key}']")
        assert route.get("WwiseEvent") == name and route.get("Continuous") == "false"
        assert (
            route.get("ViewPoint") == "Inside"
            and route.find("WwiseRTPC").get("LocalVar") == "T154SND_master_cut"
        )
        (target,) = ev.findall(
            f".//Event[@Name='{PREFIX + name}']//Reference[@Name='Target']/ObjectRef"
        )
        (group,) = am.findall(f".//RandomSequenceContainer[@Name='{name}']")
        assert group.get("ID") == target.get("ID")
        for prop, value in [
            ("RandomOrSequence", "1"),
            ("NormalOrShuffle", "1"),
            ("RandomAvoidRepeating", "True"),
            ("RandomAvoidRepeatingCount", "2"),
        ]:
            assert (
                group.find(f"PropertyList/Property[@Name='{prop}']").get("Value")
                == value
            )
        clips = []
        for snd, f, x in zip(
            group.find("ChildrenList"),
            NEW[8 * j : 8 * j + 8],
            takes(original, key, h, spread),
            strict=True,
        ):
            (obj,) = ids.findall(f".//File[@Name='{f.name}']/WObject")
            assert mids.count(obj.find("MediaID").get("ID")) == 1
            assert (
                obj.get("ID")
                == snd.find(".//ActiveSource").get("ID")
                == snd.find(".//AudioFileSource").get("ID")
            )
            assert (
                snd.findtext(".//AudioFile") == f.name
                and snd.find(".//ObjectRef[@Name='D30KU_T154SND_MASTER_CUT']")
                is not None
            )
            r, y = wavfile.read(folder / f)
            assert r == FS and np.array_equal(x, y)
            clips.append(y)
        assert len({x.tobytes() for x in clips}) == 8
        for n, t in enumerate(times):
            y = clips[0 if n == 0 else 1 + (n - 1 + 2 * j) % 7]
            i = round((3 * j + 0.22 + t) * FS)
            mix[i : i + len(y)] = y
    assert np.array_equal(mix, b)
    for tree, f, tag, n in [
        (am, AM, "ActorMixer/ChildrenList", 3),
        (ev, EV, "ChildrenList", 3),
        (ids, IDS, "MediaIDs/Language[@Name='SFX']", 24),
    ]:
        parent = tree.find(".//" + tag)
        del parent[-n:]
        assert ET.canonicalize(
            ET.tostring(tree.getroot()), strip_text=True
        ) == ET.canonicalize(from_file=SRC / f, strip_text=True)
    print("PASS 3 routes, 24 variations, exact B PCM16, prior objects unchanged")


def panel05_bytes(rel):
    data = (P / rel).read_bytes()
    if (
        rel == AM
        and hashlib.sha256(data).hexdigest()
        == "a63edcafd4243bf8aa5c1366ff382338d5c505fa8fea45fafce67db0726b0eff"
    ):
        from space03_author import SRC as pre_space
        from space03_author import mixer

        original = (pre_space / AM).read_bytes()
        assert mixer(original) == data
        return original
    return data


def before_b(rel):
    data = panel05_bytes(rel)
    if rel in FILES and b"panel05_rot_big" in data:
        hashes = [
            "eeb84ecf7734c50864e2e9adc66385b644374322843e42cd0af41844b15a5245",
            "a8be93393efa00d1829c20a7c57dcc5475bf0f4726d466d83064c69510dbbc2e",
            "36d846ab464fef91ee51a14ab1a145ebf6ccde0cf42c74f3630f35d761aa577a",
            "627a2fa0b6babf179dc86325f76647b401e0f00361a8e1807638f129c17852ce",
        ]
        assert hashlib.sha256(data).hexdigest() == hashes[FILES.index(rel)]
        return (SRC / rel).read_bytes()
    return data


def main():
    if not __debug__:
        raise RuntimeError("Assertions required")
    author()
    verify(DST)
    if "--install" in sys.argv and not (P / NEW[0]).exists():
        assert all((P / f).read_bytes() == (SRC / f).read_bytes() for f in FILES)
        assert all(not (P / f).exists() for f in NEW)
        done = []
        try:
            for f in NEW + FILES:
                tmp = (P / f).with_suffix(".panel05tmp")
                assert not tmp.exists()
                shutil.copyfile(DST / f, tmp)
                os.replace(tmp, P / f)
                done.append(f)
            verify(P)
            assert all((P / f).read_bytes() == (DST / f).read_bytes() for f in done)
        except BaseException:
            for f in reversed(done):
                if f in FILES:
                    shutil.copy2(SRC / f, P / f)
                elif (P / f).read_bytes() == (DST / f).read_bytes():
                    (P / f).unlink()
            raise
    if (P / NEW[0]).exists():
        assert all(panel05_bytes(f) == (DST / f).read_bytes() for f in NEW + FILES)
    for f in FILES:
        print(f, d.sha256_file(DST / f))


if __name__ == "__main__":
    main()
