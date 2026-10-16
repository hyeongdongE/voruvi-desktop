"""Lint — Wiki health check. **고치기 전에 보고한다.**

자동 destructive correction 을 하지 않는다 (§33). lint 가 찾은 것은 report 와
candidate 로 남고, 무엇을 지울지는 사람과 provider 가 정한다. "정리했다" 가
"지웠다" 인 시스템은 되풀이해서 지식을 잃는다.

검사는 축별로 나뉘고 `lint all` 이 전부 돌린다 (§61).

    links        broken wikilink, orphan page
    index        index 와 ledger 불일치
    provenance   source 없는 주장, 확인되지 않는 참조
    schema       frontmatter 위반
    contradictions  미해결 KNOWLEDGE_CONFLICT
    stale        근거보다 오래된 주장, superseded 에 그냥 기대는 page
                 (`supersedes:` 로 선언한 역사 edge 는 뺀다)
    duplicates   거의 같은 page
    external     ledger 와 디스크 불일치
    gaps         Research Gap / Open Question (§34)
"""

from __future__ import annotations

from dataclasses import dataclass, field

from . import conflict as conflict_mod
from . import schema
from .gateway import Gateway

AXES = ("links", "index", "provenance", "schema", "contradictions", "stale",
        "duplicates", "external", "gaps", "sync")

#: Syncthing 이 두 장치에서 같은 파일이 동시에 바뀌었을 때 만드는 파일.
#: 지우지 않는다 — 사람이 쓴 내용이 그 안에 있다.
SYNC_CONFLICT = ".sync-conflict-"

#: 전송 계층이 만드는 것이라 ledger 에 없는 것이 정상인 경로.
SYNC_ARTIFACTS = (".stversions", ".stfolder", ".stignore")

SEVERITY = {"error": 0, "warning": 1, "info": 2}


@dataclass
class Finding:
    axis: str
    severity: str
    note_id: str
    detail: str

    def to_dict(self) -> dict:
        return {"axis": self.axis, "severity": self.severity,
                "note_id": self.note_id, "detail": self.detail}


@dataclass
class LintReport:
    axes: tuple[str, ...] = ()
    findings: list[Finding] = field(default_factory=list)
    checked: dict = field(default_factory=dict)

    def add(self, axis: str, severity: str, note_id: str, detail: str) -> None:
        self.findings.append(Finding(axis, severity, note_id, detail))

    @property
    def ok(self) -> bool:
        return not any(f.severity == "error" for f in self.findings)

    def to_dict(self) -> dict:
        ordered = sorted(self.findings,
                         key=lambda f: (SEVERITY.get(f.severity, 9), f.axis,
                                        f.note_id))
        counts: dict[str, int] = {}
        for finding in ordered:
            counts[finding.severity] = counts.get(finding.severity, 0) + 1
        return {
            "axes": list(self.axes),
            "ok": self.ok,
            "counts": counts,
            "checked": self.checked,
            "findings": [f.to_dict() for f in ordered],
        }


def lint(gateway: Gateway, *, axes: tuple[str, ...] = AXES,
         note_ids: tuple[str, ...] = ()) -> LintReport:
    """`note_ids` 를 주면 targeted lint 다 (§28 step 14 — 매번 전부 돌지 않는다)."""
    gateway.require()
    report = LintReport(axes=tuple(a for a in axes if a in AXES))
    with gateway.ledger.connect() as conn:
        rows = gateway.ledger.notes(conn)
        if note_ids:
            wanted = set(note_ids)
            rows = [row for row in rows if row["note_id"] in wanted]
        notes: dict[str, schema.Note] = {}
        missing_files: list[str] = []
        for row in rows:
            try:
                notes[row["note_id"]] = gateway.vault.read_note(row["path"])
            except OSError:
                missing_files.append(row["note_id"])
        report.checked = {"notes": len(rows), "axes": len(report.axes)}

        for note_id in missing_files:
            report.add("links", "error", note_id,
                       "ledger 에 있는데 Vault 에 파일이 없다")

        known = {row["note_id"] for row in gateway.ledger.notes(conn)}
        by_id = {row["note_id"]: row for row in rows}

        if "links" in report.axes:
            _links(report, gateway, conn, rows, notes, known)
        if "index" in report.axes:
            _index(report, gateway, conn)
        if "provenance" in report.axes:
            _provenance(report, gateway, conn, notes)
        if "schema" in report.axes:
            _schema(report, notes)
        if "contradictions" in report.axes:
            _contradictions(report, gateway, conn)
        if "stale" in report.axes:
            _stale(report, gateway, conn, by_id, notes)
        if "duplicates" in report.axes:
            _duplicates(report, notes)
        if "external" in report.axes:
            _external(report, gateway, by_id)
        if "gaps" in report.axes:
            _gaps(report, gateway, conn, notes)
        if "sync" in report.axes and not note_ids:
            _sync(report, gateway, conn)
    return report


