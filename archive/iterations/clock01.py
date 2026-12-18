"""CLOCK-01: isolated positioning experiment for RC-40 + MOTOR-11/EFB-03."""
from pathlib import Path
import json
import shutil
import struct
import xml.etree.ElementTree as ET
import elec06 as e
from panel06_map import Scene, digest

ROOT = Path(__file__).resolve().parent
WORK = ROOT / '.astra/clock01'
CAND = WORK / 'candidate'
BASE = ROOT / '.astra/gsh02'
DEV = 'zz-tu154m-d30ku-sound-dev'
LIVE = Path('F:/MSFS2024_ADDONS') / DEV / e.COMMON
SRC = ROOT / '.astra/efb03-motor11/release' / DEV / e.COMMON
GLTF = e.MODEL.with_name('x0_TU154M_2024_interior.gltf')
BIN = GLTF.with_suffix('.bin')
TICK = 'sound/t154_s_acs_tik_tik.wav'
SOUND = 'sound/sound.xml'
EMITTER = 'D30KU_CLOCK_EMITTER'
PIN = {
    e.MODEL: 'db6915ea392550d81972edd6af7d43c50f0b746678341725f2d7ac45c357d614',
    GLTF: '1768dbc5848d554f8eddf7b3fc8ca2e7907f86ed3d323ebbcea4ddcffb4beec9',
    BIN: 'f2127b0fcc695271f9a1169c44aaed6ac528add60a7e9591173c8e7335edce8f',
    SRC/SOUND: '327f6873cca2b937a6574e4d56438d4fa9d1e64b6e38d0d4916c28b67a8069f9',
    SRC/TICK: '08e5b4f8cd5059d688aa7db85425e962a3010f6825d9a774cac5518b911f53fb',
    BASE/'gsh40.wasm': '5f7c9c92010a077d319a976154f92616d9770144b9f259ee91a7d845faa05417'
}


def check_inputs():
    for path, sha in PIN.items():
        assert digest(path) == sha, path
    for f in (TICK, SOUND, 'panel/tu154_native.wasm'):
        assert digest(LIVE/f) == digest(SRC/f), f
    assert digest(LIVE/'panel/tu154_native.wasm') == PIN[BASE/'gsh40.wasm']


def anchors(scene):
    anims = {a['name']: a for a in scene.data['animations']}
    pts = []
    for n in range(1, 4):
        anim = anims[f'XP_tu154b2_custom_gauges_acs{n}_needle_hours']
        node, = {c['target']['node'] for c in anim['channels']}
        pts.append(scene.world[node][:3, 3].tolist())
    return pts


def prepare_native(pts):
    rel = 'rc40/native'
    native = WORK / rel
    for folder in ('src', 'bridge'):
        shutil.copytree(BASE/rel/folder, native/folder, dirs_exist_ok=True)
    inst = native/'src/sys/inst'
    shutil.copyfile(ROOT/'clock01_pose.h', inst/'clock01_pose.h')
    pivots = ',\n'.join('    {' + ', '.join(map(str, pt)) + '}' for pt in pts)
    (inst/'clock01_pivots.h').write_text(
        '#pragma once\n#include "clock01_pose.h"\nstatic constexpr clock01::V clocks[3] = {\n'
        + pivots + '\n};\n', encoding='ascii')
    hook = """#include <MSFS/MSFS.h>
#include <MSFS/MSFS_Camera.h>
#include "clock01_pivots.h"

static void clock01_update() {
  static clock01::Locator loc;
  static const int x = t154::lvar_id("D30KU_CLOCK_X");
  static const int y = t154::lvar_id("D30KU_CLOCK_Y");
  static const int z = t154::lvar_id("D30KU_CLOCK_Z");
  if (x < 0 || y < 0 || z < 0) return;
  FsCameraData cam{};
  clock01::V eye{};
  if (fsCameraGet(FS_POSITION_REFERENTIAL_SIMOBJECT_DATUM, &cam))
    eye = {-cam.position.x, cam.position.y, cam.position.z};
  auto pos = loc.update(eye, clocks, t154::frame_dt());
  t154::lvar_set(x, pos.x);
  t154::lvar_set(y, pos.y);
  t154::lvar_set(z, pos.z);
}
"""
    src = inst/'achs1.cpp'
    data = src.read_bytes()
    assert data.count(b'  knob_work();') == 1
    src.write_bytes(data.replace(b'#include "inst.h"', b'#include "inst.h"\n' + hook.encode())
                    .replace(b'  knob_work();', b'  clock01_update();\n  knob_work();'))
    assert b'clock01_update()' in src.read_bytes()


