(function(root){
  'use strict';
  const M=root.SupervisorModel;
  class SupervisorRuntime {
    constructor({invoke,changed,uuid,observe}) {
      this.invoke=invoke;this.changed=changed;this.uuid=uuid;this.state=M.initialState();this.state.startupPending=true;
      this.save=M.saveQueue(payload=>this.call('draft.save',payload));this.readSequence=0;this.projectSequence=0;this.selectedTaskId=null;this.authGeneration=0;this.planSequence=0;this.startSequence=0;this.pendingAttempt=null;
      if(observe)this.unobserve=observe(snapshot=>{if(['STARTING','FAILED','STOPPED','RUNNING'].includes(snapshot?.state)){this.state.status={...this.state.status,engine:snapshot};if(snapshot.state!=='RUNNING')this.invalidateRuntimeConsent();if(['FAILED','STOPPED'].includes(snapshot.state)){this.state.startupFailure=true;this.state.startupPending=false;}if(snapshot.state==='STARTING'){this.state.startupPending=true;this.state.startupFailure=false;}this.update();}});
    }
    update(){this.changed(this.state);}
    requireReady(){if(this.state.startupPending||this.state.startupFailure||this.state.status?.engine?.state!=='RUNNING')throw new Error('AI Supervisor 준비가 끝난 뒤 현재 작업을 다시 확인하세요.');}
    invalidateRuntimeConsent(){
      this.startSequence++;this.authGeneration++;this.projectSequence++;this.planSequence++;this.readSequence++;
      Object.assign(this.state,{operationReview:null,dialog:null,drawer:null,importConsent:false,context:null,detail:null,agentPlan:null,agentPlanBinding:null,agentReplacements:{},mutationReviewRequired:true});
      this.selectedTaskId=null;
    }
    dismissReview(){this.state.operationReview=null;if(this.state.dialog==='operation-review')this.state.dialog=null;this.update();}
    reviewBinding(action,budgets){
      const s=this.state,c=s.detail?.verification?.contract;
      return JSON.stringify({agentPlan:s.agentPlan?.plan_hash||null,action,project:s.projectId,task:s.detail?.task?.task_id||null,contract:c?.contract_hash||null,commit:c?.target_commit||null,projectRevision:s.context?.expected_revision,projectCommit:s.context?.target_commit,session:s.session,authGeneration:this.authGeneration,projectSequence:this.projectSequence,budgets,draft:action==='draft'?M.draftPayload(s.draft):null});
    }
    reviewOperation(action,budgets={}){
      this.requireReady();
      if(this.pendingAttempt)throw new Error('이전 요청의 처리 결과를 먼저 확인하세요.');
      if(!['draft','approve','request','cancel'].includes(action))throw new Error('지원하는 작업을 다시 선택하세요.');
      const permission=M.companyPermission(this.state,action);if(!permission.allowed)throw new Error(permission.reason);
      if(action==='draft')this.requireCurrentPlan();
      if(action==='approve'&&(Object.keys(budgets).sort().join()!=='max_micros,project_limit_micros'||Object.values(budgets).some(x=>!Number.isSafeInteger(x)||x<0)))throw new Error('이번 작업의 한도를 다시 확인하세요.');
      const limits={...budgets};
      this.state.operationReview={action,budgets:limits,binding:this.reviewBinding(action,limits),copy:{...root.SupervisorExperience.permissionReview(this.state,action,limits),authGeneration:this.authGeneration}};
      this.state.dialog='operation-review';this.update();
    }
    async confirmOperation(){
      this.requireReady();
      const review=this.state.operationReview;
      this.state.operationReview=null;this.state.dialog=null;
      if(!review)throw new Error('작업을 다시 선택하고 확인하세요.');
      if(review.recovery){if(review.binding!==this.recoveryBinding())throw new Error('복구 대상이나 로그인 상태가 변경되었어요. 다시 확인하세요.');return this.recoverOperation();}
      if(review.binding!==this.reviewBinding(review.action,review.budgets)){this.update();throw new Error('작업·버전·로그인 상태가 변경되었어요. 다시 확인하세요.');}
      this.update();return this.companyMutation(review.action,review.budgets);
    }
    async call(action,payload={},current=()=>true) {
      try {
        const result=await this.invoke(action,payload);
        if(!result?.ok){const error=new Error(result?.error?.message||'응답을 확인하지 못했습니다.');error.details=result?.error||{code:'INVALID_RESPONSE',status:0};throw error;}
        return result.data;
      } catch(error) {
        if(current()){this.dismissReview();M.applyError(this.state,error.details||{code:'NETWORK_UNKNOWN',status:0,message:error.message});this.update();}throw error;
      }
    }
    async start({preserveDraft=false}={}){
      if(this.hydrated)this.invalidateRuntimeConsent();
      const generation=++this.startSequence,current=()=>generation===this.startSequence;
      const read=async action=>{const data=await this.call(action,{},current);if(!current())throw new Error('Superseded startup');return data;};
      this.state.startupPending=true;this.state.startupFailure=false;this.update();
      try{
      this.state.status=await read('app.status');this.update();
      const deadline=Date.now()+20500;
      while(this.state.status?.engine?.state==='STARTING'&&Date.now()<deadline){await new Promise(resolve=>setTimeout(resolve,150));this.state.status=await read('app.status');this.update();}
      if(this.state.status?.engine?.state==='STARTING')this.state.status.engine={...this.state.status.engine,state:'FAILED',code:'GUI_READY_DEADLINE'};
      if(['FAILED','STOPPED'].includes(this.state.status?.engine?.state)){this.state.startupFailure=true;this.state.startupPending=false;this.update();return;}
      this.state.startupFailure=false;
      const jobs=[['app.preferences','preferences'],['draft.load','draft'],['knowledge.list','knowledge'],['auth.session','session']];
      const values=await Promise.allSettled(jobs.map(([action])=>read(action)));
      if(!current())return;
      const storageFailure=values.slice(0,3).find(v=>v.status==='rejected');if(storageFailure)throw storageFailure.reason;
      if(values[3].status==='rejected')this.state.session={authenticated:false,state:'AUTH_UNCONFIRMED'};
      values.forEach((result,i)=>{if(result.status==='fulfilled'){const key=jobs[i][1];if(key==='draft'){if(preserveDraft)return;const d=result.value;this.state.draft={...this.state.draft,...d,criteria:Array.isArray(d.criteria)?d.criteria.join('\n'):d.criteria||'',outputs:d.outputs||[],reference_ids:d.reference_ids||[]};this.state.savedAt=d.saved_at;}else this.state[key]=result.value;}});
      if(this.state.status?.capabilities?.operation_recovery){const saved=await read('operation.load');if(saved.attempt){this.pendingAttempt=saved.attempt;this.state.pendingOperation={status:saved.attempt.status,action:saved.attempt.action};}}
      if(this.state.status?.capabilities?.dynamic_agents)this.state.registry=await read('agents.list');
      if(this.state.status?.capabilities?.company&&this.state.session?.authenticated){const result=await read('company.projects');this.state.projects=result.projects||[];}
      this.hydrated=true;this.state.startupPending=false;this.update();
      }catch(error){if(!current())return;this.state.startupPending=false;this.state.startupFailure=true;this.update();throw error;}
    }
    async retryStartup(){await this.call('app.retry');this.state.error=null;return this.start({preserveDraft:!!this.hydrated});}
    async probeRuntime(){this.state.probeBusy=true;this.update();try{this.state.runtimeProbe=await this.call('runtime.probe');}finally{this.state.probeBusy=false;this.update();}}
    async showDiagnostics(){this.state.runtimeDiagnostics=await this.call('app.diagnostics');this.update();}
    async saveDraft(){const snapshot=M.draftPayload(this.state.draft);const result=await this.save(snapshot);this.state.savedAt=result.saved_at;this.update();return result;}
    async preview(){
      const d=M.draftPayload(this.state.draft),projectId=this.state.projectId,replacements={...this.state.agentReplacements};if(!d.instruction.trim())throw new Error('먼저 맡길 일을 적어주세요.');
      this.dismissReview();const sequence=++this.planSequence,binding=this.planBinding();
      this.state.agentPlan=null;this.state.agentPlanBinding=null;
      const preview=await this.call('plan.preview',{instruction:d.instruction,criteria:M.criteriaLines(d.criteria)});
      if(sequence!==this.planSequence||binding!==this.planBinding())return;
      let plan=preview.agent_plan||null;
      if(this.state.status?.capabilities?.company&&this.state.session?.authenticated&&this.state.projectId){
        const result=await this.call('company.plan',{project_id:projectId,body:{instruction:d.instruction,replacements}});plan=result.agent_plan;
      }
      if(sequence===this.planSequence&&binding===this.planBinding()){
        this.state.preview=preview;this.state.agentPlan=plan;this.state.agentPlanBinding=binding;this.update();
      }else if(sequence===this.planSequence){this.state.notice='요청이나 프로젝트 정보가 바뀌었어요. 작성한 요청 확인을 다시 눌러 주세요.';this.update();}
    }
    planBinding(){return JSON.stringify({draft:M.draftPayload(this.state.draft),project:this.state.projectId,revision:this.state.context?.expected_revision,auth:this.authGeneration,session:this.state.session,replacements:this.state.agentReplacements});}
    requireCurrentPlan(){
      if(this.state.status?.capabilities?.dynamic_agents&&(!this.state.agentPlan?.scope||this.state.agentPlanBinding!==this.planBinding()))throw new Error('요청과 AI 도우미 구성을 다시 확인해 주세요.');
    }
    invalidatePlan(){this.planSequence++;this.state.agentPlan=null;this.state.agentPlanBinding=null;this.state.agentReplacements={};this.dismissReview();}
    async replaceAgent(capability,agentId){this.dismissReview();this.state.agentReplacements={...this.state.agentReplacements,[capability]:agentId};return this.preview();}
    async preference(payload){this.state.preferences=await this.call('app.preferences.save',payload);this.update();}
    async refreshKnowledge(search=false){
      const sequence=++this.readSequence;
      const data=await this.call(search?'knowledge.search':'knowledge.list',search?{query:this.state.query}:{});
      if(sequence===this.readSequence){this.state.knowledge={sources:[],candidates:[],notes:[],...data};this.update();}
    }
    async pickFiles(){const result=await this.call('files.pick');this.offerFiles(result);}
    offerFiles(result){
      if(result?.files?.length){this.state.selectedFiles=result.files;this.state.importConsent=false;this.state.importResult=null;this.state.dialog='import';this.update();}
    }
    async importFiles(){
      this.requireReady();
      if(!this.state.importConsent)throw new Error('자료 저장에 동의해야 합니다.');
      if(!this.state.selectedFiles.length)throw new Error('먼저 자료를 선택하세요.');
      const result=await this.call('knowledge.import',{selection_ids:this.state.selectedFiles.map(f=>f.selection_id),consent:true});
      const errors=(result.errors||[]).map(({selection_id,name,code,message})=>({selection_id,name,code,message}));
      const savedCount=(result.sources||[]).length;
      if(errors.length){
        const failed=new Set(errors.map(error=>error.selection_id));
        this.state.selectedFiles=this.state.selectedFiles.filter(file=>failed.has(file.selection_id));
        this.state.importResult={savedCount,errors};this.state.dialog='import';
        this.state.notice=`Raw 출처 ${savedCount}건 저장 · ${errors.length}건 저장 실패. 실패한 자료만 직접 다시 시도하세요.`;
      }else{
        this.state.selectedFiles=[];this.state.importConsent=false;this.state.importResult=null;this.state.dialog=null;
        this.state.notice=`Raw 출처 ${savedCount}건을 기록했습니다. 검증 NOT_RUN · 자동 승격 없음`;
      }
      this.state.route='knowledge';this.state.knowledgeTab='sources';
      await this.refreshKnowledge();
    }
    async readSource(sourceId){
      const sequence=++this.readSequence;this.state.drawer=null;this.update();
      try {const result=await this.call('knowledge.read',{source_id:sourceId});if(sequence===this.readSequence){this.state.drawer={kind:'source',...result};this.state.drawerTab='info';this.update();}}catch { /* call displays persistent inline error; stale content stays removed. */ }
    }
    async refreshProjects(){const result=await this.call('company.projects');this.state.projects=result.projects||[];this.update();}
    async refreshCompany(){
      this.dismissReview();
      if(!this.state.status?.capabilities?.company)throw new Error('Company 개발 Fixture가 연결되어 있지 않습니다.');
      const projectId=this.state.projectId;
      const taskId=this.selectedTaskId??this.state.detail?.task?.task_id;
      const sequence=this.projectSequence;
      await this.refreshProjects();
      if(projectId&&projectId===this.state.projectId&&sequence===this.projectSequence){
        const read=this.selectProject(projectId),readSequence=this.projectSequence;
        await read;if(taskId&&readSequence===this.projectSequence)await this.openTask(taskId);
      }
    }
    closeTask(){this.dismissReview();this.selectedTaskId=null;this.projectSequence++;this.state.detail=null;this.state.drawer=null;this.update();}
    async selectProject(id){
      this.dismissReview();
      if(!id)return;
      const sequence=++this.projectSequence;
      this.invalidatePlan();this.selectedTaskId=null;this.state.projectId=Number(id);this.state.detail=null;this.state.context=null;this.state.drawer=null;this.update();
      const data=await this.call('company.project',{project_id:Number(id)});
      if(sequence===this.projectSequence){this.state.context=data;this.update();}
    }
    async openTask(id){
      this.dismissReview();
      if(!this.state.projectId)throw new Error('먼저 프로젝트를 선택하세요.');
      const sequence=++this.projectSequence;
      this.selectedTaskId=Number(id);this.state.detail=null;this.state.drawer=null;this.update();
      const data=await this.call('company.task',{project_id:this.state.projectId,task_id:Number(id)});
      if(sequence===this.projectSequence){if(Number(data.task?.task_id)!==Number(id))throw new Error('요청 식별자가 달라졌습니다. 현재 프로젝트를 다시 읽으세요.');this.state.detail=data;this.state.route='requests';this.state.requestTab='execution';this.update();}
    }
    async resync(){
      this.authGeneration++;this.invalidatePlan();
      this.state.session=await this.call('auth.resync');
      if(this.state.status?.capabilities?.company&&this.state.session.authenticated){
        const taskId=this.selectedTaskId??this.state.detail?.task?.task_id;
        await this.refreshProjects();
        if(this.state.projectId){await this.selectProject(this.state.projectId);if(taskId)await this.openTask(taskId);}
      }
      this.state.error=null;this.state.mutationReviewRequired=true;this.state.dialog='auth-review';this.update();
    }
    async exchange(code){
      this.authGeneration++;this.invalidatePlan();
      if(!code.trim())throw new Error('일회용 개발 교환 코드를 입력하세요.');
      this.state.session=await this.call('auth.exchange',{exchange_code:code});
      this.state.notice='개발 세션을 연결했습니다. 프로젝트의 현재 버전과 권한을 확인하세요.';
      await this.refreshProjects();this.state.route='requests';this.update();
    }
    async clearAuth(){
      this.authGeneration++;this.invalidatePlan();
      await this.call('auth.clear');this.state.session={authenticated:false};this.state.projects=[];this.state.context=null;this.state.detail=null;this.state.projectId=null;this.state.drawer=null;
      this.selectedTaskId=null;this.projectSequence++;
      this.state.mutationReviewRequired=true;this.state.notice='개발 연결을 로그아웃했습니다. 로컬 초안은 유지했습니다.';this.update();
    }
    operationOwner(){const s=this.state.session?.session||{};return {principal:s.principal?.principal_id||s.principal_id||'',company:s.company_id||'',session:s.company_session_id||''};}
    recoveryBinding(){return JSON.stringify({owner:this.operationOwner(),authenticated:this.state.session?.authenticated,auth:this.authGeneration,attempt:this.pendingAttempt});}
    reviewRecovery(){
      this.requireReady();
      const a=this.pendingAttempt;if(!a||this.state.busy)throw new Error('확인할 이전 요청이 없거나 처리 중이에요.');
      if(!this.state.session?.authenticated||JSON.stringify(a.owner)!==JSON.stringify(this.operationOwner()))throw new Error('이전 요청과 같은 계정·회사·작업 세션으로 로그인해야 해요.');
      const b=a.payload.body,copy=root.SupervisorExperience.permissionReview({projectId:a.payload.project_id,agentPlan:a.review_plan,context:{expected_revision:b.expected_revision,target_commit:b.target_commit},detail:{agent_plan:a.review_plan,task:{task_id:a.payload.task_id||b.parent_task_id},verification:{contract:{contract_hash:b.expected_revision,target_commit:a.copy.targetCommit}}},draft:{instruction:b.instruction||'',criteria:b.criteria||[]},session:{session:{principal:{principal_id:a.owner.principal}}}},a.action,{max_micros:b.max_micros,project_limit_micros:b.project_limit_micros});
      this.state.operationReview={recovery:true,binding:this.recoveryBinding(),copy:{...copy,title:a.status==='REFRESH_FAILED'?'처리된 요청의 현재 기록 확인':'응답을 잃은 이전 요청 확인',facts:[...copy.facts,['이번 복구 동작',a.status==='REFRESH_FAILED'?'처리는 응답으로 확인했어요. 같은 요청을 보내지 않고 현재 기록만 읽어요.':'원래 대상·버전·한도와 동일한 요청 식별자로 확인해요. 서버 기록이 없으면 이번 확인으로 최초 처리될 수 있어요. 변경된 계약은 서버에서 거절해요.']]}};
      this.state.dialog='operation-review';this.update();
    }
    async journal(attempt){if(this.state.status?.capabilities?.operation_recovery)await this.call(attempt?'operation.save':'operation.clear',attempt?{attempt}:{});}
    async finishAttempt(){await this.journal(null);this.pendingAttempt=null;this.state.pendingOperation=null;}
    async recoverOperation(){
      this.requireReady();
      const a=this.pendingAttempt;if(!a||!this.state.session?.authenticated||JSON.stringify(a.owner)!==JSON.stringify(this.operationOwner())||this.state.busy)throw new Error('이전 요청의 계정과 처리 상태를 다시 확인하세요.');
      return this.sendAttempt(a,{route:this.state.route,project:this.state.projectId,sequence:this.projectSequence,auth:this.authGeneration},true);
    }
    async sendAttempt(a,view,recovery=false){
      const s=this.state;s.busy=true;this.update();let result=a.result;
      try{
        if(a.status!=='REFRESH_FAILED'){
          try{result=await this.call(`company.${a.action}`,a.payload);}
          catch(error){
            // A missing response is not evidence that the server did not commit.
            if([400,401,403,404,422].includes(error.details?.status)||error.details?.status===409&&['CANONICAL_CONFLICT','COMMAND_NOT_APPLICABLE','AUTH_CONTEXT_CHANGED'].includes(error.details?.code)){await this.finishAttempt();throw error;}
            a.status='OUTCOME_UNKNOWN';s.pendingOperation={status:a.status,action:a.action};await this.journal(a);throw error;
          }
          if(!result||!Number.isSafeInteger(result.task_id)||result.task_id<1||a.action!=='draft'&&result.task_id!==a.payload.task_id)throw new Error('서버 처리 기록을 확인하지 못했어요. 이전 요청 확인을 사용하세요.');
          a.result={task_id:result.task_id||a.payload.task_id,receipt_id:result.receipt_id||null};a.status='REFRESH_FAILED';await this.journal(a);
        }
        const taskId=a.result?.task_id||a.payload.task_id;
        // Refresh the exact target without stealing the user's current navigation.
        if(taskId&&view.project===a.payload.project_id&&view.project===s.projectId&&view.sequence===this.projectSequence&&view.auth===this.authGeneration&&view.route===s.route){const data=await this.call('company.task',{project_id:a.payload.project_id,task_id:taskId});
          if(Number(data.task?.task_id)!==Number(taskId))throw new Error('처리 대상 기록을 확인하지 못했어요.');
          if(view.project===s.projectId&&view.sequence===this.projectSequence&&view.auth===this.authGeneration&&view.route===s.route){this.selectedTaskId=Number(taskId);s.detail=data;s.route='requests';s.requestTab='execution';}
        }
        await this.finishAttempt();s.notice=a.action==='draft'?'Company 초안을 생성했습니다. 승인과 실행은 별도입니다.':a.action==='approve'?'정확한 Contract와 한도를 승인했습니다. 실행은 시작하지 않았습니다.':a.action==='cancel'?'취소를 요청했습니다. 종료 Evidence는 서버 기록에서 확인하세요.':'격리 Test를 요청했습니다. Gate와 Review는 서버 판정을 확인하세요.';s.error=null;
      }catch(error){if(this.pendingAttempt)s.pendingOperation={status:a.status,action:a.action};throw error;}
      finally{s.busy=false;this.update();}
    }
    async companyMutation(action,budgets={}){
      this.requireReady();
      if(this.pendingAttempt)throw new Error('이전 요청의 처리 결과를 먼저 확인하세요.');
      const permission=M.companyPermission(this.state,action);if(!permission.allowed)throw new Error(permission.reason);
      if(action==='draft')this.requireCurrentPlan();
      const s=this.state,body={idempotency_key:`desktop_${this.uuid()}`};
      const taskId=s.detail?.task?.task_id;
      if(action==='draft')Object.assign(body,{expected_revision:s.context.expected_revision,instruction:s.draft.instruction,criteria:M.criteriaLines(s.draft.criteria),target_commit:s.context.target_commit,parent_task_id:taskId||null});
      if(action==='draft'&&s.agentPlan?.scope)Object.assign(body,{agent_plan_hash:s.agentPlan.plan_hash,agent_replacements:s.agentPlan.replacements});
      else if(action!=='draft'){body.expected_revision=s.detail.verification.contract.contract_hash;if(action==='approve'){
        if(!Number.isSafeInteger(budgets.max_micros)||budgets.max_micros<0||!Number.isSafeInteger(budgets.project_limit_micros)||budgets.project_limit_micros<0)throw new Error('한도는 0 이상의 정수 micros로 입력하세요.');Object.assign(body,budgets);
      }}
      const payload={project_id:s.projectId,body};if(action!=='draft')payload.task_id=taskId;
      const originalPlan=action==='draft'?s.agentPlan:s.detail?.agent_plan;const reviewPlan=originalPlan?{plan_hash:originalPlan.plan_hash,replacements:originalPlan.replacements||{},required_permissions:originalPlan.required_permissions,selected:originalPlan.selected.map(x=>({agent_id:x.agent_id,version:x.version,display_name:x.display_name,required_permissions:x.required_permissions||[]}))}:null;
      const a=JSON.parse(JSON.stringify({review_plan:reviewPlan,action,payload,owner:this.operationOwner(),copy:root.SupervisorExperience.permissionReview(s,action,budgets),status:'OUTCOME_UNKNOWN'}));
      const view={route:s.route,project:s.projectId,sequence:this.projectSequence,auth:this.authGeneration};const binding=this.reviewBinding(action,budgets);
      this.pendingAttempt=a;s.pendingOperation={status:a.status,action};s.busy=true;this.update();
      try{await this.journal(a);}catch(error){s.busy=false;this.update();throw error;}
      if(binding!==this.reviewBinding(action,budgets)){await this.finishAttempt();s.busy=false;this.update();throw new Error('작업·버전·로그인 상태가 변경되었어요. 다시 확인하세요.');}
      return this.sendAttempt(a,view);
    }
  }
  root.SupervisorRuntime=SupervisorRuntime;
})(globalThis);
