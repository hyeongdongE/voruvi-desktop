"""의미 충돌 탐지 — 모순을 **지우지 않고 드러낸다**.

## 두 충돌은 다른 것이다 (§17)

    WRITE_CONFLICT      기술적 동시 수정. 같은 note, stale version.
                        → ledger 가 판정한다 (gateway.py)
    KNOWLEDGE_CONFLICT  내용 의미가 서로 모순.
                        → 이 파일이 판정한다

하나로 접으면 "동시에 고쳤다" 와 "서로 다른 말을 한다" 를 구분해 셀 수 없다.

## 왜 LLM 판정을 쓰지 않는가

Knowledge Gateway 는 결정론적 control plane 쪽이다. provider 에게 "이거
모순이냐" 를 물으면 판정이 provider 가용성과 비결정성에 묶이고, 무엇보다
**모순을 만든 provider 가 자기 모순을 판정**하게 된다.

그래서 여기서 하는 것은 판정이 아니라 **surface** 다. 기계가 확실히 말할 수
있는 것(같은 주제 + 반대 극성, 명시적 `contradicts:` 선언, 중복 page)만
KNOWLEDGE_CONFLICT 로 올리고, 해결은 사람과 provider 의 일로 남긴다.
자동 destructive correction 을 하지 않는다 (§33).

## 놓치는 것

의미 모순 전부를 잡지는 못한다. 완곡한 표현, 조건이 다른 주장, 숫자만 다른
주장은 통과한다. 그것을 "탐지했다" 고 적지 않는다 — `lint` 가 provenance 와
stale claim 을 함께 보고하고, 사람이 읽는 `## Contradictions` section 이
최종 안전망이다.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from . import schema
from .search import Scorer, overlap, tokenize

#: 주장이 부정/금지를 담고 있는가.
NEGATIVE = (
    r"아니다", r"아니라", r"아님", r"않는다", r"않음", r"않아", r"없다", r"없음",
    r"못한다", r"금지", r"말라", r"마라", r"불가", r"제외", r"해당하지",
    r"\bnot\b", r"\bnever\b", r"\bno\b", r"\bnone\b", r"\bwithout\b",
    r"\bexcept\b", r"\bexcluded\b", r"\bforbidden\b", r"\bfalse\b", r"!=",
)

#: 강한 보편 주장. 반대 극성과 만나면 모순 신호가 세다.
UNIVERSAL = (
    r"항상", r"반드시", r"모든", r"필수", r"무조건", r"언제나",
    r"\balways\b", r"\bmust\b", r"\brequired\b", r"\ball\b", r"\bevery\b",
)

NEGATIVE_RE = re.compile("|".join(NEGATIVE), re.IGNORECASE)
UNIVERSAL_RE = re.compile("|".join(UNIVERSAL), re.IGNORECASE)

#: 같은 주제로 볼 최소 겹침. 낮추면 무관한 문장이 모순으로 올라온다.
TOPIC_THRESHOLD = 0.34

#: ## 겹침 하나로는 부족하다
#:
#: §17 의 예시가 그것을 보여 준다.
#:
#:     기존:   HIGH risk 자체는 Claude 호출 조건이 아니다
#:     후보:   HIGH 작업은 항상 Claude 독립 검증이 필요하다
#:
#: 사람은 즉시 모순으로 읽지만 Jaccard 겹침은 0.17 이다 — 두 문장이 실제로
#: 공유하는 낱말은 둘(`high`, `claude`)뿐이기 때문이다. 임계값을 그만큼
#: 낮추면 무관한 문장 쌍이 쏟아진다.
#:
#: 그래서 두 번째 축을 둔다: **변별력 있는 공통 용어**. 코퍼스의 몇 할에
#: 나오는가로 잰다 — 이 Vault 에서 `claude` 는 흔하고 `high` 는 드물다.
#: 공통 용어 중 드문 것이 하나라도 있고 극성이 반대면 모순 후보다.
#:
#: 비율로 재는 이유는 `Scorer.rarity` 의 주석에 있다 — df 가중치는 코퍼스
#: 크기에 따라 절대값이 움직여서 고정 임계값과 함께 쓸 수 없다.
DISTINCTIVE_DF_RATIO = 0.34

#: 변별력 축을 쓸 때도 최소한 이만큼은 닮아야 한다. 공통 용어 하나만으로
#: 올리면 "Claude" 가 들어간 모든 부정문이 서로 모순이 된다.
ANCHOR_FLOOR = 0.12

#: 변별력 축이 요구하는 최소 공통 용어 수.
ANCHOR_SHARED = 2

#: 이 이상 겹치면 같은 말을 두 번 쓴 것으로 본다 (§33 duplicate/near-duplicate).
DUPLICATE_THRESHOLD = 0.82


@dataclass
class Contradiction:
    existing_note: str
    existing_claim: str
    candidate_claim: str
    topic_overlap: float
    signal: str

    def to_dict(self) -> dict:
        return {
            "existing_note": self.existing_note,
            "existing_claim": self.existing_claim,
            "candidate_claim": self.candidate_claim,
            "topic_overlap": round(self.topic_overlap, 3),
            "signal": self.signal,
        }


@dataclass
class ConflictReport:
    contradictions: list[Contradiction] = field(default_factory=list)
    declared: list[str] = field(default_factory=list)
    duplicates: list[tuple[str, float]] = field(default_factory=list)

    def __bool__(self) -> bool:
        return bool(self.contradictions or self.declared or self.duplicates)

    def to_dict(self) -> dict:
        return {
            "contradictions": [c.to_dict() for c in self.contradictions],
            "declared_contradicts": sorted(self.declared),
            "near_duplicates": [{"note_id": n, "overlap": round(s, 3)}
                                for n, s in self.duplicates],
        }


def polarity(claim: str) -> str:
    return "negative" if NEGATIVE_RE.search(claim) else "positive"


def _universal(claim: str) -> bool:
    return bool(UNIVERSAL_RE.search(claim))


def compare_claims(existing: str, candidate: str,
                   scorer: Scorer | None = None) -> tuple[bool, str, float]:
    """두 주장이 모순 신호를 보이는가. (모순?, 신호 이름, 주제 겹침)

    극성이 같으면 모순이 아니다 — 그것이 첫 관문이고 가장 많이 걸러 낸다.
    """
    score = overlap(existing, candidate)
    if polarity(existing) == polarity(candidate):
        return False, "", score

    strength = "universal_vs_negation" if (_universal(existing)
                                           or _universal(candidate)) else ""
    if score >= TOPIC_THRESHOLD:
        return True, strength or "opposite_polarity", score

    # ## 약한 겹침에서는 극성만으로 판정하지 않는다
    #
    # "반대 극성 + 공통 용어 둘" 만 요구했더니 초기 seed 20장에서 **거짓 양성이
    # 쏟아졌다.** 한국어 설명문은 "…하지 않는다", "…없다" 를 늘 쓰기 때문에
    # 관련 없는 두 문장이 자주 반대 극성이 된다.
    #
    # 그래서 약한 겹침 경로는 §17 이 실제로 가리킨 형태만 받는다 — 한쪽이
    # **보편 주장**(항상·반드시·모든·always·must)을 하고 다른 쪽이 그것을
    # 부정하는 경우. 강한 겹침(TOPIC_THRESHOLD 이상)은 위에서 이미 통과했다.
    if not strength:
        return False, "", score
    if scorer is None or score < ANCHOR_FLOOR:
        return False, "", score
    shared = set(tokenize(existing)) & set(tokenize(candidate))
    if len(shared) < ANCHOR_SHARED:
        return False, "", score
    anchors = sorted(t for t in shared
                     if scorer.rarity(t) <= DISTINCTIVE_DF_RATIO)
    if not anchors:
        return False, "", score
    return True, f"{strength}:{','.join(anchors[:3])}", score


def against_note(candidate: schema.Note, existing: schema.Note,
                 scorer: Scorer | None = None) -> list[Contradiction]:
    """후보와 기존 canonical note 한 장을 견준다.

    이미 `## Contradictions` 계열 section 에 적혀 있는 주장은 **다시 올리지
    않는다** — 사람이 이미 그 모순을 알고 명시적으로 관리하고 있다는 뜻이고,
    매번 다시 보고하면 report 가 노이즈가 되어 새 모순이 묻힌다.
    """
    known = "\n".join(existing.section(h) for h in schema.CONTRADICTION_HEADINGS)
    known_tokens = set(tokenize(known))
    out: list[Contradiction] = []
    seen: set[tuple[str, str]] = set()
    for existing_claim in existing.claims():
        for candidate_claim in candidate.claims():
            clash, signal, score = compare_claims(existing_claim,
                                                  candidate_claim, scorer)
            if not clash:
                continue
            key = (existing_claim, candidate_claim)
            if key in seen:
                continue
            if known_tokens and overlap(candidate_claim, known) >= TOPIC_THRESHOLD:
                continue
            seen.add(key)
            out.append(Contradiction(existing.note_id, existing_claim,
                                     candidate_claim, score, signal))
    return out


def detect(candidate: schema.Note, existing_notes: dict[str, schema.Note],
           *, skip_self: bool = True) -> ConflictReport:
    """후보를 기존 canonical 집합 전체와 견준다."""
    report = ConflictReport()
    declared = {str(x).strip() for x in candidate.meta.get("contradicts", [])}
    superseded = {str(x).strip() for x in candidate.meta.get("supersedes", [])}
    report.declared = sorted(declared)

    # 변별력은 코퍼스에 대해서만 정의된다. 후보와 기존 canonical 의 주장
    # 전체를 코퍼스로 삼는다 — 그래야 "이 Vault 에서 흔한 말" 이 판정된다.
    corpus = [tokenize(claim) for claim in candidate.claims()]
    for note in existing_notes.values():
        corpus.extend(tokenize(claim) for claim in note.claims())
    scorer = Scorer(corpus)

    candidate_text = candidate.body
    for note_id, existing in existing_notes.items():
        if skip_self and note_id == candidate.note_id:
            continue
        if note_id in superseded:
            # 명시적으로 대체하는 page 와는 모순이 **정상**이다. 그것이
            # supersedes 의 뜻이다. 다시 conflict 로 올리면 정상 대체가
            # 매번 사람 손을 요구한다.
            continue
        report.contradictions.extend(against_note(candidate, existing, scorer))
        if existing.type == candidate.type:
            score = overlap(candidate_text, existing.body)
            if score >= DUPLICATE_THRESHOLD:
                report.duplicates.append((note_id, score))
    report.contradictions.sort(key=lambda c: (-c.topic_overlap, c.existing_note))
    report.duplicates.sort(key=lambda pair: -pair[1])
    return report