def prepare_model(scene):
    model = CAND/'model'
    model.mkdir(parents=True, exist_ok=True)
    g = scene.data
    buf, = g['buffers']
    payload = bytearray(BIN.read_bytes())
    assert len(payload) == buf['byteLength'] and buf['uri'] == BIN.name

    def accessor(kind, lo, hi):
        payload.extend(bytes(-len(payload) % 4))
        chunk = struct.pack('<' + 'f'*len(lo)*2, *lo, *hi)
        g['bufferViews'].append(dict(buffer=0, byteLength=len(chunk), byteOffset=len(payload)))
        payload.extend(chunk)
        g['accessors'].append(dict(bufferView=len(g['bufferViews'])-1, componentType=5126,
                                   count=2, min=lo, max=hi, type=kind))
        return len(g['accessors'])-1

    start = len(g['nodes'])
    g['scenes'][g['scene']]['nodes'].append(start)
    times = accessor('SCALAR', [0], [100/24])
    codes = []
    for i, axis in enumerate('XYZ'):
        anim = 'D30KU_CLOCK_' + axis
        name = anim if i < 2 else EMITTER
        node = dict(name=name, translation=[0, 0, 0],
                    extensions={'ASOBO_unique_id': {'id': 'x0_' + name}})
        if i < 2:
            node['children'] = [start+i+1]
        g['nodes'].append(node)
        hi = [64 if j == i else 0 for j in range(3)]
        output = accessor('VEC3', [-v for v in hi], hi)
        g['animations'].append(dict(name=anim, extras={'t154_extrap': 1},
            channels=[dict(sampler=0, target=dict(node=start+i, path='translation'))],
            samplers=[dict(input=times, output=output, interpolation='LINEAR')]))
        codes.append(f"""        <Component ID="{anim}">
            <UseTemplate Name="ASOBO_GT_Anim_Code">
                <ANIM_NAME>{anim}</ANIM_NAME>
                <ANIM_CODE>(L:{anim}, number) 64 + 128 / 100 * 0 max 100 min</ANIM_CODE>
                <ANIM_LENGTH>100</ANIM_LENGTH>
            </UseTemplate>
        </Component>
""")
    buf['byteLength'] = len(payload)
    (model/BIN.name).write_bytes(payload)
    (model/GLTF.name).write_bytes(json.dumps(g, separators=(',', ':')).encode())
    data = e.MODEL.read_bytes()
    assert data.count(b'</Behaviors>') == 1
    (model/e.MODEL.name).write_bytes(data.replace(b'</Behaviors>', ''.join(codes).encode()+b'</Behaviors>'))
    ET.parse(model/e.MODEL.name)
    (CAND/'sound').mkdir(exist_ok=True)
    sound = (SRC/SOUND).read_bytes()
    match = b'FileName="t154_s_acs_tik_tik"'
    assert sound.count(match) == 1
    (CAND/SOUND).write_bytes(sound.replace(match, match+f' NodeName="{EMITTER}"'.encode()))
    ET.parse(CAND/SOUND)


if __name__ == '__main__':
    check_inputs()
    scene = Scene(GLTF)
    pts = anchors(scene)
    prepare_native(pts)
    prepare_model(scene)
    print('CLOCK-01 staged locally', pts)
