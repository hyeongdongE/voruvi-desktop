"""Obsidian 대시보드 — 학습 루프를 **보는 창**. 지식이 아니라 projection 이다.

    _system/reports/learning.md     무엇을 거뒀고, 무엇을 버렸고, 무엇이 다시 쓰였나
    _system/reports/candidates.md   승인을 기다리는 교훈 (본문 · 판정 이유 · 승인 명령)

`wiki/index.md` 와 같은 지위다 — ledger 에서 **생성**하고, 사람이 고칠 대상이
아니다. Obsidian 에서 고쳐도 다음 생성 때 덮어쓰인다. canonical 도 아니고
lifecycle 도 없다. 그래서 Gateway 후보를 지나지 않고 직접 쓴다. `wiki/` 밖에
두는 이유도 같다 — note 가 아니므로 검색·lint·중복 탐지에 섞이면 안 된다.

## 승인은 여기서 하지 않는다

페이지는 승인 **명령**을 보여줄 뿐이다. frontmatter 를 고쳐 승인하는 길을 열면
Obsidian 편집(= Syncthing 으로 들어온 파일)이 lifecycle 권한을 갖게 된다 —
외부 편집은 승격이 아니라는 원칙(`WIKI_SCHEMA` §2, §8)을 깨는 길이다.

## 바뀔 때만 쓴다

생성 시각을 본문에 넣으면 10분마다 파일이 바뀌어 Syncthing 이 쉬지 않는다.
그래서 시각 대신 **기록의 최신 시각**(as of)을 적고, 내용이 같으면 쓰지 않는다.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from . import growth, schema
from .gateway import Gateway

LEARNING = "_system/reports/learning.md"
CANDIDATES = "_system/reports/candidates.md"

HEADER = ("> [!info] 생성 파일 — `python -m company knowledge dashboard` 가 ledger 에서 "
          "만든다. 고쳐도 다음 갱신에 덮어쓰인다. 지식이 아니라 학습 루프의 창이다.")

STATUS_LABEL = {
    "CANDIDATE_CREATED": "후보 생성", "NO_REUSABLE_KNOWLEDGE": "배울 것 없음",
    "NEEDS_SEMANTIC_EXTRACTION": "추출 필요", "FAILED": "실패", "PENDING": "진행 중",
}


def build(gateway: Gateway, *, db_path: Path | str | None = None,
          recent: int = 15) -> dict[str, str]:
    """두 페이지의 본문. 읽기만 한다."""
    root = gateway.root
    report = growth.collect(root, db_path=db_path, recent=recent)
    weekly = growth.learned(root, db_path=db_path, days=7)
    with gateway.ledger.connect() as conn:
        pending = [c for c in gateway.ledger.candidates(conn)
                   if c["status"] in ("CANDIDATE", "VALIDATED")]
        harvests = [dict(r) for r in conn.execute(
            "SELECT harvest_id,source_kind,source_ref,status,decisions_json,"
            "updated_at FROM knowledge_harvests ORDER BY updated_at DESC, harvest_id")]
        reuse = [dict(r) for r in conn.execute(
            "SELECT note_id,candidate_id,stage,consumer,task_id,query,created_at "
            "FROM knowledge_reuse ORDER BY created_at DESC, reuse_id LIMIT ?",
            (recent,))]
        events = [dict(r) for r in conn.execute(
            "SELECT kind,candidate_id,note_id,reason,created_at FROM "
            "knowledge_autonomy_log ORDER BY created_at DESC, rowid DESC")]
        trust = [dict(r) for r in conn.execute(
            "SELECT note_id,trust,reason,updated_at FROM knowledge_trust "
            "ORDER BY updated_at DESC")]
        reviews = [dict(r) for r in conn.execute(
            "SELECT candidate_id,reviewer_provider,verdict,detail_json,created_at "
            "FROM knowledge_reviews ORDER BY created_at")]
    decisions = _decisions_by_candidate(harvests)
    states = {}
    for event in reversed(events):             # 오래된 것부터 — 마지막 것이 남는다
        if event["candidate_id"]:
            states[event["candidate_id"]] = event
    latest_review = {r["candidate_id"]: r for r in reviews}
    stamps = [h["updated_at"] for h in harvests] + [c["updated_at"] for c in pending]
    stamps += [r["created_at"] for r in reuse] + [e["created_at"] for e in events[:1]]
    stamps += [t["updated_at"] for t in trust[:1]]
    stamps.append(report.get("knowledge", {}).get("last_knowledge_write") or "")
    as_of = max((s for s in stamps if s), default="")
    titles = {c["candidate_id"]: schema.parse(c["content"]).title for c in pending}
    titles.update({d_id: d.get("title", "") for d_id, d in decisions.items()})
    return {LEARNING: _learning(report, weekly, harvests, reuse, as_of, recent,
                                titles) + _autonomy(events, trust, titles, recent),
            CANDIDATES: _candidates(pending, decisions, as_of, states, latest_review)}


def write(gateway: Gateway, *, db_path: Path | str | None = None) -> dict[str, Any]:
    """바뀐 페이지만 쓴다. Vault 가 없으면 아무것도 하지 않고 이유를 돌려준다."""
    status = gateway.status()
    if not status.get("available"):
        return {"available": False, "reason": status.get("reason", "UNAVAILABLE"),
                "written": []}
    written = []
    for relative, text in build(gateway, db_path=db_path).items():
        target = gateway.vault.resolve(relative)
        if target.exists() and target.read_text(encoding="utf-8") == text:
            continue
        gateway.vault.atomic_write(relative, text)
        written.append(relative)
    return {"available": True, "written": written,
            "unchanged": sorted({LEARNING, CANDIDATES} - set(written))}


# ------------------------------------------------------------------ 페이지

def _frontmatter(title: str, as_of: str) -> list[str]:
    return ["---", f"title: {title}", "generated: true", f"as_of: {as_of}",
            "tags:", "  - ai-company/report", "---", ""]


def _decisions_by_candidate(harvests: list[dict]) -> dict[str, dict]:
    out = {}
    for h in harvests:
        for d in json.loads(h["decisions_json"] or "[]"):
            if d.get("candidate_id"):
                out[d["candidate_id"]] = {**d, "source": f"{h['source_kind']}:"
                                                       f"{h['source_ref']}"}
    return out


def _cell(text: Any, limit: int = 90) -> str:
    value = " ".join(str(text or "").split()).replace("|", "\\|")
    return value if len(value) <= limit else value[: limit - 1] + "…"


def _learning(report: dict, weekly: dict, harvests: list[dict],
              reuse: list[dict], as_of: str, recent: int,
              titles: dict[str, str]) -> str:
    m = report.get("metrics", {})
    k = report.get("knowledge", {})
    lines = [*_frontmatter("Learning Loop", as_of), "# Learning Loop", "",
             HEADER, "", f"기록 기준 시각: `{as_of or '-'}`", "",
             "## 지금 브레인", "",
             "| 항목 | 값 |", "|---|---|",
             f"| canonical note | {k.get('notes_by_status', {}).get('canonical', 0)} |",
             f"| 승인 대기 후보 | {k.get('candidates_by_status', {}).get('VALIDATED', 0)} "
             f"검증 통과 · {k.get('candidates_by_status', {}).get('CANDIDATE', 0)} 검토 필요 |",
             f"| Experience 후보 누적 | {m.get('experience_candidates_created', 0)} |",
             f"| 노이즈로 버린 교훈 | {m.get('lessons_rejected_as_noise', 0)} |",
             f"| 중복 · 모순 | {m.get('duplicate_lessons_rejected', 0)} · "
             f"{m.get('contradictions_discovered', 0)} |",
             f"| 재사용 기록 | {_metric(m.get('knowledge_reuse_events'))} |",
             f"| harvest 실패 | {_metric(m.get('harvest_failures'))} |",
             "", "승인 대기 교훈은 [[candidates|후보 검토]] 에 있다.", "",
             "## 이번 주에 배운 것", ""]
    new = weekly.get("new_experiences") or []
    if new:
        lines += [f"- **{titles.get(c['candidate_id']) or c['note_id']}** — "
                  f"{c['status']} · `{c['note_id']}`" for c in new]
    else:
        lines.append("- 새 Experience 없음")
    if weekly.get("canonicalized"):
        lines += ["", "승인되어 canonical 이 된 것:", ""]
        lines += [f"- [[{n}]]" for n in weekly["canonicalized"]]
    lines += ["", "## 버린 교훈과 이유", ""]
    noise = weekly.get("rejected_as_noise") or []
    if noise:
        lines += ["| 출처 | 교훈 | 판정 | 이유 |", "|---|---|---|---|"]
        for n in noise[:recent]:
            reason = n.get("failed")
            reason = ", ".join(reason) if isinstance(reason, list) else reason
            lines.append(f"| {_cell(n['source'], 40)} | {_cell(n.get('title'), 60)} | "
                         f"{n.get('relation') if n.get('relation') == 'DUPLICATE' else n.get('verdict')} "
                         f"| {_cell(reason, 60)} |")
    else:
        lines.append("- 이번 주 없음")
    lines += ["", "## 최근 harvest", "",
              "| 시각 | 출처 | 결과 | 교훈 |", "|---|---|---|---|"]
    interesting = [h for h in harvests if h["status"] != "NO_REUSABLE_KNOWLEDGE"]
    for h in (interesting or harvests)[:recent]:
        titles = [d.get("title") for d in json.loads(h["decisions_json"] or "[]")]
        lines.append(f"| {h['updated_at'][:16]} | {h['source_kind']}:{_cell(h['source_ref'], 24)} "
                     f"| {STATUS_LABEL.get(h['status'], h['status'])} "
                     f"| {_cell('; '.join(t for t in titles if t), 70)} |")
    by_status = report.get("harvest", {}).get("by_status", {})
    lines += ["", "전체: " + " · ".join(f"{STATUS_LABEL.get(s, s)} {n}"
                                        for s, n in sorted(by_status.items())), "",
              "## 다시 쓰인 지식", ""]
    if reuse:
        lines += ["| 시각 | 지식 | 단계 | 누가 | Task |", "|---|---|---|---|---|"]
        for r in reuse:
            ref = r["note_id"] or r["candidate_id"]
            lines.append(f"| {r['created_at'][:16]} | {_cell(ref, 45)} | {r['stage']} "
                         f"| {r['consumer']} | {r['task_id'] if r['task_id'] is not None else '-'} |")
    else:
        lines.append("- 아직 없음")
    lines += ["", "재사용은 **썼다는 사실**이다. 옳았다는 뜻이 아니다.", ""]
    return "\n".join(lines)


def _metric(value: Any) -> str:
    return "계측 안 됨" if isinstance(value, dict) else str(value if value is not None else 0)


AUTONOMY_LABEL = {
    "PROMOTED": "자동 승격", "REJECTED": "검토 FAIL → 거부", "REVIEWED": "독립 검토",
    "COOLING": "대기 중", "HUMAN_REQUIRED": "사람 승인 필요", "BLOCKED": "보류",
    "REVIEW_QUEUED": "검토 대기", "ESTABLISHED": "신뢰 확립", "CONTESTED": "반박됨",
    "ERROR": "오류",
}


def _autonomy(events: list[dict], trust: list[dict], titles: dict[str, str],
              recent: int) -> str:
    lines = ["## 자율 루프", "",
             "사람 대신 **독립 AI 검토 + 대기 기간 + 실제 사용 결과**가 교훈을 판정한다. "
             "보안 경계와 대체 교훈만 사람이 승인한다.", ""]
    shown = [e for e in events if e["kind"] not in ("COOLING", "REVIEW_QUEUED")][:recent]
    if shown:
        lines += ["| 시각 | 결정 | 교훈 | 이유 |", "|---|---|---|---|"]
        for e in shown:
            title = titles.get(e["candidate_id"] or "") or e["note_id"] or ""
            lines.append(f"| {e['created_at'][:16]} | {AUTONOMY_LABEL.get(e['kind'], e['kind'])} "
                         f"| {_cell(title, 50)} | {_cell(e['reason'], 80)} |")
    else:
        lines.append("- 아직 자율 결정 없음")
    lines += ["", "### 자동 승격된 지식의 신뢰", ""]
    if trust:
        label = {"provisional": "잠정", "established": "확립", "contested": "반박됨"}
        lines += [f"- [[{t['note_id']}]] — **{label.get(t['trust'], t['trust'])}** · "
                  f"{_cell(t['reason'], 80)}" for t in trust]
    else:
        lines.append("- 아직 없음")
    lines.append("")
    return "\n".join(lines)


def _candidates(pending: list[dict], decisions: dict[str, dict], as_of: str,
                states: dict[str, dict] | None = None,
                reviews: dict[str, dict] | None = None) -> str:
    states, reviews = states or {}, reviews or {}
    lines = [*_frontmatter("Knowledge Candidates", as_of), "# 승인 대기 후보", "",
             HEADER, "",
             "승인·거부는 여기서 하지 않는다. 아래 명령을 서버에서 실행한다 — "
             "Obsidian 편집은 승인이 아니다.", ""]
    if not pending:
        lines += ["- 대기 중인 후보 없음", ""]
        return "\n".join(lines)
    order = {"VALIDATED": 0, "CANDIDATE": 1}
    for c in sorted(pending, key=lambda c: (order[c["status"]], c["created_at"],
                                            c["candidate_id"])):
        note = schema.parse(c["content"])
        decision = decisions.get(c["candidate_id"], {})
        label = "검증 통과" if c["status"] == "VALIDATED" else "검토 필요 (검증 미통과)"
        lines += [f"## {note.title}", "",
                  f"- 상태: **{label}** · 종류: `{note.meta.get('experience_type') or note.type}`"
                  f" · 제출: {c['writer']} ({c['created_at'][:10]})",
                  f"- note id: `{c['note_id']}` · candidate: `{c['candidate_id']}`"]
        if decision.get("source"):
            lines.append(f"- 출처: `{decision['source']}`")
        if c["status"] == "CANDIDATE" and c.get("decision"):
            lines.append(f"- 막힌 이유: {_cell(c['decision'], 300)}")
        lesson = note.section("## Lesson")
        if lesson:
            lines += ["", "> [!tip] 교훈", *[f"> {line}" for line in lesson.splitlines()]]
        for heading in ("## Problem", "## Applies When", "## Does Not Apply When"):
            body = note.section(heading)
            if body:
                lines += ["", f"**{heading[3:]}**", "", body]
        state = states.get(c["candidate_id"])
        if state:
            lines.append(f"- 자율 상태: **{AUTONOMY_LABEL.get(state['kind'], state['kind'])}**"
                         f" — {_cell(state['reason'], 200)}")
        verdict = reviews.get(c["candidate_id"])
        if verdict:
            detail = json.loads(verdict["detail_json"] or "{}")
            lines.append(f"- 독립 검토: {verdict['reviewer_provider']} → **{verdict['verdict']}**")
            lines += [f"    - {_cell(issue, 200)}" for issue in detail.get("issues", [])[:3]]
        axes = decision.get("axes") or {}
        if axes:
            lines += ["", "**판정**", ""]
            lines += [f"- {'✅' if v.get('ok') else '❌'} {axis} — {v.get('reason', '')}"
                      for axis, v in axes.items()]
        if note.sources:
            lines += ["", "**근거**: " + " · ".join(f"`{s}`" for s in note.sources)]
        lines += ["", "```bash",
                  f"python -m company knowledge --provider human promote {c['candidate_id']}",
                  f"python -m company knowledge --provider human reject {c['candidate_id']} "
                  "--reason \"...\"",
                  "```", ""]
    return "\n".join(lines)
