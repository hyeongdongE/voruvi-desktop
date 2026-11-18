"""Local Trusted persistence stays in the existing profile ledger."""
import tempfile
import unittest
from pathlib import Path
from desktop_engine.service import DesktopEngine, EngineError

class LocalStateTests(unittest.TestCase):
    def test_optional_schedules_are_strict_and_survive_sqlite_reopen(self):
        schedule=dict(consent=dict(version=1,at='2026-11-18T00:01:00Z'),schemaVersion=1,id='schedule-test',revision=1,projectId='p',workflowId='w',quoteId='q',stamp='a'*64,grantId='g',sourcePlanId='source',permission='PROJECT_AUTO',rule='DAILY',time='09:00',weekday=None,timeZone='Asia/Seoul',maxRuns=5,executionLimits=dict(maxProviderRequests=2,maxRework=1),attempts=0,createdAt='2026-11-18T00:00:00Z',expiresAt='2026-12-18T00:00:00Z',nextRunAt='2026-11-19T00:00:00Z',state='ACTIVE',reason='',occurrence=None,history=[])
        value=dict(projects=[],sessions=[],worktrees=[],schedules=[schedule])
        self.engine.dispatch('local.state.write',dict(revision=0,value=value))
        self.assertEqual(DesktopEngine(self.path).dispatch('local.state.read',{})['value'],value)
        import copy
        policy=dict(version=1,files=[dict(path='data/orders.csv',schemaHash='b'*64)])
        archived={**schedule,'state':'ARCHIVED','archivedAt':'2026-11-18T00:02:00Z','reasonCode':'ARCHIVED','inputPolicy':policy,'ruleStamp':'c'*64}
        stored={**value,'schedules':[archived]}
        self.engine.dispatch('local.state.write',dict(revision=1,value=stored))
        self.assertEqual(DesktopEngine(self.path).dispatch('local.state.read',{})['value'],stored)
        invalid=[dict(state='ACTIVE'),dict(archivedAt=None),dict(ruleStamp='bad'),dict(reasonCode='UNKNOWN_RAW_ERROR'),dict(inputPolicy=dict(version=1,files=[dict(path='../private.csv',schemaHash='b'*64)])),dict(attempts=1,occurrence=dict(id='o',scheduledAt='2026-11-18T00:02:00Z',status='RUNNING',planId='run',reason=''))]
        for patch in invalid:
            with self.assertRaises(EngineError):self.engine.dispatch('local.state.write',dict(revision=2,value={**stored,'schedules':[{**copy.deepcopy(archived),**patch}]}))
        self.engine.dispatch('local.state.write',dict(revision=2,value=value))
        for patch in [dict(consent=True),dict(consent=dict(version=True,at='2026-11-18T00:01:00Z')),dict(consent=dict(version=1,at='2026-11-17T00:01:00Z')),dict(permission='FULL_ACCESS'),dict(rule='CRON'),dict(time='24:00'),dict(weekday=True),dict(maxRuns=True),dict(attempts=6),dict(stamp='bad'),dict(state='VERIFIED'),dict(executionLimits=dict(maxProviderRequests=2,maxRework=2)),dict(occurrence={'id':'invalid'}),dict(expiresAt='2027-12-01T00:00:00Z'),dict(createdAt='2026-11-18T00:00:00')]:
            with self.assertRaises(EngineError):self.engine.dispatch('local.state.write',dict(revision=3,value={**value,'schedules':[{**schedule,**patch}]}))
            self.assertEqual(self.engine.dispatch('local.state.read',{}),dict(revision=3,value=value))

    def test_optional_pr_followup_records_are_strict_and_survive_sqlite_reopen(self):
        watch=dict(version=1,id='pr-test',quoteId='q',projectId='p',workflowId='w',provider='codex',url='https://github.com/a/b/pull/1',head='a'*40,grantId='g',stamp='b'*64,allowedChanges=['answer.txt'],maxProviderRequests=1,maxRework=0,state='WATCHING',createdAt='2026-10-29T00:00:00Z',expiresAt='2026-10-30T00:00:00Z',checkedAt=None,reason='',remoteStatus='NOT_CHECKED',events=[],planId=None,preflight=None)
        value=dict(projects=[],sessions=[],worktrees=[],followups=[watch])
        self.engine.dispatch('local.state.write',dict(revision=0,value=value))
        self.assertEqual(DesktopEngine(self.path).dispatch('local.state.read',{})['value'],value)
        for patch in [dict(consent=True),dict(state='VERIFIED'),dict(url='https://evil.test'),dict(maxProviderRequests=True),dict(maxRework=2),dict(head='bad'),dict(events=[{'id':'bad'}]),dict(preflight={'status':'PASS'}),dict(allowedChanges=['../private'])]:
            with self.assertRaises(EngineError):self.engine.dispatch('local.state.write',dict(revision=1,value={**value,'followups':[{**watch,**patch}]}))
            self.assertEqual(self.engine.dispatch('local.state.read',{}),dict(revision=1,value=value))

    def test_optional_team_questions_and_handoff_receipts_survive_sqlite_reopen_without_promoting_knowledge(self):
        question={'id':'q1','fromTaskId':'ui','fromRunId':'ui-run','toTaskId':'api','toRunId':'api-run','question':'응답 필드는?','answer':'data와 error','status':'ANSWERED'}
        receipt={'runId':'ui-run','sources':[{'taskId':'api','runId':'api-run','resultHash':'recorded-hash','verification':'NOT_RUN'}]}
        value={'projects':[],'sessions':[],'worktrees':[], 'plans':[{'id':'plan','tasks':[{'id':'ui','handoff':receipt}],'collaboration':{'version':1,'questions':[question]}}]}
        self.engine.dispatch('local.state.write',{'revision':0,'value':value})
        reopened=DesktopEngine(self.path)
        self.assertEqual(reopened.dispatch('local.state.read',{})['value'],value)
        self.assertEqual(self.engine.dispatch('local.state.read',{})['revision'],1)

    def test_product_metadata_uses_existing_sqlite_and_survives_free_downgrade(self):
        value={'projects':[],'sessions':[],'worktrees':[], 'membership':{'kind':'DEVELOPMENT_PLUS','issuedAt':1000,'expiresAt':1209601000},'reusableRequests':[]}
        self.engine.dispatch('local.state.write',{'revision':0,'value':value})
        self.assertEqual(self.engine.dispatch('local.state.read',{})['value'],value)
        value['membership']={'kind':'FREE','endedAt':2000}
        self.engine.dispatch('local.state.write',{'revision':1,'value':value})
        self.assertEqual(self.engine.dispatch('local.state.read',{})['value'],value)

    def test_product_metadata_does_not_accept_paid_authority_or_arbitrary_top_level_state(self):
        for extra in [{'membership':{'kind':'PAID','token':'SECRET'}},{'reusableRequests':{}},{'reusableRequests':[{}]},{'paid':True}]:
            with self.assertRaises(EngineError):self.engine.dispatch('local.state.write',{'revision':0,'value':{'projects':[],'sessions':[],'worktrees':[],**extra}})
        self.assertEqual(self.engine.dispatch('local.state.read',{})['revision'],0)

    def test_workflow_reference_and_legacy_requests_survive_real_sqlite_reopen(self):
        legacy=dict(id='w0',projectId='p',name='old',text='request',executionMode='AUTO',sourcePlanId='plan',experimental=True,createdAt='2026-10-27T00:00:00Z')
        ref=dict(version=1,sourcePlanId='plan',contractHash='hash',versions={'package.json':'v1'},grantId='grant',provider='codex',commands=[['node','--test']])
        value=dict(projects=[],sessions=[],worktrees=[],reusableRequests=[legacy,{**legacy,'id':'w1','memoryReference':ref}])
        self.engine.dispatch('local.state.write',dict(revision=0,value=value))
        self.assertEqual(DesktopEngine(self.path).dispatch('local.state.read',{})['value'],value)

    def test_invalid_reference_is_rejected_atomically_without_paid_or_execution_authority(self):
        legacy=dict(id='w',projectId='p',name='old',text='request',executionMode='AUTO',sourcePlanId='plan',experimental=True,createdAt='2026-10-27T00:00:00Z')
        original=dict(projects=[],sessions=[],worktrees=[],reusableRequests=[legacy])
        self.engine.dispatch('local.state.write',dict(revision=0,value=original))
        ref=dict(version=1,sourcePlanId='plan',contractHash=None,versions={},grantId=None,provider=None,commands=[])
        for patch in [dict(consent=True),dict(version=True),dict(sourcePlanId='foreign'),dict(provider='other'),dict(commands=[['']]),dict(commands='node'),dict(versions=[]),dict(grantId=5)]:
            bad={**original,'reusableRequests':[{**legacy,'memoryReference':{**ref,**patch}}]}
            with self.assertRaises(EngineError):self.engine.dispatch('local.state.write',dict(revision=1,value=bad))
            self.assertEqual(self.engine.dispatch('local.state.read',{}),dict(revision=1,value=original))

    def test_optional_batch_records_survive_sqlite_reopen_without_payment_or_permission_changes(self):
        item = dict(id='item-a',projectId='project-a',workflowId='saved-a',name='check',provider='codex',stamp='a'*64,maxProviderRequests=2,maxRework=1,state='WAITING',planId=None,reason='')
        batch = dict(version=1,id='batch-a',quoteId='quote-a',state='RUNNING',createdAt='2026-10-28T00:00:00Z',maxProviderRequests=3,items=[item,{**item,'id':'item-b','projectId':'project-b'}])
        value = dict(projects=[],sessions=[],worktrees=[],batches=[batch])
        self.engine.dispatch('local.state.write',dict(revision=0,value=value))
        self.assertEqual(DesktopEngine(self.path).dispatch('local.state.read',{})['value'],value)
        for bad in [{**batch,'maxProviderRequests':True},{**batch,'consent':True},{**batch,'items':[item,item]},{**batch,'items':[{**item,'stamp':'bad'},batch['items'][1]]},{**batch,'state':'PAID'}]:
            with self.assertRaises(EngineError):
                self.engine.dispatch('local.state.write',dict(revision=1,value={**value,'batches':[bad]}))
            self.assertEqual(self.engine.dispatch('local.state.read',{})['value'],value)

    def setUp(self):
        self.folder=tempfile.TemporaryDirectory();self.addCleanup(self.folder.cleanup)
        self.path=Path(self.folder.name)/'profile';self.engine=DesktopEngine(self.path)
    def test_reopen_preserves_sessions_in_existing_ledger(self):
        original=self.engine.dispatch('app.status',{})
        first=self.engine.dispatch('local.state.read',{})
        self.assertEqual(first,{'revision':0,'value':{'projects':[],'sessions':[],'worktrees':[]}})
        value={'projects':[],'worktrees':[],'sessions':[{'id':'local-test','provider':'codex','messages':[{'role':'user','text':'한글 요청'}]}]}
        self.engine.dispatch('local.state.write',{'revision':0,'value':value})
        reopened=DesktopEngine(self.path)
        self.assertEqual(reopened.dispatch('local.state.read',{}),{'revision':1,'value':value})
        self.assertEqual(reopened.dispatch('app.status',{})['protection'],original['protection'])
        self.assertEqual([p.name for p in self.path.glob('*.sqlite3')],['knowledge.sqlite3'])
    def test_optional_request_presentation_preserves_both_prompt_and_original_request_on_reopen(self):
        prompt='[HOST_ASSIGNED_ROLE]\n자료 <script> 원문 보존'
        request='로그인 오류를 수정해 주세요.\n원래 요청'
        value={'projects':[],'worktrees':[],'sessions':[{'id':'local-test','provider':'codex','messages':[
            {'role':'user','text':'legacy request'},
            {'role':'user','text':prompt,'runId':'run','presentation':{'kind':'HOST_TASK','request':request,'planId':'plan','taskId':'task','version':1,'runId':'run'}}]}]}
        protection=self.engine.dispatch('app.status',{})['protection']
        self.engine.dispatch('local.state.write',{'revision':0,'value':value})
        reopened=DesktopEngine(self.path)
        saved=reopened.dispatch('local.state.read',{})['value']
        self.assertEqual(saved,value)
        self.assertEqual(saved['sessions'][0]['messages'][1]['text'],prompt)
        self.assertEqual(saved['sessions'][0]['messages'][1]['presentation']['request'],request)
        self.assertEqual(reopened.dispatch('app.status',{})['protection'],protection)

    def test_stale_writer_cannot_replace_newer_history(self):
        value={'projects':[],'sessions':[{'id':'newer'}],'worktrees':[]}
        self.engine.dispatch('local.state.write',{'revision':0,'value':value})
        with self.assertRaises(EngineError) as caught:
            self.engine.dispatch('local.state.write',{'revision':0,'value':{'projects':[],'sessions':[],'worktrees':[]}})
        self.assertEqual(caught.exception.code,'LOCAL_STATE_CONFLICT')
        self.assertEqual(self.engine.dispatch('local.state.read',{})['value'],value)
    def test_invalid_state_is_rejected_without_mutation(self):
        with self.assertRaises(EngineError):self.engine.dispatch('local.state.write',{'revision':0,'value':{'credential':'PRIVATE'}})
        self.assertEqual(self.engine.dispatch('local.state.read',{})['revision'],0)
