"""Private SQLite store: immutable definitions, stable rows, atomic compare-and-swap writes."""
import copy
import datetime as dt
import hashlib
import json
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from .importing import parse_source, is_number
from .model import (ToolError, require, identifier, text, integer, canonical, keys,
                    validate_definition, validate_value, change_definition,
                    display_values, validate_condition, validate_sort, matches,
                    MAX_DATA, MAX_ROWS, TYPES)

APPLICATION_ID = 0x56524E58
SCHEMA = '''
CREATE TABLE tools(id TEXT PRIMARY KEY,title TEXT NOT NULL,revision INTEGER NOT NULL,epoch INTEGER NOT NULL,created TEXT NOT NULL,used TEXT NOT NULL);
CREATE TABLE revisions(tool_id TEXT NOT NULL REFERENCES tools(id),revision INTEGER NOT NULL,definition TEXT NOT NULL,request TEXT NOT NULL,kind TEXT NOT NULL,created TEXT NOT NULL,PRIMARY KEY(tool_id,revision));
CREATE TABLE records(tool_id TEXT NOT NULL REFERENCES tools(id),id TEXT NOT NULL,values_json TEXT NOT NULL,deleted INTEGER NOT NULL DEFAULT 0,PRIMARY KEY(tool_id,id));
CREATE TABLE imports(tool_id TEXT UNIQUE NOT NULL REFERENCES tools(id),source_hash TEXT UNIQUE NOT NULL,name TEXT NOT NULL,source BLOB NOT NULL,original_json TEXT NOT NULL,metadata TEXT NOT NULL);
CREATE TABLE operations(id TEXT PRIMARY KEY,digest TEXT NOT NULL,result TEXT NOT NULL);
CREATE TABLE previews(token TEXT PRIMARY KEY,tool_id TEXT NOT NULL REFERENCES tools(id),revision INTEGER NOT NULL,epoch INTEGER NOT NULL,row_digest TEXT NOT NULL,definition TEXT NOT NULL,request TEXT NOT NULL,expires REAL NOT NULL);
'''


def now():
    return dt.datetime.now(dt.timezone.utc).isoformat()


def digest(value):
    return hashlib.sha256(canonical(value).encode('utf-8')).hexdigest()