def _links(report: LintReport, gateway: Gateway, conn, rows, notes, known) -> None:
    for note_id, note in notes.items():
        for target in note.links():
            if target not in known:
                report.add("links", "error", note_id,
                           f"broken link: [[{target}]] — 그런 note 가 없다")
    for row in rows:
        note_id = row["note_id"]
        if row["type"] in ("question", "source-summary"):
            continue
        backlinks = gateway.ledger.backlinks(conn, note_id)
        links = gateway.ledger.links(conn, note_id)
        if not backlinks and not links:
            report.add("links", "warning", note_id,
                       "orphan page: 들어오는 link 도 나가는 link 도 없다")
        elif not backlinks:
            report.add("links", "info", note_id,
                       "들어오는 link 가 없다 — index 외에는 도달 경로가 없다")


def _index(report: LintReport, gateway: Gateway, conn) -> None:
    """`index.md` 와 ledger 가 일치하는가 (§63)."""
    try:
        text = gateway.vault.read("wiki/index.md")
    except OSError:
        report.add("index", "error", "", "index.md 가 없다 — `reindex` 필요")
        return
    listed: list[str] = []
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("- [[") and "]]" in line:
            listed.append(line[4:line.index("]]")])
    ledger_ids = [row["note_id"] for row in gateway.ledger.notes(conn)]
    for note_id in ledger_ids:
        if note_id not in listed:
            report.add("index", "error", note_id, "index.md 에 항목이 없다")
    for note_id in listed:
        if note_id not in ledger_ids:
            report.add("index", "error", note_id,
                       "index.md 가 없는 page 를 가리킨다")
    duplicates = {n for n in listed if listed.count(n) > 1}
    for note_id in sorted(duplicates):
        report.add("index", "warning", note_id, "index.md 항목이 중복이다")


def _provenance(report: LintReport, gateway: Gateway, conn, notes) -> None:
    for note_id, note in notes.items():
        if note.type in ("question", "runbook"):
            continue
        if not note.sources:
            report.add("provenance", "error", note_id,
                       "사실적 주장에 source 가 없다 (§27)")
            continue
        problems = gateway._check_provenance(conn, note)  # noqa: SLF001
        for problem in problems:
            report.add("provenance", "error", note_id, problem)
        if schema.SOURCES_HEADING not in note.headings():
            report.add("provenance", "warning", note_id,
                       f"`{schema.SOURCES_HEADING}` section 이 없다")


def _schema(report: LintReport, notes) -> None:
    for note_id, note in notes.items():
        for problem in schema.validate(note, strict_provenance=False):
            report.add("schema", "error", note_id, problem)


def _contradictions(report: LintReport, gateway: Gateway, conn) -> None:
    for record in gateway.ledger.conflicts(conn):
        severity = "error" if record["kind"] == "KNOWLEDGE_CONFLICT" else "warning"
        report.add("contradictions", severity, record["note_id"] or "",
                   f"{record['kind']} 미해결 ({record['conflict_id']})")


def _declared_supersedes(gateway: Gateway, note_id: str, row, notes) -> set[str]:
    """`note_id` 가 frontmatter 로 **선언한** supersedes 대상.

    `notes` 에 이미 읽어 둔 것이 있으면 그것을 쓰고, targeted lint 라 빠져
    있으면 Vault 에서 읽는다 — 읽기만 한다 (§33).
    """
    note = notes.get(note_id)
    if note is None:
        try:
            note = gateway.vault.read_note(row["path"])
        except OSError:
            return set()
    return {str(x).strip() for x in note.meta.get("supersedes", [])
            if str(x).strip()}


def _stale(report: LintReport, gateway: Gateway, conn, by_id, notes) -> None:
    for note_id, note in notes.items():
        row = by_id.get(note_id)
        if row is None:
            continue
        if row["status"] == "superseded":
            for referrer in gateway.ledger.backlinks(conn, note_id):
                referrer_row = gateway.ledger.note(conn, referrer)
                if not referrer_row or referrer_row["status"] != "canonical":
                    continue
                # `supersedes: [note_id]` 를 선언한 page 가 그 page 를
                # 가리키는 것은 **역사 관계**다. 대체한 쪽이 대체된 쪽을
                # 가리키는 경로가 남아 있어야 과거 결정에 도달할 수 있다
                # (§18). 이것을 stale 로 보고하면 진짜 stale 의존이 그
                # 경고들 속에 묻힌다.
                #
                # 예외는 **이 edge 하나**에만 준다 — (referrer, supersedes,
                # note_id). superseded page 자체를 검사에서 빼지 않는다:
                # 선언하지 않은 다른 page 가 같은 page 에 의존하면 그것은
                # 여전히 stale 이다.
                if note_id in _declared_supersedes(gateway, referrer,
                                                   referrer_row, notes):
                    continue
                report.add("stale", "warning", referrer,
                           f"superseded page 를 가리킨다: [[{note_id}]]")
        newest = ""
        for ref in note.sources:
            prefix, _, value = ref.partition(":")
            if prefix != "source":
                continue
            source = conn.execute(
                "SELECT ingested_at FROM knowledge_sources WHERE source_id=?",
                (value,)).fetchone()
            if source and source["ingested_at"] > newest:
                newest = source["ingested_at"]
        if newest and str(row["updated_at"]) < newest:
            report.add("stale", "warning", note_id,
                       "page 가 자기 source 보다 오래됐다 — 갱신되지 않은 주장")


