"use strict";
const {test}=require("node:test");
const assert=require("node:assert/strict");
const {verificationPresentation:present,reviewPrerequisites,connectionPresentation}=require("../../web_control_plane/static/app.js");
function record() {
 return {status:"NOT_VERIFIED",execution_state:"REVIEWING",execution_result:{status:"PASS"},
  budget_reservation:{status:"SETTLED",actual_micros:0},assurance:{
   test:{status:"PASS"},review:{status:"NOT_RUN",blockers:[{code:"BOUNDED_PROVIDER_CONTRACT_REQUIRED"}]},
   completion:{status:"BLOCKED"},budget:{settled:true}}};
}
test("Test PASS is separate from blocked Review and final completion",()=>{
 const result=present(record());assert.equal(result.test,"Passed");assert.equal(result.review,"Blocked · not run");
 assert.equal(result.completion,"Not complete");assert.match(result.next,/Independent Review is not complete/);
 assert.match(result.cost,/AI usage charge: \$0\.000000/);assert.match(result.cost,/Hosting \/ compute: unmeasured\. Total cost: unknown/);
});
test("old or missing projection cannot turn a recorded PASS into current assurance",()=>{
 const value=record();delete value.assurance;
 assert.equal(present(value).test,"Unknown");assert.equal(present(value).completion,"Not complete");
 value.status="STALE";assert.equal(present(value).test,"Historical");assert.match(present(value).next,/new version/);
});
test("unsettled or inconsistent billing is not shown as zero",()=>{
 for(const status of ["UNKNOWN","HELD"]) {
  const value=record();value.budget_reservation.status=status;assert.match(present(value).cost,/UNKNOWN \/ reservation retained/);
 }
 const value=record();value.assurance.budget.settled=false;assert.doesNotMatch(present(value).cost,/\$0/);
});
test("only server VERIFIED plus completion PASS presents completion as passed",()=>{
 const value=record();value.assurance.review.status="PASS";value.assurance.review.blockers=[];
 assert.equal(present(value).completion,"Not complete");assert.match(present(value).next,/settlement/);
 value.status="VERIFIED";assert.equal(present(value).completion,"Not complete");
 value.assurance.completion.status="PASS";assert.equal(present(value).completion,"Passed");
 assert.doesNotMatch(present(value).next,/Review is not complete/);
});
test("failed and ineligible evidence give correction guidance, not a success claim",()=>{
 const value=record();value.status="FAILED";value.assurance.test.status="FAIL";
 assert.equal(present(value).test,"Failed");assert.match(present(value).next,/Verification failed/);
 value.status="NOT_VERIFIED";value.assurance.test.status="INELIGIBLE";
 assert.equal(present(value).test,"Ineligible evidence");assert.match(present(value).next,/cannot be verified/);
});
test("Korean status copy does not rewrite criteria or the server's state",()=>{
 const value=record(), before=JSON.stringify(value), result=present(value,"ko");
 assert.equal(result.test,"통과");assert.equal(result.review,"차단 · 미실행");assert.equal(result.completion,"미완료");
 assert.match(result.cost,/전체 비용: 알 수 없음/);assert.equal(JSON.stringify(value),before);
});
test("Review prerequisites use only actual current server blockers, not a local cost decision",()=>{
 const value=record();value.assurance.freshness="CURRENT";
 const before=JSON.stringify(value), details=reviewPrerequisites(value);
 assert.equal(details.length,1);assert.match(details[0].action,/Reapproving the test budget cannot fix/);
 assert.equal(JSON.stringify(value),before);
 value.assurance.review.blockers=[];assert.deepEqual(reviewPrerequisites(value),[]);
});
test("stale or missing projection clears old Review prerequisites",()=>{
 const value=record();value.assurance.freshness="CURRENT";value.status="STALE";
 assert.deepEqual(reviewPrerequisites(value),[]);
 value.status="NOT_VERIFIED";value.assurance.freshness="NOT_APPROVED";assert.deepEqual(reviewPrerequisites(value),[]);
 delete value.assurance;assert.deepEqual(reviewPrerequisites(value),[]);
});
test("unknown prerequisites retain server text without inventing an approval route",()=>{
 const value=record();value.assurance.freshness="CURRENT";
 value.assurance.review.blockers=[{code:"NEW_SERVER_CONDITION",detail:"<script>not HTML</script>"},null,{}];
 const details=reviewPrerequisites(value);assert.equal(details.length,1);
 assert.equal(details[0].detail,"<script>not HTML</script>");assert.match(details[0].action,/Only the current server Gate/);
 assert.doesNotMatch(details[0].action,/click|approve/i);
});
test("prerequisite explanation supports Korean and bounds malformed server records",()=>{
 const value=record();value.assurance.freshness="CURRENT";
 value.assurance.review.blockers=Array.from({length:21},()=>({code:"GOVERNED_EXECUTION_CHAIN_REQUIRED",detail:"x".repeat(2100)}));
 const details=reviewPrerequisites(value,"ko");assert.equal(details.length,20);assert.equal(details[0].detail.length,2000);
 assert.match(details[0].action,/독립 생산자/);
 value.assurance.review.blockers={};assert.deepEqual(reviewPrerequisites(value),[]);
});
function connections(){return {scope:"CUSTOMER_PROJECT",options:[
 {provider:"codex",execution_cost_type:"CUSTOMER_SUBSCRIPTION",blocker:"COMMERCIAL_CLIENT_APPROVAL_NOT_VERIFIED"},
 {provider:"claude",execution_cost_type:"CUSTOMER_SUBSCRIPTION",blocker:"CUSTOMER_NATIVE_RUNTIME_AND_TERMS_NOT_VERIFIED"},
 {provider:"codex",execution_cost_type:"CUSTOMER_API",blocker:"CUSTOMER_CREDENTIAL_BINDING_AND_BOUNDED_COST_CONTRACT_REQUIRED"}]};}
test("management fee is not unlimited AI and API is not the default",()=>{
 const result=connectionPresentation(connections());assert.match(result.fee,/proposed.*not unlimited/);
 assert.match(result.policy,/platform-funded API billing is not the default/);
 assert.match(result.options[0].title,/Customer subscription/);assert.match(result.options[2].title,/metered usage/);
 assert.match(result.deterministic,/no AI calls/);assert.match(result.deterministic,/unmeasured/);
});
test("native Claude hosting is not presented as permission to offer Claude.ai login",()=>{
 const result=connectionPresentation(connections());assert.match(result.options[0].reason,/partner eligibility/);
 assert.match(result.options[1].reason,/No in-app Claude.ai login/);
 assert.match(result.options[2].reason,/customer's Provider account/);
});
test("catalog is not an execution grant or a maintenance cost account",()=>{
 const value=connections();value.options[0].connected=true;value.options[0].connect_available=true;
 assert.equal(connectionPresentation(value).options[0].state,"Blocked · not connected");
 value.scope="COMPANY_MAINTENANCE";assert.equal(connectionPresentation(value),null);
 assert.equal(connectionPresentation(null),null);
});
test("connection copy is bilingual, read-only and rejects unknown providers or cost types",()=>{
 const value=connections(),before=JSON.stringify(value),result=connectionPresentation(value,"ko");
 assert.match(result.fee,/19,900원/);assert.match(result.options[0].title,/고객 소유 구독/);
 assert.equal(JSON.stringify(value),before);
 value.options.push({provider:"<script>",execution_cost_type:"CUSTOMER_API"},
  {provider:"codex",execution_cost_type:"UNLIMITED_API"});
 assert.equal(connectionPresentation(value).options.length,3);
});
