const test=require('node:test'),assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs'),path=require('node:path');
test('an old preparation response cannot resurrect a quote after the user changes settings',async()=>{
 const root={SupervisorI18n:{text:v=>v},SupervisorModel:{escape:v=>v}},s={localProjectId:'p'},calls=[];vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../renderer/local-schedules.js'),'utf8'),{globalThis:root});let finish,renders=0;
 const w=root.SupervisorSchedules.wire(s,{render(){renders++;},refresh:async()=>{},call:async(a,p)=>{calls.push({a,p});return new Promise(r=>{finish=r;});}});
 w.input({dataset:{scheduleInput:'workflowId'},value:'w'});const pending=w.handlers['schedule-prepare']();w.input({dataset:{scheduleInput:'time'},value:'11:00'});finish({quoteId:'old',name:'Old quote'});await pending;assert.equal(s.scheduleUi.quote,null);assert.equal(s.scheduleUi.confirmed,false);assert.equal(calls.length,1);assert.ok(renders>=3);
});
