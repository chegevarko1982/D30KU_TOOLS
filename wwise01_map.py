"""Read-only WWISE-01. Run in project root, results under .astra/wwise01."""

import csv
import json
import re
import struct
import wave
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from bisect import bisect_right
from wwise01_snapshot import P, O, B
import cal01_audit as ca


def table(name, rows):
    with (O / (name + ".csv")).open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(
            f, fieldnames=list(dict.fromkeys(k for r in rows for k in r))
        )
        w.writeheader()
        w.writerows(rows)


def lerp(points, x):
    i = bisect_right([p[0] for p in points], x)
    if i == 0:
        return points[0][1]
    if i == len(points):
        return points[-1][1]
    a, b = points[i - 1]
    c, d = points[i]
    return b + (x - a) * (d - b) / (c - a)


def bank(data):
    assert data[:4] == b"AKPK"
    pos = 8 + struct.unpack_from("<I", data, 4)[0]
    assert data[pos : pos + 4] == b"BKHD"
    pos += 8 + struct.unpack_from("<I", data, pos + 4)[0]
    assert data[pos : pos + 4] == b"DIDX"
    length = struct.unpack_from("<I", data, pos + 4)[0]
    base = pos + 8 + length
    assert data[base : base + 4] == b"DATA"
    for mid, offset, size in struct.iter_unpack("<III", data[pos + 8 : base]):
        start = base + 8 + offset
        assert offset + size <= struct.unpack_from("<I", data, base + 4)[0]
        assert (
            data[start : start + 4] == b"RIFF"
            and data[start + 8 : start + 16] == b"WAVEfmt "
        )
        fmt, ch, hz = struct.unpack_from("<HHI", data, start + 20)
        yield dict(
            bits=struct.unpack_from("<H", data, start + 34)[0],
            byte_rate=struct.unpack_from("<I", data, start + 28)[0],
            media=mid,
            bytes=size,
            tag=hex(fmt),
            channels=ch,
            hz=hz,
        )


def props(x):
    return ca.properties(x.node)


def owner(chain, key):
    return next(
        (x for x in reversed(chain) if ca.value_is_true(props(x).get(key, ""))), None
    )


def family(name):
    name = name.lower()
    if re.search("warning|alarm|siren|chime|bell", name):
        return "signal"
    if re.search("eng[123]|motor_|e[123]_inside|starter", name):
        return "engine"
    if re.search("air02|window|wind|rain", name):
        return "air"
    return "equipment"


