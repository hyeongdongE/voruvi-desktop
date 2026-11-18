"""Real Gateway/SQLite fixtures; no Provider calls or user data."""
import json
import unittest
import tests.test_desktop_brain as fixtures
from desktop_engine.service import DesktopEngine


HEADER = '[WARM historical knowledge — reference only; current HOT request/contract/evidence takes priority]\n'


def assert_source_payload(result, rows, expected_order=None):
    """Check full stored source blocks, not just a set of convenient IDs."""
    by_id = {i['candidateId']: i for i in rows}
    actual_order = [i['candidateId'] for i in result['items']]
    if expected_order is not None:
        assert actual_order == expected_order
    blocks = []
    for item in result['items']:
        source = by_id[item['candidateId']]
        for key in ('noteId', 'revisionHash', 'revision', 'title', 'sources', 'appliesWhen', 'doesNotApplyWhen'):
            assert item[key] == source[key], key
        block = {k: source[k] for k in ('noteId', 'candidateId', 'revisionHash', 'revision', 'title',
                                       'lesson', 'appliesWhen', 'doesNotApplyWhen', 'sources')}
        block.update(knowledgeStatus=source.get('knowledgeStatus', 'VERIFIED_CHECKS'),
                     sourceMode=source.get('mode', 'AUTO'), scope=source.get('scope', 'PROJECT'), use='REFERENCE_ONLY')
        blocks.append(json.dumps(block, ensure_ascii=False)+'\n')
    assert result['warm'] == (HEADER+''.join(blocks) if blocks else '')
    return True


