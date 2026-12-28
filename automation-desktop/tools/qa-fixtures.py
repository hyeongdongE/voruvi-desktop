"""Materialize authored test vectors outside the shipped app."""
import csv
import json
from pathlib import Path
import tempfile

root = Path(__file__).resolve().parents[2]
corpus = root / "tests/automation"
dest = Path(tempfile.mkdtemp(prefix="qa-", dir=root / "build"))
with (corpus / "expected.csv").open(encoding="utf8", newline="") as f:
    expected = {row["id"]: row for row in csv.DictReader(f)}
cases = []
for item in json.loads((corpus / "sales.json").read_text(encoding="utf8")):
    files = []
    for n, content in enumerate(item["files"], 1):
        name = item["id"] + "-" + str(n) + ".csv"
        (dest / name).write_bytes(content.encode(item["encoding"]))
        files.append(name)
    cases.append(dict(files=files, **expected[item["id"]]))
(dest / "expected.json").write_text(json.dumps(cases), encoding="utf8")
print(dest.name)
