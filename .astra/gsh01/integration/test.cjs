'use strict';
const fs = require('node:fs'),vm = require('node:vm'),assert = require('node:assert/strict');
const dir='Tu154M-v0.5.5-Full/SDK-Dev/SDKProject/PackageSources/GshMode/';
const button={style:{},setAttribute(k,v){this[k]=v}};
const writes=[];
let power=0,enabled=1,value=0,mode='ok',gauge,late;
const id='L:D30KU_GSH_MODE';
const context={
  setTimeout,
  BaseInstrument:class {
    connectedCallback(){}
    Update(){}
    getChildById(k){assert.equal(k,'D30KUGshToggle');return button}
  },
  registerInstrument(k,type){assert.equal(k,'d30ku-gsh-mode');gauge=new type();gauge.connectedCallback()},
  SimVar:{
    GetSimVarValue(k,u){
      assert.equal(u,'Number');
      if(k==='L:T154X_sim_custom_t154_efb_power')return power;
      if(k==='L:T154X_sim_custom_t154_efb_enabled')return enabled;
      assert.equal(k,id);return value;
    },
    async SetSimVarValue(k,u,x){
      assert.equal(k,id);assert.equal(u,'Number');assert([0,1].includes(x));writes.push(x);
      if(mode==='throw')throw Error('refused');
      if(mode==='delay')await new Promise(r=>late=r);
      if(mode!=='timeout')value=x;
    }
  }
};
async function run(){
 vm.runInNewContext(fs.readFileSync(dir+'GshMode.js','utf8'),context);
 const tpl=fs.readFileSync(dir+'GshMode.html','utf8');
 assert(tpl.includes('id="'+gauge.templateID+'"'));assert(tpl.includes('id="D30KUGshToggle"'));
 assert.equal(button.style.display,'none');await button.onclick();assert.equal(writes.length,0);
 power=1;gauge.Update();assert.equal(button.textContent,'ГСШ ВЫКЛ');
 mode='delay';const first=button.onclick();await button.onclick();assert.deepEqual(writes,[1]);assert(button.disabled);
 late();await first;assert.equal(button.textContent,'ГСШ ВКЛ');assert.equal(button['aria-pressed'],'true');
 enabled=0;gauge.Update();assert.equal(button.style.display,'none');await button.onclick();assert.deepEqual(writes,[1]);
 enabled=1;gauge.Update();mode='ok';await button.onclick();assert.equal(value,0);assert.deepEqual(writes,[1,0]);
 value=1;gauge.Update();assert.equal(button.textContent,'ГСШ ВКЛ');
 for(const m of ['throw','timeout']){
   mode=m;await button.onclick();gauge.Update();assert.equal(button.textContent,'ГСШ ОШИБКА');assert.equal(button.disabled,false);
 }
 mode='ok';await button.onclick();assert.equal(button.textContent,'ГСШ ВЫКЛ');
 console.log('PASS DEV instrument binding, power, enable, single write, OFF/ON, external sync, rejection, timeout, retry');
}
run().catch(e=>{console.error(e);process.exitCode=1});
