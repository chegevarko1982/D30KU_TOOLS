"""Offline test of the actual CLOCK-01 C++ locator and the release-relative overlay."""
from pathlib import Path
import json
import subprocess as sp
import xml.etree.ElementTree as ET
import numpy as np
from scipy.io import wavfile
from panel06_preview import camera_positions
from clock01 import (WORK, CAND, BASE, GLTF, BIN, SRC, SOUND, TICK, EMITTER,
                     e, check_inputs, Scene, anchors, digest)

PROBE = """
#include "clock01_pivots.h"
static clock01::Locator loc;
static clock01::V result;
extern "C" double pose(double x, double y, double z, double dt) {
    result = loc.update({x,y,z}, clocks, dt);
    return result.x;
}
extern "C" double py() { return result.y; }
extern "C" double pz() { return result.z; }
"""
NODE = """
const fs = require('fs'), assert = require('assert');
const wasm = name => new WebAssembly.Module(fs.readFileSync(name+'.wasm'));
const old = wasm('../gsh02/gsh40'), now = wasm('clock01');
const list = (m,k) => WebAssembly.Module[k](m).map(x=>JSON.stringify(x)).sort();
assert.deepStrictEqual(list(old,'exports'),list(now,'exports'));
const imports = WebAssembly.Module.imports(now);
assert.equal(imports.filter(a=>a.name==='fsCameraGet').length,1);
assert.deepStrictEqual(list(old,'imports'),list(now,'imports').filter(x=>!x.includes('fsCameraGet')));
const p = new WebAssembly.Instance(wasm('probe'),{}).exports;
const pos = (x,y,z,dt) => [p.pose(x,y,z,dt),p.py(),p.pz()];
const rows = JSON.parse(fs.readFileSync(0,'utf8')).map(row=>pos(...row));
for(let x of [NaN,Infinity,-Infinity,100,0]) assert.deepStrictEqual(pos(x,0,0,0),[0,0,0]);
process.stdout.write(JSON.stringify({rows,exports:list(now,'exports').length}));
"""


def run_probe(rows):
    tools = Path('C:/MSFS 2024 SDK/WASM/llvm/bin')
    (WORK/'probe.cpp').write_text(PROBE, encoding='ascii')
    sp.run([tools/'clang-cl.exe','--driver-mode=g++','--target=wasm32-wasi','-std=c++14',
            '-O2','-Irc40/native/src/sys/inst','-c','probe.cpp','-o','probe.o'], cwd=WORK, check=True)
    sp.run([tools/'wasm-ld.exe','--no-entry','--export=pose','--export=py','--export=pz',
            'probe.o','-o','probe.wasm'], cwd=WORK, check=True)
    output = sp.check_output(['node','-e',NODE],cwd=WORK,input=json.dumps(rows.tolist()).encode())
    data = json.loads(output)
    return np.array(data['rows']), data['exports']


