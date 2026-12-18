from gsh02_efb import work, row, source
import subprocess as sp
from pathlib import Path
import os,hashlib
os.chdir(work)
assert source.read_bytes().count(row.encode())==1
sdk=Path('C:/MSFS 2024 SDK/WASM')
harness='''struct Hit { int a; };
using Fn=void(*)(const Hit&,float,float);
static Fn cb;
static int arg, renders, changes, redraws, ready;
static double state;
namespace t154 {
int lvar_id(const char*) { return ready?47:-1; }
double lvar_get(int id) { if(id!=47)__builtin_trap(); return state; }
void lvar_set(int id,double v) { if(id!=47)__builtin_trap();state=v;changes++; }
}
void dirty() {redraws++;}
const char* T3(const char* a,const char*,const char*) {return a;}
static bool visible;
float row_toggle(float,float y,float,const char*,const char*,const char*,bool on,Fn f,int a) {
    visible=on;cb=f;arg=a;renders++;return y+66;
}
extern "C" int render(int available) {
  ready=available;float x=0,y=0,w=680;
'''+row+'''
  return (int)y+visible;
}
extern "C" int press() {
  cb(Hit{arg},0,0);
  return changes*100+redraws*10+(int)state;
}
extern "C" void external(int v) {state=v;}
'''
Path('row_test.cpp').write_text(harness,encoding='utf-8')
sp.run([sdk/'llvm/bin/clang-cl.exe','--driver-mode=g++','--target=wasm32-wasi','-std=c++14','-fno-exceptions','-c','row_test.cpp','-o','row_test.o'],check=True)
sp.run([sdk/'llvm/bin/wasm-ld.exe','--no-entry','--export=render','--export=press','--export=external','row_test.o','-o','row_test.wasm'],check=True)
sp.run(['node','-e',"""
const fs=require('fs'), assert=require('node:assert/strict');
const load=p=>new WebAssembly.Module(fs.readFileSync(p));
let v=new WebAssembly.Instance(load('row_test.wasm')).exports;
assert.equal(v.render(0),0);assert.equal(v.render(1),66);assert.equal(v.press(),111);
assert.equal(v.render(1),67);assert.equal(v.press(),220);assert.equal(v.render(1),66);
v.external(1);assert.equal(v.render(1),67);
const stock=load('rc40/tu154_native.wasm');
for(const f of ['stock40.wasm','gsh40.wasm']){
 const m=load(f);
 for(const type of ['imports','exports']){
 const ids=w=>WebAssembly.Module[type](w).map(e=>[e.module,e.name,e.kind].join(':')).sort();
 assert.deepEqual(ids(m),ids(stock));}
 for(const sec of ['GuardPages','target_features']){
 const data=m=>Buffer.from(WebAssembly.Module.customSections(m,sec)[0]);assert.deepEqual(data(m),data(stock));}
}
console.log('PASS native row unavailable/off/on/off/external sync, 92 imports, 558 exports, SDK guards');
"""],check=True)
assert Path('gsh40.wasm').read_bytes().count(b'D30KU_GSH_MODE')==1
assert b'D30KU_GSH_MODE' not in Path('stock40.wasm').read_bytes()
