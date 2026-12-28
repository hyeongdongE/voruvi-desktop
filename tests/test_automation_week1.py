"""Synthetic sales corpus. The packaged engine has no access to the oracle."""
import base64
from collections import Counter
import csv
from decimal import Decimal
import json
from pathlib import Path
import tempfile
import unittest

from automation_engine.preflight import inspect, KEYS, MAX_BYTES
from personal_tools.factory import ToolFactory
from personal_tools.model import ToolError

ROOT = Path(__file__).parent / "automation"


def inputs():
    for case in json.loads((ROOT / "sales.json").read_text(encoding="utf8")):
        yield case, [text.encode(case["encoding"]) for text in case["files"]]


def expected():
    with (ROOT / "expected.csv").open(encoding="utf8", newline="") as f:
        return list(csv.DictReader(f))


def compare():
    """Compare with the existing CSV preview, never confirm or write a user file."""
    rows = []
    with tempfile.TemporaryDirectory() as tmp:
        factory = ToolFactory(Path(tmp))
        for case, files in inputs():
            result = inspect(files)
            data = [{"name": f"source{i}.csv", "data": base64.b64encode(b).decode("ascii")}
                    for i, b in enumerate(files)]
            try:
                old = factory.action("preview", {
                    "text": "여러 CSV 파일을 합치고 중복을 제거해 줘",
                    "inputs": data, "keys": list(KEYS)})
                status = "DEDUPLICATED" if old["summary"]["duplicates"] else "PREVIEW"
            except ToolError as exc:
                status = "BLOCKED_" + exc.code
            rows.append((case["id"], case["name"], status, result["state"]))
    return rows


class SalesTest(unittest.TestCase):
    def test_oracle(self):
        answers = expected()
        self.assertEqual(len(answers), 30)
        self.assertEqual(Counter(a["group"] for a in answers),
                         dict(normal=12, format=6, duplicate=6, amount=6))
        self.assertEqual(len({a["id"] for a in answers}), 30)
        for (case, files), reference in zip(inputs(), answers, strict=True):
            with self.subTest(case=case["id"]):
                self.assertEqual(case["id"], reference["id"])
                result = inspect(files)
                for key in ("state", "reason", "rows", "held", "total", "candidate", "pending"):
                    self.assertEqual(str(result.get(key, "")), reference[key], key)
                if result["state"] != "BLOCKED":
                    self.assertEqual(Decimal(result["total"]),
                                     Decimal(result["candidate"]) + Decimal(result["pending"]))

    def test_limits(self):
        for batch in ([], [b"x"] * 9, [b"x" * (MAX_BYTES + 1)]):
            self.assertEqual(inspect(batch)["reason"], "LIMIT")

    def test_no_partial_total(self):
        good = "거래처,주문번호,주문행,금액\n신규,001,2,50.00\n".encode()
        self.assertNotIn("total", inspect([good, b"\x00"]))
        self.assertEqual(inspect([good, good])["examples"], [{"file": 1, "row": 2}, {"file": 2, "row": 2}])
        self.assertEqual(inspect([good.replace(b"50.00", b"33.19")])["candidate"], "33.19")

    def test_difference_report(self):
        with (ROOT / "baseline.csv").open(encoding="utf-8-sig", newline="") as f:
            self.assertEqual(list(csv.reader(f))[1:], [list(row) for row in compare()])


if __name__ == "__main__":
    unittest.main()
