"""Compile the seven LIVE-01 update programs into a standalone MSFS WASM module."""
import json
import os
from pathlib import Path
import re
import subprocess
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'wasm'
BUILD = ROOT / '.astra/bridge'
OUT = ROOT / 'DevMode/PackageSources/modules/d30ku_sound_bridge.wasm'
ORDER = ['ELEC03_LOGIC', 'GPU_V4_LOGIC', 'APU_CYCLE_LOGIC', 'PANEL02', 'PANEL06', 'ELEC04', 'ELEC05']
OPS = dict(zip('+ - * / % max min > < >= <= == != and or ! pop'.split(),
               'ADD SUB MUL DIV MOD MAXIMUM MINIMUM GT LT GE LE EQ NE BOTH EITHER NOT DROP'.split(), strict=True))
EXTERNAL = ['E:ABSOLUTE TIME', 'E:SIMULATION TIME', *[f'A:TURB ENG N2:{i}' for i in (1, 2, 3)]]


def generate():
    # Resolve aircraft-side names once. D30KU names are the stable sound contract.
    aliases = json.loads((SRC/'aircraft_vars.json').read_text(encoding='utf8'))
    names, constants, code, programs = {}, {}, [], []
    def emit(op, arg=0):
        code.append((op, arg))
    for label in ORDER:
        comp = ET.parse(SRC/'logic'/f'D30KU_{label}.xml')
        frequency = int(comp.findtext('.//FREQUENCY'))
        start = len(code)
        jumps = []
        depth = 0
        tokens = re.findall(r'\([^)]+\)|if\{|els\{|\}|[^\s]+', comp.findtext('.//UPDATE_CODE'))
        for i, t in enumerate(tokens):
            if t.startswith('('):
                write = t.startswith('(>')
                name = t[2 if write else 1:-1].split(',')[0].strip()
                if name.startswith('L:'):
                    if write and not name.startswith('L:D30KU_'):
                        raise ValueError(f'Unexpected aircraft write: {name}')
                    idx = names.setdefault(name[2:], len(names))
                    emit('WRITE' if write else 'READ', idx)
                elif not write:
                    emit('SAMPLE', EXTERNAL.index(name))
                else:
                    raise ValueError(t)
                depth += -1 if write else 1
            elif t == 'if{':
                depth -= 1
                jumps.append((len(code), depth, None))
                emit('JZ')
            elif t == 'els{':
                if tokens[i-1] != '}':
                    raise ValueError(t)
            elif t == '}':
                pos, entry, then = jumps.pop()
                if tokens[i+1:i+2] == ['els{']:
                    jumps.append((len(code), entry, depth))
                    emit('JMP')
                    depth = entry
                elif depth != (entry if then is None else then):
                    raise ValueError(f'Branch stack mismatch in {label} at {i}')
                code[pos] = (code[pos][0], len(code))
            elif re.fullmatch(r'(sp?|l)\d+', t):
                reg = int(t.lstrip('spl'))
                if reg >= 50:
                    raise ValueError(t)
                op = 'LOAD' if t[0]=='l' else 'STORE' if t.startswith('sp') else 'SAVE'
                emit(op, reg)
                depth += {'STORE':-1, 'LOAD':1, 'SAVE':0}[op]
            elif t in OPS:
                if depth < (1 if t in ('!', 'pop') else 2):
                    raise ValueError(f'Stack underflow {label} {i}')
                emit(OPS[t])
                depth -= int(t!='!')
            else:
                emit('PUSH', constants.setdefault(float(t), len(constants)))
                depth += 1
            if not 0 <= depth <= 64:
                raise ValueError((label, t, depth))
        if jumps or depth or len(code)>65535 or frequency not in (20, 30, 60):
            raise ValueError(f'Invalid update program {label}')
        programs.append((start, len(code), frequency))
    # Each stable sound-side LVar is written once per simulator frame. Only
    # the right-hand side in aircraft_vars.json changes after a host rename.
    audio = ET.parse(ROOT/'DevMode/PackageSources/Audio/sound.xml')
    bindings = sorted({n.get('LocalVar') for s in audio.findall(".//Sound[@WwiseData='true']")
                       for n in s.iter() if n.get('LocalVar','').startswith('D30KU_SRC_')})
    pairs = []
    for output in bindings:
        source = output.removeprefix('D30KU_SRC_')
        if source not in aliases:
            raise ValueError(f'No host mapping for {output}')
        pairs.append((names.setdefault(source,len(names)), names.setdefault(output,len(names))))
    if not pairs or not aliases.keys() <= set(names) or any(not k.startswith('T154') or not v.startswith('T154')
                                                           for k,v in aliases.items()):
        raise ValueError('Adapter keys and values must be aircraft inputs')
    def array(kind, name, items):
        return f'static const {kind} {name}[] = {{\n' + ',\n'.join(items) + '\n};\n'
    def rows(entries):
        return ['{' + ','.join(map(str,row)) + '}' for row in entries]
    header = (array('char* const', 'names', [json.dumps(aliases.get(n,n)) for n in names])
              + array('double', 'constants', map(str, constants))
              + array('Instruction', 'code', rows(code))
              + array('Program', 'programs', rows(programs))
              + array('Binding', 'bindings', rows(pairs)))
    (BUILD/'programs.h').write_text(header, encoding='utf8')
    print('Compiled', len(programs), 'programs,',len(code),'instructions,',len(names),'LVars')


