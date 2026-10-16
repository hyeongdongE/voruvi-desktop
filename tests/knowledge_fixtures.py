"""Knowledge 테스트용 격리 도구.

Vault 와 ledger 를 **둘 다** 임시 디렉터리에 만든다. 저장소 안에 만들면
`harness/fingerprint.py` 가 그것을 코드 지문에 넣어 테스트를 돌리는 것만으로
진행 중 task 의 검증 근거가 STALE 이 된다.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from knowledge import schema
from knowledge.gateway import Gateway

REPO = Path(__file__).resolve().parents[1]


#: fixture page 를 서로 충분히 다르게 만드는 어휘. note_id 로 결정론적으로 고른다.
#:
#: 이것이 없으면 fixture 가 만든 page 들이 **실제 중복 탐지에 걸린다** (실측).
#: 탐지기를 약하게 고치는 대신 fixture 를 현실적으로 만든다 — 탐지기를 깎으면
#: 진짜 중복을 놓친다.
VOCABULARY = (
    ("routing", "라우팅", "실행자 선택", "프로파일"),
    ("evidence", "근거", "검증", "지문"),
    ("checkpoint", "기록점", "회복", "인계"),
    ("context", "예산", "계층", "확장"),
    ("vault", "지식", "색인", "링크"),
    ("gate", "관문", "완료", "판정"),
)


def note_text(note_id: str, *, type: str = "concept", claims=(),
              sources=("repo:README.md",), status: str = "candidate",
              extra_body: str = "", title: str | None = None,
              **meta: object) -> str:
    words = VOCABULARY[sum(note_id.encode("utf-8")) % len(VOCABULARY)]
    body = [f"# {title or note_id}", "",
            f"{note_id} 는 {words[0]} {words[1]} 을 다루는 page 다.", "",
            "## Current Synthesis", ""]
    body += [f"- {claim}" for claim in (claims or [
        f"{note_id} 에서 {words[1]} 은 {words[2]} 로 결정된다.",
        f"{words[0]} 의 {words[3]} 는 {note_id} 가 정의한다.",
    ])]
    if extra_body:
        body += ["", extra_body]
    body += ["", "## Sources", ""]
    body += [f"- `{ref}`" for ref in sources]
    note = schema.Note({
        "id": note_id, "type": type, "status": status,
        "created": schema.today(), "updated": schema.today(),
        "sources": list(sources), "tags": ["ai-company"], **meta,
    }, "\n".join(body) + "\n")
    return schema.render(note)


class KnowledgeCase(unittest.TestCase):
    """Vault + ledger 를 세운 뒤 gateway 를 준다."""

    def setUp(self) -> None:
        from knowledge.bootstrap import initialize

        self._temp = tempfile.TemporaryDirectory(prefix="knowledge-test-")
        self.addCleanup(self._temp.cleanup)
        base = Path(self._temp.name)
        self.vault_path = base / "brain"
        self.db_path = base / "state" / "harness.db"
        initialize(REPO, self.vault_path, db_path=self.db_path)
        self.gateway = self._gateway()

    def _gateway(self) -> Gateway:
        return Gateway(REPO, vault=self.vault_path, db_path=self.db_path,
                       company_session_id="cs_test")

    # ------------------------------------------------------------ 편의

    def canonical(self, note_id: str, **kwargs) -> dict:
        """후보를 만들고 결정론적 검증을 거쳐 canonical 로 올린다."""
        content = kwargs.pop("content", None) or note_text(note_id, **kwargs)
        submitted = self.gateway.submit_candidate(
            content, writer="codex", provider="codex", kind="new",
            reason=f"seed {note_id}", base_version=0, base_hash="")
        return self.gateway.promote(submitted["candidate_id"])

    def write_source(self, name: str, text: str) -> Path:
        path = Path(self._temp.name) / "inbox" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path