def run():
    assert P.resolve() == ca.PROJECT.resolve()
    at, refs, leaves, plays, stage, duplicates, issues, *_ = ca.audit(P)
    assert not issues
    table("profiles", at)
    table("duplicates", duplicates)
    table("actions", plays)
    for name, rows in [
        ("sounds", leaves),
        ("plays", plays),
        ("stage", stage),
        ("references", refs),
    ]:
        with open(".astra/cal01/D/audit/" + name + ".csv", encoding="utf-8-sig") as f:
            assert list(csv.DictReader(f)) == [
                {k: str(v) for k, v in r.items()} for r in rows
            ], name

    def cat(category):
        return ca.read_units(P, category)[0]

    am = cat("Actor-Mixer Hierarchy")
    buses = cat("Master-Mixer Hierarchy")
    gp = cat("Game Parameters")
    ev = cat("Events")
    att = cat("Attenuations")
    conv = cat("Conversion Settings")
    idx = ca.index(
        [
            x
            for x in am
            + buses
            + gp
            + ev
            + att
            + conv
            + cat("Modulators")
            + cat("Effects")
            if x.node.tag not in ("Folder", "WorkUnit")
        ],
        "id",
    )
    errors = []
    for guid, items in idx.items():
        if len(items) != 1 or not guid:
            errors.append(
                dict(kind="duplicate", guid=guid, name=str([x.name for x in items]))
            )

    def resolve(ref):
        ident = ref.get("ID").upper()
        found = idx[ident]
        if len(found) != 1 or (found[0].name, found[0].unit) != (
            ref.get("Name"),
            ref.get("WorkUnitID", "").upper(),
        ):
            errors.append(dict(kind="reference", guid=ident, name=ref.get("Name")))
        return found[0] if found else None

    def reference(x, key):
        return resolve(
            x.node.find(f'./ReferenceList/Reference[@Name="{key}"]/ObjectRef')
        )

    fx = defaultdict(list)
    curves = defaultdict(list)
    controls = []
    for x in am + buses + att + cat("Effects"):
        for r in x.node.findall("./ReferenceList/Reference"):
            if r.get("Name", "").startswith("Effect"):
                obj = r.find("ObjectRef")
                if obj is not None:
                    resolve(obj)
                fx[x.id].append(
                    (
                        r.get("PluginName")
                        or r.find("./Custom/Effect").get("PluginName")
                        if obj is None
                        else r.get("PluginName", "shared")
                    )
                    + ":"
                    + (obj.get("Name") if obj is not None else "custom")
                )
        for t in x.node.findall("./ObjectLists/ObjectList/Reference/Local/RTPC"):
            ref = t.find('./ReferenceList/Reference[@Name="ControlInput"]/ObjectRef')
            if ref is None:
                continue
            resolve(ref)
            key = ref.get("Name")
            prop = ca.properties(t).get("PropertyName")
            pts = [
                (float(v.findtext("XPos")), float(v.findtext("YPos")))
                for v in t.iter("Point")
            ]
            curves[x.id].append((key, prop, pts))
            controls.append(
                dict(
                    owner=x.name,
                    id=x.id,
                    type=x.node.tag,
                    parameter=key,
                    property=prop,
                    points=json.dumps(pts),
                    shapes="|".join(sorted({s.text for s in t.iter("SegmentShape")})),
                )
            )
    table("curves", controls)
    table(
        "buses",
        [
            dict(
                bus=x.name,
                path="/".join(x.path),
                fx="|".join(fx[x.id]),
                rtpc="|".join(k for k, _, _ in curves[x.id]),
            )
            for x in buses
        ],
    )
    table(
        "wet",
        [
            dict(
                profile=x.name,
                **{
                    v.tag: v.find("CurveUsageInfo").get("CurveToUse")
                    for v in x.node.findall("./CurveUsageInfoList/*")
                },
            )
            for x in att
            if x.node.tag == "Attenuation"
        ],
    )
    xml = ET.parse(P / "Stage/sound.xml")
    raw = list(xml.iter("Sound"))
    slots = [s for s in raw if ca.value_is_true(s.get("WwiseData", ""))]
    table(
        "legacy",
        [
            dict(group=family(s.get("WwiseEvent", "")), **s.attrib)
            for s in raw
            if s not in slots
        ],
    )
    inputs = []
    for s, r in zip(slots, stage, strict=True):
        for t in s.iter("WwiseRTPC"):
            inputs.append(dict(slot=r["slot"], event=r["event"], **t.attrib))
    table("inputs", inputs)
    table(
        "parameters",
        [
            dict(
                name=x.name,
                id=x.id,
                **props(x),
                bindings=sum(r["RTPCName"] == x.name for r in inputs),
                am=sum(
                    r["parameter"] == x.name and r["type"] in ca.POSITIONING_TYPES
                    for r in controls
                ),
                all_curves=sum(r["parameter"] == x.name for r in controls),
            )
            for x in gp
            if x.node.tag == "GameParameter"
        ],
    )
    actions = defaultdict(list)
    for x in ev:
        if x.node.tag == "Action":
            actions[reference(x, "Target").id].append((x.parents[-1], x))
    resources = []
    routes = []
    layers = []
    leafmap = {r["sound_id"]: r for r in leaves}
    for x in am:
        if x.node.tag != "Sound":
            continue
        chain = (*x.parents, x)
        busowner = owner(chain, "OverrideOutput")
        bus = reference(busowner, "OutputBus")
        path = (*bus.parents, bus)
        cv = reference(owner(chain, "OverrideConversion"), "Conversion")
        plugin = cv.node.find(
            './ConversionPluginInfoList/ConversionPluginInfo[@Platform="Windows"]/ConversionPlugin'
        )
        src = x.node.find("./ChildrenList/AudioFileSource")
        file = src.findtext("AudioFile")
        wav = P / "Originals/SFX" / file
        with wave.open(str(wav)) as w:
            resources.append(
                dict(
                    sound=x.name,
                    file=file,
                    size=wav.stat().st_size,
                    channels=w.getnchannels(),
                    hz=w.getframerate(),
                    bits=w.getsampwidth() * 8,
                    seconds=w.getnframes() / w.getframerate(),
                    pcm16=w.getnframes() * w.getnchannels() * 2,
                    loop=props(x).get("IsLoopingEnabled", "default"),
                    source_props=json.dumps(ca.properties(src)),
                    stream=props(x).get("IsStreamingEnabled", "default"),
                    conversion=cv.name,
                    codec=plugin.get("PluginName"),
                    **ca.properties(plugin),
                    **props(cv),
                )
            )
        rt = [c for y in chain for c in curves[y.id]]
        for y in chain:
            for event, action in actions[y.id]:
                for r in stage:
                    if r["event"] != event.name:
                        continue
                    s = slots[r["slot"] - 1]
                    local = {t.get("RTPCName") for t in s.iter("WwiseRTPC")}
                    v = owner(chain, "OverrideVirtualVoice")
                    limit = owner(chain, "UseMaxSoundPerInstance")
                    row = dict(
                        **r,
                        group=family(event.name),
                        trigger=json.dumps(s.attrib),
                        ranges=" ".join(
                            ET.tostring(t, encoding="unicode").strip()
                            for t in s
                            if t.tag in ("Requires", "Range")
                        ),
                        event_id=event.id,
                        action=action.id,
                        target=y.name,
                        target_id=y.id,
                        sound=x.name,
                        id=x.id,
                        parents="/".join(x.path[:-1]),
                        bus_owner=busowner.name,
                        bus="/".join(bus.path),
                        fx="|".join(z.name + ":" + f for z in path for f in fx[z.id]),
                        bus_rtpc="|".join(k for z in path for k, _, _ in curves[z.id]),
                        attenuation=leafmap[x.id]["attenuation_name"],
                        position_owner=leafmap[x.id]["positioning_owner"],
                        rtpc="|".join(k + ":" + str(pr) for k, pr, _ in rt),
                        not_local="|".join(sorted({k for k, _, _ in rt} - local)),
                        virtual=v.name if v else "",
                        limit=limit.name if limit else "",
                    )
                    routes.append(row)
                    layers.append(
                        (row, rt, sum(float(props(z).get("Volume", 0)) for z in chain))
                    )
    table("routes", routes)
    table(
        "voices",
        [
            dict(name=x.name, id=x.id, **props(x))
            for x in am
            if x.node.tag in ca.POSITIONING_TYPES
        ],
    )
    table("resources", resources)
    table("issues", errors or [dict(kind="none")])
    table("bank", list(bank(B.read_bytes())))
    scenarios(layers, att)
    live = []
    for camera in [
        "КВС",
        "второй пилот",
        "БИ",
        "проход нос–хвост",
        "иллюминаторы L/R крыло и хвост",
        "нос 10 м",
        "борт 50 м",
        "корма 100 м",
        "стационарный пролёт",
        "chase",
    ]:
        for case in [
            "пуск №1, переход на три, МГ",
            "полный на земле, разгон, взлёт",
            "крейсер, снижение AGL",
            "реверс 1, 3, 1+3",
            "дверь 0–1, форточки L/R, ВУ, панель, сигнал",
            "10 смен inside/outside, возврат к петле",
        ]:
            for mix in ["base", "test"]:
                live.append(
                    dict(
                        camera=camera,
                        case=case,
                        mix=mix,
                        status="OPEN",
                        **dict.fromkeys(
                            "run build VFS hash weather mixer cpu samplerate frames duration_ms audio_p99_ms audio_max_ms dsp_peak total_cpu_peak physical_peak virtual_peak stream_misses dropouts N1 N2 TAS AGL I S TP notes".split(),
                            "",
                        ),
                    )
                )
    table("live-template", live)
    assert not errors, errors[:3]


