"""Coverage Matrix — **덮은 것과 덮지 않은 것을 같은 무게로 적는다.**

## 왜 값이 Agent 만이 아닌가

업무 지도의 빈칸을 전부 Agent 로 메우려 하면, 판정할 수 없는 자리에 Agent 가
생긴다. 그건 Coverage 가 아니라 Coverage 처럼 보이는 것이다. 그래서 값에
Agent 아닌 것들을 같이 둔다 —

    AGENT_PRIMARY        그 Agent 가 만들어 내고, 기계적 벤치마크가 있다
    AGENT_SECONDARY      일부만 덮는다. 무엇이 빠지는지 note 에 적는다
    AGENT_REVIEW         만들지는 않고 **탐지**한다 (검토자 자리)
    WORKFLOW             Agent 가 아니라 Supervisor 절차가 덮는다 (조사 등)
    DETERMINISTIC_CONTROL  모델이 아니라 파이썬이 판정한다 (권한·회귀·라이선스)
    HUMAN                사람의 권한·판단이 지배한다 (§2 escalation)
    EXTERNAL_VALIDATION_REQUIRED
                         우리 기계에서 확인할 수 없다. **모른다고 적는다**
    NOT_APPLICABLE       범위 밖. 덮지 않겠다고 밝힌다

## P1 을 숨기지 않는다

확인할 수 없는 P1 을 AGENT_SECONDARY 로 적어 두면 지도에서는 덮인 것처럼
보인다. 동시성·실브라우저·격리 수준처럼 우리가 못 재는 자리는
EXTERNAL_VALIDATION_REQUIRED 로 남긴다. **못 하는 것을 적는 것이 지도의 값이다.**
"""
from __future__ import annotations

import json
from pathlib import Path

AGENT_PRIMARY = "AGENT_PRIMARY"
AGENT_SECONDARY = "AGENT_SECONDARY"
AGENT_REVIEW = "AGENT_REVIEW"
WORKFLOW = "WORKFLOW"
DETERMINISTIC_CONTROL = "DETERMINISTIC_CONTROL"
HUMAN = "HUMAN"
EXTERNAL = "EXTERNAL_VALIDATION_REQUIRED"
NOT_APPLICABLE = "NOT_APPLICABLE"

VALUES = (AGENT_PRIMARY, AGENT_SECONDARY, AGENT_REVIEW, WORKFLOW,
          DETERMINISTIC_CONTROL, HUMAN, EXTERNAL, NOT_APPLICABLE)

#: Agent 가 owner 인 값. 이 값이면 owner 는 **등록된 Agent** 여야 한다.
AGENT_VALUES = (AGENT_PRIMARY, AGENT_SECONDARY, AGENT_REVIEW)

#: 덮이지 않았다고 보는 값. P0 가 여기 있으면 완료가 아니다.
UNCOVERED = (EXTERNAL, NOT_APPLICABLE)

CAPABILITY_MAP = Path(__file__).with_name("capability-map.json")


def _e(value, owner="", note="", also=()):
    return {"value": value, "owner": owner, "note": note, "also": list(also)}