class ToolStore:
    def __init__(self, root):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.path = self.root / 'personal-tools.sqlite3'
        require(not self.path.is_symlink(), '자료 저장 위치를 확인해 주세요.')
        self.import_previews = {}
        with self.connection() as c:
            c.execute('BEGIN IMMEDIATE')
            try:
                tables = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}
                if not tables:
                    for statement in SCHEMA.split(';'):
                        if statement.strip(): c.execute(statement)
                    c.execute(f'PRAGMA application_id={APPLICATION_ID}')
                    c.execute('PRAGMA user_version=1')
                else:
                    require(tables == {'tools', 'revisions', 'records', 'imports', 'operations', 'previews'} and c.execute('PRAGMA application_id').fetchone()[0] == APPLICATION_ID and c.execute('PRAGMA user_version').fetchone()[0] == 1, '다른 형식의 자료 저장소입니다. 변경하지 않았습니다.', 'FOREIGN_DATABASE')
                c.commit()
            except BaseException:
                c.rollback(); raise

    @contextmanager
    def connection(self):
        c = sqlite3.connect(self.path, timeout=5, isolation_level=None)
        c.row_factory = sqlite3.Row
        c.execute('PRAGMA foreign_keys=ON')
        c.execute('PRAGMA busy_timeout=5000')
        try: yield c
        finally: c.close()

    def operation(self, op_id, body, fn):
        text(op_id, 128); body_digest = digest(body)
        with self.connection() as c:
            c.execute('BEGIN IMMEDIATE')
            try:
                prior = c.execute('SELECT * FROM operations WHERE id=?', (op_id,)).fetchone()
                if prior:
                    require(prior['digest'] == body_digest, '같은 요청 번호로 다른 작업을 적용할 수 없어요.', 'IDEMPOTENCY_CONFLICT')
                    c.rollback(); return json.loads(prior['result'])
                result = fn(c)
                c.execute('INSERT INTO operations VALUES(?,?,?)', (op_id, body_digest, canonical(result)))
                c.commit(); return result
            except BaseException:
                c.rollback(); raise

    def preview(self, name, data, sheet=None):
        parsed = parse_source(name, data, sheet)
        stamp = time.time()
        self.import_previews = {k: v for k, v in self.import_previews.items() if v['expires'] >= stamp}
        if len(self.import_previews) >= 8:
            del self.import_previews[next(iter(self.import_previews))]
        token = identifier(); source_hash = hashlib.sha256(data).hexdigest()
        self.import_previews[token] = {'parsed': parsed, 'data': data, 'name': name, 'expires': stamp + 600}
        with self.connection() as c:
            existing = c.execute('SELECT tool_id FROM imports WHERE source_hash=?', (source_hash,)).fetchone()
        layout = 'cards' if any(f['type'] == 'attachment' for f in parsed['fields']) else 'table'
        return {'token': token, 'name': name, 'fields': parsed['fields'], 'sample': parsed['rows'][:5], 'rows': len(parsed['rows']), 'columns': len(parsed['fields']), 'warnings': parsed['warnings'], 'layout': layout, 'sheets': parsed['sheets'], 'sheet': parsed['sheet'], 'existingToolId': existing[0] if existing else None}

    def create(self, token, title, op_id, types=None, layout=None):
        text(title); text(token, 64); types = types or {}
        require(type(types) is dict, '항목 종류를 확인해 주세요.')
        def write(c):
            preview = self.import_previews.get(token)
            require(preview is not None and preview['expires'] >= time.time(), '파일 미리보기가 만료됐어요. 다시 선택해 주세요.', 'PREVIEW_EXPIRED')
            source_hash = hashlib.sha256(preview['data']).hexdigest()
            require(c.execute('SELECT 1 FROM imports WHERE source_hash=?', (source_hash,)).fetchone() is None, '이미 가져온 자료입니다. 기존 도구를 열어 주세요.', 'DUPLICATE_IMPORT')
            p = preview['parsed']; fields = copy.deepcopy(p['fields']); known = {f['id'] for f in fields}
            require(set(types) <= known and all(t in TYPES for t in types.values()), '항목 종류를 확인해 주세요.')
            for field in fields:
                if field['id'] in types: field['type'] = types[field['id']]
            definition = {'fields': fields, 'layout': layout or ('cards' if any(f['type'] == 'attachment' for f in fields) else 'table'), 'views': []}
            validate_definition(definition)
            tool_id = identifier(); created = now()
            c.execute('INSERT INTO tools VALUES(?,?,1,1,?,?)', (tool_id, title, created, created))
            c.execute('INSERT INTO revisions VALUES(?,1,?,?,?,?)', (tool_id, canonical(definition), '자료 가져오기', 'IMPORT', created))
            total_bytes = 0
            for row in p['rows']:
                values = {}
                for f, value in zip(fields, row):
                    if f['type'] in {'text', 'longtext', 'attachment'} and value is not None: value = str(value)
                    if f['type'] == 'number' and isinstance(value, str) and value != '':
                        require(is_number(value), f"{f['label']}: 숫자로 바꿀 수 없는 값이 있습니다.")
                        value = float(value) if '.' in value else int(value)
                    validate_value(f, value); values[f['id']] = value
                encoded = canonical(values); row_bytes = len(encoded.encode('utf-8')); total_bytes += row_bytes
                require(row_bytes <= 160000 and total_bytes <= MAX_DATA, '가져온 자료의 실제 저장 용량이 한도를 넘습니다. 작은 사본으로 나누어 주세요.', 'IMPORT_LIMIT')
                c.execute('INSERT INTO records VALUES(?,?,?,0)', (tool_id, identifier(), encoded))
            original = {'headers': p['headers'], 'rows': p['original']}
            c.execute('INSERT INTO imports VALUES(?,?,?,?,?,?)', (tool_id, source_hash, preview['name'], preview['data'], canonical(original), canonical({'sheet': p['sheet'], 'warnings': p['warnings']})))
            return self._get(c, tool_id)
        return self.operation(op_id, ['create', token, title, types, layout], write)

    def _get(self, c, tool_id):
        text(tool_id, 64)
        row = c.execute('SELECT * FROM tools WHERE id=?', (tool_id,)).fetchone()
        require(row is not None, '도구를 찾을 수 없어요.', 'NOT_FOUND')
        result = dict(row)
        revision = c.execute('SELECT definition FROM revisions WHERE tool_id=? AND revision=?', (tool_id, row['revision'])).fetchone()
        require(revision is not None, '도구 버전을 확인하지 못했어요.')
        result['definition'] = validate_definition(json.loads(revision[0]))
        return result

    def get(self, tool_id):
        with self.connection() as c: return self._get(c, tool_id)

    def list_tools(self):
        with self.connection() as c:
            return [dict(r) for r in c.execute('SELECT t.*, (SELECT count(*) FROM records r WHERE r.tool_id=t.id AND deleted=0) AS count FROM tools t ORDER BY used DESC,id')]

    def _rows(self, c, tool_id):
        return [{'id': r['id'], 'values': json.loads(r['values_json']), 'deleted': bool(r['deleted'])} for r in c.execute('SELECT * FROM records WHERE tool_id=? ORDER BY rowid', (tool_id,))]

    def export(self, tool_id):
        with self.connection() as c:
            c.execute('BEGIN')
            tool = self._get(c, tool_id)
            source = c.execute('SELECT source_hash,name,original_json,metadata FROM imports WHERE tool_id=?', (tool_id,)).fetchone()
            return {'format': 'voruvi-personal-tool-v1', 'tool': tool, 'rows': self._rows(c, tool_id), 'source': {'sha256': source['source_hash'], 'name': source['name'], 'original': json.loads(source['original_json']), 'metadata': json.loads(source['metadata'])}}

    def source_bytes(self, tool_id):
        with self.connection() as c:
            self._get(c, tool_id)
            return bytes(c.execute('SELECT source FROM imports WHERE tool_id=?', (tool_id,)).fetchone()[0])

    def query(self, tool_id, search='', view_id=None, condition=None, sort=None, deleted=False, offset=0):
        text(search, 500, blank=True); integer(offset, 0, MAX_ROWS); require(type(deleted) is bool, '삭제 표시를 확인해 주세요.')
        with self.connection() as c:
            c.execute('BEGIN')
            tool = self._get(c, tool_id); definition = tool['definition']; fields = {f['id']: f for f in definition['fields']}
            view = next((v for v in definition['views'] if v['id'] == view_id), None)
            require(view_id is None or view is not None, '저장한 보기를 찾을 수 없어요.')
            validate_condition(condition, fields)
            if sort is not None: validate_sort(sort, fields)
            rows = self._rows(c, tool_id)
        output = []
        for row in rows:
            values = display_values(definition, row['values'])
            if row['deleted'] != deleted or search.casefold() not in ' '.join(str(v) for v in values.values() if v is not None).casefold(): continue
            if not matches(values, condition, fields) or view and not matches(values, view.get('condition'), fields): continue
            output.append({**row, 'display': values})
        selected_sort = sort or (view or {}).get('sort')
        if selected_sort:
            field = selected_sort['field']; kind = fields[field]['type']
            def order(row):
                v = row['display'].get(field)
                if kind == 'number':
                    try: return (v is None or v == '', float(v or 0))
                    except (TypeError, ValueError): return (True, 0)
                return (v is None or v == '', str(v or '').casefold())
            output.sort(key=order, reverse=selected_sort['direction'] == 'desc')
        group_field = (view or {}).get('groupBy') or next((f['id'] for f in fields.values() if not f.get('hidden') and f['type'] == 'choice'), None)
        counts = {}
        for row in output:
            label = str(row['display'].get(group_field) or '미분류')
            counts[label] = counts.get(label, 0) + 1
        return {'tool': tool, 'rows': output[offset:offset + 50], 'total': len(output), 'offset': offset, 'groupBy': group_field, 'groups': counts, 'layout': (view or {}).get('layout', definition['layout'])}

    def _expect(self, c, tool_id, epoch, revision=None):
        integer(epoch, 1); tool = self._get(c, tool_id)
        require(tool['epoch'] == epoch and (revision is None or tool['revision'] == integer(revision, 1)), '자료가 변경됐어요. 최신 화면에서 다시 확인해 주세요.', 'STALE_STATE')
        return tool

    def _touch(self, c, tool_id):
        c.execute('UPDATE tools SET epoch=epoch+1,used=? WHERE id=?', (now(), tool_id))

    def write_row(self, tool_id, row_id, values, expected_epoch, op_id):
        def write(c):
            tool = self._expect(c, tool_id, expected_epoch)
            require(type(values) is dict, '입력한 자료를 확인해 주세요.')
            fields = {f['id']: f for f in tool['definition']['fields']}
            require(set(values) <= set(fields) and not any('calculation' in fields[k] for k in values), '계산값 또는 알 수 없는 항목은 직접 수정할 수 없어요.')
            for key, value in values.items(): validate_value(fields[key], value)
            if row_id:
                row = c.execute('SELECT * FROM records WHERE tool_id=? AND id=? AND deleted=0', (tool_id, row_id)).fetchone()
                require(row is not None, '수정할 자료를 찾을 수 없어요.'); current = json.loads(row['values_json']); current.update(values)
            else:
                require(c.execute('SELECT count(*) FROM records WHERE tool_id=?', (tool_id,)).fetchone()[0] < MAX_ROWS, '5000개 자료까지 지원합니다. 삭제한 자료도 포함합니다.')
                current = values
            encoded = canonical(current)
            require(len(encoded.encode('utf-8')) <= 160000, '한 항목의 자료가 너무 큽니다.')
            size = c.execute('SELECT coalesce(sum(length(CAST(values_json AS BLOB))),0) FROM records WHERE tool_id=?', (tool_id,)).fetchone()[0]
            old_size = len(row['values_json'].encode('utf-8')) if row_id else 0
            require(size - old_size + len(encoded.encode('utf-8')) <= MAX_DATA, '자료 용량 한도에 도달했습니다. 내보내기로 자료를 보관할 수 있어요.')
            result_id = row_id or identifier()
            if row_id: c.execute('UPDATE records SET values_json=? WHERE tool_id=? AND id=?', (encoded, tool_id, row_id))
            else: c.execute('INSERT INTO records VALUES(?,?,?,0)', (tool_id, result_id, encoded))
            self._touch(c, tool_id)
            return {'rowId': result_id, 'epoch': expected_epoch + 1}
        return self.operation(op_id, ['write_row', tool_id, row_id, values, expected_epoch], write)

    def set_deleted(self, tool_id, row_id, deleted, expected_epoch, op_id):
        require(type(deleted) is bool, '삭제 설정을 확인해 주세요.')
        def write(c):
            self._expect(c, tool_id, expected_epoch)
            require(c.execute('SELECT 1 FROM records WHERE tool_id=? AND id=?', (tool_id, row_id)).fetchone() is not None, '자료를 찾을 수 없어요.')
            c.execute('UPDATE records SET deleted=? WHERE tool_id=? AND id=?', (int(deleted), tool_id, row_id)); self._touch(c, tool_id)
            return {'rowId': row_id, 'deleted': deleted, 'epoch': expected_epoch + 1}
        return self.operation(op_id, ['delete', tool_id, row_id, deleted, expected_epoch], write)

    def preview_change(self, tool_id, request, operations, expected_revision, expected_epoch):
        text(request, 2000)
        with self.connection() as c:
            c.execute('BEGIN IMMEDIATE')
            try:
                tool = self._expect(c, tool_id, expected_epoch, expected_revision)
                definition = change_definition(tool['definition'], operations)
                rows = self._rows(c, tool_id); token = identifier()
                c.execute('DELETE FROM previews WHERE expires<?', (time.time(),))
                require(c.execute('SELECT count(*) FROM previews').fetchone()[0] < 100, '미리보기가 많습니다. 잠시 후 다시 시도해 주세요.')
                c.execute('INSERT INTO previews VALUES(?,?,?,?,?,?,?,?)', (token, tool_id, expected_revision, expected_epoch, digest(rows), canonical(definition), request, time.time() + 600))
                c.commit()
            except BaseException: c.rollback(); raise
        old = {f['id']: f for f in tool['definition']['fields']}
        return {'token': token, 'toolId': tool_id, 'baseRevision': expected_revision, 'baseEpoch': expected_epoch, 'definition': definition, 'preservedRows': len(rows), 'added': [f['label'] for f in definition['fields'] if f['id'] not in old], 'renamed': [{'before': old[f['id']]['label'], 'after': f['label']} for f in definition['fields'] if f['id'] in old and old[f['id']]['label'] != f['label']], 'modelExecuted': False}

    def apply_change(self, tool_id, token, op_id):
        def write(c):
            p = c.execute('SELECT * FROM previews WHERE token=? AND tool_id=?', (token, tool_id)).fetchone()
            require(p is not None and p['expires'] >= time.time(), '변경 미리보기를 다시 만들어 주세요.', 'PREVIEW_EXPIRED')
            self._expect(c, tool_id, p['epoch'], p['revision']); before = self._rows(c, tool_id)
            require(digest(before) == p['row_digest'], '자료가 변경되어 미리보기를 다시 확인해야 해요.', 'STALE_STATE')
            definition = validate_definition(json.loads(p['definition']))
            revision = p['revision'] + 1
            c.execute('INSERT INTO revisions VALUES(?,?,?,?,?,?)', (tool_id, revision, canonical(definition), p['request'], 'CHANGE', now()))
            c.execute('UPDATE tools SET revision=? WHERE id=?', (revision, tool_id)); self._touch(c, tool_id)
            after = self._rows(c, tool_id)
            require(before == after, '기존 자료 보존 검사에 실패했습니다.', 'PRESERVATION_FAILED')
            return {'revision': revision, 'epoch': p['epoch'] + 1, 'preservedRows': len(after), 'preservedValues': True, 'modelExecuted': False}
        return self.operation(op_id, ['apply', tool_id, token], write)

    def history(self, tool_id):
        with self.connection() as c:
            self._get(c, tool_id)
            return [dict(r) for r in c.execute('SELECT revision,request,kind,created FROM revisions WHERE tool_id=? ORDER BY revision DESC', (tool_id,))]

    def restore(self, tool_id, target, expected_revision, expected_epoch, op_id):
        integer(target, 1)
        def write(c):
            tool = self._expect(c, tool_id, expected_epoch, expected_revision)
            row = c.execute('SELECT definition FROM revisions WHERE tool_id=? AND revision=?', (tool_id, target)).fetchone()
            require(row is not None, '이전 버전을 찾지 못했어요.')
            definition = json.loads(row[0]); ids = {f['id'] for f in definition['fields']}
            labels = {f['label'] for f in definition['fields']}
            for f in tool['definition']['fields']:
                if f['id'] in ids: continue
                hidden = {**f, 'hidden': True}
                n = 1
                while hidden['label'] in labels:
                    suffix = f' (보관 {n})'; hidden['label'] = f['label'][:80 - len(suffix)] + suffix; n += 1
                labels.add(hidden['label']); definition['fields'].append(hidden)
            validate_definition(definition); before = self._rows(c, tool_id); revision = tool['revision'] + 1
            c.execute('INSERT INTO revisions VALUES(?,?,?,?,?,?)', (tool_id, revision, canonical(definition), f'{target}번 구성으로 되돌리기. 이후 입력 자료는 유지.', 'RESTORE', now()))
            c.execute('UPDATE tools SET revision=? WHERE id=?', (revision, tool_id)); self._touch(c, tool_id)
            require(before == self._rows(c, tool_id), '되돌리기 자료 검사에 실패했습니다.')
            return {'revision': revision, 'epoch': expected_epoch + 1, 'preservedRows': len(before), 'preservedValues': True}
        return self.operation(op_id, ['restore', tool_id, target, expected_revision, expected_epoch], write)