def check_overlay():
    sound = CAND/SOUND
    assert sound.read_bytes().replace(f' NodeName="{EMITTER}"'.encode(),b'') == (SRC/SOUND).read_bytes()
    tick, = [x for x in ET.parse(sound).iter('Sound') if x.get('LocalVar') == 'T154SND_clock_tick_LP']
    assert tick.get('NodeName') == EMITTER and tick.get('Continuous') == 'true'
    assert not list(CAND.rglob('*.wav'))
    for src in (BASE/'rc40/native/src').rglob('*.cpp'):
        dst = WORK/src.relative_to(BASE)
        if src.name == 'achs1.cpp':
            assert dst.read_bytes().count(b'clock01_update();') == 1
        else:
            assert digest(src) == digest(dst), src
    assert b'? 250 : 0' in (WORK/'rc40/native/src/sys/sounds/panel_clicks.cpp').read_bytes()
    model = CAND/'model'
    scene = Scene(model/GLTF.name)
    i, = scene.names[EMITTER]
    assert i in scene.world and i == len(scene.nodes)-1
    old = Scene(GLTF)
    g = scene.data
    payload = (model/BIN.name).read_bytes()
    assert payload.startswith(BIN.read_bytes()) and len(payload) == g['buffers'][0]['byteLength']
    desc = ET.parse(model/e.MODEL.name)
    endpoints = []
    for k, axis in enumerate('XYZ'):
        anim = g['animations'][-3+k]
        name = 'D30KU_CLOCK_'+axis
        assert anim['name'] == name
        assert anim['channels'][0]['target'] == dict(node=i-2+k,path='translation')
        assert desc.find(f".//Component[@ID='{name}']/UseTemplate/ANIM_NAME").text == name
        assert f"(L:{name}, number) 64 + 128 / 100 * 0 max 100 min" == desc.find(
            f".//Component[@ID='{name}']/UseTemplate/ANIM_CODE").text
        def read(key):
            a = g['accessors'][anim['samplers'][0][key]]
            b = g['bufferViews'][a['bufferView']]
            return np.frombuffer(payload,'<f4',b['byteLength']//4,b['byteOffset']).reshape(2,-1)
        assert np.allclose(read('input').ravel(), [0,100/24])
        endpoints.append(read('output'))
    for key, n in [('nodes',3),('animations',3),('accessors',4),('bufferViews',4)]:
        del g[key][-n:]
    assert g['scenes'][g['scene']]['nodes'].pop() == i-2
    g['buffers'][0]['byteLength'] = BIN.stat().st_size
    assert g == old.data
    return np.array(anchors(old)), np.array(endpoints)


def main():
    check_inputs()
    pts, keys = check_overlay()
    seats = np.array(list(camera_positions().values()))
    sr, sample = wavfile.read(SRC/TICK)
    assert sr == 44100 and sample.ndim == 1 and sample.dtype == np.int16
    mono = np.tile(sample.astype(float)/32768, 3)
    length = len(mono)/sr
    # Hold at each seat and move continuously. The FE faces right.
    t = np.arange(0,length+1/60,1/60)
    knots = [0,3.5,5,8,10, length]
    blend = np.interp(t,knots,[0,0,1,1,2,2])
    eyes = np.column_stack([np.interp(blend,[0,1,2],v) for v in seats.T])
    yaw = np.radians(np.interp(t,[0,1,2,3,8,10,length],[0,0,-55,0,0,90,90]))
    right = np.column_stack([-np.cos(yaw),np.zeros(len(t)),-np.sin(yaw)])
    # Include instantaneous changes and exact pivots outside the listening test.
    extra = np.vstack([np.repeat(seats,120,axis=0), pts, np.zeros(3)])
    rows = np.vstack([eyes,extra])
    out, exports = run_probe(np.column_stack([rows,np.full(len(rows),1/60)]))
    assert np.isfinite(out).all() and np.abs(out).max() < 64
    u = ((out+64)/128).astype('float32')
    actual = ((1-u[:,:,None])*keys[None,:,0,:]+u[:,:,None]*keys[None,:,1,:]).sum(axis=1)
    dist_error = abs(np.linalg.norm(actual-rows,axis=1)-np.linalg.norm(rows,axis=1)).max()
    assert dist_error < 0.00002
    def unit(v):
        return v/np.linalg.norm(v,axis=1,keepdims=True)
    direction = unit(actual[:len(t)]-eyes)
    expected = unit(pts-seats)
    idx = np.array([0,390,780])
    err = np.degrees(np.arccos(np.clip((direction[idx]*expected).sum(axis=1),-1,1)))
    assert max(err) < 1
    def stereo(d):
        pan = (d*right).sum(axis=1)
        curve = np.interp(np.arange(len(mono))/sr,t,pan)
        theta = np.pi/4*(1+curve)
        return mono[:,None]*np.column_stack([np.cos(theta),np.sin(theta)]),pan
    a,oldpan = stereo(unit(-eyes))
    b,pan = stereo(direction)
    assert pan[0] < -0.25 and pan[120] > 0.2 and pan[390] > 0.25 and pan[780] > 0.25
    assert np.max(abs(np.diff(pan))) < 0.09
    # Local illustrative mix only. No normalization, limiter or clock ducking.
    rate, bed = wavfile.read(SRC/'sound/t154_s_inverters.wav')
    assert rate == sr and bed.ndim == 1
    noise = np.resize(bed.astype(float)/32768,len(mono))[:,None]/np.sqrt(2)
    # Keep the much louder bed out of the A/B file. Test superposition in memory.
    mix = b+noise
    assert np.max(abs(mix)) < 1 and np.allclose(mix-noise,b)
    demo = WORK/'CLOCK01-AB.wav'
    wavfile.write(demo,sr,np.vstack([a,b]).astype('float32'))
    _,rendered = wavfile.read(demo)
    power = (rendered.astype(float).reshape(2,len(mono),2)**2).sum(axis=2)
    delta = 10*np.log10(power.sum(axis=1)/(mono**2).sum())
    assert max(abs(delta)) < 0.00001
    assert np.allclose(power,mono**2,atol=1e-14,rtol=2e-7)
    info = dict(frames=len(rows), exports=exports, max_radius_error_m=float(dist_error),
                seat_error_deg=err.tolist(), pan=pan[idx].tolist(), max_pan_step=float(max(abs(np.diff(pan)))),
                combined_delta_db=delta.tolist(), segment_seconds=length,
                background_relative_db=float(10*np.log10(np.sum(noise**2)*2/np.sum(b**2))),
                sha256={p.name:digest(p) for p in [SRC/TICK,WORK/'clock01.wasm',demo,*CAND.rglob('*.*')]})
    check_inputs()
    (WORK/'checks.json').write_text(json.dumps(info,indent=2))
    print(json.dumps(info,indent=2))


if __name__ == '__main__':
    main()
