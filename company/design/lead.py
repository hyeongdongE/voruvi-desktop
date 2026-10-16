"""Design Lead — 상시로 서 있는 유일한 디자인 담당.

    ProductSpec
        │  design()   UX 구조 + Visual Direction + Design System + Interaction
        ▼
    DesignSpec (초안)
        │  review()   네 관점으로 다시 본다
        ▼
    DesignSpec (저장)  ─▶  Design Gate  ─▶  DESIGN_READY

전문 능력은 `skills.py` 의 함수로 붙는다. UX Researcher / UI Designer /
Interaction Designer 를 각각 세우지 않는다 — 필요성이 확인되기 전까지
Subagent 를 늘리지 않는다.

## Product 경계

**ProductSpec 을 고치지 않는다.** 가입 절차·결제·권한·MVP 범위·가격 같은
비즈니스 규칙이 디자인을 어렵게 만들어도 마찬가지다. 고칠 수 있으면 두
판단의 경계가 사라지고, 나중에 누가 무엇을 정했는지 알 수 없게 된다.

대신 `feedback()` 으로 `DesignFeedback` 을 남긴다. 받아서 어떻게 할지는
Product + GTM Lead 가 정한다.

## 상태를 바꾸지 않는다

C1~C3 와 같은 규칙이다. Lead 는 Artifact 를 만들 뿐이고, 상태를 옮기는 것은
`Orchestrator.transition()` 이다.
"""

from __future__ import annotations

from .. import contracts, db, state
from . import (implementation, journey, quality, references, review, router,
               skills, sources)
from . import lineage as design_lineage

DEPARTMENT = "design"


def compose_body(features: list, interpretation,
                 digests: list[dict] | None = None,
                 product_spec: dict | None = None) -> dict:
    """features + 참고 해석 → DesignSpec 본문. 저장하지도 상태를 알지도 않는다.

    화면은 `journey.user_journey` 가 만든다 — 기능당 3화면 고정 경로
    (`skills._screens_for`)는 화면 생성에 더 이상 쓰이지 않는다. 화면 수는
    feature 수의 배수가 아니라 실제로 쓰인 여정 단계의 수다.

    테스트 fixture (`tests/company_fixtures.design_body`)도 이 함수를 그대로
    부른다. 생성 경로가 갈라지면 fixture 만 통과하고 실물은 막히는 일이 생긴다.

    예전 판(문자열 scope)의 feature 는 `skills.normalize_feature` 로 받아
    준다 — 읽을 수는 있어야 지난 기록을 다시 열 수 있다. 다만 `user_task` 가
    비어 있으므로 Design Gate 의 intent 축에서 막힌다.
    """
    normalized = [
        item if isinstance(item, dict) else skills.normalize_feature(item)
        for item in features
    ]
    flows, screens = journey.user_journey(normalized)
    # 우선순위: Product Intent > 우리 시스템 > 규칙 > 레퍼런스.
    # digest 의 원칙은 비어 있는 축만 채운다.
    tokens, components = skills.design_system(interpretation, digests)
    #: **제품이 밝힌 부품도 시스템에 오른다.** 화면에만 싣고 여기 올리지
    #: 않으면 visual 축이 "카탈로그에 없는 컴포넌트를 쓴다" 로 막는다 —
    #: 그 검사가 맞다. 시스템 밖에서 부품을 즉흥으로 만드는 것을 막는다.
    for declared in journey.declared_components(normalized):
        if declared["component_id"] not in {c["component_id"] for c in components}:
            components.append({**declared, "tokens": []})
    components = implementation.apply(components)
    flow_index, screen_index = skills.summary_index(flows, screens)
    return {
        # v1 색인 (사람이 훑어보는 용도)
        "flows": flow_index,
        "screens": screen_index,
        "constraints": skills.constraints(interpretation),
        # v2 명세 (게이트가 판정하는 것)
        "user_flows": flows,
        "screen_specs": screens,
        "components": components,
        "interactions": skills.interactions(screens),
        "responsive_rules": skills.responsive_rules(interpretation),
        "accessibility_rules": skills.accessibility_rules(),
        "design_tokens": tokens,
        "states": skills.state_catalog(),
        "visual_direction": skills.visual_direction(
            product_spec or {}, interpretation),
    }


