"""Install ELEC-03 B2 in authoring only. No SoundBank or package build."""

import copy
import os
import shutil
import sys
import xml.etree.ElementTree as ET

import numpy as np
from scipy.io import wavfile

import gpu06_author as g
from elec03_media import FS, media
from elec03_preview import OUT
from gpu05_author import IDS, MODEL, PREFIX, PROJECT, SOUND, b, chk
from test_gpu_v4_rpn import run_steps, tokenize_rpn

SRC, DST = OUT / "before-B2", OUT / "candidate-B2"
AM, EV, GP = chk.AM_REL, chk.EV_REL, chk.GP_REL
AGE = "D30KU_ELEC03_AGE"
CUT = "D30KU_T154SND_MASTER_CUT"
INV = "inverters_LP"
HASHES = [
    "ebb188aa6a29",
    "bf08ef34fc37",
    "1768398b994e",
    "a75821b42f16",
    "52744a4b2c71",
    "31666644a6e9",
]


def patch_model(raw):
    marker = b'<Component ID="D30KU_GPU_V4_LOGIC">'
    assert raw.count(marker) == 1 and b"D30KU_ELEC03_LOGIC" not in raw
    # Hold the last gain during fade-out. Re-arm only on a fresh start or master cut.
    code = """<Component ID="D30KU_ELEC03_LOGIC">
            <UseTemplate Name="ASOBO_GT_Update">
                <FREQUENCY>20</FREQUENCY>
                <UPDATE_CODE>
                    (L:T154SND_inverters_LP, number) 0.5 &gt; (L:T154SND_inverters_LP, number) 1.5 &lt; and
                    (L:T154SND_master_cut, bool) ! and if{
                        (L:D30KU_ELEC03_ON, bool) ! if{
                            (E:ABSOLUTE TIME, seconds) (&gt;L:D30KU_ELEC03_START, seconds)
                            1 (&gt;L:D30KU_ELEC03_ON, bool)
                        }
                        (E:ABSOLUTE TIME, seconds) (L:D30KU_ELEC03_START, seconds) - 0 max 2.8 min (&gt;L:D30KU_ELEC03_AGE, number)
                    } els{
                        0 (&gt;L:D30KU_ELEC03_ON, bool)
                        (L:T154SND_master_cut, bool) if{ 0 (&gt;L:D30KU_ELEC03_AGE, number) }
                    }
                </UPDATE_CODE>
            </UseTemplate>
        </Component>
        """
    return raw.replace(marker, code.replace("\n", "\r\n").encode() + marker)


def name(k):
    return "elec03_" + k.lower()


def wav(k):
    return chk.ORIG_REL / (name(k) + ".wav")


