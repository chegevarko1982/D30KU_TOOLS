"""PANEL-04 C. Six white grips; one native counter drives mutually exclusive events."""

import os
import shutil
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from xml.sax.saxutils import escape

import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, sosfilt

import panel03_author as prev
from panel03_author import AM, EV, FS, IDS, XML, P, d
from panel03_web import cut
from test_gpu_v4_rpn import exec_rpn, tokenize_rpn

ROOT = d.ROOT / ".astra/panel04"
SRC = ROOT / "before-C"
DST = ROOT / "candidate-C"
MODEL = Path("TU154M_2024_ext.xml")
FILES = [*prev.FILES, MODEL]
NAME = "panel_sleeve_c"
NEW = [d.ORIG_REL / f"{NAME}_{i}.wav" for i in range(1, 5)]
KEYS = [
    "T154_switchers_" + k
    for k in (
        "ovhd_rv5_1_on",
        "ovhd_rv5_2_on",
        "ovhd_vhf_1_on",
        "ovhd_vhf_2_on",
        "fuel_fuel_level",
        "fuel_fuel_meter_mech_on",
    )
]
NORMAL = "D30KU_PANEL04_METAL"
SPECIAL = "D30KU_PANEL04_SLEEVE"
CLK = "T154SND_clk_metal"


def patch_model(data):
    marker = b"</Behaviors>"
    assert data.count(marker) == 1 and b"D30KU_PANEL04" not in data
    # Raw switches are written by XML before the native event. Consume a recent
    # edge at most once. Late or absent edges fall back to metal with no delay.
    code = """(E:SIMULATION TIME, seconds) sp0
(L:T154_HOST_READY, bool) (L:T154SND_master_cut, bool) ! and sp1
l1 (L:D30KU_PANEL04_READY, bool) and
l0 (L:D30KU_PANEL04_TIME, seconds) - 0 >= and
l0 (L:D30KU_PANEL04_TIME, seconds) - 0.5 <= and sp2
0 sp3
"""
    for i, k in enumerate(KEYS):
        code += f"""(L:{k}, number) 0.5 >= sp4
l3 l4 (L:D30KU_PANEL04_PREV_{i}, bool) != or sp3
l4 (>L:D30KU_PANEL04_PREV_{i}, bool)
"""
    code += f"""(L:D30KU_PANEL04_EDGE, seconds) sp5
l2 if{{
    l3 if{{ l0 sp5 }}
    (L:{CLK}, number) (L:D30KU_PANEL04_LAST, number) != if{{
        l5 0 >= l0 l5 - 0.035 <= and if{{
            (L:{SPECIAL}, number) 1 + (>L:{SPECIAL}, number)
        }} els{{
            (L:{NORMAL}, number) 1 + (>L:{NORMAL}, number)
        }}
        -1 sp5
    }}
}} els{{ -1 sp5 }}
l5 (>L:D30KU_PANEL04_EDGE, seconds)
(L:{CLK}, number) (>L:D30KU_PANEL04_LAST, number)
l1 (>L:D30KU_PANEL04_READY, bool)
l0 (>L:D30KU_PANEL04_TIME, seconds)
"""
    comp = (
        '<Component ID="D30KU_PANEL04"><UseTemplate Name="ASOBO_GT_Update"><FREQUENCY>60</FREQUENCY><UPDATE_CODE>'
        + escape(code)
        + "</UPDATE_CODE></UseTemplate></Component>\n"
    )
    return data.replace(marker, comp.replace("\n", "\r\n").encode() + marker)


def samples():
    path = prev.ROOT / "sleeves-ABC.wav"
    assert (
        d.sha256_file(path)
        == "4554a06f904dba3f9509834c65fc7101e76189201ddcab973000b9feda6ce4f5"
    )
    _, ref = wavfile.read(path)
    aux = sosfilt(butter(2, 1500, fs=FS, btype="high", output="sos"), cut("841396", 0))
    result = []
    for profile in (2, 4):
        for take in (1, 2):
            r, q = wavfile.read(P / d.ORIG_REL / f"panel_toggle_{profile}_{take}.wav")
            x = q / 32768.0
            start = np.argmax(abs(x)) - np.argmax(abs(aux)) + 24
            assert r == FS and 0 <= start <= len(x) - len(aux)
            y = x.copy()
            y[start : start + len(aux)] += (
                aux * 10 ** (-9 / 20) * np.linalg.norm(x) / np.linalg.norm(aux)
            )
            y *= np.linalg.norm(x) / np.linalg.norm(y)
            assert np.max(abs(y)) < 0.999
            pcm = np.rint(y * 32768).astype("<i2")
            if take == 1:
                i = round((8.4 if profile == 2 else 10.5) * FS)
                assert np.array_equal(ref[i : i + len(pcm)], pcm)
            result.append(pcm)
    return result