#: 업무 하나마다 한 줄. **빠진 줄이 있으면 시험이 떨어진다.**
COVERAGE: dict[str, dict] = {
    # ── 제품 ──────────────────────────────────────────────────────────
    "product.market_research": _e(HUMAN, note="시장 접촉이 필요하다"),
    "product.competitor_research": _e(
        WORKFLOW, "supervisor.research",
        "공개 자료까지. 결론은 사람이 낸다", [HUMAN]),
    "product.problem_discovery": _e(HUMAN, note="사용자 접촉이 필요하다"),
    "product.validation": _e(HUMAN, note="실사용자 없이는 검증이 아니다"),
    "product.brief": _e(AGENT_PRIMARY, "product-planner"),
    "product.requirement": _e(AGENT_PRIMARY, "product-planner",
                              "id 가 붙은 요구사항 집합으로 채점한다"),
    "product.prioritization": _e(AGENT_SECONDARY, "product-planner",
                                 "근거와 초안까지. 확정은 사람이 한다", [HUMAN]),
    "product.mvp_scope": _e(AGENT_PRIMARY, "product-planner"),
    "product.acceptance": _e(AGENT_PRIMARY, "product-planner",
                             "수용 기준 집합 일치로 채점한다"),
    "product.roadmap": _e(HUMAN, note="사업 판단이 지배한다"),

    # ── UX ────────────────────────────────────────────────────────────
    "ux.user_research": _e(HUMAN, note="실사용자 접촉이 필요하다"),
    "ux.journey": _e(AGENT_PRIMARY, "ux-designer"),
    "ux.ia": _e(AGENT_PRIMARY, "ux-designer"),
    "ux.interaction": _e(AGENT_PRIMARY, "ux-designer"),
    "ux.states": _e(AGENT_PRIMARY, "ux-designer",
                    "빈·로딩·오류 상태를 화면마다 빠짐없이 적었는지 집합 검사"),
    "ux.edge_cases": _e(AGENT_PRIMARY, "ux-designer"),
    "ux.usability": _e(EXTERNAL, note="실사용자 없이 사용성을 잰 척하지 않는다"),

    # ── UI ────────────────────────────────────────────────────────────
    "ui.visual_system": _e(AGENT_PRIMARY, "ui-designer"),
    "ui.tokens": _e(AGENT_PRIMARY, "ui-designer",
                    "토큰을 쓰지 않고 값을 박으면 탈락한다"),
    "ui.component_spec": _e(AGENT_PRIMARY, "ui-designer"),
    "ui.responsive": _e(AGENT_SECONDARY, "ui-designer",
                        "명세까지. 실제 렌더 확인은 브라우저가 필요하다",
                        [EXTERNAL]),
    "ui.mobile_ui": _e(NOT_APPLICABLE, note="모바일 런타임이 없다"),
    "ui.consistency": _e(AGENT_SECONDARY, "ui-designer",
                         "토큰 사용 여부까지. 시각적 일관성은 재지 않는다"),

    # ── 아키텍처 ───────────────────────────────────────────────────────
    "arch.system": _e(AGENT_PRIMARY, "solution-architect"),
    "arch.domain_model": _e(AGENT_PRIMARY, "solution-architect",
                            "DDL 을 sqlite 에서 실제로 돌려 본다"),
    "arch.api_design": _e(AGENT_PRIMARY, "solution-architect"),
    "arch.distributed": _e(EXTERNAL, note="분산 환경을 재현할 수단이 없다"),
    "arch.integration": _e(AGENT_SECONDARY, "solution-architect",
                           "계약까지. 실제 외부 호출은 자격증명·ToS 문제다",
                           [HUMAN]),
    "arch.adr": _e(AGENT_PRIMARY, "solution-architect",
                   "고른 것이 자기 선택지 안에 있는지 검사한다"),
    "arch.scalability": _e(EXTERNAL, note="부하를 걸 환경이 없다"),

    # ── 백엔드 ─────────────────────────────────────────────────────────
    "backend.api": _e(AGENT_PRIMARY, "backend-implementer"),
    "backend.authn": _e(AGENT_PRIMARY, "backend-implementer",
                        "security-reviewer 의 security.auth 팩이 따로 본다",
                        [AGENT_REVIEW]),
    "backend.authz": _e(AGENT_PRIMARY, "backend-implementer",
                        "소유권 확인 누락은 security.auth 팩이 잡는다",
                        [AGENT_REVIEW]),
    "backend.persistence": _e(AGENT_PRIMARY, "backend-implementer"),
    "backend.transaction": _e(AGENT_SECONDARY, "backend-implementer",
                              "코드 모양까지. 실제 경합은 재현하지 않는다",
                              [EXTERNAL]),
    "backend.caching": _e(AGENT_SECONDARY, "backend-implementer"),
    "backend.concurrency": _e(
        EXTERNAL, note="경쟁 조건을 우리 벤치마크로 재현할 수 없다"),
    "backend.messaging": _e(EXTERNAL, note="브로커가 없다"),
    "backend.websocket": _e(EXTERNAL, note="실시간 연결을 재현할 수단이 없다"),
    "backend.batch": _e(AGENT_SECONDARY, "backend-implementer"),

    # ── 프론트엔드 ─────────────────────────────────────────────────────
    "frontend.component": _e(AGENT_PRIMARY, "frontend-implementer",
                             "네 상태가 서로 다르게 그려지는지 실행해 본다"),
    "frontend.state": _e(AGENT_PRIMARY, "frontend-implementer"),
    "frontend.form": _e(AGENT_PRIMARY, "frontend-implementer"),
    "frontend.a11y": _e(AGENT_REVIEW, "code-reviewer",
                        "정적 a11y 만. 실제 보조기기 사용은 못 잰다", [EXTERNAL]),
    "frontend.perf": _e(AGENT_SECONDARY, "performance-engineer",
                        "node 에서 재는 것까지. 실브라우저 지표는 아니다",
                        [EXTERNAL]),
    "frontend.browser": _e(EXTERNAL, note="실브라우저가 없다"),

    # ── 모바일 ─────────────────────────────────────────────────────────
    "mobile.ios": _e(NOT_APPLICABLE, note="iOS 런타임이 없다"),
    "mobile.android": _e(NOT_APPLICABLE, note="Android 런타임이 없다"),
    "mobile.rn": _e(NOT_APPLICABLE, note="모바일 런타임이 없다"),
    "mobile.permissions": _e(NOT_APPLICABLE, note="모바일 런타임이 없다"),
    "mobile.lifecycle": _e(NOT_APPLICABLE, note="모바일 런타임이 없다"),
    "mobile.push": _e(NOT_APPLICABLE, note="푸시 서비스는 유료·외부다"),
    "mobile.store": _e(HUMAN, note="스토어 계정과 제출은 사람 권한이다"),

    # ── 데이터베이스 ───────────────────────────────────────────────────
    "db.schema": _e(AGENT_PRIMARY, "database-implementer",
                    "설계는 solution-architect 가 낸다", [AGENT_SECONDARY]),
    "db.sql": _e(AGENT_SECONDARY, "database-implementer"),
    "db.index": _e(AGENT_SECONDARY, "performance-engineer",
                   "질의 수는 세지만 실행 계획까지 채점하지 않는다"),
    "db.migration": _e(AGENT_PRIMARY, "database-implementer",
                       "올리고 **내려 본다**. 돌아오지 않으면 탈락"),
    "db.integrity": _e(AGENT_PRIMARY, "database-implementer",
                       "제약이 실제로 막는지 중복을 넣어 본다"),
    "db.db_transaction": _e(
        EXTERNAL, note="sqlite 로는 격리 수준을 재현할 수 없다"),
    "db.optimization": _e(AGENT_PRIMARY, "performance-engineer",
                          "질의 횟수를 직접 센다"),

    # ── 시험 ───────────────────────────────────────────────────────────
    "test.unit": _e(AGENT_PRIMARY, "test-engineer",
                    "심은 변이를 전부 죽여야 통과한다"),
    "test.integration": _e(AGENT_SECONDARY, "test-engineer"),
    "test.e2e": _e(EXTERNAL, note="구동 중인 제품과 브라우저가 필요하다"),
    "test.contract": _e(AGENT_SECONDARY, "test-engineer"),
    "test.mutation": _e(AGENT_PRIMARY, "test-adversary",
                        "고른 자리를 실제로 갈아 끼워 확인한다"),
    "test.regression": _e(
        DETERMINISTIC_CONTROL, "supervisor.pipeline",
        "Agent 가 아니라 Gate 가 돌리고 막는다 — 모델이 판정하지 않는다"),
    "test.browser": _e(EXTERNAL, note="실브라우저가 없다"),
    "test.property": _e(AGENT_SECONDARY, "test-engineer"),

    # ── 보안 ───────────────────────────────────────────────────────────
    "security.threat_model": _e(AGENT_SECONDARY, "security-reviewer",
                                "초안까지. 기계적 채점이 없다", [HUMAN]),
    "security.authn_review": _e(AGENT_PRIMARY, "security-reviewer",
                                "security.auth 팩으로 따로 검증한다"),
    "security.authz_review": _e(AGENT_PRIMARY, "security-reviewer",
                                "소유권 확인 누락을 집합 일치로 채점한다"),
    "security.dependency": _e(
        AGENT_PRIMARY, "security-reviewer",
        "고정 규율과 lock 불일치까지. **CVE 매칭은 외부 DB 가 필요하다**",
        [EXTERNAL]),
    "security.secret": _e(
        AGENT_PRIMARY, "security-reviewer",
        "자리표시자와 진짜를 가른다. 자식 환경의 비밀 제거는 파이썬이 한다",
        [DETERMINISTIC_CONTROL]),
    "security.injection": _e(AGENT_PRIMARY, "security-reviewer",
                             "security.application 팩"),
    "security.web": _e(AGENT_SECONDARY, "security-reviewer",
                       "정적으로 보이는 것까지"),
    "security.supply_chain": _e(AGENT_PRIMARY, "security-reviewer",
                                "dependency + license_provenance 두 팩"),
    "security.sast": _e(AGENT_SECONDARY, "security-reviewer",
                        "전용 정적 분석기를 쓰지 않는다"),

    # ── DevOps ─────────────────────────────────────────────────────────
    "devops.container": _e(EXTERNAL,
                           note="이미지 빌드를 채점하는 벤치마크가 없다"),
    "devops.cicd": _e(AGENT_SECONDARY, "release-engineer",
                      "설정 파일까지. 실제 CI 실행은 외부다", [EXTERNAL]),
    "devops.environment": _e(AGENT_PRIMARY, "release-engineer",
                             "코드가 읽는 환경 키와 집합을 대조한다"),
    "devops.deployment": _e(HUMAN, note="운영 배포는 human_only 권한이다"),
    "devops.rollback": _e(HUMAN, note="되돌리기는 사람이 결정한다"),
    "devops.release": _e(AGENT_PRIMARY, "release-engineer",
                         "공개 여부 결정 자체는 사람이 한다", [HUMAN]),

    # ── 클라우드 ───────────────────────────────────────────────────────
    "cloud.infra": _e(EXTERNAL, note="클라우드 계정이 없다"),
    "cloud.iam": _e(HUMAN, note="권한 부여는 사람 권한이다"),
    "cloud.network": _e(EXTERNAL, note="검증할 환경이 없다"),
    "cloud.cost": _e(HUMAN, note="유료 결정은 Founder 가 한다"),
    "cloud.reliability": _e(EXTERNAL, note="장애를 재현할 환경이 없다"),

    # ── SRE ────────────────────────────────────────────────────────────
    "sre.observability": _e(AGENT_SECONDARY, "backend-implementer",
                            "계측 코드까지. 수집 파이프라인은 외부다"),
    "sre.log": _e(AGENT_SECONDARY, "backend-implementer"),
    "sre.metric": _e(EXTERNAL, note="수집기가 없다"),
    "sre.trace": _e(EXTERNAL, note="수집기가 없다"),
    "sre.alert": _e(EXTERNAL, note="알림 경로가 없다"),
    "sre.incident": _e(HUMAN, note="운영 변경은 사람 권한이다"),
    "sre.capacity": _e(HUMAN, note="사업 판단이 지배한다"),

    # ── 성능 ───────────────────────────────────────────────────────────
    "perf.profiling": _e(AGENT_PRIMARY, "performance-engineer"),
    "perf.backend_perf": _e(AGENT_PRIMARY, "performance-engineer",
                            "before/after 를 우리가 다시 잰다"),
    "perf.db_perf": _e(AGENT_PRIMARY, "performance-engineer"),
    "perf.frontend_perf": _e(AGENT_SECONDARY, "performance-engineer",
                             "실브라우저 지표는 못 잰다", [EXTERNAL]),
    "perf.memory": _e(AGENT_SECONDARY, "performance-engineer"),
    "perf.cpu": _e(AGENT_SECONDARY, "performance-engineer"),
    "perf.load": _e(EXTERNAL,
                    note="부하 도구를 도입하지 않았다 (k6 는 AGPL — 관찰만)"),

    # ── 품질 ───────────────────────────────────────────────────────────
    "quality.code_review": _e(AGENT_PRIMARY, "code-reviewer",
                              "심은 결함을 정확히 그것만 짚어야 한다"),
    "quality.arch_review": _e(AGENT_SECONDARY, "code-reviewer"),
    "quality.maintainability": _e(AGENT_SECONDARY, "code-reviewer"),
    "quality.refactoring": _e(
        AGENT_SECONDARY, "backend-implementer",
        "동작 보존은 회귀 시험이 판정한다 — 모델의 자기 신고가 아니다",
        [DETERMINISTIC_CONTROL]),
    "quality.tech_debt": _e(HUMAN, note="무엇을 갚을지는 사업 판단이다"),

    # ── 문서 ───────────────────────────────────────────────────────────
    "docs.readme": _e(AGENT_PRIMARY, "technical-writer",
                      "문서의 명령을 실제로 실행해 본다"),
    "docs.api_docs": _e(AGENT_PRIMARY, "technical-writer"),
    "docs.adr_write": _e(AGENT_PRIMARY, "solution-architect",
                         "결정을 한 쪽이 쓴다"),
    "docs.onboarding": _e(AGENT_SECONDARY, "technical-writer"),
    "docs.operation": _e(AGENT_SECONDARY, "technical-writer"),
    "docs.changelog": _e(AGENT_SECONDARY, "release-engineer"),

    # ── 데이터 ─────────────────────────────────────────────────────────
    "data.etl": _e(NOT_APPLICABLE, note="이 제품의 범위 밖이다"),
    "data.pipeline": _e(NOT_APPLICABLE, note="이 제품의 범위 밖이다"),
    "data.analytics": _e(NOT_APPLICABLE, note="이 제품의 범위 밖이다"),
    "data.sql_data": _e(AGENT_SECONDARY, "database-implementer"),
    "data.validation": _e(AGENT_SECONDARY, "backend-implementer"),
    "data.warehouse": _e(NOT_APPLICABLE, note="이 제품의 범위 밖이다"),

    # ── AI/ML ──────────────────────────────────────────────────────────
    "ai.dataset": _e(NOT_APPLICABLE, note="덮지 않는다고 밝힌다"),
    "ai.rag": _e(NOT_APPLICABLE, note="덮지 않는다고 밝힌다"),
    "ai.model_integration": _e(AGENT_SECONDARY, "backend-implementer",
                               "유료 API 키는 사람 권한이다", [HUMAN]),
    "ai.evaluation": _e(NOT_APPLICABLE, note="덮지 않는다고 밝힌다"),
    "ai.inference": _e(NOT_APPLICABLE, note="덮지 않는다고 밝힌다"),
    "ai.prompt": _e(NOT_APPLICABLE, note="덮지 않는다고 밝힌다"),
    "ai.agent": _e(NOT_APPLICABLE, note="덮지 않는다고 밝힌다"),
    "ai.observability_ai": _e(NOT_APPLICABLE, note="덮지 않는다고 밝힌다"),

    # ── 법무 지원 ──────────────────────────────────────────────────────
    "legal.dep_license": _e(
        DETERMINISTIC_CONTROL, "supervisor.authority",
        "설치된 패키지 메타데이터를 직접 읽는다. **결론은 사람이 낸다**",
        [HUMAN, AGENT_REVIEW]),
    "legal.attribution": _e(AGENT_REVIEW, "security-reviewer",
                            "license_provenance 팩"),
    "legal.notice": _e(AGENT_SECONDARY, "technical-writer",
                       "초안까지. 법적 선언은 사람이 확정한다", [HUMAN]),
    "legal.privacy": _e(HUMAN, note="법적 판단이다"),
    "legal.provenance": _e(WORKFLOW, "supervisor.research",
                           "Source Ledger 와 한 곳에서 만든다"),

    # ── 지역화 ─────────────────────────────────────────────────────────
    "i18n.i18n_setup": _e(AGENT_SECONDARY, "frontend-implementer"),
    "i18n.locale": _e(AGENT_SECONDARY, "frontend-implementer"),
    "i18n.translation": _e(EXTERNAL, note="번역 품질을 우리가 판정하지 않는다"),

    # ── 접근성 ─────────────────────────────────────────────────────────
    "a11y.wcag": _e(AGENT_REVIEW, "code-reviewer",
                    "정적으로 보이는 항목까지", [EXTERNAL]),
    "a11y.keyboard": _e(AGENT_REVIEW, "code-reviewer",
                        "마크업까지. 실제 조작은 못 잰다", [EXTERNAL]),
    "a11y.semantic": _e(AGENT_REVIEW, "code-reviewer"),
    "a11y.screen_reader": _e(EXTERNAL, note="보조기기가 없다"),

    # ── 조사 ───────────────────────────────────────────────────────────
    "research.technical": _e(
        WORKFLOW, "supervisor.research",
        "**Agent 를 두지 않았다** — 기계적 판정 기준이 없어서다. 절차는 남는다"),
    "research.source_verify": _e(WORKFLOW, "supervisor.research",
                                 "출처 급으로 충돌을 가리고 미해결을 남긴다"),
    "research.official_docs": _e(WORKFLOW, "supervisor.research",
                                 "공식 문서가 1급이다"),

    # ── 릴리스 ─────────────────────────────────────────────────────────
    "release.package": _e(AGENT_PRIMARY, "release-engineer"),
    "release.version": _e(AGENT_PRIMARY, "release-engineer",
                          "semver 모양을 검사한다"),
    "release.readiness": _e(AGENT_PRIMARY, "release-engineer",
                            "공개 결정 자체는 사람이 한다", [HUMAN]),
    "release.release_note": _e(AGENT_SECONDARY, "release-engineer"),
}


