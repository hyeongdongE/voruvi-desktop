"""Independent bounded CSV result checks. Does not call the merge producer."""
import csv
import io
import re
from collections import Counter
from decimal import Decimal, localcontext


def totals(rows, columns, types):
    result = {}
    with localcontext() as context:
        context.prec = 48
        for i, name in enumerate(columns):
            if types[name] != 'number':
                continue
            values = [r[i] for r in rows if r[i] != '']
            if not all(re.fullmatch(r'-?(?:0|[1-9]\d{0,11})(?:\.\d{1,12})?', value) for value in values):
                raise ValueError('Numeric precision exceeds the declared contract')
            value = sum((Decimal(v) for v in values), Decimal(0))
            result[name] = format(value.normalize(), 'f')
    return result


def verify_csv(parts, rules, output):
    try:
        if len(output) > 2 * 1024 * 1024:
            raise ValueError('size')
        parsed = list(csv.reader(io.StringIO(output.decode('utf-8-sig'), newline=''), strict=True))
        columns, keys = rules['columns'], rules['keys']
        if not parsed or parsed[0] != columns or any(len(r) != len(columns) for r in parsed[1:]):
            raise ValueError('schema')
        source = [row for part in parts for row in part['rows']]
        positions = [columns.index(k) for k in keys]
        groups = {}
        for row in source:
            key = tuple(row[i] for i in positions)
            groups.setdefault(key, []).append(tuple(row))
        conflict = any(len(set(rows)) != 1 for rows in groups.values())
        expected = [rows[0] for rows in groups.values()]
        actual = [tuple(row) for row in parsed[1:]]
        count_ok = len(actual) == len(groups) and len(source) >= len(actual)
        keys_ok=rules.get('blankKeys')!='BLOCK' or all(all(row[i].strip() for i in positions) for row in source)
        values_ok = not conflict and keys_ok and Counter(actual) == Counter(expected) and actual == expected
        before = totals(source, columns, rules['types'])
        after = totals(parsed[1:], columns, rules['types'])
        removed = []
        for rows in groups.values():
            removed.extend(rows[1:])
        removed_totals = totals(removed, columns, rules['types'])
        with localcontext() as context:
            context.prec = 48
            sums_ok = all(Decimal(before[k]) == Decimal(after[k]) + Decimal(removed_totals[k]) for k in before)
        checks = [{'label':'행 수와 중복 건수 일치','passed':count_ok},
                  {'label':'남긴 값과 순서 일치','passed':values_ok},
                  {'label':'입력 합계 = 결과 + 제거 합계' if before else '숫자 열 없음: 합계 검사 대상 없음','passed':sums_ok,'status':'PASS' if before else 'NOT_APPLICABLE'}]
        if rules.get('blankKeys')=='BLOCK':checks.append({'label':'지정한 중복 기준에 빈 값 없음','passed':keys_ok})
        return {'passed':all(c['passed'] for c in checks), 'checks':checks,
                'summary':{'inputRows':len(source),'outputRows':len(actual),'duplicates':len(removed)},
                'totals':{k:{'input':before[k],'output':after[k],'removed':removed_totals[k]} for k in before}}
    except (ValueError, TypeError, KeyError, IndexError, UnicodeError, csv.Error):
        return {'passed':False,'checks':[{'label':'결과 CSV 구조와 원본 값 비교','passed':False}]}
