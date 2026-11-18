"""Same private JSON wire envelope as the existing Desktop engine, distinct action set."""
import base64
from .store import ToolStore
from .model import ToolError, keys, require

ACTIONS = {
    'tool.list': (set(), set()),
    'import.preview': ({'name', 'data', 'sheet'}, {'name', 'data'}),
    'import.create': ({'token', 'title', 'opId', 'types', 'layout'}, {'token', 'title', 'opId'}),
    'tool.get': ({'toolId'}, {'toolId'}),
    'tool.query': ({'toolId', 'search', 'viewId', 'condition', 'sort', 'deleted', 'offset'}, {'toolId'}),
    'row.write': ({'toolId', 'rowId', 'values', 'epoch', 'opId'}, {'toolId', 'values', 'epoch', 'opId'}),
    'row.delete': ({'toolId', 'rowId', 'deleted', 'epoch', 'opId'}, {'toolId', 'rowId', 'deleted', 'epoch', 'opId'}),
    'change.preview': ({'toolId', 'request', 'operations', 'revision', 'epoch'}, {'toolId', 'request', 'operations', 'revision', 'epoch'}),
    'change.apply': ({'toolId', 'token', 'opId'}, {'toolId', 'token', 'opId'}),
    'tool.history': ({'toolId'}, {'toolId'}),
    'tool.restore': ({'toolId', 'target', 'revision', 'epoch', 'opId'}, {'toolId', 'target', 'revision', 'epoch', 'opId'}),
    'tool.export': ({'toolId'}, {'toolId'}),
}


class PersonalEngine:
    def __init__(self, root): self.store = ToolStore(root)

    def dispatch(self, action, p):
        require(isinstance(action, str) and action in ACTIONS, '지원하지 않는 작업입니다.', 'UNSUPPORTED_ACTION')
        allowed, required = ACTIONS[action]; keys(p, allowed, required)
        s = self.store
        if action == 'tool.list': return s.list_tools()
        if action == 'import.preview':
            require(isinstance(p['data'], str) and len(p['data']) <= 2800000, '파일 크기를 확인해 주세요.')
            try: data = base64.b64decode(p['data'], validate=True)
            except Exception as exc: raise ToolError('파일 내용을 읽지 못했어요.') from exc
            return s.preview(p['name'], data, p.get('sheet'))
        if action == 'import.create': return s.create(p['token'], p['title'], p['opId'], p.get('types'), p.get('layout'))
        if action == 'tool.get': return s.get(p['toolId'])
        if action == 'tool.query': return s.query(p['toolId'], p.get('search', ''), p.get('viewId'), p.get('condition'), p.get('sort'), p.get('deleted', False), p.get('offset', 0))
        if action == 'row.write': return s.write_row(p['toolId'], p.get('rowId'), p['values'], p['epoch'], p['opId'])
        if action == 'row.delete': return s.set_deleted(p['toolId'], p['rowId'], p['deleted'], p['epoch'], p['opId'])
        if action == 'change.preview': return s.preview_change(p['toolId'], p['request'], p['operations'], p['revision'], p['epoch'])
        if action == 'change.apply': return s.apply_change(p['toolId'], p['token'], p['opId'])
        if action == 'tool.history': return s.history(p['toolId'])
        if action == 'tool.restore': return s.restore(p['toolId'], p['target'], p['revision'], p['epoch'], p['opId'])
        if action == 'tool.export': return s.export(p['toolId'])