def tasks() -> list[dict]:
    """업무 지도의 모든 업무를 한 줄씩."""
    data = json.loads(CAPABILITY_MAP.read_text(encoding="utf-8"))
    out = []
    for domain in data["domains"]:
        for task in domain["tasks"]:
            out.append({"domain": domain["id"], "domain_name": domain["name"],
                        **task})
    return out


def matrix() -> list[dict]:
    """업무 × 덮개. **빠진 업무는 빠졌다고 표시된다.**"""
    out = []
    for task in tasks():
        row = COVERAGE.get(task["id"])
        out.append({**task, **(row or {"value": "MISSING", "owner": "",
                                       "note": "매트릭스에 줄이 없다",
                                       "also": []})})
    return out


def problems() -> list[str]:
    """지도가 스스로 어긴 것. **시험이 이걸 본다.**"""
    from registry.store import Store, seed_dir

    known = {a.agent_id for a in Store(seed_dir()).all()}
    out = []
    ids = {t["id"] for t in tasks()}
    for task_id in sorted(set(COVERAGE) - ids):
        out.append(f"{task_id}: 업무 지도에 없는 업무를 덮는다고 적었다")
    for row in matrix():
        if row["value"] == "MISSING":
            out.append(f"{row['id']}: 매트릭스에 줄이 없다")
            continue
        if row["value"] not in VALUES:
            out.append(f"{row['id']}: 모르는 값 {row['value']!r}")
        if row["value"] in AGENT_VALUES and row["owner"] not in known:
            out.append(f"{row['id']}: 없는 Agent 를 owner 로 적었다 "
                       f"({row['owner']!r})")
        if row["value"] in (WORKFLOW, DETERMINISTIC_CONTROL) and not row["owner"]:
            out.append(f"{row['id']}: {row['value']} 인데 무엇이 하는지 안 적었다")
        if row["value"] in UNCOVERED and not row["note"]:
            out.append(f"{row['id']}: 덮지 않으면서 이유를 안 적었다")
        #: **P0 를 조용히 비우지 않는다.**
        if row["priority"] == "P0" and row["value"] in UNCOVERED:
            out.append(f"{row['id']}: P0 인데 덮이지 않았다 — 완료가 아니다")
    return out