def _duplicates(report: LintReport, notes) -> None:
    items = sorted(notes.items())
    for index, (left_id, left) in enumerate(items):
        for right_id, right in items[index + 1:]:
            if left.type != right.type:
                continue
            score = conflict_mod.overlap(left.body, right.body)
            if score >= conflict_mod.DUPLICATE_THRESHOLD:
                report.add("duplicates", "warning", left_id,
                           f"거의 같은 page: {right_id} (겹침 {score:.2f})")


def _external(report: LintReport, gateway: Gateway, by_id) -> None:
    for note_id, row in by_id.items():
        disk = gateway.vault.digest(row["path"])
        if disk and disk != row["content_hash"]:
            report.add("external", "warning", note_id,
                       "EXTERNAL_EDIT_DETECTED — 디스크가 ledger 와 다르다 "
                       f"(`knowledge reconcile {note_id}`)")


def _sync(report: LintReport, gateway: Gateway, conn) -> None:
    """전송 계층이 Vault 에 남긴 것을 드러낸다.

    ## 왜 이 축이 필요했는가

    Syncthing 을 transport 로 붙이자 **lint 가 보지 못하는 지식**이 생겼다.
    두 장치가 같은 note 를 동시에 고치면 Syncthing 은 원본을 덮어쓰지 않고
    `<name>.sync-conflict-<date>-<time>-<device>.md` 를 함께 남긴다. 그 파일은
    ledger 에 없으므로 다른 모든 축이 지나친다 — 실측으로 사람이 쓴 내용이
    Vault 에 있는데 `lint ok=True` 가 나왔다.

    `_external` 축과 다른 것을 본다. 저것은 **ledger 에 있는 note 의 디스크
    내용이 달라진 것**을 보고, 이 축은 **ledger 에 아예 없는 파일**을 본다.

    지우지 않는다 (§13). 사람이 쓴 내용이고, 무엇을 남길지는 사람이 정한다.
    """
    root = gateway.vault.root
    known = {row["path"] for row in gateway.ledger.notes(conn)}
    generated = {"wiki/index.md", "wiki/log.md"}
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        try:
            relative = gateway.vault.relative(path)
        except ValueError:
            continue
        head = relative.split("/")[0]
        if head in SYNC_ARTIFACTS or head.startswith("."):
            continue
        if SYNC_CONFLICT in path.name:
            report.add("sync", "error", _owner(relative),
                       f"Syncthing 충돌 사본이 있다: {relative} — 두 장치가 같은 "
                       "파일을 동시에 고쳤다. 내용을 확인하고 합친 뒤 Gateway 를 "
                       "통해 commit 하라. 지우기 전에 반드시 읽을 것")
            continue
        if not relative.startswith("wiki/") or not relative.endswith(".md"):
            continue
        if relative in known or relative in generated:
            continue
        report.add("sync", "warning", path.stem,
                   f"ledger 에 없는 wiki 파일: {relative} — 다른 장치에서 만들어져 "
                   "동기화된 것으로 보인다. Gateway 를 지나지 않았으므로 canonical "
                   "이 아니다")


def _owner(relative: str) -> str:
    """충돌 사본의 이름에서 원래 note 를 되짚는다."""
    name = relative.rsplit("/", 1)[-1]
    return name.split(SYNC_CONFLICT)[0]


def _gaps(report: LintReport, gateway: Gateway, conn, notes) -> None:
    """Research Gap / Open Question (§34). **자동 web search 를 하지 않는다.**

    외부 정보를 canonical knowledge 에 임의로 섞지 않는다는 것이 §34 후단이다.
    그래서 여기서는 "자료로 해결되지 않은 것" 을 **표시만** 한다.
    """
    for note_id, note in notes.items():
        if note.type != "question":
            continue
        row = gateway.ledger.note(conn, note_id)
        if row and row["status"] == "canonical" and not note.sources:
            report.add("gaps", "info", note_id,
                       "Open Question: 아직 이를 해결하는 source 가 없다")
    for note_id, note in notes.items():
        if note.type == "question":
            continue
        gap = note.section("## Open Questions")
        if gap:
            report.add("gaps", "info", note_id,
                       "page 안에 미해결 질문이 있다 — question page 로 올릴지 검토")
