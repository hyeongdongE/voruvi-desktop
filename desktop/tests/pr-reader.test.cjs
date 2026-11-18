const test=require('node:test'),assert=require('node:assert/strict');
const {parsePR,readPR,localIdentity}=require('../local-pr-reader.cjs');
const sha='a'.repeat(40),pr={number:7,state:'open',head:{sha,repo:{full_name:'owner/repo'}},base:{repo:{full_name:'owner/repo'}}};
test('PR links are fixed GitHub HTTPS paths; credential, query and traversal URLs are rejected',()=>{
 assert.deepEqual(parsePR('https://github.com/owner/repo/pull/7'),{owner:'owner',repo:'repo',number:7,url:'https://github.com/owner/repo/pull/7'});
 for(const url of ['https://evil.test/owner/repo/pull/7','http://github.com/owner/repo/pull/7','https://token@github.com/owner/repo/pull/7','https://github.com/owner/repo/pull/7?x=1','https://github.com/owner/repo/pull/../7','https://github.com/owner/repo/pull/0'])assert.throws(()=>parsePR(url));
});
test('reader uses only fixed GET API paths; current-head failures and latest review decisions are selected',async()=>{
 const calls=[],get=async endpoint=>{calls.push(endpoint);if(endpoint==='repos/owner/repo/pulls/7')return pr;
 if(endpoint.includes('/check-runs'))return {total_count:2,check_runs:[{id:1,head_sha:sha,name:'unit',status:'completed',conclusion:'failure',output:{summary:'check failed'}},{id:2,head_sha:sha,name:'pending',status:'in_progress',conclusion:null}]};
 if(endpoint.includes('/reviews?'))return [{id:10,state:'CHANGES_REQUESTED',commit_id:sha,user:{login:'sam'},body:'Fix it'},{id:11,state:'APPROVED',commit_id:sha,user:{login:'sam'}},{id:12,state:'CHANGES_REQUESTED',commit_id:sha,user:{login:'lee'},body:'Handle empty input'}];
 if(endpoint.includes('/comments?'))return [{id:20,pull_request_review_id:12,commit_id:sha,path:'src/a.cjs',body:'<script>untrusted</script>'}];throw Error(endpoint);};
 const s=await readPR(parsePR('https://github.com/owner/repo/pull/7'),{get});
 assert.equal(s.head,sha);assert.equal(s.events.length,2);assert.deepEqual(s.events.map(e=>e.kind),['CI_FAILURE','REVIEW_CHANGE']);assert.equal(s.events[1].id,'review:12');assert.match(s.events[1].text,/Handle empty input/);assert.match(s.events[1].text,/src\/a.cjs/);assert.equal(s.pending,true);assert.equal(calls.length,5);
});
test('truncated totals, duplicate non-failing IDs and invalid superseding approvals fail closed',async()=>{
 const ref=parsePR('https://github.com/owner/repo/pull/7'),success={id:1,head_sha:sha,name:'check',status:'completed',conclusion:'success'};
 for(const mode of ['truncated','duplicate','badApproval','badComment']){const get=async e=>e.endsWith('/pulls/7')?pr:e.includes('/check-runs')?{total_count:mode==='truncated'?200:mode==='duplicate'?2:1,check_runs:mode==='duplicate'?[success,success]:[success]}:e.includes('/reviews?')?mode==='badApproval'?[{id:11,state:'APPROVED',commit_id:'bad',user:{login:'sam'}}]:[]:mode==='badComment'?[{id:12,pull_request_review_id:11,path:'src/a.cjs',body:'fix',commit_id:'bad'}]:[];await assert.rejects(readPR(ref,{get}),undefined,mode);}
});
test('moving PR heads, malformed responses, pagination overflow and foreign fork heads fail closed',async()=>{
 for(const mode of ['moving','bad','overflow','fork']){let reads=0;const get=async endpoint=>{if(endpoint.endsWith('/pulls/7'))return mode==='fork'?{...pr,head:{sha,repo:{full_name:'fork/repo'}}}:++reads===2&&mode==='moving'?{...pr,head:{...pr.head,sha:'b'.repeat(40)}}:pr;if(endpoint.includes('/check-runs'))return mode==='bad'?{}:mode==='overflow'?{total_count:301,check_runs:Array.from({length:100},(_,i)=>({id:i,head_sha:sha,name:'check',status:'completed',conclusion:'success'}))}:{total_count:0,check_runs:[]};return [];};await assert.rejects(readPR(parsePR('https://github.com/owner/repo/pull/7'),{get}),undefined,mode);}
});
test('local identity requires matching clean origin and HEAD without checkout or network git operations',async()=>{
 const calls=[],r={git:async(cwd,args)=>{calls.push(args);if(args[0]==='remote')return 'git@github.com:owner/repo.git\n';if(args[0]==='rev-parse')return sha;return '';}};
 assert.equal((await localIdentity(r,'X',parsePR('https://github.com/owner/repo/pull/7'))).head,sha);assert.equal(calls.length,3);
 r.git=async()=> 'https://other.test/owner/repo';await assert.rejects(localIdentity(r,'X',parsePR('https://github.com/owner/repo/pull/7')));
});
test('malformed completion and commit identities fail closed; common provider and GitHub secrets are removed',async()=>{
 const ref=parsePR('https://github.com/owner/repo/pull/7');
 for(const invalid of ['conclusion','review']){const get=async e=>e.endsWith('/pulls/7')?pr:e.includes('/check-runs')?{total_count:1,check_runs:[{id:1,head_sha:sha,name:'check',status:'completed',conclusion:invalid==='conclusion'?null:'success'}]}:e.includes('/reviews?')?[{id:12,state:'CHANGES_REQUESTED',commit_id:invalid==='review'?'bad':sha,user:{login:'lee'}}]:[];await assert.rejects(readPR(ref,{get}));}
 const secrets=['ghp_abcdefghijklmnopqrstuvwxyz123456','github_pat_abcdefghijklmnopqrstuvwxyz123456','sk-secret123456','Bearer SECRET_TOKEN'];
 const get=async e=>e.endsWith('/pulls/7')?pr:e.includes('/check-runs')?{total_count:1,check_runs:[{id:1,head_sha:sha,name:'check',status:'completed',conclusion:'failure',output:{summary:secrets.join(' ')}}]}:[];
 const value=JSON.stringify(await readPR(ref,{get}));for(const secret of secrets)assert.equal(value.includes(secret),false,secret);
});
test('a scope check blocks an Agent commit even when file contents are all allowed',()=>{
 const {scopeChanges}=require('../local-verification-io.cjs'),before={head:'a'.repeat(40),files:[{path:'src/a.cjs',sha256:'old'}],changed:[]},after={head:'b'.repeat(40),files:[{path:'src/a.cjs',sha256:'new'}],changed:[]};const result=scopeChanges(before,after,['src/a.cjs']);assert.equal(result.status,'BLOCKED');assert.equal(result.code,'HEAD_CHANGED');
});
