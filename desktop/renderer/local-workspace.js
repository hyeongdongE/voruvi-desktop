(function(root){
'use strict';
const I=root.SupervisorI18n,e=v=>root.SupervisorModel.escape(v);
const button=(action,label,disabled=false)=>`<button type="button" class="btn" data-action="${action}" data-testid="${action}" ${disabled?'disabled':''}>${I.text(label)}</button>`;
function dirty(s){const d=s.localEditor;return !!d&&d.text.replaceAll('\r\n','\n')!==d.original.replaceAll('\r\n','\n');}
function plan(s){return (s.local?.plans||[]).find(p=>p.id===(s.composition?.showPlan?s.composition.planId:s.local?.sessions.find(v=>v.id===s.localSessionId)?.planId));}
function sameTask(s,d){return !!d?.originPlanId&&plan(s)?.id===d.originPlanId&&s.localProjectId===d.projectId;}
function hasLocalCommands(p){const c=p?.checks?.contract;return !p?.followup&&c?.budget?.codex===0&&c?.budget?.claude===0&&c.criteria?.some(v=>v.kind==='command')&&!c.criteria.some(v=>v.kind==='review');}
function dialog(s){
 const d=s.localEditor;if(!d)return '';
 return I.html`<div class="dialog-backdrop"><section class="dialog workspace-editor" role="dialog" aria-modal="true" aria-labelledby="dialog-title">
 <div class="local-panel-heading"><h1 id="dialog-title">파일 편집</h1>${button('dialog-close','닫기',d.saving)}</div>
 <p class="workspace-path">${e(s.local?.projects?.find(p=>p.id===d.projectId)?.name||'')} / ${e(d.file)}</p>
 <details class="tech-record"><summary>저장 위치</summary><p class="workspace-path">${e(d.cwd)}</p></details>
 <p class="caption">저장 버튼을 눌러야 파일이 바뀌어요. AI에 전송하지 않으며 저장 전 사본을 보관해요.</p>
 <label for="workspace-editor-text">내가 수정한 내용 <span class="caption">Ctrl+S로 저장</span></label><textarea id="workspace-editor-text" data-workspace-editor="1" spellcheck="false" ${d.saving?'disabled':''} ${d.saved?'readonly':''}>${/^[\r\n]/.test(d.text)?'\n':''}${e(d.text)}</textarea>
 ${s.local?.editorState==='STOP_CONFIRMATION_PENDING'?I.html`<p role="status">저장 프로세스의 종료를 확인하고 있어요. 확인 전까지 새 실행과 검사를 시작하지 않아요.</p>`:''}
 ${d.error?`<p role="alert">${e(I.text(d.error))}</p>`:''}
 ${d.needsReopen?I.html`<p class="caption">내 수정은 위에 그대로 있어요. 현재 파일과 비교한 뒤 저장해 주세요.</p><div class="actions">${button('workspace-editor-recover','현재 파일과 비교')}${button('workspace-editor-copy',d.copied?'복사했어요':'내 수정 복사')}</div>`:''}
 ${d.comparisonText!==undefined?I.html`<section class="workspace-file-comparison" aria-label="파일 내용 비교"><h2>현재 디스크에 저장된 내용</h2><pre class="workspace-terminal-output">${e(d.comparisonText)}</pre><p class="caption">저장하면 위의 내 수정으로 바꿔요. 지금 파일은 복구 사본으로 남겨요.</p></section>`:''}
 ${d.refreshWarning?I.html`<p role="status">파일은 저장했어요. 목록과 검사 상태를 다시 불러오지 못했어요.</p><div class="actions">${button('workspace-editor-refresh','파일 상태 다시 확인',d.saving)}</div>`:''}
 ${d.backup?I.html`<details class="tech-record"><summary>저장 전 사본 보관됨</summary><p class="caption workspace-path">${e(d.backup)}</p></details>`:''}
 ${d.discard?I.html`<p role="alert">저장하지 않은 수정을 버릴까요?</p><div class="actions">${button('workspace-editor-keep','계속 편집')}${button('workspace-editor-discard','수정 버리기')}</div>`:I.html`<div class="actions">
 ${button('workspace-editor-save',d.saving?(d.saved?'상태 갱신 중':'저장 중'):'파일 저장',!dirty(s)||d.saving||d.saved||d.needsReopen)}
 ${d.saved&&sameTask(s,d)?button('workspace-editor-checks','검사 화면 열기',d.saving):''}${d.saved?button('workspace-editor-again','다시 편집',d.saving):''}
 ${button('workspace-editor-discard','작업으로 돌아가기',d.saving)}<span role="status" data-editor-status="1">${I.text(d.saved?(d.saving?'저장 완료 · 목록을 갱신하고 있어요.':'저장 완료 · 현재 파일은 다시 검사해야 해요.'):dirty(s)?'저장하지 않은 수정':'아직 수정하지 않았어요.')}</span></div>`}
 </section></div>`;
}
function terminal(s,p){
 const c=p?.checks,criteria=c?.contract?.criteria?.filter(v=>v.kind==='command')||[];
 if(!criteria.length)return I.html`<section class="workspace-terminal"><h3>검사 터미널</h3><p>이 작업에 승인된 검사 명령이 없어요.</p><p class="caption">작업 설정에서 검사 명령을 선택하면 실행과 결과를 여기에서 볼 수 있어요.</p>${p?button('verification-details','검증 화면 보기'):''}</section>`;
 const only=hasLocalCommands(p);
 const running=!c.stopped&&Object.values(c.tasks||{}).some(r=>r.phase!=='IDLE'||r.force),done=p.tasks.every(t=>s.local?.sessions?.some(v=>v.id===t.sessionId&&v.state==='COMPLETED'));
 const saving=['SAVING','STOP_CONFIRMATION_PENDING'].includes(s.local?.editorState);
 const failure=s.workspaceCheckError?.planId===p.id&&s.workspaceCheckError.version===p.version?s.workspaceCheckError.message:null;
 const reason=!only?'추가 AI 작업이 포함된 검사는 검증 화면에서 범위와 비용을 확인해 주세요.':!done?'작업이 끝나면 검사를 실행할 수 있어요.':saving?'파일 저장이 끝난 뒤 검사를 실행할 수 있어요.':'';
 return I.html`<section class="workspace-terminal"><h3>검사 터미널</h3><p class="caption">실행을 누르면 승인한 검사만 실행해요. 추가 AI 호출은 없어요.</p>
 <div class="actions">${button('workspace-check-run',c.stopped?'검사 다시 실행':'검사 실행',!only||!done||running||saving||s.workspaceCheckBusy)}${button('workspace-check-stop','검사 중단',!running||s.workspaceCheckBusy)}</div>
 ${failure?`<p role="alert">${e(failure)}</p>`:''}
 ${reason?`<p role="status">${I.text(reason)}</p>`:''}${!only?button('verification-details','검증 화면 보기'):''}
 ${criteria.map(q=>{
 const record=c.tasks?.[q.taskId],r=record?.current?.evidence?.find(ev=>ev.criterionId===q.id&&ev.evidenceType==='command')?.result;
 const pending=!!record&&(record.phase!=='IDLE'||record.force),stale=c.status==='STALE'||record?.status==='STALE';
 const freshness=root.SupervisorFinalReport?.currentStatus(r&&!r.error&&!r.aborted&&!r.timedOut&&r.exitCode===0?'PASS':'FAIL',s.localFreshness,p.id)||'PASS',sourceChecking=freshness==='CHECKING',sourceUnknown=freshness==='UNAVAILABLE';
 const history=!!r&&(c.stopped||pending||stale||sourceChecking||sourceUnknown||record?.status==='BLOCKED');
 const state=c.stopped?'STOP_REQUESTED':pending?'RUNNING':stale?'STALE':sourceChecking?'SOURCE_CHECKING':sourceUnknown?'SOURCE_UNKNOWN':!r?'NOT_RUN':r.aborted?'STOPPED':r.timedOut?'TIMED_OUT':r.error||r.exitCode===null||record?.status==='BLOCKED'?'UNKNOWN':r.exitCode===0?'PASS':'FAIL';
 const labels={SOURCE_CHECKING:'파일 상태 확인 중',SOURCE_UNKNOWN:'파일 상태 확인 필요',STOP_REQUESTED:'검사 중단 요청됨',RUNNING:'검사 중',STALE:'파일 변경 · 다시 검사해 주세요',NOT_RUN:'아직 실행하지 않았어요',STOPPED:'검사 중단됨',TIMED_OUT:'검사 시간 초과',UNKNOWN:'검사 결과 확인 필요',PASS:'검사 통과',FAIL:'검사 실패'};
 return I.html`<article><strong>${e(I.text(q.label))}</strong><p id="workspace-check-${e(encodeURIComponent(p.id))}/${e(encodeURIComponent(q.id))}" class="workspace-check-state" role="status" tabindex="-1" data-testid="workspace-check-status" data-check-task-id="${e(q.taskId)}" data-check-state="${state}">${e(I.text(labels[state]))}</p>
 ${sourceUnknown?button('local-freshness-refresh','파일 상태 다시 확인'):''}
 ${c.stopped?I.html`<p class="caption">새 검사는 시작하지 않아요. 아래에 이전 출력이 있으면 중단 전 기록이에요.</p>`:pending?I.html`<p class="caption">실행 결과는 검사가 끝나면 표시해요.</p>`:stale?I.html`<p class="caption">아래는 이전 파일의 결과예요. 현재 파일의 통과 여부는 아직 몰라요.</p>`:''}
 <details class="tech-record" data-command-details><summary>실행 명령</summary><code class="workspace-command">${e(q.argv.map(v=>JSON.stringify(v)).join(' '))}</code></details>
 ${r?I.html`<details class="tech-record" ${history?'data-check-history':''} ${!history&&state==='FAIL'?'open':''}><summary>${I.text(history?'이전 검사 출력 보기':'출력과 종료값 보기')}</summary><p>${I.text('종료값')} ${e(r.exitCode??'UNKNOWN')}</p><pre class="workspace-terminal-output">${e([r.stdout,r.stderr,r.error].filter(Boolean).join('\n')||I.text('출력 없음'))}</pre>${r.stdoutTruncated||r.stderrTruncated?`<p>${I.text('긴 출력의 일부만 표시해요.')}</p>`:''}</details>`:''}</article>`;
 }).join('')}<p class="caption">승인한 검사의 결과예요. 작업 전체가 올바르다는 보장은 아니에요.</p></section>`;
}
function wire(s,{call,render,refresh,git}){
 root.addEventListener?.('beforeunload',event=>{if(dirty(s)){event.preventDefault();event.returnValue='';}});
 async function refreshSaved(d){s.localFileReview=null;d.refreshWarning=false;try{await refresh();}catch(error){d.refreshWarning=true;if(s.localUiError===errorMessage(error.message))s.localUiError=null;}}
 function checkFailure(p,error){const message=errorMessage(error.message);s.workspaceCheckError={planId:p.id,version:p.version,message};if(s.localUiError===message)s.localUiError=null;}
 const handlers={
 'workspace-open-files':async()=>{s.localDetails=true;s.localDetailTab='files';render();await git();},
 'workspace-open-checks':node=>{if(node?.dataset?.value&&plan(s)?.id!==node.dataset.value)return;s.localDetails=true;s.localDetailTab='terminal';render();},
 'workspace-editor-open':async()=>{if(s.localEditor&&dirty(s)){s.dialog='local-editor';render();return;}const g=s.localGit;if(!g?.selectedFile)return;const d=await call('local.editor.open',{projectId:g.projectId,cwd:g.cwd,file:g.selectedFile});s.localEditor={...d,original:d.text,originPlanId:plan(s)?.id||null};s.dialog='local-editor';render();},
 'workspace-editor-again':async()=>{const old=s.localEditor;if(!old||old.saving||!old.saved)return;const d=await call('local.editor.open',{projectId:old.projectId,cwd:old.cwd,file:old.file});s.localEditor={...d,original:d.text,backup:old.backup,originPlanId:old.originPlanId};render();},
 'workspace-editor-recover':async()=>{const old=s.localEditor;if(!old||old.saving)return;try{const current=await call('local.editor.open',{projectId:old.projectId,cwd:old.cwd,file:old.file});if(s.localEditor!==old)return;if(s.localUiError===old.error)s.localUiError=null;s.localEditor={...current,original:current.text,text:old.text,comparisonText:current.text,originPlanId:old.originPlanId};}catch(error){if(s.localEditor!==old)return;old.error=errorMessage(error.message);old.needsReopen=true;if(s.localUiError===old.error)s.localUiError=null;}render();},
 'workspace-editor-copy':async()=>{const d=s.localEditor;if(!d||d.saving)return;await call('local.clipboard.write',{text:d.text});if(s.localEditor===d){d.copied=true;render();}},
 'workspace-editor-checks':()=>{const d=s.localEditor;if(!d?.saved||d.saving||!sameTask(s,d))return;s.localEditor=null;s.dialog=null;handlers['workspace-open-checks']();},
 'workspace-editor-refresh':async()=>{const d=s.localEditor;if(!d?.saved||d.saving)return;d.saving=true;render();try{await refreshSaved(d);}finally{d.saving=false;render();}},
 'workspace-editor-save':async()=>{const d=s.localEditor;if(!d||!dirty(s)||d.saving||d.saved||d.needsReopen)return;d.saving=true;d.error=null;render();try{
  const result=await call('local.editor.save',{ticketId:d.ticketId,text:d.text});d.original=d.text;d.saved=true;d.needsReopen=false;d.backup=result.backup;delete d.comparisonText;await refreshSaved(d);
 }catch(error){d.error=errorMessage(error.message);d.needsReopen=!['EDITOR_BUSY','EDITOR_TYPE'].includes(error.details?.code||error.code);if(s.localUiError===d.error)s.localUiError=null;}finally{d.saving=false;render();}},
 'workspace-editor-discard':()=>{if(s.localEditor?.saving)return;if(dirty(s)&&!s.localEditor.discard){s.localEditor.discard=true;render();return;}if(s.localUiError===s.localEditor?.error)s.localUiError=null;s.localEditor=null;s.dialog=null;render();},
 'workspace-editor-keep':()=>{s.localEditor.discard=false;render();},
 'workspace-check-run':async()=>{const p=plan(s);if(!p||s.workspaceCheckBusy)return;s.workspaceCheckBusy=true;s.workspaceCheckError=null;render();try{await call('local.verify.commands',{planId:p.id,version:p.version,consent:true});await refresh();}catch(error){checkFailure(p,error);}finally{s.workspaceCheckBusy=false;render();}},
 'workspace-check-stop':async()=>{const p=plan(s);if(!p||s.workspaceCheckBusy)return;s.workspaceCheckBusy=true;s.workspaceCheckError=null;render();try{await call('local.verify.stop',{planId:p.id,version:p.version});await refresh();}catch(error){checkFailure(p,error);}finally{s.workspaceCheckBusy=false;render();}}
 };
 return {handlers,input(node){if(node.dataset.workspaceEditor&&s.localEditor&&!s.localEditor.saved){const d=s.localEditor;d.text=node.value;d.copied=false;const save=root.document?.querySelector('[data-action=workspace-editor-save]'),status=root.document?.querySelector('[data-editor-status]');if(save)save.disabled=!dirty(s)||!!d.saving||!!d.saved||!!d.needsReopen;const copy=root.document?.querySelector('[data-action=workspace-editor-copy]');if(copy)copy.textContent=I.text('내 수정 복사');if(status)status.textContent=I.text(dirty(s)?'저장하지 않은 수정':'아직 수정하지 않았어요.');return true;}return false;}};
}
function errorMessage(message){for(const prefix of ['저장 도중 외부에서 파일이 바뀌었어요. 현재 파일에는 작성한 내용이 있을 수 있고 외부 변경본은 이곳에 보관했어요: ','저장하지 못했어요. 작성한 내용은 유지했어요. 임시 사본은 일부만 기록됐을 수 있어요: ','저장 결과를 확인하지 못했어요. 재시도 전에 현재 파일과 임시·복구 사본을 확인해 주세요: '])if(message.startsWith(prefix))return I.text(prefix)+message.slice(prefix.length);return I.text(message);}
root.SupervisorWorkspace=Object.freeze({dirty,dialog,terminal,wire,errorMessage,hasLocalCommands});
})(globalThis);
