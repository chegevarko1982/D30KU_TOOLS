from pathlib import Path
import subprocess as sp, concurrent.futures as cf, sys, os, hashlib
root=Path(__file__).resolve().parents[1]
wd=root/'NativeProject'
if not wd.is_dir():
    wd=root/'.astra/live01'
if not (wd/'rc40/native/src').is_dir():
    raise SystemExit('Extract the private LIVE-01 archive with NativeProject first.')
if not os.environ.get('MSFS2024_SDK'):
    raise SystemExit('Set MSFS2024_SDK to your local SDK installation')
os.chdir(wd)
sdk=Path(os.environ['MSFS2024_SDK'])
wasm=sdk/'WASM'
bin=wasm/'llvm/bin'
lib=wasm/'wasi-sysroot/lib/wasm32-wasi'
src=Path('rc40/native/src')
obj=Path('obj40sdk')
obj.mkdir(exist_ok=True)
flags=['--driver-mode=g++','--target=wasm32-wasi','--sysroot='+str(wasm/'wasi-sysroot'),'-std=c++14','-O0','-fstack-size-section','-mbulk-memory','-fno-exceptions','-fno-rtti','-fms-extensions','-D_MSFS_WASM','-DT154_NATIVE_PKG','-D__wasi__','-D_WINDLL','-D_LIBCPP_HAS_NO_THREADS','-I'+str(src),'-I'+str(wasm/'include'),'-I'+str(sdk/'SimConnect SDK/include'),'-isystem',str(wasm/'wasi-sysroot/include/c++/v1'),'-Wno-ignored-attributes','-Wno-unknown-pragmas','-Wno-deprecated-declarations','-Wno-unused-command-line-argument']
# Include all local headers and tables in the cache key.
headers=hashlib.sha256()
for path in sorted(Path('rc40/native').rglob('*')):
    if path.suffix in ('.h','.inc'):headers.update(path.read_bytes())
def compile_one(p):
    o=obj/('_'.join(p.relative_to(src).parts)+'.o')
    cmd=[str(bin/'clang-cl.exe'),*flags,'-c',str(p),'-o',str(o)]
    key=hashlib.sha256(headers.digest()+str(cmd).encode()+p.read_bytes()).hexdigest()
    stamp=o.with_suffix('.sha')
    if o.exists() and stamp.exists() and stamp.read_text()==key:return o
    r=sp.run(cmd,capture_output=True)
    log=o.with_suffix('.log')
    log.write_bytes(r.stdout+r.stderr)
    if r.returncode:
        print(p,log.read_text(errors='replace')[:800],flush=True)
        return None
    stamp.write_text(key)
    return o
files=sorted(src.rglob('*.cpp'))
assert len(files)==284
with cf.ThreadPoolExecutor(6) as pool:
    outputs=list(pool.map(compile_one,files))
print('compiled',len(outputs)-outputs.count(None),'of',len(outputs),flush=True)
if None in outputs:sys.exit(1)

out=Path('tu154_native.wasm')
cmd=[bin/'wasm-ld.exe','--no-entry','--allow-undefined','--export-dynamic','--export=__wasm_call_ctors','--export=malloc','--export=free','--export-table','-z','stack-size=1048576','--global-base=1048576','--stack-guard-page','--strip-debug',*['--export='+x for x in 'mallinfo mchunkit_begin mchunkit_next get_pages_state mark_decommit_pages GetSimConnectVersion GetExtensionVersionBuffer GetExtensionVersion'.split()],'-o',out,*outputs,*[lib/x for x in ['libc++.a','libc++abi.a','libc.a','libclang_rt.builtins-wasm32.a']],wasm/'WasmVersions/MSFS_WasmVersions.a']
sp.run(cmd,check=True)
print(out,out.stat().st_size)
active=root/'DevMode/PackageSources/Panel/tu154_native.wasm'
print('SHA256',hashlib.sha256(out.read_bytes()).hexdigest())
print('Identical to LIVE-01:',active.is_file() and out.read_bytes()==active.read_bytes())
print('Candidate only:',out.resolve())
