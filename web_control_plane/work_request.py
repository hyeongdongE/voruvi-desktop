"""Small, deterministic structure for authenticated Web work intake.

The immutable Task objective remains the exact submitted text.  This module
only extracts explicit criteria or accepts criteria supplied by the operator;
it does not let a Worker invent success conditions after dispatch.
"""
from __future__ import annotations

import json
import hashlib
import re


class WorkRequestNeedsCriteria(ValueError):
    pass


_SECTION = re.compile(r"^\s*(?:#{1,4}\s*)?(완료\s*조건|검증\s*기준|성공\s*기준|acceptance\s*criteria|acceptance|constraints|제약|금지|non-goals?|산출물|artifacts?)\s*[:：]?\s*$", re.I)
_BULLET = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s+(.+?)\s*$")
_VAGUE = {"좋게 해줘", "개선해줘", "고쳐줘", "fix it", "improve it", "make it better"}
_ACCEPTANCE = {"완료조건", "검증기준", "성공기준", "acceptancecriteria", "acceptance"}
_CONSTRAINT = {"constraints", "제약"}
_NON_GOAL = {"금지", "nongoal", "nongoals"}
_ARTIFACT = {"산출물", "artifact", "artifacts"}


def _list(value: object, name: str) -> list[str]:
    if not isinstance(value, list) or not 1 <= len(value) <= 20:
        raise WorkRequestNeedsCriteria(f"{name} must contain 1–20 criteria")
    if not all(isinstance(item, str) and 1 <= len(item.strip()) <= 500
               for item in value):
        raise WorkRequestNeedsCriteria(f"{name} contains an invalid criterion")
    normalized = [item.strip() for item in value]
    if len(set(normalized)) != len(normalized):
        raise WorkRequestNeedsCriteria(f"{name} contains duplicates")
    return normalized


def structure_request(original: str, *, acceptance_criteria: object = None) -> tuple[list[str], dict]:
    if not isinstance(original, str) or not original.strip():
        raise WorkRequestNeedsCriteria("original request is empty")
    sections: dict[str, list[str]] = {
        "acceptance": [], "constraints": [], "non_goals": [], "artifacts": []}
    current = ""
    for line in original.splitlines():
        heading = _SECTION.fullmatch(line)
        if heading:
            label = re.sub(r"[\s-]", "", heading.group(1).lower())
            current = ("acceptance" if label in _ACCEPTANCE else
                       "constraints" if label in _CONSTRAINT else
                       "non_goals" if label in _NON_GOAL else "artifacts")
            continue
        bullet = _BULLET.fullmatch(line)
        if current and bullet:
            sections[current].append(bullet.group(1))
    if acceptance_criteria is not None:
        criteria = _list(acceptance_criteria, "acceptance_criteria")
        source = "OPERATOR_SUPPLIED"
    elif sections["acceptance"]:
        criteria = _list(sections["acceptance"], "explicit acceptance section")
        source = "EXPLICIT_REQUEST_SECTION"
    else:
        compact = " ".join(original.split())
        if compact.lower().rstrip(".!?。") in _VAGUE or len(compact) > 200:
            raise WorkRequestNeedsCriteria(
                "complex or ambiguous request needs explicit acceptance criteria")
        criteria = [f"원문 요청의 명시적 결과를 확인하고 검증 가능한 근거를 남긴다: {compact}"]
        source = "SIMPLE_REQUEST_DERIVED"
    first = next((line.strip() for line in original.splitlines() if line.strip()), "")
    return criteria, {
        "contract_version": 1,
        "original_request_sha256": hashlib.sha256(original.encode("utf-8")).hexdigest(),
        "acceptance_sha256": hashlib.sha256(json.dumps(
            criteria, ensure_ascii=False, separators=(",", ":")).encode("utf-8")).hexdigest(),
        "objective_summary": first[:300],
        "acceptance_source": source,
        "constraints": sections["constraints"],
        "non_goals": sections["non_goals"],
        "requested_artifacts": sections["artifacts"],
        "criteria_frozen_before_execution": True,
    }
