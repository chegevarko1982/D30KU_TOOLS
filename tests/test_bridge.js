// Execute the production WASM through its SimConnect dispatch table with an in-memory SDK host.
const fs = require('fs'), assert = require('assert');
const frames = JSON.parse(fs.readFileSync(0,'utf8'));
const mod = new WebAssembly.Module(fs.readFileSync(process.argv[2]));
const vars = new Map(), names = [], defs = [];
let dispatch, wasm, times, closed = false, writes = 0;
const view = () => new DataView(wasm.memory.buffer);
function str(p) {
    const bytes = Buffer.from(wasm.memory.buffer);
    return bytes.toString('utf8',p,bytes.indexOf(0,p));
}
const api = {
    SimConnect_Open(ptr) {view().setBigUint64(ptr,1n,true); return 0;},
    SimConnect_Close() {closed=true;return 0;},
    SimConnect_CallDispatch(h, fn) {assert(!dispatch);dispatch=wasm.__indirect_function_table.get(fn);return 0;},
    SimConnect_AddToDataDefinition(h,id,name) {defs.push(str(name));return 0;},
    SimConnect_SubscribeToSystemEvent() {return 0;},
    SimConnect_RequestDataOnSimObject() {return 0;},
    fsVarsGetUnitId() {return 1;},
    fsVarsGetEVarId(name) {return ['ABSOLUTE TIME','SIMULATION TIME'].indexOf(str(name));},
    fsVarsEVarGet(id,u,p) {view().setFloat64(p,times[id],true); return 0;},
    fsVarsRegisterLVar(p) {const n = 'L:'+str(p); return names.push(n)-1;},
    fsVarsLVarGet(i,u,p) {view().setFloat64(p,vars.get(names[i])??0,true);return 0;},
    fsVarsLVarSet(i,u,x) {assert(names[i].startsWith('L:D30KU_')); vars.set(names[i],x); writes++;return 0;},
    commit_pages() {return 0;}
};
const imports={};
for(const imp of WebAssembly.Module.imports(mod)) {
    assert(api[imp.name],imp.name);
    (imports[imp.module]??={})[imp.name]=api[imp.name];
}
wasm=new WebAssembly.Instance(mod,imports).exports;
wasm.__wasm_call_ctors();
wasm.module_init();
assert.deepStrictEqual(defs,['TURB ENG N2:1','TURB ENG N2:2','TURB ENG N2:3','TITLE']);
const p=wasm.malloc(320);
function send(title, engines=[0,0,0]) {
    const bytes=Buffer.from(wasm.memory.buffer,p,320);
    bytes.fill(0);
    for(const [offset,n] of [[0,320],[8,8],[12,1],[20,1],[36,4]]) bytes.writeUInt32LE(n,offset);
    engines.forEach((v,i)=>bytes.writeDoubleLE(v,40+i*8));
    bytes.write(title,64);
    dispatch(p,320,0);
}
send('Other aircraft'); assert.strictEqual(writes,0);
let checked=0;
for(const [index,frame] of frames.entries()) {
    if(frame.reset) {
        vars.clear();
        send('Other aircraft');
    }
    for(const [n,x] of Object.entries(frame.inputs)) vars.set(n,x);
    times=frame.times;
    send('Tu154M for MSFS [EN cockpit]',frame.n2);
    assert.strictEqual(vars.get('L:D30KU_SRC_T154SND_master_cut'),vars.get('L:T154SND_master_cut')??0);
    for(const [name,x] of Object.entries(frame.expected)) {
        const y=vars.get(name)??0;
        assert(Math.abs(y-x)<1e-9, 'tick '+index+' '+name+' actual '+y+' expected '+x);
        checked++;
    }
    for(const [n,x] of vars) if(n.startsWith('L:D30KU_GPU_') && !(n in frame.expected)) assert.strictEqual(x,0,n);
}
const before=writes;
send('Tu154M for MSFS'); // paused
send('Unrelated aircraft');
assert.strictEqual(writes,before);
wasm.free(p);
wasm.module_deinit();
assert(closed);
console.log('PASS production WASM vs LIVE-01 RPN:',frames.length,'ticks,',checked,'values, pause, TITLE and shutdown');