def author():
    assert [d.sha256_file(SRC / f)[:12] for f in FILES] == [
        "acdb4e1a5443",
        "744518fc4cc9",
        "8a9702259246",
        "4b5c10db1fb4",
        "2d418f8f474b",
    ]
    prev.add_group(SRC, DST, NAME, NEW, samples(), 142000001, 0xD7B0)
    (DST / MODEL).write_bytes(patch_model((SRC / MODEL).read_bytes()))
    raw = (SRC / XML).read_bytes()
    marker = b'LocalVar="T154SND_clk_metal"'
    assert raw.count(marker) == 1
    i = raw.rindex(b"<Sound ", 0, raw.index(marker))
    j = raw.index(b"</Sound>", raw.index(marker)) + 8
    block = raw[i:j]
    assert b'WwiseEvent="panel_toggle"' in block
    routes = (
        block.replace(CLK.encode(), NORMAL.encode())
        + b"\r\n    "
        + block.replace(CLK.encode(), SPECIAL.encode()).replace(
            b"panel_toggle", NAME.encode()
        )
    )
    (DST / XML).write_bytes(raw[:i] + routes + raw[j:])


def verify(folder):
    am, ev, xml, ids, model = [ET.parse(folder / f) for f in FILES]
    assert not xml.findall(f".//Sound[@LocalVar='{CLK}']")
    for key, name in [(NORMAL, "panel_toggle"), (SPECIAL, NAME)]:
        (node,) = xml.findall(f".//Sound[@LocalVar='{key}']")
        assert node.get("WwiseEvent") == name and node.get("Continuous") == "false"
        assert node.find("WwiseRTPC").get("LocalVar") == "T154SND_master_cut"
        (target,) = ev.findall(
            f".//Event[@Name='{prev.PREFIX + name}']//Reference[@Name='Target']/ObjectRef"
        )
        (group,) = am.findall(f".//RandomSequenceContainer[@Name='{name}']")
        assert group.get("ID") == target.get("ID")
    for snd, f, x in zip(group.find("ChildrenList"), NEW, samples(), strict=True):
        (src,) = ids.findall(f".//File[@Name='{f.name}']/WObject")
        assert (
            src.get("ID")
            == snd.find(".//ActiveSource").get("ID")
            == snd.find(".//AudioFileSource").get("ID")
        )
        assert (
            snd.findtext(".//AudioFile") == f.name
            and snd.find(".//ObjectRef[@Name='D30KU_T154SND_MASTER_CUT']") is not None
        )
        r, y = wavfile.read(folder / f)
        assert r == FS and np.array_equal(x, y)
    for tree, f, tag in [
        (am, AM, "ActorMixer/ChildrenList"),
        (ev, EV, "ChildrenList"),
        (ids, IDS, "MediaIDs/Language[@Name='SFX']"),
    ]:
        parent = tree.find(".//" + tag)
        del parent[-(4 if f == IDS else 1) :]
        assert ET.canonicalize(
            ET.tostring(tree.getroot()), strip_text=True
        ) == ET.canonicalize(from_file=SRC / f, strip_text=True)
    tokens = tokenize_rpn(
        model.findtext(".//Component[@ID='D30KU_PANEL04']//UPDATE_CODE")
    )
    for k in KEYS:
        for initial in (0, 1):
            for delay in (0, 0.017, 0.033, 0.05):
                env = {"L:T154_HOST_READY": 1, "L:" + CLK: 5, "L:" + k: initial}

                def step(t, click=0, muted=0, env=env):
                    env["E:SIMULATION TIME"] = t
                    env["L:T154SND_master_cut"] = muted
                    env["L:" + CLK] += click
                    exec_rpn(tokens, env)
                    return tuple(env.get("L:" + x, 0) for x in (SPECIAL, NORMAL))

                assert step(0) == (0, 0)
                env["L:" + k] = 1 - initial
                if delay:
                    assert step(0.1) == (0, 0)
                expect = (1, 0) if delay <= 0.035 else (0, 1)
                assert step(0.1 + delay, 1) == expect
                assert step(0.17, 1) == (expect[0], expect[1] + 1)
                assert (
                    step(0.2, 1, 1)
                    == step(0.22)
                    == step(1.2, 1)
                    == (expect[0], expect[1] + 1)
                )
    print("PASS 48 routing traces, four takes, C matches, previous objects preserved")


def before_c(rel):
    import hashlib

    from panel05_author import before_b

    data = before_b(rel)
    if rel in FILES and (NAME.encode() in data or b"D30KU_PANEL04" in data):
        hashes = [
            "563f81767ce7a8d52f3295785e93af7503d72a2e4f4fe36f0cd87734947097c4",
            "680d56b857496c1b73d4cb078d47eeaf51e8d563fe3a3a4059ab4ea121ece24b",
            "e127e8f622fc516b73ab4ffc45200e2614d858e75e5f6500478534ba6773fe5c",
            "a8a775cceaf2740f877f0400ed6003b350b6b338480c9a29abb0c3aa7fd50ccd",
            "f9992e1f533b3eb8571842e34a5517bc9abec6b5d90a2035ead51503a19be489",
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
                tmp = (P / f).with_suffix(".panel04tmp")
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
        from panel05_author import before_b

        assert all(before_b(f) == (DST / f).read_bytes() for f in NEW + FILES)
    for f in FILES:
        print(f, d.sha256_file(DST / f))


if __name__ == "__main__":
    main()
