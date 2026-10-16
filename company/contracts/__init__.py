"""Artifact 계약 모음.

이 패키지를 import 하면 일곱 타입이 전부 레지스트리에 등록된다. 모듈을
따로 import 해야 등록되는 구조면, 등록을 빠뜨린 타입이 "알 수 없는
artifact_type" 으로 조용히 거부된다 — 그런 실패는 원인을 찾기 어렵다.
"""

from __future__ import annotations

from . import (browser_qa, constraint, decision, design, engineering, experiment,
               feature, feedback,
               insight, research_plan,  # noqa: F401  (등록만 시킨다)
               metrics, opportunity, product, reference, validation)
from .base import (ArtifactError, Field, RecordSpec, Spec, check, new, problems,
                   register, spec_for)
from .claim import CLAIM, REFUTES, SUPPORTS, claim, refutes
from .criterion import CRITERION, criterion
from .feature import FEATURE, feature
from .insight import INSIGHT, insight
from .constraint import CONSTRAINT, constraint
from .reference import DIGEST, digest

OPPORTUNITY_BRIEF = opportunity.ARTIFACT_TYPE
VALIDATION_REPORT = validation.ARTIFACT_TYPE
PRODUCT_SPEC = product.ARTIFACT_TYPE
DESIGN_SPEC = design.ARTIFACT_TYPE
ENGINEERING_RESULT = engineering.ARTIFACT_TYPE
METRICS_SNAPSHOT = metrics.ARTIFACT_TYPE
DECISION_RECORD = decision.ARTIFACT_TYPE
DESIGN_FEEDBACK = feedback.ARTIFACT_TYPE
RESEARCH_PLAN = research_plan.ARTIFACT_TYPE
#: Founder 가 승인한 실험의 헌장. **검증 결과가 아니다.**
EXPERIMENT_CHARTER = experiment.ARTIFACT_TYPE
BROWSER_QA_REPORT = browser_qa.ARTIFACT_TYPE

#: Stage C1 이 정의한 전부. 새 타입이 늘면 여기에도 올라와야 한다.
ALL_TYPES = (
    OPPORTUNITY_BRIEF,
    VALIDATION_REPORT,
    PRODUCT_SPEC,
    DESIGN_SPEC,
    ENGINEERING_RESULT,
    METRICS_SNAPSHOT,
    DECISION_RECORD,
    DESIGN_FEEDBACK,
    RESEARCH_PLAN,
    EXPERIMENT_CHARTER,
    BROWSER_QA_REPORT,
)

__all__ = [
    "ALL_TYPES", "ArtifactError", "CLAIM", "Field", "RecordSpec", "Spec",
    "CRITERION", "DIGEST", "FEATURE", "INSIGHT", "REFUTES", "SUPPORTS",
    "claim", "criterion", "digest", "feature", "insight", "refutes",
    "OPPORTUNITY_BRIEF", "VALIDATION_REPORT", "PRODUCT_SPEC", "DESIGN_SPEC",
    "ENGINEERING_RESULT", "METRICS_SNAPSHOT", "DECISION_RECORD",
    "EXPERIMENT_CHARTER",
    "BROWSER_QA_REPORT",
    "DESIGN_FEEDBACK", "RESEARCH_PLAN", "CONSTRAINT", "constraint",
    "check", "new", "problems", "register", "spec_for",
]
