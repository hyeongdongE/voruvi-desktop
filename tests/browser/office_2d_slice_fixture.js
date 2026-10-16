"use strict";
(()=>{
 const organization={schema_version:1,employees:{items:[
  {employee_id:"emp_backend_implementer",display_name:"Rowan",job_title:"Backend Engineer",department_id:"engineering",avatar_key:"avatar_backend_01"},
  {employee_id:"emp_database_implementer",display_name:"Dae",job_title:"Database Engineer",department_id:"engineering",avatar_key:"avatar_database_01"},
  {employee_id:"emp_frontend_implementer",display_name:"Iris",job_title:"Frontend Engineer",department_id:"engineering",avatar_key:"avatar_frontend_01"}
 ]}};
 const environmentOnly=new URLSearchParams(location.search).has("environment");
 if(environmentOnly)organization.employees.items=[];
 const projection=(state,working,version)=>({schema_version:1,meta:{consistent:true,partial:false},canonical_watermark:{fixture:{kind:"flat-2d-review",value:version}},employees:{items:working?[{employee_id:"emp_backend_implementer",zone_id:"ENGINEERING_FLOOR",behavior:"GENERIC_WORK",assignment_ids:["fixture_runtime_assignment"],task_ids:[9001]}]:[]},tasks:{items:state==="COMPLETED"?[]:[{task_id:9001,canonical_state:state,zone_id:state==="READY"?"WORK_QUEUE":state==="RUNNING"?"ENGINEERING_FLOOR":state==="VERIFYING"?"TEST_LAB":state==="REVIEWING"?"REVIEW_ROOM":"BLOCKED_RECOVERY",source:"test.fixture",confidence:"DIRECT"}]}});
 const renderer=new globalThis.AIOffice2DRenderer.Office2DRenderer({container:document.getElementById("stage"),status:document.getElementById("status"),detail:document.getElementById("detail"),document,window,assetResolver:url=>`/web_control_plane${url}`});
 const sequence=[{at:0,state:"READY",working:false,label:"업무 대기"},{at:3500,state:"RUNNING",working:true,label:"담당 직원에게 전달"},{at:10500,state:"VERIFYING",working:false,label:"테스트 랩으로 전달"},{at:15500,state:"REVIEWING",working:false,label:"리뷰 룸으로 전달"},{at:20500,state:"COMPLETED",working:false,label:"완료 · 활성 장면에서 정리"}];
 let timers=[];
 function play(){timers.forEach(clearTimeout);timers=[];sequence.forEach((step,index)=>timers.push(setTimeout(()=>{renderer.update(projection(step.state,step.working,index+1),organization);document.getElementById("phase").textContent=step.label;},step.at)));timers.push(setTimeout(play,25000));}
 renderer.activate(projection(environmentOnly?"COMPLETED":"READY",false,0),organization).then(()=>{if(environmentOnly){document.getElementById("phase").textContent="환경 레이어"}else play()}).catch(error=>{document.getElementById("status").textContent=error.message});
 globalThis.__office2DFixture=renderer;globalThis.__playDynamicFixture=play;
})();