def scenarios(layers, att):
    dry = {}
    for x in att:
        if x.name.startswith("motor_attenuation_"):
            points = x.node.findall("./CurveUsageInfoList/VolumeDryUsage//Point")
            if points and all(
                t.findtext("SegmentShape") == "Linear" for t in points[:-1]
            ):
                dry[x.name] = [
                    (float(t.findtext("XPos")), float(t.findtext("YPos")))
                    for t in points
                ]
    distances = []
    summary = []
    detail = []
    for mode, n1, n2, tas in [
        ("start", 12, 25, 0),
        ("idle", 30, 60, 0),
        ("accel", 65, 80, 65),
        ("takeoff", 100, 98, 145),
        ("cruise", 78, 90, 440),
        ("reverse", 85, 92, 85),
        ("camera", 100, 98, 145),
    ]:
        for engines in [1] if mode == "start" else [1, 3]:
            for opened in [0, 1]:
                totals = Counter()
                motors = []
                for r, rt, gain in layers:
                    name = r["event"].split("Tu154M_")[-1]
                    m = re.search(r"(?:eng|motor_e|^e)([123])", name)
                    if name.startswith("window_"):
                        if "_apu_" in r["sound"] or "_gpu_" in r["sound"]:
                            continue
                        m = re.search(r"d30_e([123])", r["sound"])
                    if m and int(m[1]) > engines:
                        continue
                    if mode == "start":
                        if not (
                            "starter" in name
                            and "cutout" not in name
                            or "non_combustion" in name
                        ):
                            continue
                    elif not (
                        "combustion_motor" in name
                        or "inside_continuous" in name
                        or ("reverse" in name and mode == "reverse")
                        or (name == "air02_inside" and tas >= 40)
                        or (name.startswith("window_") and opened)
                    ):
                        continue
                    for k, prop, pts in rt:
                        if prop != "Volume":
                            continue
                        if "N2_" in k:
                            value = n2
                        elif "N1_" in k:
                            value = n1
                        elif "TAS" in k:
                            value = tas
                        elif "MASTER_CUT" in k:
                            value = 0
                        elif "INT_G" in k:
                            value = 0.9
                        elif "DOOR" in k or "WINDOW" in k:
                            value = opened
                        elif "HOWL" in k or "ENG_MIX" in k:
                            value = 1
                        else:
                            raise ValueError(k)
                        gain += lerp(pts, value)
                    if r["wwise_event"] == "Combustion":
                        motors.append((gain, dry[r["attenuation"]]))
                    side = r["view"] or "unset"
                    totals[side] += 1
                    for t in (70, 80):
                        if gain >= -t:
                            totals[side + str(t)] += 1
                    detail.append(
                        dict(
                            mode=mode,
                            engines=engines,
                            opened=opened,
                            view=side,
                            sound=r["sound"],
                            slot=r["slot"],
                            db=round(gain, 3),
                        )
                    )
                if motors and not opened:
                    for m in range(0, 3001, 10):
                        levels = [g + lerp(points, m) for g, points in motors]
                        n80 = sum(g >= -80 for g in levels)
                        n70 = sum(g >= -70 for g in levels)
                        distances.append(
                            dict(
                                mode=mode,
                                engines=engines,
                                m=m,
                                n80=n80,
                                n70=n70,
                                lost=n80 - n70,
                                over16=max(0, n70 - 16),
                            )
                        )
                summary.append(
                    dict(
                        mode=mode,
                        engines=engines,
                        opened=opened,
                        n1=n1,
                        n2=n2,
                        ktas=tas,
                        **{
                            k: totals[k]
                            for k in (
                                "Inside",
                                "Inside80",
                                "Inside70",
                                "Outside",
                                "Outside80",
                                "Outside70",
                                "unset",
                                "unset70",
                            )
                        },
                        above16=max(0, totals["Outside70"] - 16),
                        both70=sum(
                            totals[k + "70"] for k in ("Inside", "Outside", "unset")
                        ),
                    )
                )
    table("distance", distances)
    table("layers", detail)
    table("scenarios", summary)


if __name__ == "__main__":
    run()
