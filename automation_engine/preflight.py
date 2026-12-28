"""Sales CSV preflight v1. No write, dispatch, deduplication or approval."""
import base64
from collections import Counter
import csv
from decimal import Decimal
import io
import json
import re
import sys

KEYS = ("거래처", "주문번호", "주문행")
COLUMNS = (*KEYS, "금액")
MAX_FILES, MAX_BYTES, MAX_ROWS = 8, 1536 * 1024, 5000
NUMBER = re.compile(r"-?(?:0|[1-9][0-9]{0,11})(?:\.[0-9]{1,2})?")


class Invalid(Exception):
    def __init__(self, code, file=None, row=None):
        self.result = dict(state="BLOCKED", reason=code, file=file, row=row)


def rows(data, index):
    if not data or b"\x00" in data:
        raise Invalid("FORMAT", index)
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            text = data.decode("cp949")
        except UnicodeDecodeError:
            raise Invalid("ENCODING", index) from None
    reader = csv.reader(io.StringIO(text, newline=""), strict=True)
    header = next(reader, [])
    if len(header) != len(COLUMNS) or set(header) != set(COLUMNS):
        raise Invalid("HEADER", index, 1)
    order = tuple(header.index(name) for name in COLUMNS)
    count = 0
    for number, row in enumerate(reader, 2):
        if len(row) != len(header) or any(len(v) > 16000 for v in row):
            raise Invalid("FORMAT", index, number)
        *key, amount = [row[i] for i in order]
        if any(not s.strip() or s.strip() != s or s.startswith(("=", "+", "-", "@"))
               or any(ord(c) < 32 for c in s) for s in key):
            raise Invalid("KEY", index, number)
        if not NUMBER.fullmatch(amount):
            raise Invalid("AMOUNT", index, number)
        count += 1
        yield tuple(key), Decimal(amount), index, number
    if not count:
        raise Invalid("EMPTY", index)


def inspect(files):
    try:
        if not 1 <= len(files) <= MAX_FILES or sum(map(len, files)) > MAX_BYTES:
            raise Invalid("LIMIT")
        records = []
        for index, data in enumerate(files, 1):
            for row in rows(data, index):
                if len(records) >= MAX_ROWS:
                    raise Invalid("LIMIT", index)
                records.append(row)
    except Invalid as exc:
        return exc.result
    except csv.Error:
        return dict(state="BLOCKED", reason="FORMAT", file=index, row=None)
    counts = Counter(key for key, *_ in records)
    held = [(v, i, n) for key, v, i, n in records if counts[key] > 1]
    amount = sum((v for _, v, *_ in records), Decimal(0))
    pending = sum((v for v, *_ in held), Decimal(0))
    return dict(state="REVIEW" if held else "READY", rows=len(records),
                held=len(held), total=format(amount, ".2f"),
                candidate=format(amount - pending, ".2f"), pending=format(pending, ".2f"),
                examples=[dict(file=i, row=n) for _, i, n in held[:10]])


def main():
    limit = 3 * 1024 * 1024
    payload = sys.stdin.buffer.read(limit + 1)
    try:
        if len(payload) > limit:
            raise ValueError()
        items = json.loads(payload)
        if type(items) is not list or not 1 <= len(items) <= MAX_FILES:
            raise ValueError()
        result = inspect([base64.b64decode(data, validate=True) for data in items])
    except (ValueError, TypeError, RecursionError):
        result = dict(state="BLOCKED", reason="REQUEST")
    print(json.dumps(result, ensure_ascii=True))


if __name__ == "__main__":
    main()