def author(parts):
    for f in g.FILES + [wav(INV)]:
        (DST / f).parent.mkdir(parents=True, exist_ok=True)
    (DST / MODEL).write_bytes(patch_model((SRC / MODEL).read_bytes()))
    am, ev, gp, ids = [ET.parse(SRC / f) for f in (AM, EV, GP, IDS)]
    raw = (SRC / SOUND).read_bytes()
    bus = am.find(
        ".//Sound[@Name='panel_toggle_1_1']/ReferenceList/Reference[@Name='OutputBus']/ObjectRef"
    )
    mixer = am.find(".//ActorMixer/ChildrenList")
    events = ev.find(".//ChildrenList")
    lang = ids.find(".//MediaIDs/Language[@Name='SFX']")
    alloc = b.IdAllocator(
        {n.get("ShortID") for tree in (am, ev) for n in tree.iter()}
        | {n.get("ID") for n in ids.iter("MediaID")}
        | set((PROJECT / "structureIDs.txt").read_text().split())
        | set((PROJECT / "mediaIDs.txt").read_text().split())
    )
    alloc.next_short = 139000001
    age_id = b.guid_seq(0xD780, 1)
    param = ET.SubElement(
        gp.find(".//ChildrenList"), "GameParameter", Name=AGE, ID=age_id
    )
    pl = ET.SubElement(param, "PropertyList")
    for key, v in [("InitialValue", "0"), ("Min", "0"), ("Max", "2.8")]:
        ET.SubElement(pl, "Property", Name=key, Value=v, Type="Real64")
    cut_id = gp.find(f".//GameParameter[@Name='{CUT}']").get("ID")
    for i, (k, x) in enumerate(parts.items()):
        n = name(k)
        guid = 0xD781 + i
        loop = k.endswith("_LP")
        assert np.max(abs(x)) < 1
        wavfile.write(DST / wav(k), FS, np.rint(x * 32768).astype("<i2"))
        specs = [("Volume", CUT, cut_id, [(0, 0), (1, -200)])]
        if k == INV:
            points = [(0, -200)] + [
                (t, 60 * np.log10(np.sin(t * np.pi / 5.6)))
                for t in np.linspace(0.05, 2.8, 56)
            ]
            specs.append(("Volume", AGE, age_id, points))
        snd = b.make_sound_element(
            alloc,
            n,
            wav(k).name,
            b.guid_seq(guid, 1),
            alloc.alloc_short_id(),
            b.guid_seq(guid, 2),
            0,
            tuple(bus.get(a) for a in ("Name", "ID", "WorkUnitID")),
            loop,
            specs,
            guid,
            override_positioning=False,
        )
        if loop:
            g.limit(snd)
        mixer.append(snd)
        file = ET.SubElement(lang, "File", Name=wav(k).name)
        ET.SubElement(
            ET.SubElement(file, "WObject", ID=b.guid_seq(guid, 2)),
            "MediaID",
            ID=alloc.alloc_short_id(),
        )
        event = copy.deepcopy(events.find(f"Event[@Name='{PREFIX}gpu05_start_inside']"))
        event.attrib.update(Name=PREFIX + n, ID=b.guid_seq(guid, 3))
        event.find(".//Action").attrib.update(
            ID=b.guid_seq(guid, 4), ShortID=alloc.alloc_short_id()
        )
        event.find(".//Reference[@Name='Target']/ObjectRef").attrib.update(
            Name=n, ID=snd.get("ID")
        )
        if loop and k != INV:
            event.find(".//Property[@Name='FadeTime']").set("Value", "0.075")
        events.append(event)
        marker = f'LocalVar="T154SND_{k}"'.encode()
        assert raw.count(marker) == 1
        idx = raw.index(marker)
        start = raw.rindex(b"<Sound ", 0, idx)
        end = raw.index(b"</Sound>", idx) + 8
        route = ET.fromstring(raw[start:end])
        assert (
            route.attrib.pop("FileName")
            and route.get("Continuous") == str(loop).lower()
        )
        route.attrib.update(WwiseData="true", WwiseEvent=n)
        route.remove(route.find("VolumeCurve"))
        ET.SubElement(route, "WwiseRTPC", LocalVar="T154SND_master_cut", RTPCName=CUT)
        if k == INV:
            ET.SubElement(route, "WwiseRTPC", LocalVar=AGE, RTPCName=AGE)
        elif loop:
            route.set("FadeOutTime", "0.18")
        ET.indent(route, space="  ", level=2)
        raw = (
            raw[:start]
            + ET.tostring(route, encoding="utf-8").replace(b"\n", b"\r\n")
            + raw[end:]
        )
    (DST / SOUND).write_bytes(raw)
    for f, tree in [(AM, am), (EV, ev), (GP, gp)]:
        b.write_wwise_xml(DST / f, tree.getroot())
    ET.indent(ids, space="  ")
    ids.write(DST / IDS, encoding="utf-8", xml_declaration=True)