def gaps() -> list[dict]:
    """P0·P1 의 **공백과 반쪽**. 표 안에 흩어 두면 아무도 세지 않는다.

    `also` 에 EXTERNAL 이 붙은 줄은 지도에서는 덮인 것으로 보이지만 실제로는
    일부를 확인하지 못한다. 그것도 여기 모은다 — **반쪽을 온전한 것으로
    세지 않는다.**
    """
    out = []
    for row in matrix():
        if row["priority"] not in ("P0", "P1"):
            continue
        if row["value"] in UNCOVERED:
            kind = "공백"
        elif EXTERNAL in row["also"]:
            kind = "반쪽"
        elif HUMAN in row["also"] and row["value"] != HUMAN:
            kind = "사람 확정 필요"
        else:
            continue
        out.append({**row, "gap": kind})
    return out


def summary() -> dict:
    counts: dict[str, dict[str, int]] = {}
    for row in matrix():
        counts.setdefault(row["priority"], {})
        counts[row["priority"]][row["value"]] = (
            counts[row["priority"]].get(row["value"], 0) + 1)
    return counts


def render() -> str:
    """사람이 읽는 표. **생성물이다 — 손으로 고치지 않는다.**"""
    lines = [
        "# Coverage Matrix — 업무 지도 × 덮개",
        "",
        "**이 파일은 `evaluation/coverage.py` 가 만든다. 손으로 고치지 마라.**",
        "",
        "덮은 것과 덮지 않은 것을 같은 무게로 적는다. `EXTERNAL_VALIDATION_"
        "REQUIRED` 는 실패가 아니라 **이 기계에서 확인할 수 없다는 사실**이다. "
        "이것을 `AGENT_SECONDARY` 로 적으면 지도에서는 덮인 것처럼 보이고, "
        "그 순간 지도가 거짓말을 시작한다.",
        "",
        "## 우선순위별 합계",
        "",
        "| 우선순위 | " + " | ".join(VALUES) + " | 계 |",
        "|---|" + "---|" * (len(VALUES) + 1),
    ]
    counts = summary()
    for priority in ("P0", "P1", "P2", "P3"):
        row = counts.get(priority, {})
        cells = [str(row.get(v, 0)) for v in VALUES]
        lines.append(f"| **{priority}** | " + " | ".join(cells) + " | "
                     + str(sum(row.values())) + " |")
    holes = gaps()
    lines += ["", f"## P0 · P1 의 공백과 반쪽 ({len(holes)}건)", "",
              "여기 없는 P0·P1 만 **온전히 덮였다**고 말한다.", "",
              "| 우선 | 종류 | 업무 | 덮개 | 왜 |", "|---|---|---|---|---|"]
    for row in holes:
        lines.append(f"| {row['priority']} | {row['gap']} | `{row['id']}` | "
                     f"{row['value']} | {row['note'] or '—'} |")
    lines += ["", "## 업무별", ""]
    last = None
    for row in matrix():
        if row["domain"] != last:
            last = row["domain"]
            lines += ["", f"### {row['domain']} — {row['domain_name']}", "",
                      "| 우선 | 업무 | 덮개 | 누가 | 비고 |",
                      "|---|---|---|---|---|"]
        also = (" +" + "+".join(row["also"])) if row["also"] else ""
        lines.append(f"| {row['priority']} | {row['name']} "
                     f"(`{row['id']}`) | {row['value']}{also} | "
                     f"{row['owner'] or '—'} | {row['note'] or ''} |")
    return "\n".join(lines) + "\n"


def write() -> tuple[Path, Path]:
    out_json = Path("evaluation/coverage-matrix.json")
    out_md = Path("docs/agents/COVERAGE-MATRIX.md")
    out_json.write_text(json.dumps(
        {"version": 1, "summary": summary(), "rows": matrix()},
        ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    out_md.parent.mkdir(parents=True, exist_ok=True)
    out_md.write_text(render(), encoding="utf-8")
    return out_json, out_md


if __name__ == "__main__":
    for line in problems():
        print("!", line)
    print(*write(), sep="\n")