def main():
    if not os.getenv('MSFS2024_SDK'):
        raise SystemExit('Set MSFS2024_SDK to the MSFS 2024 SDK root')
    sdk = Path(os.environ['MSFS2024_SDK'])
    wasm = sdk/'WASM'
    tools = wasm/'llvm/bin'
    sysroot = wasm/'wasi-sysroot'
    lib = sysroot/'lib/wasm32-wasi'
    BUILD.mkdir(parents=True, exist_ok=True)
    generate()
    obj = BUILD/'bridge.o'
    subprocess.run([tools/'clang-cl.exe','--driver-mode=g++','--target=wasm32-wasi',
                    '--sysroot='+str(sysroot),'-std=c++17','-Oz','-mbulk-memory','-fno-exceptions',
                    '-fno-rtti','-fms-extensions','-D_MSFS_WASM','-D__wasi__','-D_WINDLL',
                    '-I'+str(BUILD),'-I'+str(wasm/'include'),'-I'+str(sdk/'SimConnect SDK/include'),
                    '-Wno-ignored-attributes','-Wno-unknown-pragmas','-c',SRC/'bridge.cpp','-o',obj], check=True)
    exports = ('__wasm_call_ctors malloc free mallinfo mchunkit_begin mchunkit_next get_pages_state '
               'mark_decommit_pages GetSimConnectVersion GetExtensionVersionBuffer GetExtensionVersion')
    tmp = BUILD/'bridge.wasm'
    subprocess.run([tools/'wasm-ld.exe','--no-entry','--allow-undefined','--export-dynamic',
                    '--export-table','-z','stack-size=1048576','--global-base=1048576',
                    '--stack-guard-page','--strip-all', *['--export='+s for s in exports.split()],
                    '-o',tmp,obj,lib/'libc.a',lib/'libclang_rt.builtins-wasm32.a',
                    wasm/'WasmVersions/MSFS_WasmVersions.a'],check=True)
    OUT.parent.mkdir(exist_ok=True, parents=True)
    tmp.replace(OUT)
    legacy = ROOT/'Tu154M-v0.5.5-Full/SDK-Dev/SDKProject/PackageSources/modules'
    if legacy.is_dir():
        import shutil
        shutil.copy2(OUT, legacy/OUT.name)
    print(OUT, OUT.stat().st_size)


if __name__ == '__main__':
    main()
