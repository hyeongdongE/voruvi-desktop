"""Bounded definitions and operations. Field IDs never depend on display names."""
import copy
import datetime as dt
import decimal
import json
import math
import re
import uuid

MAX_ROWS = 5000
MAX_FIELDS = 64
MAX_CELL = 16000
MAX_DATA = 16 * 1024 * 1024
TYPES = {'text', 'longtext', 'number', 'date', 'boolean', 'choice', 'attachment'}
LAYOUTS = {'table', 'cards', 'groups', 'chart'}


class ToolError(ValueError):
    def __init__(self, message, code='INVALID_INPUT'):
        super().__init__(message)
        self.code = code


def require(condition, message, code='INVALID_INPUT'):
    if not condition:
        raise ToolError(message, code)


def identifier():
    return uuid.uuid4().hex


def text(value, maximum=80, blank=False):
    require(isinstance(value, str) and len(value) <= maximum and (blank or value.strip()) and '\x00' not in value, '입력 길이와 내용을 확인해 주세요.')
    return value


def integer(value, minimum=0, maximum=10**12):
    require(type(value) is int and minimum <= value <= maximum, '숫자 범위를 확인해 주세요.')
    return value


def canonical(value):
    try:
        return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise ToolError('저장할 수 없는 값입니다.') from exc


def keys(value, allowed, required=()):
    require(type(value) is dict and set(value) <= set(allowed) and set(required) <= set(value), '요청에 알 수 없는 항목이 있습니다.')


def validate_value(field, value):
    if value is None or value == '':
        return value
    kind = field['type']
    if kind == 'number':
        require(type(value) in (int, float) and math.isfinite(value) and abs(value) <= 10**12, '숫자를 입력해 주세요.')
    elif kind == 'boolean':
        require(type(value) is bool, '체크 값을 확인해 주세요.')
    elif kind == 'date':
        require(isinstance(value, str) and re.fullmatch(r'\d{4}-\d{2}-\d{2}', value), '날짜는 YYYY-MM-DD로 입력해 주세요.')
        try:
            dt.date.fromisoformat(value)
        except ValueError as exc:
            raise ToolError('실제 존재하는 날짜를 입력해 주세요.') from exc
    else:
        text(value, MAX_CELL, blank=True)
        if kind == 'choice':
            require(value in field.get('options', []), '목록에 있는 값을 선택해 주세요.')
    return value


def validate_condition(condition, fields):
    if condition is None:
        return
    keys(condition, {'field', 'op', 'value'}, {'field', 'op'})
    field = fields.get(condition['field'])
    require(field is not None and condition['op'] in {'eq', 'ne', 'contains', 'empty', 'not_empty', 'lt', 'lte', 'gt', 'gte', 'on_or_before_today'}, '필터 조건을 확인해 주세요.')
    if condition['op'] in {'lt', 'lte', 'gt', 'gte'}:
        require(field['type'] in {'date', 'number'}, '크기 비교는 날짜와 숫자에만 사용할 수 있어요.')
    if condition['op'] == 'on_or_before_today':
        require(field['type'] == 'date', '날짜 항목을 선택해 주세요.')
    elif condition['op'] not in {'empty', 'not_empty'}:
        validate_value(field, condition.get('value'))


def validate_definition(d):
    keys(d, {'fields', 'layout', 'views'}, {'fields', 'layout', 'views'})
    require(d['layout'] in LAYOUTS and type(d['fields']) is list and 1 <= len(d['fields']) <= MAX_FIELDS, '화면 구성을 확인해 주세요.')
    fields = {}
    labels = set()
    for f in d['fields']:
        keys(f, {'id', 'label', 'type', 'default', 'options', 'hidden', 'calculation'}, {'id', 'label', 'type'})
        require(isinstance(f['id'], str) and re.fullmatch(r'[a-f0-9]{32}', f['id']) and f['id'] not in fields, '자료 항목 식별자가 올바르지 않습니다.')
        text(f['label']); require(f['label'].strip() not in labels and f['type'] in TYPES, '항목 이름이 중복되거나 종류가 잘못됐어요.')
        if 'hidden' in f: require(type(f['hidden']) is bool, '표시 설정을 확인해 주세요.')
        if f['type'] == 'choice':
            require(type(f.get('options')) is list and 1 <= len(f['options']) <= 30 and len(set(f['options'])) == len(f['options']), '선택 항목을 확인해 주세요.')
            for option in f['options']: text(option, MAX_CELL)
        validate_value(f, f.get('default'))
        fields[f['id']] = f; labels.add(f['label'].strip())
    for f in fields.values():
        if 'calculation' in f:
            c = f['calculation']; keys(c, {'operation', 'fields', 'constant'}, {'operation', 'fields'})
            require(f['type'] == 'number' and c['operation'] in {'sum', 'difference', 'multiply'} and type(c['fields']) is list and 1 <= len(c['fields']) <= 8, '계산 구성을 확인해 주세요.')
            require(all(k in fields and fields[k]['type'] == 'number' and 'calculation' not in fields[k] for k in c['fields']), '기본 숫자 항목만 계산할 수 있어요.')
            if 'constant' in c: validate_value({'type': 'number'}, c['constant'])
    require(type(d['views']) is list and len(d['views']) <= 16, '저장한 보기는 16개까지 지원합니다.')
    view_ids = set()
    for view in d['views']:
        keys(view, {'id', 'title', 'layout', 'condition', 'sort', 'groupBy'}, {'id', 'title', 'layout'})
        text(view['id']); text(view['title']); require(view['id'] not in view_ids and view['layout'] in LAYOUTS, '보기 구성을 확인해 주세요.')
        view_ids.add(view['id']); validate_condition(view.get('condition'), fields)
        if view.get('groupBy'): require(view['groupBy'] in fields, '묶을 항목을 확인해 주세요.')
        if view.get('sort'): validate_sort(view['sort'], fields)
    return d


