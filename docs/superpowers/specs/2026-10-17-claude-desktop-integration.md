# Claude Design Desktop Integration — settled implementation specification

User authority: the pasted Desktop UI request and local AI_Supervisor_Desktop_Design_Integration_Handoff.md. Original archive SHA2565c2c4e6fd3134e96dd8f61f8d936061d711c7be318fbbf09b72b1e463190c4bc,56 files/18 boards; immutable private reference at /home/hyeongdong/src/design-references/ai-supervisor-5c2c4e6f. No original ZIP/PNG/DC source is copied into the repository or uploaded.

## Platform ruling
No Desktop Shell exists. Use ONE Electron shell with sandboxed/context-isolated renderer, vanilla HTML/CSS/JS consistent with the existing frontend, private typed IPC and a bundled Python stdlib engine. Electron/Python are product resources: no end-user WSL/Node/Python/Git/Docker/manual server setup. Original Linux Company server cannot import on native Windows because promotion.py imports fcntl. Existing Knowledge Gateway/bootstrap/ingest(auto_promote=False) has passed an actual native Windows source probe. Do not replace fcntl or weaken Linux execution security. Native Company execution stays unsupported. Existing Company HTTP contracts may be used by an explicitly labelled, isolated development Fixture connection, with no operational server/credentials.

## Native functional scope
Default local personal workspace opens with no account/Agent/project setup. It is the current OS profile's local data, NOT an authenticated remote Company Principal or paid membership. Existing Knowledge Gateway creates the built-in Second Brain, ingests explicitly selected UTF8 reference files without automatic promotion, returns source/candidate identity/hash/provenance, searches and reads its own workspace. Raw receipts are source provenance, NEVER trusted execution Evidence/Review/Gate PASS. Draft editing and exact text restoration are local app state; plan preview reuses existing structure_request, is NOT a canonical Contract/Claim or cost prediction. Actual Company draft/approval/request/cancel/Task Evidence actions use existing authenticated API only in approved isolated development Fixture mode. Missing support is visibly disabled with reasons.

## Design
Read all source/*.dc.html plus images; do not ship DCLogic/sc-for/dc-import or sample data. System colors canvas#F6F7F8 sidebar#EEF0F2 surface#fff text#15181C ink#1B1F24 accent#3341A8 border#E2E5E8 strong#CDD2D7. Sidebar232/collapsed64, TopBar52, Drawer360/480,4px spacing, original typography/cards/tables/status shapes. Package licensed IBM Plex Sans KR/Mono fonts offline. Initial indigo design is settled; brand green decision deferred. 1440px screenshot comparison must report actual differences, especially truthful Empty/Unknown/Blocked data replacing source demo metrics.

## Renderer interface (owned by root)
window.aiSupervisor.invoke(action,payload={}) returns {ok:true,data} or {ok:false,error:{code,message,status,retryable}}. No credential/cookie/CSRF/absolute file path is returned to renderer. No generic URL/file/command IPC.

Actions and DTOs:
- app.status {} -> {version,mode,engine:{state,platform},workspace:{id,name},account:{status,label},capabilities:{local_knowledge,company,test_fixture,execution,billing,provider_connection},protection,development_fixture}
- app.preferences {} / app.preferences.save {sidebar_collapsed?,notifications?} -> preferences
- draft.load {} / draft.save {instruction,criteria,goal,priority,outputs,reference_ids} -> same plus saved_at. Local draft only.
- plan.preview {instruction,criteria} -> {criteria,contract_preview,execution_status:'BLOCKED',cost:'UNKNOWN',duration:'UNKNOWN'}; existing parser, no AI.
- files.pick {} -> {files:[{selection_id,name,size_bytes}]} (native dialog). files dropped bridge selectDroppedFiles(File[]) returns same after native validation.
- knowledge.import {selection_ids,consent:true} -> {sources:[{source_id,original_name,content_hash,source_type,size_bytes,candidates,status:'RAW',verification:'NOT_RUN'}]}; no autopromotion
- knowledge.list {} / knowledge.search {query} -> {sources,candidates,notes,workspace_id}
- knowledge.read {source_id} -> {source,content,integrity:'CURRENT'|'STALE',candidate_status}; bounded content/hash check
- knowledge.export {source_id} -> {saved:boolean}; native Save dialog writes a labelled raw-source receipt, no trusted Evidence promotion
- auth.session {} -> {authenticated,session?,state}; auth.exchange {exchange_code}; auth.resync {}; auth.clear {}. Remote development connection only; cookie/CSRF remain in main process memory.
- company.projects {} -> original {projects}; company.project {project_id} -> original project context; company.task {project_id,task_id} -> original detail
- company.draft {project_id,body:{idempotency_key,expected_revision,instruction,criteria,target_commit,parent_task_id}}
- company.approve {project_id,task_id,body:{idempotency_key,expected_revision,max_micros,project_limit_micros}}
- company.request / company.cancel {project_id,task_id,body:{idempotency_key,expected_revision}}. Development Fixture only, existing backend Authority remains final.
- company.knowledge {project_id} -> original Gateway view (read); all unsupported managed/canonical mutations are disabled with reason, never mapped to native local data implicitly.

UI routing: Login, optional Onboarding, Dashboard, NewRequest, Requests/Run, Result, Knowledge, Billing, Settings. IA/Flows/Specs/Main/Plan/System/Sidebar/TopBar/States become implementation guidance/shared components, not fake product pages. Every visible control has a data-action and a real handler or disabled+reason. Navigation/tabs/filter/search/preferences/dialogs are real. Billing/email/Google/GitHub/SSO/provider purchase/review/promotion/update actions lacking contracts are transparently unavailable. Never show source example people/orgs/balances/Agents/results.

## Auth and trust
Historical401 stays NOT_REPRODUCED. Differentiate401 request-auth/security from403 authorization,503/unavailable and network unknown. Preserve drafts; explicit resync/review before resubmission; no automatic mutation retries. Exact body/envelope/scopes/project/session/commit/hash/version remain backend-owned. Main IPC validates sender frame and schemas, blocks navigation/new windows/remote content, keeps secrets private, and child engine accepts fixed methods/bounded JSON only. No real Provider LIVE, purchases, server modifications, OS service changes, upload, Push, protected adoption or baseline updates.
Keep SELF_INTEGRITY=TAMPERED, Task373 BLOCKED, Gate DENY, Isolation NOT_PROVEN, governed Review BLOCKED, LIVE0, Export/Push BLOCKED and T4 NOT_RUN. Native local receipts do not certify these canonical guarantees.

## Acceptance
At least one actual native desktop flow selects a synthetic test file via Windows GUI/IPC, existing Gateway records exact source/hash/Candidate without promotion, and same UI shows result/provenance after restart. Also exercise existing real Company backend through an isolated authenticated Fixture: draft/Contract/approval/safe deterministic Test/Task Evidence/GUI Gate DENY, no LIVE. Package/install/start/stop a Windows app with bundled engine and restricted PATH to demonstrate no CLI/WSL requirement for supported native features. Honest unsupported native execution remains blocked. Fresh regression, independent security review, per-screen visual comparison and action coverage are required; no static-only completion or production-ready claim.
