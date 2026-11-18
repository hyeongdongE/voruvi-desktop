"""Real isolated SQLite and file import; no model, credentials, or customer data."""
import csv
import io
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

try:
    from personal_tools.store import ToolStore, ToolError
except ImportError:
    ToolStore = None
    ToolError = ValueError


class PersonalToolsTests(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(ToolStore, 'The shared structured tool engine is not implemented')
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.store = ToolStore(self.root)

    def make(self, headers=None, rows=None, title='개인 자료'):
        headers = headers or ['이름', '분류', '수량']
        rows = rows if rows is not None else [['책', '서재', '2'], ['컵', '주방', '3']]
        stream = io.StringIO(newline='')
        writer = csv.writer(stream)
        writer.writerow(headers)
        writer.writerows(rows)
        data = stream.getvalue().encode('utf-8-sig')
        preview = self.store.preview(title + '.csv', data)
        tool = self.store.create(preview['token'], title, 'create-' + preview['token'])
        return tool, data

    def field(self, tool, label):
        return next(f for f in tool['definition']['fields'] if f['label'] == label)['id']

    def plan(self, tool, ops, request='합성 변경 명세, 모델 실행 아님'):
        return self.store.preview_change(tool['id'], request, ops, tool['revision'], tool['epoch'])

    def apply(self, tool, ops, op='apply'):
        plan = self.plan(tool, ops)
        return self.store.apply_change(tool['id'], plan['token'], op)

    def test_csv_full_source_and_restart(self):
        tool, data = self.make(['이름', '전화번호', '우편번호', '혼합'], [['가', '01000112233', '00123', '1'], ['', '', '', '잘못된 날짜'], ['가', '01000112233', '00123', '1']])
        exported = self.store.export(tool['id'])
        self.assertEqual(len(exported['rows']), 3)
        self.assertEqual(exported['source']['sha256'], __import__('hashlib').sha256(data).hexdigest())
        self.assertEqual(self.store.source_bytes(tool['id']), data)
        self.assertEqual([r['values'] for r in ToolStore(self.root).export(tool['id'])['rows']], [r['values'] for r in exported['rows']])
        self.assertEqual(next(f for f in tool['definition']['fields'] if f['label'] == '전화번호')['type'], 'text')

    def test_blank_and_duplicate_rows_are_preserved(self):
        tool, _ = self.make(rows=[['책', '서재', '2'], ['', '', ''], ['책', '서재', '2']])
        self.assertEqual(len(self.store.export(tool['id'])['rows']), 3)

    def test_duplicate_import_detected_without_extra_tool(self):
        tool, data = self.make()
        p = self.store.preview('다른 이름.csv', data)
        self.assertEqual(p['existingToolId'], tool['id'])
        with self.assertRaises(ToolError):
            self.store.create(p['token'], '복제', 'duplicate')
        self.assertEqual(len(self.store.list_tools()), 1)

    def test_invalid_imports_fail_without_data(self):
        for data in [b'', b'a,a\n1,2', b',b\n1,2', b'a,b\n1,2,3', b'not a table', b'a,b\n\x00,x']:
            with self.subTest(data=data), self.assertRaises(ToolError):
                self.store.preview('자료.csv', data)
        self.assertEqual(self.store.list_tools(), [])

    def test_file_and_cell_limits(self):
        for name, data in [('large.csv', b'a\n' + b'x' * (2 * 1024 * 1024)), ('long.csv', b'a\n' + b'x' * 16001), ('wrong.exe', b'a,b\n1,2'), ('many.csv', ('a\n' + 'x\n' * 5001).encode())]:
            with self.subTest(name=name), self.assertRaises(ToolError):
                self.store.preview(name, data)

    def test_mixed_dates_leading_zero_and_korean(self):
        p = self.store.preview('자료.csv', '항목,일정,상태,수량,코드\n가,2026-11-02,진행,2,001\n나,03/04/26,완료,세개,002\n'.encode())
        fields = {f['label']: f['type'] for f in p['fields']}
        self.assertEqual(fields['일정'], 'text')
        self.assertEqual(fields['수량'], 'text')
        self.assertEqual(fields['코드'], 'text')
        self.assertTrue(p['warnings'])

    def test_xlsx_and_sheets_and_formula_rejection(self):
        from openpyxl import Workbook
        book = Workbook()
        book.active.title = '물품'
        book.active.append(['이름', '수량', '전화번호'])
        book.active.append(['컵', 2, '01000112233'])
        sheet = book.create_sheet('일정')
        sheet.append(['활동', '일정'])
        sheet.append(['산책', '2026-11-02'])
        buf = io.BytesIO(); book.save(buf)
        p = self.store.preview('자료.xlsx', buf.getvalue(), '일정')
        self.assertEqual(p['sheet'], '일정')
        self.assertEqual(p['sheets'], ['물품', '일정'])
        tool = self.store.create(p['token'], '일정', 'xlsx-create')
        self.assertEqual(len(self.store.export(tool['id'])['rows']), 1)
        sheet.append(['수식', '=1+1']); buf = io.BytesIO(); book.save(buf)
        with self.assertRaises(ToolError):
            self.store.preview('수식.xlsx', buf.getvalue(), '일정')

    def test_xlsx_corruption_and_active_relationships(self):
        import zipfile
        with self.assertRaises(ToolError):
            self.store.preview('bad.xlsx', b'PKnot a workbook')
        b = io.BytesIO()
        with zipfile.ZipFile(b, 'w') as z:
            z.writestr('a', b'a' * (16 * 1024 * 1024 + 1))
        with self.assertRaises(ToolError):
            self.store.preview('bomb.xlsx', b.getvalue())

    def xlsx_rewrite(self, contents):
        import zipfile
        from openpyxl import Workbook
        book = Workbook(); book.active.append(['이름']); book.active.append(['하나']); book.active.append(['둘']); book.active.append(['셋'])
        b = io.BytesIO(); book.save(b); out = io.BytesIO()
        with zipfile.ZipFile(b) as src, zipfile.ZipFile(out, 'w') as dst:
            for item in src.infolist(): dst.writestr(item.filename, contents(item.filename, src.read(item)))
        return out.getvalue()

    def test_understated_xlsx_dimensions_do_not_hide_rows(self):
        data = self.xlsx_rewrite(lambda name, data: data.replace(b'A1:A4', b'A1:A2') if name == 'xl/worksheets/sheet1.xml' else data)
        p = self.store.preview('틀린 범위.xlsx', data)
        self.assertEqual(p['rows'], 3)
        self.assertEqual([r[0] for r in p['sample']], ['하나', '둘', '셋'])

    def test_formula_on_unselected_sheet_and_external_relationship_rejected(self):
        from openpyxl import Workbook
        book = Workbook(); book.active.append(['이름']); book.active.append(['정상'])
        hidden = book.create_sheet('숨김'); hidden.sheet_state = 'hidden'; hidden.append(['제목']); hidden.append(['=1+1'])
        b = io.BytesIO(); book.save(b)
        with self.assertRaises(ToolError): self.store.preview('수식.xlsx', b.getvalue(), book.sheetnames[0])
        xml = b'<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rIdX" Type="test" Target="https://example.invalid/private" TargetMode="External"/></Relationships>'
        data = self.xlsx_rewrite(lambda name, data: xml if name == '_rels/.rels' else data)
        with self.assertRaises(ToolError): self.store.preview('외부 연결.xlsx', data)

    def test_csv_parser_stops_before_allocating_unbounded_blank_records(self):
        from unittest.mock import patch
        observed = []
        def records(*args, **kwargs):
            yield ['이름']
            for n in range(2000000):
                observed.append(n)
                if n > 5001: raise AssertionError('Parser continued beyond bounded records')
                yield []
        with patch('personal_tools.importing.csv.reader', records), self.assertRaises(ToolError):
            self.store.preview('빈 행.csv', b'header\n')
        self.assertLessEqual(len(observed), 5002)

    def test_long_label_collision_restore_terminates_without_loss(self):
        import subprocess, sys
        label = 'X' * 65
        t, _ = self.make([label], [['유지']])
        self.apply(t, [{'kind': 'rename_field', 'field': self.field(t, label), 'label': '새 이름'}, {'kind': 'add_field', 'label': label, 'type': 'text'}, {'kind': 'add_field', 'label': label + ' (보관)', 'type': 'text'}])
        current = self.store.get(t['id'])
        # A subprocess timeout exposes an accidental infinite restore without hanging the suite.
        script = 'from personal_tools.store import ToolStore; s=ToolStore('+repr(str(self.root))+'); s.restore('+repr(t['id'])+',1,'+str(current['revision'])+','+str(current['epoch'])+',"restore-chain")'
        p = subprocess.run([sys.executable, '-B', '-c', script], cwd=Path(__file__).resolve().parents[1], capture_output=True, timeout=5)
        self.assertEqual(p.returncode, 0, p.stderr.decode('utf-8', 'replace'))
        after = self.store.get(t['id']); self.assertEqual(len({f['label'] for f in after['definition']['fields']}), 3)
        self.assertEqual(len(self.store.export(t['id'])['rows']), 1)

    def test_calculated_fields_support_eq_range_and_saved_view(self):
        t, _ = self.make(); qty = self.field(t, '수량')
        self.apply(t, [{'kind': 'add_calculation', 'label': '계산값', 'operation': 'multiply', 'fields': [qty], 'constant': 2}])
        current = self.store.get(t['id']); calc = self.field(current, '계산값')
        self.assertEqual(self.store.query(t['id'], condition={'field': calc, 'op': 'eq', 'value': 4})['total'], 1)
        self.assertEqual(self.store.query(t['id'], condition={'field': calc, 'op': 'gte', 'value': 4})['total'], 2)
        self.apply(current, [{'kind': 'add_view', 'title': '계산한 보기', 'layout': 'cards', 'condition': {'field': calc, 'op': 'gte', 'value': 6}}], 'saved-calc')
        view = self.store.get(t['id'])['definition']['views'][0]
        self.assertEqual(self.store.query(t['id'], view_id=view['id'])['total'], 1)

    def test_crud_search_filter_sort_and_recoverable_delete(self):
        tool, _ = self.make(); name = self.field(tool, '이름'); qty = self.field(tool, '수량')
        added = self.store.write_row(tool['id'], None, {name: '접시', qty: 5}, tool['epoch'], 'add')
        current = self.store.get(tool['id'])
        self.store.write_row(tool['id'], added['rowId'], {name: '큰 접시', qty: 7}, current['epoch'], 'edit')
        self.assertEqual(self.store.query(tool['id'], search='접시')['total'], 1)
        self.assertEqual(self.store.query(tool['id'], condition={'field': qty, 'op': 'gte', 'value': 3})['total'], 2)
        self.assertEqual(self.store.query(tool['id'], sort={'field': qty, 'direction': 'desc'})['rows'][0]['values'][qty], 7)
        current = self.store.get(tool['id'])
        self.store.set_deleted(tool['id'], added['rowId'], True, current['epoch'], 'delete')
        self.assertEqual(self.store.query(tool['id'])['total'], 2)
        self.assertEqual(self.store.query(tool['id'], deleted=True)['total'], 1)
        current = self.store.get(tool['id'])
        self.store.set_deleted(tool['id'], added['rowId'], False, current['epoch'], 'undelete')
        self.assertEqual(self.store.query(tool['id'])['total'], 3)

    def test_add_fields_rename_view_and_preserve_every_original_value(self):
        tool, _ = self.make(); original = self.store.export(tool['id'])['rows']; name = self.field(tool, '이름')
        result = self.apply(tool, [{'kind': 'add_field', 'label': '대여 중', 'type': 'boolean', 'default': False}, {'kind': 'add_field', 'label': '반납 예정일', 'type': 'date'}, {'kind': 'rename_field', 'field': name, 'label': '물품명'}, {'kind': 'set_layout', 'layout': 'cards'}])
        self.assertEqual(result['preservedRows'], 2)
        after = self.store.get(tool['id'])
        self.assertEqual(after['definition']['layout'], 'cards')
        self.assertEqual(self.field(after, '물품명'), name)
        for before, now in zip(original, self.store.export(tool['id'])['rows']):
            self.assertEqual(before['id'], now['id']); self.assertEqual(before['values'], now['values'])

    def test_common_engine_three_distinct_followups(self):
        fixtures = [
            (['물品', '장소', '수량'], [['책', '서재', '1']], [{'kind': 'add_field', 'label': '대여 중', 'type': 'boolean'}, {'kind': 'add_field', 'label': '반납 예정일', 'type': 'date'}]),
            (['활동', '일정', '상태'], [['산책', '2026-11-02', '예정'], ['독서', '2026-11-01', '완료']], None),
            (['고객명', '연락처', '분류'], [['합성 거래처', '01000000000', '시험']], [{'kind': 'add_field', 'label': '다음 연락 예정일', 'type': 'date'}]),
        ]
        for headers, rows, ops in fixtures:
            t, _ = self.make(headers, rows, headers[0]); before = self.store.export(t['id'])['rows']
            if ops is None: ops = [{'kind': 'add_view', 'title': '미완료', 'layout': 'table', 'condition': {'field': self.field(t, '상태'), 'op': 'ne', 'value': '완료'}}]
            self.apply(t, ops, 'apply-' + t['id'])
            self.assertEqual(self.store.export(t['id'])['rows'], before)
            self.assertEqual(ToolStore(self.root).export(t['id'])['rows'], before)

    def test_computed_field_no_eval_and_additional_view(self):
        tool, _ = self.make(); qty = self.field(tool, '수량')
        self.apply(tool, [{'kind': 'add_calculation', 'label': '두 배', 'operation': 'multiply', 'fields': [qty], 'constant': 2}])
        t = self.store.get(tool['id']); calc = self.field(t, '두 배')
        self.assertEqual(self.store.query(t['id'])['rows'][0]['display'][calc], '4')
        with self.assertRaises(ToolError): self.plan(t, [{'kind': 'execute', 'code': 'print(1)'}])

    def test_stale_preview_and_epoch_changes_block_apply(self):
        tool, _ = self.make(); plan = self.plan(tool, [{'kind': 'set_layout', 'layout': 'cards'}])
        self.store.write_row(tool['id'], None, {}, tool['epoch'], 'newrow')
        with self.assertRaises(ToolError): self.store.apply_change(tool['id'], plan['token'], 'stale')
        self.assertEqual(self.store.get(tool['id'])['revision'], tool['revision'])

    def test_idempotent_apply_and_conflicting_operation(self):
        t, _ = self.make(); p = self.plan(t, [{'kind': 'set_layout', 'layout': 'cards'}])
        a = self.store.apply_change(t['id'], p['token'], 'same')
        self.assertEqual(self.store.apply_change(t['id'], p['token'], 'same'), a)
        t = self.store.get(t['id']); p2 = self.plan(t, [{'kind': 'set_layout', 'layout': 'table'}])
        with self.assertRaises(ToolError): self.store.apply_change(t['id'], p2['token'], 'same')

    def test_stale_and_idempotent_row_updates(self):
        t, _ = self.make(); body = {self.field(t, '이름'): '새 값'}
        r = self.store.write_row(t['id'], None, body, t['epoch'], 'once')
        self.assertEqual(self.store.write_row(t['id'], None, body, t['epoch'], 'once'), r)
        with self.assertRaises(ToolError): self.store.write_row(t['id'], None, {}, t['epoch'], 'stale')

    def test_restore_keeps_later_rows_and_added_field_values(self):
        t, _ = self.make(); first = t['revision']
        self.apply(t, [{'kind': 'add_field', 'label': '새 정보', 'type': 'text'}, {'kind': 'set_layout', 'layout': 'cards'}])
        current = self.store.get(t['id']); extra = self.field(current, '새 정보')
        self.store.write_row(t['id'], None, {extra: '유지해야 함'}, current['epoch'], 'later')
        current = self.store.get(t['id']); before = self.store.export(t['id'])['rows']
        self.store.restore(t['id'], first, current['revision'], current['epoch'], 'restore')
        now = self.store.get(t['id']); self.assertEqual(now['definition']['layout'], 'table')
        self.assertTrue(next(f for f in now['definition']['fields'] if f['id'] == extra)['hidden'])
        self.assertEqual(self.store.export(t['id'])['rows'], before)
        self.assertEqual(len(self.store.history(t['id'])), 3)

    def test_cross_tool_tokens_and_invalid_changes_fail_closed(self):
        a, _ = self.make(); b, _ = self.make(['다른 열'], [['다른 값']], '다른 자료')
        p = self.plan(a, [{'kind': 'set_layout', 'layout': 'cards'}])
        with self.assertRaises(ToolError): self.store.apply_change(b['id'], p['token'], 'cross')
        for ops in [[{'kind': 'delete_field', 'field': self.field(a, '이름')}], [{'kind': 'set_layout', 'layout': '<script>'}], [{'kind': 'add_view', 'title': '오류', 'layout': 'table', 'condition': {'field': 'foreign', 'op': 'eq', 'value': 1}}]]:
            with self.subTest(ops=ops), self.assertRaises(ToolError): self.plan(a, ops)

    def test_bad_types_and_unknown_fields_are_not_silently_stored(self):
        t, _ = self.make(); qty = self.field(t, '수량')
        for values in [{qty: True}, {qty: float('inf')}, {'not_a_field': 'x'}, {qty: '아무 숫자'}]:
            with self.subTest(values=values), self.assertRaises(ToolError): self.store.write_row(t['id'], None, values, t['epoch'], 'bad')

    def test_expired_and_evicted_import_previews_do_not_create_data(self):
        p = self.store.preview('만료.csv', b'name\nold')
        self.store.import_previews[p['token']]['expires'] = 0
        with self.assertRaises(ToolError): self.store.create(p['token'], '만료', 'expired')
        previews = [self.store.preview(str(n)+'.csv', ('name\n'+str(n)).encode()) for n in range(10)]
        self.assertEqual(len(self.store.import_previews), 8)
        with self.assertRaises(ToolError): self.store.create(previews[0]['token'], '예전', 'evicted')
        self.assertEqual(self.store.list_tools(), [])

    def test_create_and_delete_retries_are_idempotent(self):
        p = self.store.preview('재시도.csv', b'name\nrow')
        a = self.store.create(p['token'], '자료', 'create-same')
        self.assertEqual(a, self.store.create(p['token'], '자료', 'create-same'))
        row = self.store.query(a['id'])['rows'][0]
        result = self.store.set_deleted(a['id'], row['id'], True, a['epoch'], 'delete-same')
        self.assertEqual(result, self.store.set_deleted(a['id'], row['id'], True, a['epoch'], 'delete-same'))
        with self.assertRaises(ToolError): self.store.set_deleted(a['id'], row['id'], False, a['epoch'], 'delete-same')

    def test_two_writers_with_same_epoch_only_one_commits(self):
        from concurrent.futures import ThreadPoolExecutor
        t, _ = self.make(); label = self.field(t, '이름')
        def write(n):
            try:
                ToolStore(self.root).write_row(t['id'], None, {label: '동시 '+str(n)}, t['epoch'], 'parallel-'+str(n)); return True
            except ToolError as e:
                self.assertEqual(e.code, 'STALE_STATE'); return False
        with ThreadPoolExecutor(max_workers=2) as pool: results = list(pool.map(write, [1, 2]))
        self.assertEqual(sum(results), 1); self.assertEqual(self.store.query(t['id'])['total'], 3)

    def test_real_process_exit_during_write_restores_last_committed_data(self):
        import subprocess, sys
        t, _ = self.make(); before = self.store.export(t['id'])
        code = 'import sqlite3,os;c=sqlite3.connect('+repr(str(self.store.path))+');c.execute("BEGIN IMMEDIATE");c.execute("UPDATE tools SET title=\\\'손상\\\'");os._exit(17)'
        result = subprocess.run([sys.executable, '-B', '-c', code], capture_output=True, timeout=5)
        self.assertEqual(result.returncode, 17, result.stderr)
        self.assertEqual(ToolStore(self.root).export(t['id']), before)

    def test_xlsx_leading_zero_phone_and_blank_cells(self):
        from openpyxl import Workbook
        book = Workbook(); book.active.append(['이름', '우편번호', '수량', '연락처'])
        book.active.append(['합성', 123, 0, '01000112233']); book.active['B2'].number_format = '00000'
        book.active.append([None, None, None, None]); book.active.append(['다음'])
        b = io.BytesIO(); book.save(b)
        p = self.store.preview('앞자리.xlsx', b.getvalue()); self.assertEqual(p['rows'], 3)
        self.assertEqual(p['sample'][0][1], '00123'); self.assertEqual(p['sample'][0][3], '01000112233')
        t = self.store.create(p['token'], '빈칸 유지', 'xlsx-zero')
        self.assertEqual(len(self.store.export(t['id'])['rows']), 3)

    def test_original_cells_remain_available_after_conservative_type_conversion(self):
        t, data = self.make(['이름', '수량', '일정'], [['가', '2', '2026-11-31']])
        exported = self.store.export(t['id'])
        self.assertEqual(exported['source']['original']['rows'], [['가', '2', '2026-11-31']])
        self.assertEqual(self.store.source_bytes(t['id']), data)

    def test_shared_string_amplification_is_bounded_before_materializing_rows(self):
        import zipfile
        from openpyxl import Workbook
        from openpyxl.utils import get_column_letter
        book = Workbook(); book.active.append(['열'+str(n) for n in range(40)])
        b = io.BytesIO(); book.save(b); out = io.BytesIO()
        rows = ''.join('<row r="'+str(n)+'">'+''.join('<c r="'+get_column_letter(col)+str(n)+'" t="s"><v>0</v></c>' for col in range(1,41))+'</row>'for n in range(2,502))
        with zipfile.ZipFile(b) as src, zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as dst:
            for item in src.infolist():
                data=src.read(item)
                if item.filename=='xl/worksheets/sheet1.xml': data=data.replace(b'</sheetData>',rows.encode()+b'</sheetData>').replace(b'A1:AN1',b'A1:AN501')
                if item.filename=='xl/_rels/workbook.xml.rels': data=data.replace(b'</Relationships>',b'<Relationship Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/sharedStrings" Target="sharedStrings.xml" Id="rIdS"/></Relationships>')
                if item.filename=='[Content_Types].xml': data=data.replace(b'</Types>',b'<Override PartName="/xl/sharedStrings.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml"/></Types>')
                dst.writestr(item.filename,data)
            dst.writestr('xl/sharedStrings.xml','<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" count="20000" uniqueCount="1"><si><t>'+'X'*1000+'</t></si></sst>')
        self.assertLess(len(out.getvalue()),2*1024*1024)
        with self.assertRaises(ToolError): self.store.preview('반복 문자열.xlsx',out.getvalue())

    def test_import_rechecks_exact_storage_budget_atomically(self):
        from unittest.mock import patch
        p=self.store.preview('한도.csv',b'name\na long value')
        with patch('personal_tools.store.MAX_DATA',1),self.assertRaises(ToolError): self.store.create(p['token'],'한도','limited')
        self.assertEqual(self.store.list_tools(),[])

    def test_interrupted_schema_initialization_rolls_back_and_can_reopen(self):
        from unittest.mock import patch
        from personal_tools import store
        target=self.root/'interrupted'
        with patch('personal_tools.store.SCHEMA',store.SCHEMA.split(';')[0]+'; INVALID SCHEMA;'),self.assertRaises(sqlite3.Error): ToolStore(target)
        reopened=ToolStore(target)
        self.assertEqual(reopened.list_tools(),[])

    def test_failed_transaction_leaves_last_good_state(self):
        t, _ = self.make(); p = self.plan(t, [{'kind': 'set_layout', 'layout': 'cards'}]); before = self.store.export(t['id'])
        with closing(sqlite3.connect(self.root / 'personal-tools.sqlite3', isolation_level=None)) as c:
            c.execute("CREATE TRIGGER fail_revision BEFORE INSERT ON revisions BEGIN SELECT RAISE(ABORT,'test failure'); END")
        with self.assertRaises(Exception): self.store.apply_change(t['id'], p['token'], 'failure')
        self.assertEqual(ToolStore(self.root).export(t['id']), before)

    def test_foreign_database_not_adopted(self):
        other = self.root / 'foreign'; other.mkdir()
        with closing(sqlite3.connect(other / 'personal-tools.sqlite3', isolation_level=None)) as c: c.execute('CREATE TABLE sessions(id TEXT)')
        before = (other / 'personal-tools.sqlite3').read_bytes()
        with self.assertRaises(ToolError): ToolStore(other)
        self.assertEqual((other / 'personal-tools.sqlite3').read_bytes(), before)


if __name__ == '__main__': unittest.main()