def validate_sort(sort, fields):
    keys(sort, {'field', 'direction'}, {'field', 'direction'})
    require(sort['field'] in fields and sort['direction'] in {'asc', 'desc'}, '정렬 항목을 확인해 주세요.')


def change_definition(definition, operations):
    require(type(operations) is list and 1 <= len(operations) <= 16, '변경할 항목을 선택해 주세요.')
    d = copy.deepcopy(definition)
    for op in operations:
        require(type(op) is dict, '변경 형식을 확인해 주세요.')
        kind = op.get('kind'); fields = {f['id']: f for f in d['fields']}
        if kind == 'add_field':
            keys(op, {'kind', 'label', 'type', 'default', 'options'}, {'kind', 'label', 'type'})
            f = {'id': identifier(), 'label': op['label'], 'type': op['type']}
            for k in ('default', 'options'):
                if k in op: f[k] = op[k]
            d['fields'].append(f)
        elif kind == 'rename_field':
            keys(op, {'kind', 'field', 'label'}, {'kind', 'field', 'label'})
            require(op['field'] in fields, '이름을 바꿀 항목이 없어요.'); fields[op['field']]['label'] = op['label']
        elif kind == 'set_layout':
            keys(op, {'kind', 'layout'}, {'kind', 'layout'}); d['layout'] = op['layout']
        elif kind == 'add_view':
            keys(op, {'kind', 'title', 'layout', 'condition', 'sort', 'groupBy'}, {'kind', 'title', 'layout'})
            d['views'].append({**{k: v for k, v in op.items() if k != 'kind'}, 'id': identifier()})
        elif kind == 'set_sort':
            keys(op, {'kind', 'field', 'direction'}, {'kind', 'field', 'direction'})
            sort = {k: v for k, v in op.items() if k != 'kind'}; validate_sort(sort, fields)
            d['views'].append({'id': identifier(), 'title': '정렬한 보기', 'layout': d['layout'], 'sort': sort})
        elif kind == 'add_calculation':
            keys(op, {'kind', 'label', 'operation', 'fields', 'constant'}, {'kind', 'label', 'operation', 'fields'})
            d['fields'].append({'id': identifier(), 'label': op['label'], 'type': 'number', 'calculation': {k: v for k, v in op.items() if k not in {'kind', 'label'}}})
        else:
            raise ToolError('자료를 지우거나 종류를 바꾸는 변경 및 임의 코드는 지원하지 않아요.', 'UNSUPPORTED_CHANGE')
        validate_definition(d)
    return d


def display_values(definition, values):
    result = {f['id']: values.get(f['id'], f.get('default')) for f in definition['fields']}
    for f in definition['fields']:
        if 'calculation' not in f: continue
        c = f['calculation']; parts = [result.get(k) for k in c['fields']]
        if any(v is None or v == '' for v in parts): result[f['id']] = None; continue
        try:
            nums = [decimal.Decimal(str(v)) for v in parts]
            if 'constant' in c: nums.append(decimal.Decimal(str(c['constant'])))
            if c['operation'] == 'sum': total = sum(nums)
            elif c['operation'] == 'difference': total = nums[0] - sum(nums[1:])
            else:
                total = decimal.Decimal(1)
                for n in nums: total *= n
            result[f['id']] = format(total, 'f') if total.is_finite() and abs(total) <= 10**24 else '범위 초과'
        except decimal.InvalidOperation: result[f['id']] = None
    return result


def matches(values, condition, fields=None):
    if not condition: return True
    value = values.get(condition['field']); target = condition.get('value'); op = condition['op']
    if fields and fields[condition['field']]['type'] == 'number' and op not in {'empty', 'not_empty'} and value is not None and value != '' and target is not None and target != '':
        try:
            value = decimal.Decimal(str(value)); target = decimal.Decimal(str(target))
            if not value.is_finite() or not target.is_finite(): return False
        except decimal.InvalidOperation: return False
    if op == 'empty': return value is None or value == ''
    if op == 'not_empty': return value is not None and value != ''
    if op == 'eq': return value == target
    if op == 'ne': return value != target
    if op == 'contains': return str(target).casefold() in str(value or '').casefold()
    if value is None or value == '': return False
    if op == 'on_or_before_today': target = dt.date.today().isoformat(); op = 'lte'
    try:
        if op == 'lt': return value < target
        if op == 'lte': return value <= target
        if op == 'gt': return value > target
        if op == 'gte': return value >= target
    except TypeError: return False
    return False
