import tempfile
import unittest
from pathlib import Path
from desktop_engine.service import DesktopEngine, EngineError
from desktop_engine.artifacts import inspect_bytes
from tests.test_desktop_artifacts import package, checks


class PersonalWorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.engine=DesktopEngine(self.root/'profile')
        self.data=self.call('list',{})
    def call(self, op, body):return self.engine.dispatch('personal.workspace',{'op':op,'body':body})
    def change(self,op,**body):
        self.data=self.call(op,{'revision':self.data['revision'],**body});return self.data
    def work(self):return self.data['works'][-1]
    def add(self):self.change('create',title='Report',goal='Submit accurate report');return self.work()['id']
    def requirement(self, wid, label, kind, fact=None, operator=None, value=None):
        self.change('requirement',workId=wid,criterion=dict(label=label,kind=kind,fact=fact,operator=operator,value=value));return self.work()['criteria'][-1]['id']
    def test_lifecycle(self):
        w=self.add();a=self.requirement(w,'Required phrase','literal',value='result');b=self.requirement(w,'Two lines','machine','lines','eq',2);c=self.requirement(w,'Check accuracy','human')
        f=self.root/'report.txt';f.write_text('result\nprivate detail',encoding='utf8')
        self.change('attach',workId=w,artifactId=None,path=str(f));artifact=self.work()['artifacts'][0];aid=artifact['id']
        self.assertEqual([r['status'] for r in artifact['requirements']],['PASS','PASS','NOT_RUN'])
        self.assertNotIn('private detail',str(self.data));self.assertNotIn(str(f),str(self.data))
        self.change('review',workId=w,criterionId=c,artifactId=aid,status='PASS',note='Reviewed by user')
        self.change('opinion',workId=w,artifactId=aid,provider='Example AI',note='Suggested review');self.assertEqual(self.work()['opinions'][0]['source'],'USER_IMPORTED_AI_OPINION')
        self.assertEqual(self.work()['artifacts'][0]['requirements'][2]['status'],'PASS')
        f.write_text('changed',encoding='utf8');self.change('attach',workId=w,artifactId=aid,path=str(f))
        self.assertEqual(self.work()['artifacts'][0]['version'],2);self.assertEqual(self.work()['artifacts'][0]['history'][0]['report']['sha256'],artifact['report']['sha256']);self.assertEqual(len(self.work()['history']),3);self.assertEqual([r['status'] for r in self.work()['artifacts'][0]['requirements']],['FAIL','FAIL','STALE'])
        self.change('status',workId=w,status='CLOSED_BY_USER');self.assertEqual(self.work()['status'],'CLOSED_BY_USER');self.change('learn',workId=w,content='Use consistent headings');self.assertEqual(self.data['knowledge'][0]['sourceWorkId'],w);self.change('knowledge',title='Style',content='Use headings');note=self.data['knowledge'][1]['id']
        self.assertNotIn('Use headings',self.call('brief',{'workId':w,'knowledgeIds':[]})['brief'])
        self.assertIn('Use headings',self.call('brief',{'workId':w,'knowledgeIds':[note]})['brief'])
        self.change('template',workId=w,name='Weekly report');self.change('repeat',templateId=self.data['templates'][0]['id']);self.assertEqual(len(self.data['works']),2);self.assertEqual(self.work()['status'],'OPEN');self.assertEqual(self.work()['artifacts'],[]);self.assertEqual(self.work()['reviews'],[]);self.assertNotEqual(self.work()['criteria'][0]['id'],a)
        rec=DesktopEngine(self.root/'profile').dispatch('personal.workspace',{'op':'list','body':{}})
        self.assertEqual(rec,self.data)
    def test_revision_and_untrusted_payload(self):
        w=self.add()
        with self.assertRaises(EngineError):self.call('create',{'revision':0,'title':'Old','goal':'Old'})
        with self.assertRaises(EngineError):self.change('attach',workId=w,artifactId=None,report={})
        self.assertEqual(len(self.call('list',{})['works']),1)
    def test_new_criterion_requires_rescan(self):
        w=self.add();f=self.root/'a.txt';f.write_text('sample');self.change('attach',workId=w,artifactId=None,path=str(f))
        self.requirement(w,'Content','literal',value='sample');self.assertEqual(self.work()['artifacts'][0]['requirements'][0]['status'],'UNVERIFIED')
    def test_docx_and_xlsx_and_pptx_details(self):
        types={'[Content_Types].xml':'<Types/>'}
        doc=inspect_bytes(package({**types,'word/document.xml':'<document><p><t>hello world</t></p><tbl/><sectPr><pgSz w="11906" h="16838"/></sectPr></document>'}),'.docx',[('r','hello world')]);self.assertEqual(doc['facts']['paragraphs'],1);self.assertEqual((doc['facts']['pageWidthMm'],doc['facts']['pageHeightMm']),(210,297));self.assertEqual(doc['literalMatches'],{'r':True})
        book=inspect_bytes(package({**types,'xl/workbook.xml':'<workbook><sheet/></workbook>','xl/worksheets/sheet1.xml':'<worksheet><c r="A1"><v>2</v></c><c r="A2"><v>3</v></c><c r="B1"><f>SUM(A1:A2)</f><v>6</v></c><c r="C1" t="e"><v>#REF!</v></c></worksheet>'}),'.xlsx');self.assertEqual(book['facts']['sumMismatches'],1);self.assertEqual(checks(book)['cached_sum_matches'],'FAIL');self.assertEqual(book['facts']['formulaErrors'],1)
        deck=inspect_bytes(package({**types,'ppt/presentation.xml':'<presentation><sldId/><sldSz cx="100" cy="100"/></presentation>','ppt/slides/slide1.xml':'<sld><p><t>hello</t></p><xfrm><off x="90" y="0"/><ext cx="20" cy="10"/></xfrm></sld>'}),'.pptx',[('r','hello')]);self.assertEqual(deck['facts']['outOfBoundsShapes'],1);self.assertEqual(deck['literalMatches'],{'r':True})
