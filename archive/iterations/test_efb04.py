"""Run the actual EFB-04 I/O object with MSFS file opens forced to fail."""
import json
import hashlib
import subprocess as sp
from pathlib import Path
import efb04

CPP = """
namespace t154 {
void read_file(const char*,void(*)(const char*,const char*,unsigned long,void*),void*);
namespace plat { void files_poll(); }
}
static const char *result;
static unsigned size_out, calls;
static void capture(const char *,const char *bytes,unsigned long n,void *ud) {
  if (ud != &calls) __builtin_trap();
  result = bytes; size_out = n; ++calls;
}
extern "C" const char* probe(const char *s) {
  result = nullptr; size_out = calls = 0;
  t154::read_file(s,capture,&calls);
  if (calls) __builtin_trap();
  t154::plat::files_poll();
  if (calls!=1) __builtin_trap();
  return result;
}
extern "C" unsigned length() { return size_out; }
"""
JS = r"""
const fs=require('fs'), assert=require('node:assert/strict'), crypto=require('crypto');
const m=new WebAssembly.Module(fs.readFileSync('test_io.wasm'));
const env={};let opens=0;
for(const {module,name} of WebAssembly.Module.imports(m)){
 (env[module]??={})[name]=()=>{if(name==="fd_prestat_get") return 8;if(name==="commit_pages")return 1;if(name.includes("fsIOOpen")) {++opens;return 0n}return 0};
}
const x=new WebAssembly.Instance(m,env).exports;
x.__wasm_call_ctors();
const addr=x.malloc(1024);
function probe(key){
 const s=Buffer.from(key+'\0');
 new Uint8Array(x.memory.buffer,addr,s.length).set(s);
 const p=x.probe(addr), n=x.length();
 if(!p){assert.equal(n,0);return null}
 const bytes=Buffer.from(x.memory.buffer,p,n);
 return crypto.createHash('sha256').update(bytes).digest('hex');
}
const cases=JSON.parse(fs.readFileSync('test_io.json','utf8'));
for(const [path,sha] of Object.entries(cases))assert.equal(probe(path),sha,path);
assert.equal(opens,0);
assert.equal(probe('assets/no_such_texture.png'),null);
assert.equal(opens,10);
for(const [path,sha] of Object.entries(cases))assert.equal(probe(path),sha,path);
assert.equal(opens,10);
console.log('PASS SDK object: '+Object.keys(cases).length+' paths twice, exact bytes, 10 fallback misses for unknown texture');
"""

def main():
    wd=efb04.WORK
    sdk=Path('C:/MSFS 2024 SDK/WASM')
    bin=sdk/'llvm/bin'
    lib=sdk/'wasi-sysroot/lib/wasm32-wasi'
    cases={}
    for rel,b in efb04.assets().items():
        name=rel
        if rel.startswith(('c/','x/')):
            name='xp/Aircraft/tu154m/'+('plugins/sasl/data/modules/Custom Module/' if rel.startswith('c/') else '')+rel[2:]
        cases[name]=hashlib.sha256(b).hexdigest()
    cases['/XP/'+name[3:]]=cases[name]
    cases[name.replace('/','\\')]=cases[name]
    (wd/'test_io.json').write_text(json.dumps(cases),encoding='ascii')
    (wd/'test_io.cpp').write_text(CPP,encoding='ascii')
    sp.run([bin/'clang-cl.exe','--driver-mode=g++','--target=wasm32-wasi','-std=c++14','-fno-exceptions','-c','test_io.cpp','-o','test_io.o'],cwd=wd,check=True)
    sp.run([bin/'wasm-ld.exe','--no-entry','--allow-undefined','--export=__wasm_call_ctors','--export=malloc',
            '--export=probe','--export=length','-o','test_io.wasm','test_io.o','obj40sdk/core_msfs_io.cpp.o',
            *[lib/x for x in ('libc++.a','libc++abi.a','libc.a','libclang_rt.builtins-wasm32.a')]],cwd=wd,check=True)
    sp.run(['node','-e',JS],cwd=wd,check=True,timeout=12)


if __name__=='__main__':
    main()
