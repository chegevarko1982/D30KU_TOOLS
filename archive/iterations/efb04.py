"""EFB-04: compile a private RC-40 DEV gauge with resident, hash-checked artwork."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import gsh02_package as pkg

ROOT = pkg.work.parents[1]
WORK = pkg.work.parent / 'efb04'
IO = Path('rc40/native/src/core/msfs_io.cpp')
BASE = pkg.work.parent / 'efb03-motor11/release'
WASM = WORK / 'efb04.wasm'
# On 18 Dec, these instruments reported missing graphics in the DEV WASM log.
INSTRUMENTS = """
assets/panel_bg.png
assets/fonts/MS33558C.ttf
x/cockpit_3d/generic/TYPE/green-4.png
x/cockpit_3d/generic/VBE2A/bg.png
x/cockpit_3d/generic/GLASS/glass2.png
c/main_panel/vbe_altimeter/vbe_scale.png
c/main_panel/tcas/tcas_marks.png
c/main_panel/tcas/tcas_scale.png
c/bold_digit_strip.png
c/black_digit_strip.png
c/t154_seg7.ttf
c/digital7_space.fnt
c/digital7_space_0.png
c/panels_2d/checklist_tex.png
c/efb_win/wallpapers/wp6_solid.png
""".split()


def assets():
    hashes = json.loads((BASE/'sha256.json').read_text('utf-8-sig'))
    pkg.require_efb(hashes)
    assert hashes[pkg.module.as_posix()] == pkg.digest(pkg.work/'gsh40.wasm')
    names = set(INSTRUMENTS)
    for k in hashes:
        rel = k.removeprefix(pkg.RC40_PREFIX)
        if rel.startswith('c/efb_win/') and Path(rel).parent.name != 'wallpapers' and rel.endswith(('.png','.ttf')):
            names.add(rel)
    assert {'c/efb_win/icons.png', 'c/efb_win/glyphs.png', 'c/efb_win/fonts/Inter.ttf'} <= names
    data = {}
    for rel in sorted(names):
        k = pkg.RC40_PREFIX + rel
        blob = (BASE/pkg.pkg.name/k).read_bytes()
        assert blob and hashlib.sha256(blob).hexdigest() == hashes[k]
        data[rel] = blob
    return data


# Run from the existing files_poll queue, never re-enter the caller of read_file.
# The static blobs have the same size and NUL sentinel as the SDK read buffer.
DISPATCH = """    if (g_ftry == 0) {
      const std::string key = short_rel(g_fq.front().rel);
      const DevAsset *asset = dev_asset(key.c_str());
      if (asset) {
        FileReq r = g_fq.front();
        g_fq.pop_front();
        ++g_ftok;
        log("gfx: DEV resident %s (%u)", key.c_str(), asset->size);
        r.done(r.rel.c_str(), asset->bytes, asset->size, r.ud);
        return true;
      }
    }
"""


def header(data):
    lines = ['struct DevAsset { const char *path; const char *bytes; unsigned size; };']
    for i, blob in enumerate(data.values()):
        lines.append('static const char dev_blob_%d[] =' % i)
        for start in range(0,len(blob),256):
            lines.append('"' + ''.join('\\x%02x'%x for x in blob[start:start+256]) + '"')
        lines.append(';')
    lines.append('static const DevAsset dev_assets[] = {')
    for i, name in enumerate(data):
        lines.append('  {"%s", dev_blob_%d, sizeof(dev_blob_%d)-1},' % (name,i,i))
    lines += ['};', 'static const DevAsset *dev_asset(const char *path) {',
              '  for (const DevAsset &a : dev_assets) if (strcmp(path, a.path) == 0) return &a;',
              '  return nullptr;', '}']
    return '\n'.join(lines)+'\n'


def prepare():
    data = assets()
    assert pkg.digest(pkg.work/IO) == '60272a67c13d85d6474509359643aa6908bffc4851712d024b9aeda79174f500'
    source = pkg.work/'rc40/native/src'
    dest = WORK/'rc40/native/src'
    bridge = source.parent/'bridge/sc_keynames.inc'
    (dest.parent/'bridge').mkdir(exist_ok=True,parents=True)
    shutil.copy2(bridge,dest.parent/'bridge/sc_keynames.inc')
    if not dest.exists():
        shutil.copytree(source, dest)
    for f in source.rglob('*'):
        if f.is_file() and f != pkg.work/IO:
            assert f.read_bytes() == (dest/f.relative_to(source)).read_bytes()
    text = (pkg.work/IO).read_text('utf8')
    anchor = '    if (g_ftry >= 2 * NPRE)'
    assert text.count(anchor) == text.count('bool f_step() {') == 1
    text = text.replace('bool f_step() {','#include "dev_assets.inc"\nbool f_step() {')
    text = text.replace(anchor,DISPATCH+anchor)
    (WORK/IO).write_bytes(text.encode('utf8'))
    (WORK/IO.parent/'dev_assets.inc').write_bytes(header(data).encode('ascii'))
    subprocess.run([sys.executable,'-B',ROOT/'gsh02_compile.py','efb04'],check=True)


def verify():
    data = assets()
    raw = WASM.read_bytes()
    assert raw.count(b'D30KU_GSH_MODE') == 1 and b'gfx: DEV resident' in raw
    for name, blob in data.items():
        assert name.encode()+b'\0' in raw and blob+b'\0' in raw, name
    subprocess.run(['node','-e',"""
const fs=require('fs'), assert=require('node:assert/strict');
const [ref,out]=process.argv.slice(1).map(p=>new WebAssembly.Module(fs.readFileSync(p)));
for(const fn of ['imports','exports']){
 const sig=m=>WebAssembly.Module[fn](m).map(x=>JSON.stringify(x)).sort();
 assert.deepEqual(sig(ref),sig(out));
}
""",pkg.work/'gsh40.wasm',WASM],check=True)
    print('PASS resident resources',len(data),sum(map(len,data.values())),'WASM',pkg.digest(WASM))
    return WASM


if __name__ == '__main__':
    assert __debug__ and sys.argv[1:] in (['compile'],['verify'])
    if sys.argv[1]=='compile':
        prepare()
    verify()
