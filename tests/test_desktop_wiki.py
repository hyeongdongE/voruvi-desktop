import copy
import unittest
from knowledge import schema, search
from knowledge.desktop_wiki import project_graph

def note(ident,title,body='',**extra):
    value=dict(candidateId=ident,noteId='note-'+ident,title=title,projectId='p',revision=1,revisionHash='hash-'+ident,lifecycle='CANDIDATE',knowledgeStatus='USER_PROVIDED',sources=[],provenanceValid=True,content=schema.render(schema.Note(dict(id='note-'+ident,title=title,type='concept',status='candidate',sources=[]),body)))
    value.update(extra)
    return value

class WikiTests(unittest.TestCase):
    def test_titles_and_only_explicit_links_and_source_edges(self):
        rows=[note('a','API rules','See [[Test convention]].',sources=['desktop-user-input:one']),note('b','Test convention'),note('c','Similar API title')]
        before=copy.deepcopy(rows);g=project_graph(rows,'p')
        self.assertEqual([n['title'] for n in g['nodes'] if n['kind']=='knowledge'],['API rules','Similar API title','Test convention'])
        self.assertEqual(sorted(e['kind'] for e in g['edges']),['cites','references'])
        self.assertTrue(all(e['basis'] for e in g['edges']))
        self.assertEqual(rows,before)
    def test_scope_invalid_provenance_and_code_examples_do_not_fabricate_edges(self):
        rows=[note('a','A','```md\n[[B]]\n```\n`[[B]]`'),note('b','B'),note('other','SECRET',projectId='other'),note('bad','Bad','[[B]]',sources=['evidence:unverified'],provenanceValid=False)]
        g=project_graph(rows,'p');self.assertEqual(g['edges'],[])
        self.assertNotIn('SECRET',str(g));self.assertEqual(g['health']['invalidProvenance'],1)
    def test_duplicate_title_links_are_ambiguous_not_guessed(self):
        g=project_graph([note('a','A','[[same]] [[missing]]'),note('b','same'),note('c','same')],'p')
        self.assertEqual(g['edges'],[]);self.assertEqual(g['health']['ambiguousLinks'],1);self.assertEqual(g['health']['missingLinks'],1)
    def test_revision_relationship_requires_recorded_context_not_similar_titles(self):
        rows=[note('a','Rules',contextKey='same',revision=1,lifecycle='SUPERSEDED'),note('b','Rules',contextKey='same',revision=2),note('c','Rules',revision=3)]
        g=project_graph(rows,'p');self.assertEqual(len(g['edges']),1);self.assertEqual(g['edges'][0]['kind'],'revisionOf')
    def test_bounded_graph_search_and_focus_keep_metadata_and_valid_endpoints(self):
        rows=[note(str(n),'Rule '+str(n),'[[Rule 1]]' if n else '') for n in range(12)]
        g=project_graph(rows,'p',limit=4);self.assertLessEqual(len(g['catalog']),4);self.assertTrue(g['catalogTruncated']);self.assertTrue(g['truncated']);self.assertLessEqual(len(g['nodes']),4)
        ids={n['id'] for n in g['nodes']};self.assertTrue(all(e['source'] in ids and e['target'] in ids for e in g['edges']))
        h=project_graph(rows,'p',query='Rule 11');self.assertIn('Rule 11',[n['title'] for n in h['nodes']])
        self.assertNotIn('content',h['nodes'][0]);self.assertIn('raw/',h['architecture']['raw']);self.assertIn('wiki/index.md',h['architecture']['index'])
        with self.assertRaises(ValueError):project_graph(rows,'p',limit=True)
    def test_catalog_prioritizes_saved_order_before_the_limit_and_searches_full_content(self):
        rows=[note('a','Alphabetical first',savedAt='2026-11-20T08:00:00+00:00'),
              note('z','Recent note','A long introduction. '*25+'Unique detail near the end.',savedAt='2026-11-24T08:00:00+00:00'),
              note('foreign','Other project','Unique detail near the end.',projectId='other',savedAt='2026-11-25T08:00:00+00:00')]
        self.assertEqual([n['candidateId'] for n in project_graph(rows,'p',limit=1)['catalog']],['z'])
        result=project_graph(rows,'p',query='Unique detail near the end.')
        self.assertEqual([n['candidateId'] for n in result['catalog']],['z'])
        self.assertNotIn('content',result['catalog'][0])
    def test_search_index_matches_existing_ranking_and_updates_without_stale_hits(self):
        docs={'a':'API response convention','b':'API 오류 응답과 검증 규칙','c':'Document style preference'}
        idx=search.SearchIndex()
        for q in ['API response','오류 응답','style','unmatched']:
            self.assertEqual(idx.rank(q,docs,limit=10),search.rank(q,docs,limit=10))
        docs['a']='Different topic';docs.pop('b')
        self.assertEqual(idx.rank('API response',docs),search.rank('API response',docs))
        self.assertEqual(idx.rank('API response',docs),[])

class IndexRegressionTests(unittest.TestCase):
    def test_repeated_search_only_tokenizes_query_and_invalidates_changed_text(self):
        from unittest.mock import patch
        idx=search.SearchIndex();docs={'a':'API response rules','b':'테스트 검증 규칙'}
        idx.rank('API',docs)
        original=search.tokenize
        with patch.object(search,'tokenize',wraps=original) as tokenize:
            idx.rank('API',docs)
            self.assertEqual(tokenize.call_count,1)
            docs['a']='New code convention';idx.rank('API',docs)
            self.assertEqual(tokenize.call_count,3)
    def test_index_matches_legacy_ranking_for_varied_corpora_and_thresholds(self):
        import random
        rng=random.Random(73);words=['API','response','검증','코드','문서','규칙','scope','test','error']
        idx=search.SearchIndex()
        for _ in range(20):
            docs={str(n):' '.join(rng.choices(words,k=rng.randrange(1,12))) for n in range(30)}
            for threshold in [0,0.1,0.4]:
                query=' '.join(rng.choices(words,k=3))
                self.assertEqual(idx.rank(query,docs,limit=30,min_score=threshold),search.rank(query,docs,limit=30,min_score=threshold))

if __name__=='__main__':unittest.main()