def verify(folder, parts):
    am, ev, gp, ids, xml, model = [
        ET.parse(folder / f) for f in (AM, EV, GP, IDS, SOUND, MODEL)
    ]
    for key in ("ID", "ShortID"):

        def values(trees, key=key):
            return [
                n.get(key)
                for tree in trees
                for n in tree.iter()
                if n.get(key) and n.tag not in ("ObjectRef", "ActiveSource", "WorkUnit")
            ]

        old = values([ET.parse(SRC / f) for f in (AM, EV, GP)])
        now = values([am, ev, gp])
        assert len(now) - len(old) == len(set(now) - set(old))
    mids = [n.get("ID") for n in ids.iter("MediaID")]
    old_mids = [n.get("ID") for n in ET.parse(SRC / IDS).iter("MediaID")]
    added = set(mids) - set(old_mids)
    extra = 0
    if ids.find(".//File[@Name='panel_small_g_1.wav']") is not None:
        from panel03_author import NEW, prior_bytes
        assert folder == PROJECT
        prior_bytes(IDS)
        extra = len(NEW)
        if ids.find(".//File[@Name='panel_sleeve_c_1.wav']") is not None:
            from panel04_author import NEW as sleeves
            extra += len(sleeves)
        if ids.find(".//File[@Name='panel05_rot_big_0.wav']") is not None:
            from panel05_author import NEW as variants
            extra += len(variants)
    assert len(added) == len(parts) + extra and all(mids.count(i) == 1 for i in added)
    assert [i for i in mids if i not in added] == old_mids
    for k, x in parts.items():
        n = name(k)
        (route,) = xml.findall(f".//Sound[@LocalVar='T154SND_{k}']")
        assert route.get("WwiseEvent") == n and route.get("WwiseData") == "true"
        (obj,) = am.findall(f".//Sound[@Name='{n}']")
        (target,) = ev.findall(
            f".//Event[@Name='{PREFIX + n}']//Reference[@Name='Target']/ObjectRef"
        )
        assert target.get("ID") == obj.get("ID")
        assert (
            obj.find(".//Reference[@Name='OutputBus']/ObjectRef").get("Name")
            == "instrument_inside_generic"
        )
        assert obj.find(".//Property[@Name='IsLoopingEnabled']").get("Value") == str(
            k.endswith("_LP")
        )
        assert (
            {v.get("RTPCName") for v in route.iter("WwiseRTPC")}
            == {
                v.get("Name")
                for v in obj.findall(".//Reference[@Name='ControlInput']/ObjectRef")
            }
            == ({CUT, AGE} if k == INV else {CUT})
        )
        (source,) = ids.findall(f".//File[@Name='{wav(k).name}']/WObject")
        assert source.find("MediaID").get("ID") in added
        assert (
            source.get("ID")
            == obj.find(".//AudioFileSource").get("ID")
            == obj.find(".//ActiveSource").get("ID")
        )
        rate, y = wavfile.read(folder / wav(k))
        assert rate == FS and np.max(abs(y / 32768.0 - x)) <= 0.5 / 32768
    code = model.findtext(".//Component[@ID='D30KU_ELEC03_LOGIC']//UPDATE_CODE")
    tokens = tokenize_rpn(code)
    state = {"L:T154SND_inverters_LP": 1}

    def step(t):
        return np.array([s["L:" + AGE] for s in run_steps(tokens, state, t)])

    assert np.allclose(step(10), np.minimum(np.arange(200) * 0.05, 2.8))
    for control, off in [("L:T154SND_inverters_LP", 0), ("L:T154SND_master_cut", 1)]:
        state[control] = off
        step(0.3)
        state[control] = 1 - off
        assert np.allclose(step(3), np.minimum(np.arange(60) * 0.05, 2.8))
    pts = am.findall(f".//Sound[@Name='{name(INV)}']//RTPC")[1].findall(".//Point")
    t = np.arange(57) * 0.05
    assert np.allclose([float(p.findtext("XPos")) for p in pts], t)
    assert (
        np.max(
            abs(
                10 ** (np.array([float(p.findtext("YPos")) for p in pts]) / 20)
                - np.sin(t * np.pi / 5.6) ** 3
            )
        )
        < 1e-5
    )
    print("PASS 7 routes, PCM, IDs, 57 ramp points, sustained run, restart, master cut")


def main():
    if not __debug__:
        raise RuntimeError("Assertions required")
    assert (
        chk.sha256_file(OUT / "smooth/ELEC03-B2.wav")
        == "62039a2d79f03597c1a13de69bb89ddcc642b553e64e879c9911da721c733eb1"
    )
    assert [chk.sha256_file(SRC / f)[:12] for f in g.FILES] == HASHES
    parts = media()
    new = [wav(k) for k in parts]
    author(parts)
    verify(DST, parts)
    if "--install" in sys.argv and not (PROJECT / new[0]).exists():
        assert all(
            (PROJECT / f).read_bytes() == (SRC / f).read_bytes() for f in g.FILES
        )
        assert not any((PROJECT / f).exists() for f in new)
        done = []
        try:
            for f in new + g.FILES:
                target = PROJECT / f
                tmp = target.with_suffix(target.suffix + ".elec03tmp")
                assert not tmp.exists()
                shutil.copyfile(DST / f, tmp)
                os.replace(tmp, target)
                done.append(f)
            verify(PROJECT, parts)
            assert all(
                (PROJECT / f).read_bytes() == (DST / f).read_bytes() for f in done
            )
        except BaseException:
            for f in reversed(done):
                if f in g.FILES:
                    shutil.copy2(SRC / f, PROJECT / f)
                elif (PROJECT / f).read_bytes() == (DST / f).read_bytes():
                    (PROJECT / f).unlink()
            raise
    if (PROJECT / new[0]).exists():
        verify(PROJECT, parts)
        for f in g.FILES + new:
            expected = (DST / f).read_bytes()
            if f == AM and b"{B1E1D790-" in (PROJECT / f).read_bytes():
                from air03_author import patch
                expected = patch(expected)
            from panel03_author import prior_bytes
            assert prior_bytes(f) == expected
            print(f, chk.sha256_file(PROJECT / f)[:12])


if __name__ == "__main__":
    main()