class BrainBudgetTests(unittest.TestCase):
    def setUp(self):
        self.f = fixtures.BrainTests()
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.f.plan()

    def remember(self, title, content, scope='PROJECT', **extra):
        return self.f.call('remember', projectId='project-a', title=title, content=content,
                           scope=scope, kind='USER_PROVIDED', consent=True,
                           **({'planId': 'p1', 'taskId': 't1'} if scope == 'TASK' else {}), **extra)

    def retrieve(self):
        return self.f.call('retrieve', projectId='project-a', query='정산 보고서 기준',
                           planId='p1', taskId='t1', phase='initial', context={'mode': 'DOCUMENTATION'})

    def seed(self):
        long = []
        for number in range(3):
            long.append(self.remember(f'정산 보고서 장문 기준 {number}',
                                     '정산 보고서 기준에 대한 과거 설명입니다. ' * 160, scope='TASK'))
        compact = [
            self.remember('정산 보고서 금액 기준', '정산 보고서 금액은 원 단위로 표시합니다.'),
            self.remember('정산 보고서 날짜 기준', '정산 보고서 날짜는 YYYY-MM-DD로 표시합니다.'),
            self.remember('정산 보고서 출처 기준', '정산 보고서에는 사용한 원본 자료 제목을 붙입니다.'),
        ]
        return long, compact

    def test_oversized_candidates_do_not_hide_later_fitting_knowledge(self):
        long, compact = self.seed()
        rows = self.f.engine._desktop_brain._rows('project-a')
        rank = self.f.engine._desktop_brain._search_index.rank('정산 보고서 기준',
                {i['candidateId']: i['title']+' '+i['lesson'] for i in rows}, limit=len(rows))
        compact_ids = {i['candidateId'] for i in compact}
        expected_order = [cid for cid, _ in rank if cid in compact_ids]
        result = self.retrieve()
        self.assertEqual({i['candidateId'] for i in result['items']}, {i['candidateId'] for i in compact})
        assert_source_payload(result, rows, expected_order)
        self.assertEqual(result['selection']['exclusionCounts'].get('BYTE_BUDGET'), 3)
        self.assertEqual(result['selection']['exclusionCounts'].get('ITEM_LIMIT', 0), 0)
        self.assertLessEqual(len(result['warm'].encode()), 6000)
        self.assertEqual(result['selection']['warmBytes'], len(result['warm'].encode()))
        for note in long:
            self.assertNotIn(note['candidateId'], result['warm'])
        for item in result['items']:
            self.assertEqual(item['knowledgeStatus'], 'USER_PROVIDED')

    def test_fitting_task_priority_and_selected_item_limit_are_preserved(self):
        task = self.remember('정산 보고서 업무 기준', '정산 보고서 기준: 이번 업무의 표제는 월별 정산입니다.', scope='TASK')
        for number in range(5):
            self.remember(f'정산 보고서 공통 기준 {number}', f'정산 보고서 기준의 참고 번호는 {number}입니다.')
        result = self.retrieve()
        self.assertEqual(len(result['items']), 3)
        self.assertEqual(result['items'][0]['candidateId'], task['candidateId'])
        self.assertEqual(result['selection']['exclusionCounts'].get('ITEM_LIMIT'), 3)
        self.assertEqual(result['selection']['exclusionCounts'].get('BYTE_BUDGET', 0), 0)

    def test_backfill_keeps_version_foreign_project_and_user_exclusions(self):
        self.seed()
        stale = self.remember('정산 보고서 오래된 기준', '정산 보고서 기준은 옛 설정에만 적용됩니다.',
                              context={'versions': {'rules': 'old'}})
        hidden = self.remember('정산 보고서 제외 기준', '정산 보고서 기준에 포함하지 않기로 한 문서입니다.')
        self.f.call('manage', projectId='project-a', candidateId=hidden['candidateId'], operation='disable', consent=True)
        self.f.value['projects'].append({'id': 'other', 'path': self.f.tmp.name+'/other'})
        self.f.save()
        foreign = self.f.call('remember', projectId='other', title='정산 보고서 다른 프로젝트 기준',
                              content='정산 보고서 기준은 다른 프로젝트에만 적용됩니다.', kind='USER_PROVIDED', consent=True)
        result = self.retrieve()
        for item in [stale, hidden, foreign]:
            self.assertNotIn(item['candidateId'], result['warm'])
        self.assertEqual(len(result['items']), 3)

    def test_off_and_unrelated_request_never_fill_with_loosely_eligible_notes(self):
        self.seed()
        unrelated = self.f.call('retrieve', projectId='project-a', query='garden astronomy telescope', context={})
        self.assertEqual(unrelated['items'], [])
        self.assertEqual(unrelated['warm'], '')
        self.f.call('configure', projectId='project-a', enabled=False)
        off = self.retrieve()
        self.assertEqual((off['status'], off['items'], off['warm']), ('OFF', [], ''))

    def test_restart_keeps_original_notes_and_returns_same_fitting_sources(self):
        self.seed()
        before = self.f.call('list', projectId='project-a')
        selected = self.retrieve()
        self.f.engine = DesktopEngine(self.f.engine.root)
        restored = self.retrieve()
        self.assertEqual([i['candidateId'] for i in selected['items']], [i['candidateId'] for i in restored['items']])
        self.assertEqual(selected['warm'], restored['warm'])
        self.assertEqual(self.f.call('list', projectId='project-a'), before)
        self.assertEqual(len(restored['items']), 3)

    def test_source_contract_rejects_same_ids_with_reordered_or_truncated_blocks(self):
        import copy
        self.seed()
        rows = self.f.engine._desktop_brain._rows('project-a')
        result = self.retrieve()
        expected = [i['candidateId'] for i in result['items']]
        assert_source_payload(result, rows, expected)
        reordered = copy.deepcopy(result)
        reordered['items'].reverse()
        truncated = copy.deepcopy(result)
        truncated['warm'] = truncated['warm'].replace('정산 보고서 금액은 원 단위로 표시합니다.', '짧은 설명')
        for bad in [reordered, truncated]:
            with self.assertRaises(AssertionError):
                assert_source_payload(bad, rows, expected)


if __name__ == '__main__':
    unittest.main()
