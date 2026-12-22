const {test}=require('node:test');
const assert=require('node:assert/strict');
const path=require('node:path');
const os=require('node:os');
const fs=require('node:fs/promises');
const {TeamRoom,verify}=require('../team-room.cjs');
const {git}=require('../team-git.cjs');
const {validateAction,assetPath}=require('../security.cjs');
const board={goal:'Reliable readings',rules:'UTC only',why:'Reconnect',contract:'age >= 600',
 tasks:['api','web'].map(id=>({id,who:id,scope:id+' role',files:[id+'.js'],done:'Boundary tests',checks:id+'.js | + | measuredAt'}))};
async function setup(t,empty=false){
 const dir=await fs.mkdtemp(path.join(os.tmpdir(),'voruvi rooms '));
 t.after(()=>fs.rm(dir,{force:true,recursive:true,maxRetries:3}));
 const remote=path.join(dir,'remote.git');await git(dir,['init','--bare',remote]);
 async function client(id){
  const cwd=path.join(dir,id);await fs.mkdir(cwd);
  await git(cwd,['init']);await git(cwd,['remote','add','origin',remote]);
  for(const f of ['api','web'])await fs.writeFile(path.join(cwd,f+'.js'),'measuredAt');
  await git(cwd,['add','api.js','web.js']);await git(cwd,['commit','-m','Private commit']);
  const room=new TeamRoom(path.join(dir,id+'-profile')),host={project:()=>({path:cwd}),view:()=>({sessions:[{id:'one',projectId:id,provider:id==='A'?'codex':'claude'}]})};
  const c={room,host,cwd,id,async call(op,body={}){
   const p={projectId:id,op,body,revision:c.state?.revision||''};
   validateAction('local.room',p);
   const result=await room.action(host,p);
   if(!['origin','join','preview'].includes(op))c.state=result;
   return result;
  },async send(fn,workflow=false){return room.dispatch(host,{projectId:id,sessionId:'one',text:'Private request'},workflow,fn);},
  async bind(i,target='one'){const task=c.state.tasks[i];return c.call('bind',{target,stamp:task.stamp,task:task.id});}};
  c.remote=(await c.call('origin')).id;
  return c;
 }
 const a=await client('A'),b=await client('B');
 if(!empty)await a.call('create',{board});return {a,b,remote,client};
}
async function connect(a,b){
 await a.call('publish',{remote:a.remote});
 const {pin}=await b.call('join',{remote:b.remote});assert.equal(pin,a.state.pin);
 await b.call('connect',{pin,remote:b.remote});
}
test('room IPC rejects arbitrary paths, shell and malformed boards',()=>{
 const testBody=body=>validateAction('local.room',{op:'create',projectId:'A',revision:'',body});
 assert.throws(()=>testBody({board,cmd:'x'}));assert.throws(()=>testBody({board:{...board,tasks:[]}}));
 const copy=structuredClone(board);copy.tasks[0].files=['../.env'];assert.throws(()=>testBody({board:copy}));
 assert.throws(()=>testBody({board:{...board,tasks:[board.tasks[0],board.tasks[0]]}}));
 assert.throws(()=>validateAction('local.room',{op:'toString',projectId:'A',revision:'',body:{}}));
 assert.ok(assetPath('supervisor://app/team-room.js',__dirname));
});
test('two isolated clients, signed approval, scoped freshness, remote offline and no private data on branch',async t=>{
 const {a,b,remote}=await setup(t);await connect(a,b);
 await a.bind(0);await b.bind(1);
 await b.send(p=>{assert.match(p.text,/web role/);assert.doesNotMatch(p.text,/api role/);return true;});
 const newer=structuredClone(board);newer.tasks[1].scope='Use UTC clock';
 await b.call('propose',{author:'B',board:newer});await a.call('refresh');
 await assert.rejects(b.call('accept',{id:a.state.proposals[0].id}));
 await a.call('accept',{id:a.state.proposals[0].id});
 await a.send(p=>assert.match(p.text,/api role/));
 let count=0;await assert.rejects(b.send(()=>count++),/변경/);assert.equal(count,0);
 await b.call('refresh');await b.bind(1);await b.send(p=>assert.match(p.text,/Use UTC clock/));
 await b.call('inspect',{task:'web'});await b.call('report',{task:'web'});
 await a.call('refresh');assert.equal(a.state.reports[0].provider,'claude');
 const raw=await git(remote,['show','refs/heads/voruvi/team-v1:team.json']);
 assert.doesNotMatch(raw,/Private|PRIVATE KEY|bindings|practice|sessionId|secret/);
 const altered=JSON.parse(raw);altered.approved.value.board.goal='injected';
 assert.throws(()=>verify(altered,a.state.pin));
 assert.equal(await git(a.cwd,['status','--porcelain']),'');
 await git(b.cwd,['remote','remove','origin']);await assert.rejects(b.send(()=>count++));
 await b.call('unbind',{target:'one'});await b.send(p=>assert.equal(p.text,'Private request'));
});
test('lost update blocked for simultaneous publications and prior evidence expires',async t=>{
 const {a,b}=await setup(t);await connect(a,b);
 const v2={...board,why:'latest'};
 await a.call('save',{board:v2});
 await assert.rejects(b.call('propose',{author:'B',board:{...board,why:'stale'}}),/새로고침/);
 await b.call('refresh');assert.equal(b.state.version,2);
 await b.call('inspect',{task:'web'});assert.equal(b.state.tasks[1].evidence.current,true);
 await a.call('save',{board:{...v2,contract:'600s'}});await b.call('refresh');assert.equal(b.state.tasks[1].evidence.current,false);
});
test('private interview anchored to immutable evidence with feedback, retry and stale code guard',async t=>{
 const {a}=await setup(t);
 await a.bind(0,'workflow');await a.send(p=>assert.match(p.text,/UTC only/),true);
 await a.call('inspect',{task:'api'});const e=a.state.tasks[0].evidence;
 assert.equal(e.rows[0].pass,true);assert.match(e.history,/api.js/);
 await a.call('learn',{task:'api',head:e.head,role:'API',decision:'Use UTC',alternative:'local',proof:'test'});
 for(let i=0;i<4;i++)await a.call('answer',{task:'api',attempt:a.state.practice[0].id,text:'My private answer'});
 assert.equal(a.state.practice[0].answers.length,4);assert.equal(a.state.practice[0].question,'');
 assert.match(a.state.practice[0].answers[1].question,/api.js/);
 await fs.writeFile(path.join(a.cwd,'api.js'),'receivedAt');
 await a.call('read');assert.equal(a.state.tasks[0].evidence.current,false);
 await assert.rejects(a.call('report',{task:'api'}));await assert.rejects(a.call('inspect',{task:'api'}));
 await git(a.cwd,['commit','-am','Regress']);await a.call('inspect',{task:'api'});
 assert.equal(a.state.tasks[0].evidence.rows[0].pass,false);
});
test('recorded workflow facts and tracked symbols stay separate from literal results',async t=>{
 const {a}=await setup(t);
 await fs.writeFile(path.join(a.cwd,'api.js'),'export function measuredAt() { return 0; }');
 await git(a.cwd,['commit','-am','Add reading function']);
 await a.bind(0,'workflow');
 await a.send(()=>({id:'run1'}),true);
 a.host.view=()=>({plans:[{projectId:'A',id:'run1',version:1}],outcomes:{
  run1:{projectId:'A',execution:{completion:'FAILED',verification:'FAIL',changeScope:'UNKNOWN'}}}});
 await a.call('inspect',{task:'api'});const e=a.state.tasks[0].evidence;
 assert.equal(e.rows[0].pass,true);assert.equal(e.workflow.completion,'FAILED');
 assert.deepEqual(e.symbols,[{file:'api.js',name:'measuredAt',line:1}]);
 await a.call('learn',{task:'api',head:e.head,role:'API',decision:'UTC',alternative:'offsets',proof:'unit tests'});
 await a.call('answer',{task:'api',attempt:a.state.practice[0].id,text:'trade-off'});
 assert.match(a.state.practice[0].question,/measuredAt/);
 assert.equal(a.state.practice[0].workflow.verification,'FAIL');
});
test('an unpublished execution cannot bypass changed rules or let a foreign session bind',async t=>{
 const {a}=await setup(t);await a.bind(1);
 await assert.rejects(a.bind(1,'foreign-session'));
 await a.call('save',{board:{...board,rules:'new policy'}});
 let calls=0;
 await assert.rejects(a.send(()=>calls++));
 assert.equal(calls,0);
 await a.bind(1);
 await a.send(p=>{assert.match(p.text,/new policy/);calls++;});
 assert.equal(calls,1);
});
test('workspace before tasks, per-person invitations, isolated identities, real Git and stale links',async t=>{
 const {a,b,client,remote}=await setup(t,true);
 const c=await client('C');
 await a.call('workspace',{name:'수온 알림',lead:'형동'});
 assert.equal(a.state.tasks.length,0);
 await a.call('publish',{remote:a.remote});
 await assert.rejects(a.call('invite',{names:'민지\n민지'}),/표시 이름/);
 await a.call('invite',{names:'민지\n준호\n초대취소'});
 const [,bSlot,cSlot,revoked]=a.state.workspace.people;
 await a.call('cancelInvite',{id:revoked.id});
 await assert.rejects(b.call('redeem',{remote:b.remote,code:revoked.code}),/초대 코드/);
 await assert.rejects(b.call('connect',{remote:b.remote,pin:a.state.pin}),/초대 코드/);
 assert.equal((await b.call('preview',{remote:b.remote,code:bSlot.code})).display,'민지');
 await b.call('redeem',{remote:b.remote,code:bSlot.code});
 await assert.rejects(c.call('redeem',{remote:c.remote,code:bSlot.code}),/이미 사용/);
 assert.ok(!b.state.workspace.people.some(p=>p.code));
 await c.call('redeem',{remote:c.remote,code:cSlot.code});
 await a.call('refresh');assert.equal(a.state.workspace.people.filter(p=>p.joined).length,3);
 await assert.rejects(a.call('save',{board}),/요구사항/);
 await assert.rejects(a.send(()=>assert.fail()),/요구사항/);
 const specs={...board,requirements:[{id:'R1',description:'정확한 수온',acceptance:'오래된 값 구분'}],
  apis:[{id:'A1',method:'GET',path:'/status',request:'id',response:'200 FRESH or STALE'}],
  tasks:board.tasks.map((t,i)=>({...t,who:i?'민지':'형동',requirement:'R1',api:'A1'}))};
 await assert.rejects(a.call('save',{board:{...specs,apis:[]}}),/API/);
 await a.call('save',{board:{...specs,tasks:[]}});
 await assert.rejects(a.send(()=>assert.fail()),/연결/);
 await a.call('save',{board:specs});
 await assert.rejects(a.bind(1),/배정/);
 await assert.rejects(a.call('save',{board:{...specs,apis:[{...specs.apis[0],id:'new'}]}}),/연결한/);
 await assert.rejects(a.bind(0,'workflow'));
 await a.bind(0);await b.call('refresh');await b.bind(1);await a.call('refresh');
 const links=a.state.workspace.people.map(p=>p.links.map(l=>l.provider));
 assert.deepEqual(links,[['codex'],['claude'],[]]);
 await b.send(p=>{assert.match(p.text,/UTC only/);assert.doesNotMatch(p.text,/민지|준호|VOR1-/);});
 await b.call('inspect',{task:'web'});
 await assert.rejects(b.call('report',{task:'web'}));
 await b.call('contribute',{task:'web',work:'수온 상태 표시 및 경계값 검사'});
 await b.call('learn',{task:'web',head:b.state.tasks[1].evidence.head,role:'UI',decision:'Clock',alternative:'Cache',proof:'Tests',language:'en'});
 assert.match(b.state.practice[0].question,/what problem/);
 await b.call('answer',{task:'web',attempt:b.state.practice[0].id,text:'Tested alternative'});
 assert.match(b.state.practice[0].question,/web.js/);
 await a.call('refresh');assert.equal(a.state.reports[0].who,'민지');assert.equal(a.state.reports[0].api,'A1');
 const more={...specs,requirements:[...specs.requirements,{...specs.requirements[0],id:'R2'}],apis:[...specs.apis,{...specs.apis[0],id:'A2',path:'/v2'}]};
 await b.call('propose',{author:'fake',board:more});await a.call('refresh');
 assert.equal(a.state.proposals[0].author,'민지');await a.call('accept',{id:a.state.proposals[0].id});await assert.rejects(b.send(()=>assert.fail()),/변경/);
 await b.call('refresh');await b.call('unbind',{target:'one'});await a.call('refresh');
 assert.equal(a.state.workspace.people[1].links.length,0);
 const raw=await git(remote,['show','refs/heads/voruvi/team-v1:team.json']);
 assert.doesNotMatch(raw,/VOR1-|PRIVATE KEY|sessionId|Private request|bindings/);
 const fake=JSON.parse(raw);fake.workspace.value.lead='fake';assert.throws(()=>verify(fake,a.state.pin));
});
