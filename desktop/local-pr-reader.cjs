// Read-only GitHub integration. Remote text never supplies commands, scope or permission.
const {execFile}=require('node:child_process'),{promisify}=require('node:util');
const {resolveBinary,safeError}=require('./local-providers.cjs'),{hash}=require('./local-verification-io.cjs');
const exec=promisify(execFile),fail=message=>Object.assign(Error(message),{code:'PR_FOLLOWUP_ERROR',status:409});
const hex=v=>typeof v==='string'&&/^[a-f0-9]{40}$/.test(v);
function parsePR(value){
 if(typeof value!=='string'||!/^https:\/\/github\.com\/[A-Za-z0-9_-]+\/[A-Za-z0-9_.-]+\/pull\/[1-9]\d*$/.test(value))throw fail('https://github.com/소유자/저장소/pull/번호 형식으로 입력해 주세요.');
 const [,owner,repo]=new URL(value).pathname.split('/');
 // pathname: /owner/repo/pull/number
 const num=Number(value.split('/').at(-1));if(!Number.isSafeInteger(num)||repo==='.'||repo==='..')throw fail('PR 주소를 확인해 주세요.');
 return {owner,repo,number:num,url:value};
}
async function localIdentity(r,cwd,ref){
 const origin=(await r.git(cwd,['remote','get-url','origin'])).trim();
 const match=/^(?:https:\/\/github\.com\/|git@github\.com:)([A-Za-z0-9_-]+)\/([A-Za-z0-9_.-]+?)(?:\.git)?$/.exec(origin);
 if(!match||match[1].toLowerCase()!==ref.owner.toLowerCase()||match[2].toLowerCase()!==ref.repo.toLowerCase())throw fail('프로젝트의 origin과 PR 저장소가 같아야 해요. 자동으로 연결을 바꾸지 않아요.');
 const head=(await r.git(cwd,['rev-parse','HEAD'])).trim(),dirty=await r.git(cwd,['status','--porcelain=v1','-z','--untracked-files=all']);
 if(!hex(head)||dirty)throw fail('PR과 같은 커밋의 깨끗한 프로젝트가 필요해요. 기존 변경을 지우거나 체크아웃하지 않아요.');return {head};
}
async function githubGET(endpoint,{signal}={}){
 const binary=await resolveBinary('gh');if(!binary)throw fail('GitHub CLI(gh)를 설치하고 직접 로그인한 뒤 다시 확인해 주세요.');
 try{const {stdout}=await exec(binary,['api','--hostname','github.com','--method','GET','-H','Accept: application/vnd.github+json','-H','X-GitHub-Api-Version: 2022-11-28',endpoint],{windowsHide:true,timeout:20000,maxBuffer:2*1024*1024,signal});return JSON.parse(stdout);}
 catch(error){if(signal?.aborted)throw fail('PR 확인을 중단했어요.');throw fail('GitHub 읽기에 실패했어요. gh 로그인·저장소 접근 권한과 네트워크를 확인해 주세요. 자동으로 재로그인하지 않아요.');}
}
async function readPR(ref,{get=githubGET,signal}={}){
 const base=`repos/${ref.owner}/${ref.repo}`,endpoint=`${base}/pulls/${ref.number}`,read=e=>get(e,{signal}),first=await read(endpoint);
 const identity=p=>p&&p.number===ref.number&&p.state==='open'&&hex(p.head?.sha)&&p.head?.repo?.full_name?.toLowerCase()===`${ref.owner}/${ref.repo}`.toLowerCase()&&p.base?.repo?.full_name?.toLowerCase()===`${ref.owner}/${ref.repo}`.toLowerCase();
 if(!identity(first))throw fail('열린 동일 저장소 PR만 지원해요. 포크 PR이나 닫힌 PR은 자동 처리하지 않아요.');
 const head=first.head.sha;
 async function pages(path,checks=false){const all=[],ids=new Set();let total;for(let page=1;page<=3;page++){
  const data=await read(`${path}?per_page=100&page=${page}`),rows=checks?data?.check_runs:data;
  if(!Array.isArray(rows)||rows.length>100||checks&&(!Number.isSafeInteger(data.total_count)||data.total_count<rows.length||data.total_count>300))throw fail('GitHub 결과 전체를 확인하지 못했어요. 자동 수정을 시작하지 않아요.');
  if(checks){if(total===undefined)total=data.total_count;if(total!==data.total_count)throw fail('확인 중 검사 목록이 바뀌었어요.');}
  for(const row of rows){if(!Number.isSafeInteger(row?.id)||row.id<1||ids.has(row.id))throw fail('검사·리뷰 ID가 중복되거나 올바르지 않아요.');ids.add(row.id);}
  all.push(...rows);if(rows.length<100){if(checks&&all.length!==total)throw fail('검사 목록 전체를 받지 못했어요.');return all;}
 }throw fail('PR 검사·리뷰가 너무 많아 전체를 확인하지 못했어요. 범위를 직접 확인해 주세요.');}
 const checks=await pages(`${base}/commits/${head}/check-runs`,true),reviews=await pages(`${endpoint}/reviews`),comments=await pages(`${endpoint}/comments`);
 const last=await read(endpoint);if(!identity(last)||last.head.sha!==head)throw fail('확인 중 PR 커밋이 바뀌었어요. 최신 상태를 다시 준비해 주세요.');
 const text=v=>require('./company-client.cjs').publicDTO(safeError(typeof v==='string'?v:'')).slice(0,6000),events=[],ids=new Set();
 for(const c of checks){if(!Number.isSafeInteger(c.id)||typeof c.name!=='string'||c.head_sha!==head||!['queued','in_progress','completed','waiting','requested','pending'].includes(c.status)||c.status==='completed'&&!['success','failure','neutral','cancelled','skipped','timed_out','action_required','startup_failure','stale'].includes(c.conclusion))throw fail('검사의 커밋과 형식을 확인하지 못했어요.');
  if(c.status==='completed'&&['failure','timed_out','action_required','startup_failure','stale'].includes(c.conclusion)){const e={id:`check:${c.id}`,kind:'CI_FAILURE',text:text(c.name)+'\n'+text(c.output?.title)+'\n'+text(c.output?.summary)};e.digest=hash(JSON.stringify(e));if(ids.has(e.id))throw fail('검사 ID가 중복됐어요.');ids.add(e.id);events.push(e);}}
 const decisions=new Map();for(const v of reviews){if(!Number.isSafeInteger(v.id)||typeof v.user?.login!=='string'||!['APPROVED','CHANGES_REQUESTED','DISMISSED','COMMENTED','PENDING'].includes(v.state)||v.state!=='PENDING'&&!hex(v.commit_id))throw fail('리뷰 결과를 확인하지 못했어요.');if(v.state!=='COMMENTED'&&v.state!=='PENDING'){const prev=decisions.get(v.user.login);if(!prev||prev.id<v.id)decisions.set(v.user.login,v);}}
 for(const v of comments)if(!Number.isSafeInteger(v.id)||typeof v.path!=='string'||typeof v.body!=='string'||!Number.isSafeInteger(v.pull_request_review_id)||!hex(v.commit_id))throw fail('리뷰 댓글을 확인하지 못했어요.');
 for(const v of decisions.values())if(v.state==='CHANGES_REQUESTED'&&v.commit_id===head){const e={id:`review:${v.id}`,kind:'REVIEW_CHANGE',text:text(v.body)+'\n'+comments.filter(c=>c.pull_request_review_id===v.id&&c.commit_id===head).map(c=>text(c.path)+': '+text(c.body)).join('\n').slice(0,12000)};e.digest=hash(JSON.stringify(e));events.push(e);}
 if(events.length>50)throw fail('후속 요청이 너무 많아요. 자동 수정 범위를 먼저 좁혀 주세요.');
 return {head,events,pending:checks.some(c=>c.status!=='completed'),checkedAt:new Date().toISOString(),coverage:'CHECK_RUNS_AND_CHANGE_REVIEWS',remoteStatus:events.length?'ACTION_NEEDED':checks.length&&!checks.some(c=>c.status!=='completed')?'NO_ACTIONABLE_EVENTS':'WAITING'};
}
module.exports={parsePR,localIdentity,readPR};
