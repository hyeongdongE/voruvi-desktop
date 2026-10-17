const {validateAction,BoundaryError}=require('./security.cjs');
class CompanyError extends Error{constructor(status,code,message){super(message);this.status=status;this.code=code;}}
async function readJSON(response){
 const limit=2*1024*1024;
 const invalid=()=>new CompanyError(502,'INVALID_RESPONSE','서버 응답 크기 또는 형식을 확인할 수 없습니다.');
 if(Number(response.headers.get('content-length'))>limit)throw invalid();
 let data;
 if(response.body?.getReader){
  const reader=response.body.getReader(),chunks=[];let size=0;
  try{while(true){const {done,value}=await reader.read();if(done)break;size+=value.byteLength;if(size>limit){await reader.cancel();throw invalid();}chunks.push(Buffer.from(value));}
   try{data=JSON.parse(Buffer.concat(chunks).toString('utf8'));}catch{throw invalid();}
  }finally{reader.releaseLock();}
 }else{data=await response.json();if(Buffer.byteLength(JSON.stringify(data))>limit)throw invalid();}
 const pending=[[data,0]];while(pending.length){const [value,depth]=pending.pop();if(depth>20)throw invalid();if(value&&typeof value==='object'){if(Object.keys(value).length>2000)throw invalid();for(const child of Object.values(value))pending.push([child,depth+1]);}}
 if(!data||typeof data!=='object'||Array.isArray(data))throw invalid();
 return data;
}
// Defense in depth for the explicit action response projections below. The
// credential value forms match knowledge.schema.scan_secrets; never echo them.
const credentialValues=[
 /\bsk-(?:(?:proj|svcacct|ant)-)?[A-Za-z0-9_-]{16,}/,
 /\bghp_[A-Za-z0-9]{20,}/,/\bgithub_pat_[A-Za-z0-9_]{20,}/,
 /\bAKIA[0-9A-Z]{16}\b/,/\bey[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}/,
 /-----BEGIN (?:RSA |EC |OPENSSH |PGP )?PRIVATE KEY-----/,
 /\b(?:password|passwd|secret|api[_-]?key|access[_-]?token|client[_-]?secret)\b\s*[:=]\s*['"]?[^\s'"#]{8,}/i,
];
function publicDTO(value){
 if(Array.isArray(value))return value.map(publicDTO);
 if(value&&typeof value==='object')return Object.fromEntries(Object.entries(value)
  .filter(([k])=>!/(?:csrf|cookie|token|password|secret|credential|authorization|apikey|privatekey|exchangecode)/i.test(k.replace(/[^a-z0-9]/gi,'')))
  .map(([k,v])=>[k,/^(?:artifact_refs?|source_path|vault_path|db_path|path|root|source_root)$/i.test(k)?(Array.isArray(v)?v.map(()=>'[비공개 경로]'):'[비공개 경로]'):publicDTO(v)]));
 if(typeof value==='string'&&credentialValues.some(pattern=>pattern.test(value)))return '[비공개 값]';
 if(typeof value==='string'&&(/^(?:[A-Za-z]:[\\/]|\\\\|\/(?!\/))/.test(value)))return '[비공개 경로]';
 if(typeof value==='string')return value.replace(/(?:_workspace\/|(?:\/home\/|\/srv\/|[A-Za-z]:[\\/]|\\\\))[^\s;"'<>]*/g,'[비공개 경로]');
 return value;
}
class CompanyClient{
 constructor({baseURL,fixtureId,fixtureMode=false,transport=fetch}){
  const u=new URL(baseURL);
  if(!fixtureMode||!fixtureId||u.protocol!=='http:'||u.hostname!=='127.0.0.1'||!u.port||u.username||u.password||u.search||u.hash||u.pathname!=='/')throw new BoundaryError('격리된 개발 Fixture만 연결할 수 있습니다.',403);
  this.base=u.origin;this.fixtureId=fixtureId;this.transport=transport;this.cookie=null;this.csrf=null;this.session=null;this.generation=0;
 }
 async identity(){
  let r;try{r=await this.transport(this.base+'/api/health',{method:'GET',redirect:'error',signal:AbortSignal.timeout(5000)});}catch{throw new CompanyError(0,'NETWORK_UNKNOWN','개발 연결 응답을 확인할 수 없습니다. 변경 요청은 전송하지 않았습니다.');}
  const body=await readJSON(r);if(r.status!==200||body.development_fixture_id!==this.fixtureId)throw new BoundaryError('Fixture 식별자가 일치하지 않습니다.',403);
 }
 async request(method,route,body){
  const generation=this.generation,cookieSnapshot=this.cookie,csrfSnapshot=this.csrf;
  await this.identity();if(generation!==this.generation)throw new CompanyError(409,'AUTH_CONTEXT_CHANGED','로그인 상태가 변경되어 요청을 보내지 않았습니다.');
  const headers={'Content-Type':'application/json','Origin':this.base};
  if(cookieSnapshot)headers.Cookie=cookieSnapshot;if(csrfSnapshot)headers['X-CSRF-Token']=csrfSnapshot;
  let r;try{r=await this.transport(this.base+route,{method,headers,body:body===undefined?undefined:JSON.stringify(body),redirect:'error',signal:AbortSignal.timeout(15000)});}
  catch{throw new CompanyError(0,'NETWORK_UNKNOWN','서버 응답을 확인하지 못했습니다. 변경 요청은 자동 재시도하지 않습니다.');}
  // Only the exact server cookie is held in the main process. Nothing is persisted.
  const cookie=r.headers.get('set-cookie');
  let data;try{data=await readJSON(r);}catch{throw new CompanyError(502,'INVALID_RESPONSE','서버 응답 형식을 확인할 수 없습니다.');}
  if(generation!==this.generation)throw new CompanyError(409,'AUTH_RESPONSE_STALE','로그인 상태가 변경되어 이전 응답을 적용하지 않았습니다. 처리 결과를 확인하세요.');
  const current=true;
  if(cookie){const m=/^aicp_operator=([A-Za-z0-9_.-]+);/.exec(cookie);if(m)this.cookie=m[0].slice(0,-1);}
  if(r.status<200||r.status>=300){
   if(r.status===401&&current){this.csrf=null;this.session=null;}
   const copy={401:'인증 또는 세션을 다시 확인해 주세요.',403:'이 작업에 대한 권한이 없습니다.',409:'현재 버전이 변경되었습니다. 다시 확인해 주세요.',503:'서버를 사용할 수 없습니다.'};
   throw new CompanyError(r.status,['CANONICAL_CONFLICT','COMMAND_NOT_APPLICABLE','COMMAND_OUTCOME_INDETERMINATE','COMMAND_PENDING'].includes(data.error)?data.error:'COMPANY_REQUEST_FAILED',copy[r.status]||'요청이 거절되었습니다.');
  }
  if(current&&data.csrf_token)this.csrf=data.csrf_token;
  if(current&&data.operator_session)this.session=data.operator_session;
  const {csrf_token,session_token,token,exchange_code,...publicData}=data;
  return publicDTO(publicData);
 }
 async invoke(action,payload={}){
  validateAction(action,payload);
  if(['auth.clear','auth.exchange','auth.resync'].includes(action))this.generation++;
  if(action==='auth.clear'){this.cookie=this.csrf=this.session=null;return {authenticated:false,state:'DISCONNECTED'};}
  if(action==='auth.exchange'){await this.request('POST','/api/auth/exchange',payload);return {authenticated:!!this.session,session:publicDTO(this.session),state:'AUTHENTICATED'};}
  if(action==='auth.session'){
   if(!this.cookie)return {authenticated:false,state:'AUTH_REQUIRED'};
   const d=await this.request('GET','/api/auth/session');this.session=d.operator_session||d.session||null;
   return {authenticated:!!this.session,session:publicDTO(this.session),state:this.session?'AUTHENTICATED':'AUTH_REQUIRED'};
  }
  if(action==='auth.resync'){await this.request('POST','/api/auth/csrf',{});return this.invoke('auth.session');}
  const root='/api/verification';const p=root+'/projects/'+payload.project_id;
  const t=p+'/tasks/'+payload.task_id;
  const routes={
   'company.projects':['GET',root], 'company.project':['GET',p], 'company.task':['GET',t],
   'company.agents':['GET',p+'/agents'],'company.plan':['POST',p+'/agent-plan'],
   'company.knowledge':['GET',p+'/knowledge'], 'company.draft':['POST',p+'/drafts'],
   'company.approve':['POST',t+'/approve'],'company.request':['POST',t+'/request'],'company.cancel':['POST',t+'/cancel'],
  };
  if(!routes[action])throw new BoundaryError();
  const data=await this.request(...routes[action],payload.body);
  const responseKeys={
   'company.projects':['projects'],
   'company.project':['project','tasks','target_commit','expected_revision','budget','execution_available','verification_profile','execution_blocker'],
   'company.task':['task','verification','runs','evidence','evidence_refs','result','timeline','knowledge','agent_plan'],
   'company.agents':['schema_version','agents','catalog_revision','publisher_signature','execution_kind','live_available'],'company.plan':['agent_plan'],
   'company.knowledge':['project','notes','managed_sources','tasks','context_usage','available','reason','status'],
   'company.draft':['ok','task_id','contract','canonical_state','receipt_id'],
   'company.approve':['ok','task_id','approval_ref','contract_hash','status','receipt_id'],
   'company.request':['ok','task_id','status','contract_hash','receipt_id'],
   'company.cancel':['ok','task_id','status','contract_hash','receipt_id'],
  };
  return Object.fromEntries(Object.entries(data).filter(([key])=>responseKeys[action].includes(key)));
 }
}
module.exports={CompanyClient,CompanyError,publicDTO,readJSON};