class DesignError(RuntimeError):
    """디자인을 진행할 수 없다. 무엇이 없어서인지 메시지에 담는다."""


class DesignLead:
    """Design 부서. 회사에 하나만 있다."""

    def __init__(self, company) -> None:
        self.company = company
        #: 마지막 draft 의 참고 계획. 무엇을 열었고 무엇을 건너뛰었는지 남는다.
        self.last_routing: router.Routing | None = None
        #: 마지막 draft 의 참고 표현 해석. 해석되지 못한 인용이 여기 남는다.
        self.last_interpretation = None

    # ------------------------------------------------------- 생성

    def draft(self, project_id: int, reference_hints: list[str] | None = None,
              task_type: str = router.PRODUCT_UI,
              providers: dict | None = None,
              extra_sources: tuple[str, ...] = ()) -> dict:
        """ProductSpec 을 읽어 DesignSpec 본문을 만든다. 저장하지 않는다.

        저장 전에 돌려주는 이유: 리뷰가 초안을 보고 지적할 수 있어야 한다.
        저장부터 하면 지적받은 것이 이미 기록에 들어가 있게 된다.

        `task_type` 이 참고처를 정한다 (`router.py`). 모든 참고처를 매번
        뒤지지 않는다 - 대시보드를 만들면서 랜딩 페이지를 참고하면 화면마다
        언어가 달라진다.

        참고 결과는 **digest 로 압축된 것만** 들어온다. 원문은 라우터에서
        끝난다 - Context 를 타고 흐르면 비용이 늘고 화면을 따라 그리게 된다.
        """
        product_spec = self._product_spec(project_id)
        from .. import gates
        if gates.si_planning_required(self.company.conn, project_id,
                                      state.DESIGNING):
            if self.company.state_of(project_id) not in {
                    state.PRODUCT_READY, state.DESIGNING,
                    state.DESIGN_READY, state.BUILDING, state.BUILD_READY,
                    state.RELEASE_READY, state.LAUNCHED}:
                raise DesignError("authoritative planning transition required")
            reasons = gates._si_planning_reasons(self.company.conn, project_id,
                                                 state.DESIGNING)
            if reasons:
                raise DesignError("approved ProductSpec required: " + "; ".join(reasons))
        # Feature 선언이 있으면 그것으로 그린다. 없으면 예전 판(문자열 scope)이고,
        # 그 경우 Design Gate 의 intent 축에서 막힌다.
        features = quality.intent_of(product_spec) or quality.features_of(product_spec)
        if not features:
            raise DesignError(
                "ProductSpec 에 MVP 범위가 없다. 무엇을 화면으로 옮길지 알 수 없다"
            )

        routing = router.route(
            task_type, product_spec.get("problem", ""),
            providers if providers is not None else sources.unconnected(),
            extra_sources=extra_sources,
        )
        self.last_routing = routing

        interpretation = references.interpret(reference_hints)
        self.last_interpretation = interpretation
        body = compose_body(features, interpretation, routing.digests,
                            product_spec)
        body["product_spec_artifact_id"] = product_spec["artifact_id"]
        # 참고를 실제 흐름에 잇는다. 어디에도 이어지지 않은 참고는 장식이다.
        # 원문이 아니라 압축된 기록. provenance 는 여기 남는다.
        #: **설계가 어느 조사 위에 섰는지 밝힌다.** 이 파일은 헌법이 아니므로
        #: 쓰는 쪽은 여기서 한다 — 계약이 이 칸을 선언하는 것만 ACP 로 올린다
        #: (G1 의 `ProductSpec.source_artifacts` 와 같은 나눔).
        #: 밝히지 않으면 소산 판정이 아무것도 재지 못한다.
        body[design_lineage.RESEARCH_SOURCES] = sorted({
            str(entry.get("source") or "").strip()
            for entry in (routing.digests or [])
            if str(entry.get("source") or "").strip()})
        body["reference_digests"] = router.relate(
            routing.digests, body["user_flows"])
        return body

    def review(self, project_id: int, body: dict,
               interpretation=None) -> review.ReviewResult:
        """초안을 다섯 관점으로 다시 본다. 지적이 없어도 돌린 기록은 남는다.

        `interpretation` 을 넘기면 해석되지 못한 인용까지 지적에 들어온다.
        넘기지 않으면 마지막 draft 의 것을 쓴다 - 인용이 조용히 사라지는 것을
        막는 것이 이 인자의 목적이므로, 부르는 쪽이 잊어도 남아야 한다.
        """
        product_spec = self._product_spec(project_id)
        if interpretation is None:
            interpretation = self.last_interpretation
        result = review.review(body, product_spec, interpretation)
        self._record(
            project_id,
            "ok" if result.ok else "failed",
            note=(f"review perspectives={len(review.PERSPECTIVES)} "
                  f"findings={len(result.findings)}"),
        )
        return result

    def design(self, project_id: int,
               reference_hints: list[str] | None = None,
               task_type: str = router.PRODUCT_UI,
               providers: dict | None = None,
               extra_sources: tuple[str, ...] = ()) -> dict:
        """초안 -> 리뷰 -> 저장. 리뷰에서 막히면 저장하지 않는다.

        지적이 남은 채로 저장하면, 저장소에 있는 것과 통과한 것이 달라진다.
        고쳐야 할 것이 있으면 그것부터다.
        """
        open_items = self.open_feedback(project_id)
        if open_items:
            raise DesignError(
                "아직 답이 오지 않은 DesignFeedback 이 있다. Product 가 "
                "ProductSpec 을 고쳐 주기 전에는 다시 그리지 않는다:\n"
                + "\n".join(
                    f"  - {item['artifact_id']}: {item['design_issue']}"
                    for item in open_items
                )
            )
        body = self.draft(project_id, reference_hints, task_type,
                          providers, extra_sources)
        result = self.review(project_id, body)
        if not result.ok:
            raise DesignError(
                "디자인 리뷰에서 막혔다. 고친 뒤 다시 돌려라:\n" + result.report()
            )

        spec = self.company.save_artifact(
            project_id, contracts.DESIGN_SPEC, **body)
        self._record(
            project_id, "ok", note="DesignSpec 작성",
            external_ref=spec["artifact_id"],
        )
        return spec

    # -------------------------------------------------- Product 경계

    def feedback(self, project_id: int, design_issue: str, reason: str,
                 affected_requirement: str, suggested_change: str,
                 severity: str = "major") -> dict:
        """Product 쪽 결정에 문제가 보이면 고치지 않고 되돌려 보낸다."""
        artifact = self.company.save_artifact(
            project_id,
            contracts.DESIGN_FEEDBACK,
            design_issue=design_issue,
            reason=reason,
            affected_requirement=affected_requirement,
            suggested_change=suggested_change,
            severity=severity,
        )
        self._record(
            project_id, "ok", note=f"Product 피드백: {severity}",
            external_ref=artifact["artifact_id"],
        )
        return artifact

    def open_feedback(self, project_id: int) -> list[dict]:
        """아직 ProductSpec 이 받아 주지 않은 피드백.

        Run A 감사에서 `DesignFeedback` 은 만들어지기만 하고 받는 쪽이 없었다.
        이제 Product 가 `revise(..., resolves_feedback=[...])` 로 답하고,
        답이 오기 전에는 `design()` 이 다시 그리지 않는다.

        "받았다" 의 기준은 **최신 ProductSpec 에 적힌 것**이다. 예전 판이
        답했더라도 그 뒤에 새 명세가 나왔으면 다시 확인해야 한다 - 답한 내용이
        새 판에 남아 있지 않으면 반영되지 않은 것이다.
        """
        product_spec = self.company.artifact(
            project_id, contracts.PRODUCT_SPEC) or {}
        resolved = set(product_spec.get("resolves_feedback") or ())
        return [
            item for item in self.feedback_given(project_id)
            if item["artifact_id"] not in resolved
        ]

    def feedback_given(self, project_id: int) -> list[dict]:
        return [
            payload
            for payload in self.company.artifacts(project_id)
            if payload.get("artifact_type") == contracts.DESIGN_FEEDBACK
        ]

    # ------------------------------------------------------- 추적

    def handoff(self, project_id: int) -> list[str]:
        """엔지니어링이 그대로 읽는 구현 힌트.

        "이 modal 은 뭘로 만들지" 를 엔지니어링이 처음부터 정해야 한다면
        핸드오프가 부족한 것이다. 의도와 후보와 토큰을 함께 넘긴다.
        """
        spec = self.company.artifact(project_id, contracts.DESIGN_SPEC)
        if spec is None:
            raise DesignError("DesignSpec 이 없다")
        return implementation.handoff_lines(spec.get("components") or [])

    def trace(self, project_id: int) -> dict[str, dict]:
        """MVP Feature 하나가 어디까지 내려갔는지.

            Feature -> Flow -> Screen -> Component -> Interaction

        디자인에서 기능이 조용히 사라지지 않았는지 보는 곳이다.
        """
        product_spec = self._product_spec(project_id)
        spec = self.company.artifact(project_id, contracts.DESIGN_SPEC)
        if spec is None:
            raise DesignError("DesignSpec 이 없다")

        screens = {s["screen_id"]: s for s in (spec.get("screen_specs") or [])}
        interactions = spec.get("interactions") or []

        chain: dict[str, dict] = {}
        for feature in quality.features_of(product_spec):
            flows = [f for f in (spec.get("user_flows") or [])
                     if f.get("feature_ref") == feature]
            step_ids = [step for flow in flows for step in (flow.get("steps") or [])]
            used_screens = [screens[sid] for sid in step_ids if sid in screens]
            components = sorted({
                component
                for screen in used_screens
                for component in (screen.get("components") or [])
            })
            chain[feature] = {
                "flows": [f["flow_id"] for f in flows],
                "screens": [s["screen_id"] for s in used_screens],
                "components": components,
                "interactions": [
                    ix["interaction_id"] for ix in interactions
                    if ix.get("screen_ref") in step_ids
                ],
            }
        return chain

    def dropped_features(self, project_id: int) -> list[str]:
        """사슬이 끊긴 기능. 하나라도 있으면 디자인이 기능을 잃은 것이다."""
        return [
            feature
            for feature, links in self.trace(project_id).items()
            if not (links["flows"] and links["screens"]
                    and links["components"] and links["interactions"])
        ]

    def runs(self, project_id: int) -> list:
        return [
            row
            for row in db.rows(self.company.conn, "department_runs", project_id)
            if row["department"] == DEPARTMENT
        ]

    # ------------------------------------------------------------ 내부

    def _product_spec(self, project_id: int) -> dict:
        product_spec = self.company.artifact(project_id, contracts.PRODUCT_SPEC)
        if product_spec is None:
            raise DesignError("ProductSpec 없이 디자인할 것이 없다")
        return product_spec

    def _record(self, project_id: int, status: str, note: str,
                external_ref: str | None = None) -> None:
        db.record_department_run(
            self.company.conn, project_id, DEPARTMENT,
            self.company.state_of(project_id), status,
            note=note, external_ref=external_ref,
        )


#: `DESIGNING -> DESIGN_READY` 가 이 부서가 여는 문이다.
OPENS_TRANSITION = (state.DESIGNING, state.DESIGN_READY)
