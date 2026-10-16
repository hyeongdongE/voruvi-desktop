"""Product + GTM Lead — 상시로 서 있는 유일한 부서 담당.

    Founder Goal ─discover()─▶ OpportunityBrief
                 ─validate()─▶ ValidationReport
                 ─decide()───▶ CONTINUE | MORE_RESEARCH | PIVOT | KILL
                 ─specify()──▶ ProductSpec

전문 기능(시장·경쟁·고객·가격·유통)은 `skills.py` 의 Skill 로 붙는다.
Agent 를 늘리지 않는 이유는 그쪽에 적었다.

## 상태를 바꾸지 않는다

C1/C2 와 같은 규칙이다. Lead 는 Artifact 를 만들고 **무엇을 해야 하는지
알려줄 뿐**, 상태를 옮기는 것은 `Orchestrator.transition()` 이다. 만드는
쪽이 스스로 다음 칸으로 넘어갈 수 있으면 게이트는 자기 서명이 된다.

## 판정은 confidence 로 하지 않는다

`decide()` 는 저장된 ValidationReport 만 보고, 그 안에서 **뒷받침되는
Claim 이 몇 건인지**로 갈린다 (`company/evidence.py`). 스스로 매긴
confidence 는 기록될 뿐 판정에 들어가지 않는다.

## 밖으로 나가는 일은 제안까지만

고객 연락·게시·지출은 `proposals.py` 로 제안만 남긴다. 실행 함수는 없다.
"""

from __future__ import annotations

from .. import approvals, contracts, db, evidence, state
from ..metrics import decision as metrics_decision
from . import proposals, skills, synthesis

DEPARTMENT = "product"

#: 다른 가설을 향해 집계에서 빠진 관측. 몇 건이 **어느 가설로** 빠졌는지 남는다 —
#: 오타 하나로 근거가 사라지는 것을 기록에서 볼 수 있어야 한다.
OFF_HYPOTHESIS = "off_hypothesis"

#: 조사하지 않기로 판정한 물음. 실패도 완료도 아닌 **범위 선언**이라 따로 적는다.
#: 기록이 없으면 "왜 이 축을 안 봤나" 에 나중에 답할 수 없다.
SKIPPED = "skipped"

#: 검증되었다고 부르기 위해 필요한 최소 근거 건수.
#: 한 건은 일화이고, 두 건부터 패턴이다.
MIN_SUPPORTED = 2

CONTINUE = "CONTINUE"
MORE_RESEARCH = "MORE_RESEARCH"

#: **이 Claim 은 discovery 에서 승격된 것이다.**
#:
#: 기록에는 남기되 **저울에서는 뺀다.** `_weigh` 는 지금 판정 중인 가설에
#: 대해 세는 자리이고 discovery 가설은 시장·경쟁처럼 다른 물음의 답이다 —
#: 섞으면 F-02("서로 다른 물음의 답이 한 판정을 갈랐다")가 재발한다.
#:
#: 표식을 쓰는 이유: `decide()` 는 **저장된 보고서만** 보고 판정한다(그것이
#: 결정성 불변이다). 그래서 어느 Claim 이 승격분인지 보고서 안에서 알 수
#: 있어야 한다. 문장으로 가르는 것은 금지된 부분문자열 판정이므로 칸으로
#: 적는다. 계약이 선언하지 않은 칸이지만 `hypothesis_ref` 와 같은 선례로
#: 허용된다 (실측: 계약 검사 통과).
PROMOTED = "promoted_from_discovery"
PIVOT = "PIVOT"
KILL = "KILL"

OUTCOMES = (CONTINUE, MORE_RESEARCH, PIVOT, KILL)

#: 판정 결과가 가리키는 다음 상태. MORE_RESEARCH 는 제자리다.
NEXT_STATE = {
    CONTINUE: state.PRODUCT_READY,
    MORE_RESEARCH: None,
    PIVOT: state.PIVOT,
    KILL: state.KILLED,
}


class LeadError(RuntimeError):
    """일을 진행할 수 없다. 무엇이 없어서인지 메시지에 담는다."""


class ProductGTMLead:
    """Product + GTM 부서. 회사에 하나만 있다."""

    def __init__(
        self,
        company,
        provider: skills.SourceProvider,
        discovery_skills=skills.DISCOVERY_SKILLS,
        validation_skills=skills.VALIDATION_SKILLS,
        research_plan=None,
    ) -> None:
        self.company = company
        self.provider = provider
        self.discovery_skills = tuple(discovery_skills)
        self.validation_skills = tuple(validation_skills)
        #: 무엇을 알아보기로 했는가 (`company/research/plan.py`).
        #: 주지 않으면 **예전 그대로** 전부 조사한다 — 계획을 빠뜨리는 것이
        #: 조사를 건너뛰는 방법이 되면 안 된다.
        self.research_plan = research_plan

    # ------------------------------------------------------ DISCOVERY

    def discover(self, project_id: int, founder_goal: str) -> dict:
        """Founder Goal 을 받아 OpportunityBrief 를 만든다.

        Founder Goal 은 아직 주장이 아니다. 그것을 문제 진술로 두고, Skill 이
        가져온 관측을 Claim 으로 붙인다.
        """
        if not founder_goal or not founder_goal.strip():
            raise LeadError("Founder Goal 이 비어 있다")
        self._require_state(project_id, state.DISCOVERY, "OpportunityBrief")

        claims = skills.run_all(
            self.discovery_skills, self.provider, self.research_plan)
        brief = self.company.save_artifact(
            project_id,
            contracts.OPPORTUNITY_BRIEF,
            problem=founder_goal.strip(),
            segment=self._first_observation("target_user", "(미확인)"),
            hypotheses=claims,
            #: **모델이 낸 값은 출처가 아니다.** 관측이 없을 때 Skill 은
            #: `NO_OBSERVATION`("assumption")을 출처로 단 Claim 을 낸다. 그것을
            #: 그대로 `sources` 에 실으면 조사 출처 목록에 모델 출력이 앉는다 —
            #: 게이트가 이 칸을 보지 않아 지금은 무해하지만, 기록으로는 거짓이다
            #: (goal #35 에서 VALUE Skill 을 더하며 내가 만든 것이다).
            #: 정규화까지 **정본 헬퍼**에 맡긴다. 날 문자열로 비교하면
            #: `"Assumption"`·`" model "`·`"N/A"` 가 빠져나간다 — 시험은
            #: 정규화해서 보므로 **시험이 코드보다 엄격해진다** (리뷰 실측).
            sources=sorted({claim["source"] for claim in claims
                            if not evidence.is_model_origin(claim["source"])}),
            target_user=self._first_observation("target_user", "(미확인)"),
            alternatives=[
                record.observation
                for record in self.provider.lookup("alternatives")
            ],
        )
        self._record(
            project_id, "ok",
            note=f"founder_goal={founder_goal.strip()[:60]}",
            external_ref=brief["artifact_id"],
        )
        self._record_skips(project_id, self.discovery_skills)
        return brief

    # ----------------------------------------------------- VALIDATION

    def validate(self, project_id: int) -> dict:
        """가설을 확인하고 ValidationReport 를 만든다.

        `verdict` 는 관측으로 결정된다. 뒷받침되는 Claim 이 반박하는 관측보다
        적으면 "invalidated", 최소 건수에 못 미치면 "inconclusive" 다.
        """
        self._require_state(project_id, state.VALIDATION, "ValidationReport")
        brief = self.company.artifact(project_id, contracts.OPPORTUNITY_BRIEF)
        if brief is None:
            raise LeadError("OpportunityBrief 없이 검증할 것이 없다")

        claims = skills.run_all(
            self.validation_skills, self.provider, self.research_plan)
        hypothesis = brief["problem"]
        supporting, refuting = _weigh(claims, hypothesis)
        off = _off_hypothesis(claims, hypothesis)

        report = self.company.save_artifact(
            project_id,
            contracts.VALIDATION_REPORT,
            hypothesis=brief["problem"],
            method=", ".join(skill.name for skill in self.validation_skills),
            #: **관측에 뿌리내린 discovery 가설도 근거로 함께 남긴다.**
            #:
            #: G3 실측(프로젝트 #5 Lumina): 조사로 모은 관측 17건 중 검증이
            #: 보는 것은 4건뿐이었고, 보지 못한 13건에 이 제품을 가장 강하게
            #: 반증하는 것들이 있었다 — 같은 개념의 경쟁 서비스가 이미 있다,
            #: 대상 연령이 어긋난다, 앱 세그먼트만 성장이 멈췄다. 근거의
            #: 76%가 판정 기록 밖에 있었다.
            #:
            #: **거르는 기준은 뿌리다.** 출처가 모델이거나(`is_model_origin`)
            #: 근거가 비어 있는 Claim 은 승격하지 않는다 — "아직 관측된 것이
            #: 없다" 는 관측이 아니다. 이것을 거르지 않으면 근거 없는 주장이
            #: 근거로 보이고, 실제로 게이트의 충분성 검사가 전체 회귀를
            #: 140·124건 깨뜨렸다 (변이 A·B).
            #:
            #: **저울에는 넣지 않는다 — `PROMOTED` 표식으로 뺀다.**
            #:
            #: `_weigh` 는 지금 판정 중인 가설에 대해 세는 자리다. discovery
            #: 가설은 시장·경쟁처럼 **다른 물음의 답**이라 넣으면 F-02 가
            #: 재발한다 (실측: 저울에 넣으면 F-02 불변 시험 넷이 깨진다).
            #:
            #: 이 주석의 앞선 판은 `validate()` 만 보고 "넣지 않는다" 고
            #: 적었는데 **거짓이었다** — `decide()` 와 `record_decision()` 이
            #: `report["evidence"]` 를 다시 저울에 올린다. 그래서 아무것도
            #: 남지 않은 프로젝트가 KILL 이 아니라 PIVOT 이 됐다 (독립 리뷰
            #: 실측). 지금은 `_judged()` 가 세 자리 모두에서 승격분을 뺀다.
            evidence=claims + [
                dict(c, **{PROMOTED: True})
                for c in (brief.get("hypotheses") or [])
                if c not in claims
                and not evidence.is_model_origin(c.get("source", ""))
                and c.get("evidence")],
            verdict=_verdict(len(supporting), len(refuting)),
            #: 이 보고서가 선 조사. 재진입 권한의 소진을 이것으로 판정한다.
            source_artifacts=[brief["artifact_id"]],
        )
        self._record(
            project_id, "ok",
            note=(f"supporting={len(supporting)} refuting={len(refuting)} "
                  f"off_hypothesis={len(off)} "
                  f"verdict={report['verdict']}"),
            external_ref=report["artifact_id"],
        )
        self._record_skips(project_id, self.validation_skills)
        self._record_off_hypothesis(project_id, off)
        # 고객에게 직접 묻는 일은 사람이 결정한다. 제안만 남긴다.
        self.propose(project_id, proposals.interview(brief["segment"], 5))
        return report

    def decide(self, project_id: int) -> str:
        """저장된 ValidationReport 만 보고 다음에 무엇을 할지 정한다.

        같은 보고서면 언제 몇 번을 불러도 같은 답이 나온다. 판정이 실행할
        때마다 달라지면 그것은 판정이 아니다.
        """
        report = self.company.artifact(project_id, contracts.VALIDATION_REPORT)
        if report is None:
            raise LeadError("ValidationReport 가 없다. 먼저 검증해야 한다")

        validated, invalidated, _ = contracts.validation.VERDICTS
        if report["verdict"] == validated:
            return CONTINUE
        if report["verdict"] == invalidated:
            # 뒷받침되는 관측이 하나도 남지 않았으면 방향을 틀 자리도 없다.
            supporting, _ = _weigh(_judged(report), report["hypothesis"])
            return PIVOT if supporting else KILL
        return MORE_RESEARCH

    def record_decision(self, project_id: int, outcome: str) -> dict:
        """판정을 DecisionRecord 로 남긴다. PIVOT / KILL 은 이것이 있어야 한다.

        근거는 지어내지 않고 ValidationReport 에 있는 것을 그대로 옮긴다.
        """
        if outcome not in OUTCOMES:
            raise LeadError(f"알 수 없는 판정: {outcome!r}")
        report = self.company.artifact(project_id, contracts.VALIDATION_REPORT)
        if report is None:
            raise LeadError("ValidationReport 가 없다")

        return self.company.save_artifact(
            project_id,
            contracts.DECISION_RECORD,
            question=f"'{report['hypothesis']}' 를 계속할 것인가",
            decision=_DECISION_OF[outcome],
            rationale=(f"검증 판정 {report['verdict']}, "
                       f"뒷받침되는 근거 "
                       f"{len(_weigh(_judged(report), report['hypothesis'])[0])}건"),
            evidence=list(report["evidence"]),
            #: **어느 보고서에서 나온 판정인가.** 게이트가 이것으로 "지금
            #: 보고서의 판정인가" 를 묻는다 — 문장도 시각도 보지 않는다.
            source_artifacts=[report["artifact_id"]],
        )

    # -------------------------------------------------- PRODUCT_READY

    def charter(self, project_id: int, *,
                unvalidated_hypothesis: str,
                behavioural_metrics: list[dict],
                distribution: str,
                exit_conditions: str,
                known_refutations: list[str] | None = None) -> dict:
        """Founder 가 승인할 실험의 헌장을 적는다.

        **검증 결과가 아니다.** 판정을 읽기만 하고 바꾸지 않는다.

        `known_refutations` 를 주지 않으면 **지금 ValidationReport 의 반박
        관측을 그대로 옮긴다** — 지어내지도, 지우지도 않는다. 무엇을 알고도
        만드는지가 이 칸이고, 비어 있으면 게이트가 거부한다.

        직접 넘길 수도 있지만 **보고서에 없는 문장은 받지 않는다.** 받아 주면
        이 함수가 반증을 지어내는 자리가 된다 — CLI 는 계획 파일의 값을 그대로
        여기로 넘기므로, 막는 자리는 여기여야 한다 (독립 리뷰 지적 m4).

        `source_artifacts` 는 여기서 정한다 — 지금 보고서와 지금 판정이다.
        사람이 손으로 넣는 값이 아니다. 그래야 권한이 이 검증 주기에 묶인다.
        """
        report = self.company.artifact(project_id, contracts.VALIDATION_REPORT)
        if report is None:
            raise LeadError("ValidationReport 없이 실험을 정할 수 없다")
        record = self.company.artifact(project_id, contracts.DECISION_RECORD)
        if record is None:
            raise LeadError(
                "DecisionRecord 없이 실험을 정할 수 없다 — 무엇으로 판정했는지 "
                "먼저 남겨야 한다")

        in_report = {
            str(claim.get("claim") or "").strip()
            for claim in (report.get("evidence") or [])
            if claim.get("stance") == contracts.REFUTES
        }
        refuted = [
            line if isinstance(line, dict) else {"claim": str(line)}
            for line in (known_refutations or [
                {"claim": str(claim.get("claim") or "")}
                for claim in (report.get("evidence") or [])
                if claim.get("stance") == contracts.REFUTES
            ])
        ]
        given = [str(line.get("claim") or "").strip() for line in refuted]
        strayed = [line for line in given if line and line not in in_report]
        if known_refutations and strayed:
            raise LeadError(
                f"보고서에 없는 반증을 헌장에 넣을 수 없다: {strayed[0]!r}. "
                f"반증은 관측에서 나온다 — 지어낸 문장은 무엇을 알고도 만드는지를 "
                f"말해 주지 않는다. 그 반박이 진짜면 먼저 관측으로 기록하라")
        if not [line for line in given if line]:
            raise LeadError(
                "알려진 반증이 하나도 없다. 보고서에 반박 관측이 없으면 "
                "`known_refutations` 를 사람이 적어야 한다 — 무엇을 알고도 "
                "만드는지가 이 실험의 근거다. 지어내지 않는다")

        return self.company.save_artifact(
            project_id, contracts.EXPERIMENT_CHARTER,
            unvalidated_hypothesis=str(unvalidated_hypothesis),
            known_refutations=refuted,
            behavioural_metrics=list(behavioural_metrics),
            distribution=str(distribution),
            exit_conditions=str(exit_conditions),
            source_artifacts=[report["artifact_id"], record["artifact_id"]],
        )

    def specify(self, project_id: int,
                features: list[dict] | None = None,
                success_criteria: list[dict] | None = None,
                non_goals: list[str] | None = None,
                insights: list[dict] | None = None,
                resolves_feedback: list[str] | None = None,
                constraints: list[dict] | None = None,
                #: **사람이 말하는 자리.** 정해 주지 않는다 — 말하지 않으면
                #: 비운다. 이 함수의 다른 인자들과 같은 규칙이다.
                value_proposition: str | None = None,
                #: **Founder 가 말한 대상과 문제.** 주면 이것이 이긴다.
                #:
                #: 주지 않으면 예전처럼 관측·가설에서 온다. 그 값들이 무엇이었는지
                #: 실측해 두면: `target_user` 는 관측 문장 한 줄이었고
                #: (`_first_observation`), `problem` 은 검증된 가설이었다. 둘 다
                #: "누구의 문제인가" 와 "무엇이 불편한가" 에 대한 답이 아니라
                #: 그 근처에 있던 문장이다 — Founder 가 말하면 그 말이 이긴다.
                target_user: str | None = None,
                problem: str | None = None,
                planning: dict | None = None) -> dict:
        """사람이 정한 것을 ProductSpec 으로 적는다. **정해 주지 않는다.**

        Run A 에서는 이 함수가 관측 문장을 그대로 MVP 범위로 옮겼다. 지금은
        네 칸의 주인이 갈려 있다 (`company/product/synthesis.py`).

            Evidence  밖에서 온 관측        SourceProvider
            Insight   무엇에 대한 관측인가  여기서 묶는다 (해석하지 않는다)
            Decision  무엇을 만들 것인가    **사람** — `features` 인자
            Feature   그 결정을 적은 명세   받아서 적는다

        `features` 없이 부르면 만들지 않고 멈춘다. 대신 사람에게 무엇이
        필요한지 제안(information)으로 남긴다 - 조용히 빈 명세를 만들어 두면
        Run A 처럼 게이트를 통과한 빈 명세가 남는다.

        `success_criteria` 도 같은 이유로 받아서 적을 뿐이다. 없으면 출시 뒤
        판정 게이트가 "판정할 기준이 없다" 로 막는다.
        """
        report = self.company.artifact(project_id, contracts.VALIDATION_REPORT)
        if report is None:
            raise LeadError("ValidationReport 없이 명세할 수 없다")
        supported, _ = _weigh(_judged(report), report["hypothesis"])
        if not supported:
            raise LeadError(
                "뒷받침되는 근거가 하나도 없다. 명세할 것이 아니라 더 알아볼 것이다"
            )
        #: **실험 경로에서는 CONTINUE 를 요구하지 않는다.**
        #:
        #: 그 경로의 권한은 판정이 아니라 Founder 가 승인한 헌장이고, 그
        #: 승인은 이미 `VALIDATION -> EXPERIMENT` 게이트가 받았다. 여기서
        #: 다시 CONTINUE 를 요구하면 실험 제품은 명세될 수 없고, 그러면
        #: `DESIGNING` 으로 갈 수 없어 경로가 막다른 골목이 된다
        #: (독립 리뷰 실측).
        #:
        #: 검증을 우회하지 않는다 — 이렇게 만든 명세로도
        #: `VALIDATION -> PRODUCT_READY` 는 열리지 않는다. 그 문은 verdict 를
        #: 보고, verdict 는 그대로다.
        if self.company.state_of(project_id) != state.EXPERIMENT:
            self._ensure_decision(project_id)

        derived = synthesis.insights_from(report)
        merged = synthesis.merge_insights(derived, insights)

        found = synthesis.problems(features, merged, report)
        if found:
            self.propose(project_id, proposals.information(
                "MVP features",
                "무엇을 만들지 사람이 정해야 한다",
                found,
            ))
            raise LeadError(
                "ProductSpec 을 만들 수 없다. 사람 결정이 필요하다:\n"
                + "\n".join(f"  - {why}" for why in found)
            )

        brief = self.company.artifact(project_id, contracts.OPPORTUNITY_BRIEF)
        spec = self.company.save_artifact(
            project_id,
            contracts.PRODUCT_SPEC,
            problem=(str(problem).strip() if str(problem or "").strip()
                     else report["hypothesis"]),
            # scope 는 이제 관측이 아니라 사람이 정한 기능 이름이다.
            scope=[str(item["name"]) for item in features],
            acceptance_criteria=[
                str(line)
                for item in features
                for line in item.get("acceptance") or ()
            ],
            non_goals=list(non_goals or ["검증되지 않은 것은 만들지 않는다"]),
            target_user=(str(target_user).strip()
                         if str(target_user or "").strip()
                         else (brief or {}).get("target_user", "(미확인)")),
            #: **가치 제안은 지어내지 않는다.**
            #:
            #: 이 자리는 두 번 틀렸다. 처음에는 `features[0]["user_task"]`
            #: 였다 — 목록을 뒤집는 것만으로 제품의 정체성이 바뀌었고, 서로
            #: 다른 두 제품을 가른 **유일한** 칸이 그것이었다(G0 실측 F-06).
            #: 그래서 순서와 무관한 가설(`problem`)로 바꿨는데, 그러자
            #: `problem` 과 바이트 단위로 같아졌다. 그 값은
            #: `design/skills.py` 를 거쳐 `visual_direction.brand_tone` 으로,
            #: `proposals.launch_post` 로 흘러간다 — **고통 진술이 제품의
            #: 인상이자 출시 문구가 됐다** (지적 #365).
            #:
            #: 두 번 모두 병은 같다: **모르는 것을 아는 척했다.** 사람이
            #: 무엇을 주는 제품인지 말하지 않았는데 시스템이 근처 문장을
            #: 옮겨 적었다. 순서 의존을 없애도, 출처를 바꿔도, 지어낸다는
            #: 사실은 그대로다.
            #:
            #: `value_proposition` 은 선택 칸이다(`contracts/product.py`).
            #: 사람이 말하지 않았으면 **비워 둔다** — 감추는 것보다 비어
            #: 있다고 말하는 편이 낫다.
            #:
            #: **비어 있음을 드러내는 판정은 아직 없다.** 이 주석의 앞선 판은
            #: `lineage.py` 의 `VALUE_RULE` 이 그 일을 한다고 적었는데, 그
            #: 규칙은 만들어지지 않았다 — `lineage.gate_problems` 는 게이트에
            #: 배선돼 있어서 규칙을 더하면 가치 제안 없는 과거 명세 전부를
            #: 소급해 막는다. 그래서 사람이 범위를 생성으로 한정했다
            #: (2026-09-02). 존재하지 않는 규칙을 가리키던 문장을 지운다
            #: (지적 #412).
            #:
            #: 문자열이 같은지로 판정하지 않는 이유: 두 칸이 우연히 같을 수도,
            #: 서로 다른 말로 같은 것을 되풀이할 수도 있다. 재야 할 것은 표현의
            #: 동일성이 아니라 **무엇을 주는지 말했는가**다 (사람 결정, 2026-09-02).
            #: 판정과 저장을 **같은 값**으로 한다. 앞선 판은 `.strip()` 으로
            #: 판정하고 원본을 저장해서, `lead.specify` 를 직접 부르면
            #: `" x "` 가 그대로 실렸다 (리뷰 #416). CLI 경로는 로더가 이미
            #: 다듬으므로 영향이 없었지만, 두 값이 다르면 언젠가 갈린다.
            **({"value_proposition": str(value_proposition).strip()}
               if str(value_proposition or "").strip() else {}),
            success_metrics=[dict(entry) for entry in (success_criteria or [])],
            insights=[dict(entry) for entry in merged],
            features=[dict(entry) for entry in features],
            resolves_feedback=list(resolves_feedback or []),
            # **이 명세가 어느 보고서에서 나왔는가.** 없으면 개정 전 보고서로
            # 쓴 명세와 지금 보고서로 쓴 명세를 구분할 수 없다 — G0 에서
            # 정확히 그 일이 일어났고, `invalidated` 인 프로젝트가
            # PRODUCT_READY 를 통과했다 (F-03).
            source_artifacts=[report["artifact_id"]],
            # Founder 가 못박은 조건. 담을 자리가 없어 `notes` 에만 있었고
            # 아무도 판정하지 않았다.
            constraints=[dict(entry) for entry in (constraints or [])],
            **({"planning": dict(planning)} if planning is not None else {}),
            gtm_plan={
                "pricing": self._observations("pricing"),
                "distribution": self._observations("distribution"),
                "channels": sorted({c["source"] for c in supported}),
            },
        )
        self._record(
            project_id, "ok",
            note=f"ProductSpec 작성 features={len(features)}",
            external_ref=spec["artifact_id"],
        )
        # 출시 준비물도 제안까지만. 실행은 사람이 정한다.
        for proposal in (
            #: 가치 제안이 없으면 출시 문구도 "(미정)" 이다. 없는 것을
            #: problem 으로 채우면 고통 진술이 출시 문구가 된다 (#365).
            proposals.launch_post(
                "(미정)", str(spec.get("value_proposition") or "(미정)")),
            proposals.acquisition_budget("(미정)", "(미정)"),
        ):
            self.propose(project_id, proposal)
        return spec

    def revise(self, project_id: int, features: list[dict],
               resolves_feedback: list[str],
               success_criteria: list[dict] | None = None,
               non_goals: list[str] | None = None,
               insights: list[dict] | None = None,
               constraints: list[dict] | None = None,
               value_proposition: str | None = None,
               planning: dict | None = None) -> dict:
        """DesignFeedback 을 받아 ProductSpec 을 다시 적는다.

        Run A 감사에서 `DesignFeedback` 은 만들어지기만 하고 받는 쪽이 없었다.
        받는 쪽이 여기다 - 어떤 피드백을 반영한 판인지 `resolves_feedback` 에
        남기고, Design 은 그것을 보고 열린 피드백이 없는지 확인한다
        (`DesignLead.open_feedback`).

        상태를 되돌리지 않는다. 되돌림 간선을 새로 만드는 것은 그래프 변경이다.
        여기서 하는 것은 **같은 상태에서 새 판을 남기는 것**뿐이다.
        """
        if not resolves_feedback:
            raise LeadError(
                "어떤 DesignFeedback 을 반영한 것인지 없으면 개정이 아니다. "
                "새로 쓰는 것이라면 specify() 를 써라"
            )
        given = {
            payload["artifact_id"]
            for payload in self.company.artifacts(project_id)
            if payload.get("artifact_type") == contracts.DESIGN_FEEDBACK
        }
        unknown = [ref for ref in resolves_feedback if ref not in given]
        if unknown:
            raise LeadError(f"없는 DesignFeedback 을 반영했다고 적었다: {unknown}")

        #: 직전 판. 사람이 이미 말한 것을 이어받기 위해 읽는다 (#411).
        previous = self.company.artifact(project_id, contracts.PRODUCT_SPEC) or {}

        return self.specify(
            project_id,
            features=features,
            success_criteria=success_criteria,
            non_goals=non_goals,
            insights=insights,
            resolves_feedback=list(resolves_feedback),
            constraints=constraints,
            #: **개정이 사람의 말을 지우지 않는다.**
            #:
            #: 실측(#411): `revise()` 가 이 인자를 넘기지 않아서, Founder 가
            #: 적어 둔 가치 제안이 개정 한 번에 사라졌다. 개정은 feature 를
            #: 다시 쓰는 일이지 사람이 말한 것을 지우는 일이 아니다.
            #:
            #: 넘기지 않으면 **직전 명세의 값을 이어받는다.** 이것은 지어내는
            #: 것이 아니다 — 사람이 이미 말한 것을 잃지 않는 것뿐이다.
            #: 아무도 말한 적이 없으면 이어받을 것도 없어 그대로 빈다.
            value_proposition=(
                value_proposition
                if str(value_proposition or "").strip()
                else str(previous.get("value_proposition") or "")),
            planning=(planning if planning is not None
                      else previous.get("planning")),
        )

    def _ensure_decision(self, project_id: int) -> dict:
        """**계속 가기로 한 경우에만** 그 결정을 기록한다.

        Run A 에서 `decide()` 는 CONTINUE 를 돌려줬지만 아무것도 남지 않았다 -
        DecisionRecord 는 PIVOT/KILL 경로에서만 요구되기 때문이다. 그래서
        "왜 계속 갔는가" 가 트레이스에 없었다. 그것을 여기서 채운다.

        ## 방향 결정은 만들어 내지 않는다

        판정이 CONTINUE 가 아니면 **기록하지 않고 멈춘다.** 앞선 판(이 함수가
        모든 판정을 자동으로 기록하던 판)에는 두 가지 문제가 있었다.

        1. 제품을 명세하는 행위가 "방향을 틀기로 했다" 는 결정을 사람 대신
           적었다. ProductSpec 과 pivot 결정이 나란히 남아 서로를 반박한다.
        2. `gates.REQUIRED[PIVOT]` 이 DecisionRecord 다. 그래서 `specify()` 를
           부르는 것만으로 **PIVOT 게이트가 열렸다.** 게이트를 고치지 않고도
           게이트가 열리는 조건이 바뀌는 것은 게이트가 없는 것과 같다.

        되돌리거나 접는 결정은 `record_decision()` 으로 **사람이 부른다.**

        같은 판정을 두 번 적지 않는다 - 이미 CONTINUE 기록이 있으면 그것을 쓴다.
        """
        outcome = self.decide(project_id)
        if outcome != CONTINUE:
            raise LeadError(
                f"검증 판정이 {outcome} 다. 명세할 단계가 아니다 — 방향 결정은 "
                f"사람이 record_decision() 으로 남긴다. "
                f"specify() 는 그것을 대신 적지 않는다"
            )

        existing = self.company.artifact(project_id, contracts.DECISION_RECORD)
        if existing is not None and existing.get("decision") == _DECISION_OF[CONTINUE]:
            return existing

        record = self.record_decision(project_id, outcome)
        self._record(
            project_id, "ok", note="판정 기록 (CONTINUE, specify 전)",
            external_ref=record["artifact_id"],
        )
        return record

    # ------------------------------------------------------- 사람 승인

    def propose(self, project_id: int, proposal: proposals.Proposal) -> int:
        """실행하지 않고 제안만 남긴다."""
        return db.record_department_run(
            self.company.conn, project_id, DEPARTMENT,
            self.company.state_of(project_id), proposals.STATUS,
            note=proposal.as_note(),
        )

    def proposals(self, project_id: int) -> list[dict]:
        """사람 승인을 기다리는 제안들."""
        return [
            proposals.parse(row["note"])
            for row in db.rows(self.company.conn, "department_runs", project_id)
            if row["department"] == DEPARTMENT and row["status"] == proposals.STATUS
        ]

    # -------------------------------------------------- 측정 -> 판정

    def measure(self, project_id: int, metrics: dict, window: str,
                sample_size: int, source: str) -> dict:
        """관측된 숫자를 MetricsSnapshot 으로 남긴다.

        숫자를 만들어 내지 않는다. 어디서 나온 것인지(`source`)가 없으면
        계약이 막고, 출처가 모델 자신이면 게이트가 막는다.
        """
        self._require_state(project_id, state.MEASURING, "MetricsSnapshot")
        snapshot = self.company.save_artifact(
            project_id,
            contracts.METRICS_SNAPSHOT,
            window=window,
            metrics=dict(metrics),
            sample_size=sample_size,
            source=source,
        )
        self._record(
            project_id, "ok",
            note=f"측정 {window} n={sample_size} source={source}",
            external_ref=snapshot["artifact_id"],
        )
        return snapshot

    def assess(self, project_id: int) -> metrics_decision.Assessment:
        """제품이 선언한 기준으로 최근 측정을 읽는다.

        기준은 `ProductSpec.success_metrics` 에 있다. 이 메서드에도, 그 아래
        어디에도 임계값이 없다 - 무엇을 성공이라고 부를지는 제품이 정한다.
        """
        product_spec = self.company.artifact(project_id, contracts.PRODUCT_SPEC)
        snapshot = self.company.artifact(project_id, contracts.METRICS_SNAPSHOT)
        if product_spec is None:
            raise LeadError("ProductSpec 이 없다")
        if snapshot is None:
            raise LeadError("MetricsSnapshot 이 없다. 먼저 측정해야 한다")
        return metrics_decision.assess(product_spec, snapshot)

    def record_metric_decision(self, project_id: int,
                               next_hypothesis: str) -> dict:
        """측정이 가리키는 판정을 그대로 기록한다.

        결정을 고를 수 있게 두지 않는다. 숫자를 옆에 두고 다른 결론을 적을 수
        있으면 숫자는 장식이다. 다르게 가고 싶으면 기준을 고쳐야 한다.
        """
        if not str(next_hypothesis or "").strip():
            raise LeadError("다음에 무엇을 확인할지 없으면 결정이 아니다")

        assessment = self.assess(project_id)
        snapshot = self.company.artifact(project_id, contracts.METRICS_SNAPSHOT)
        report = self.company.artifact(project_id, contracts.VALIDATION_REPORT)

        record = self.company.save_artifact(
            project_id,
            contracts.DECISION_RECORD,
            question=f"측정 {snapshot['window']} 이후 무엇을 할 것인가",
            decision=metrics_decision.DECISION_OF[assessment.outcome],
            rationale=assessment.report(),
            evidence=list((report or {}).get("evidence") or []),
            metrics_ref=snapshot["artifact_id"],
            next_hypothesis=next_hypothesis.strip(),
        )
        self._record(
            project_id, "ok", note=f"판정 {assessment.outcome}",
            external_ref=record["artifact_id"],
        )

        # 되돌리기 어려운 결정은 사람 승인을 기다린다. 제안만 남기고 멈춘다.
        if assessment.outcome in metrics_decision.NEEDS_APPROVAL:
            self.propose(project_id, proposals.turning_point(
                _PROPOSAL_KIND[assessment.outcome],
                _APPROVAL_SUBJECT[assessment.outcome],
                assessment.report(),
            ))
        return record

    def runs(self, project_id: int) -> list:
        return [
            row
            for row in db.rows(self.company.conn, "department_runs", project_id)
            if row["department"] == DEPARTMENT
        ]

    # ------------------------------------------------------------ 내부

    def _require_state(self, project_id: int, expected: str, what: str) -> None:
        current = self.company.state_of(project_id)
        if current != expected:
            raise LeadError(
                f"{what} 는 {expected} 에서 만든다 (지금 {current})"
            )

    def _observations(self, topic: str) -> list[str]:
        return [record.observation for record in self.provider.lookup(topic)]

    def _first_observation(self, topic: str, fallback: str) -> str:
        found = self._observations(topic)
        return found[0] if found else fallback

    def _record_skips(self, project_id: int, used) -> None:
        """조사하지 않기로 한 물음과 **그 이유**를 남긴다.

        기록이 없으면 나중에 "왜 이 축을 안 봤나" 에 답할 수 없고, 그러면
        건너뛴 것과 빠뜨린 것이 구분되지 않는다.
        """
        for _skill, uncertainty in skills.skipped_skills(used, self.research_plan):
            self._record(
                project_id, SKIPPED,
                note=f"topic={uncertainty.topic} "
                     f"rationale={uncertainty.rationale}",
            )

    def _record_off_hypothesis(self, project_id: int, off) -> None:
        """어느 가설로 몇 건이 빠졌는지. 가설마다 한 줄.

        건수만 남기면 "오타로 어긋난 것" 과 "정말 다른 물음이었던 것" 을
        구분할 수 없다. 어긋난 ref 는 언제나 근거를 버리는 쪽이므로, 무엇이
        빠졌는지는 기록에서 읽을 수 있어야 한다.
        """
        counts: dict = {}
        for record in off or []:
            ref = skills.hypothesis_of(record)
            counts[ref] = counts.get(ref, 0) + 1
        for ref, count in sorted(counts.items()):
            self._record(
                project_id, OFF_HYPOTHESIS,
                note=f"count={count} hypothesis_ref={ref}",
            )

    def _record(self, project_id: int, status: str, note: str,
                external_ref: str | None = None) -> None:
        db.record_department_run(
            self.company.conn, project_id, DEPARTMENT,
            self.company.state_of(project_id), status,
            note=note, external_ref=external_ref,
        )


#: 측정 뒤 판정 -> 사람에게 올릴 제안 종류
_PROPOSAL_KIND = {
    metrics_decision.SCALE: proposals.SCALE,
    metrics_decision.PIVOT: proposals.PIVOT,
    metrics_decision.KILL: proposals.KILL,
}

#: 측정 뒤 판정 -> 사람이 승인해야 하는 사안.
#: 이름은 `company/approvals.py` 한 곳에서 온다.
_APPROVAL_SUBJECT = {
    metrics_decision.SCALE: approvals.SCALE_INVESTMENT,
    metrics_decision.PIVOT: approvals.MAJOR_PIVOT,
    metrics_decision.KILL: approvals.SHUT_DOWN,
}

#: 검증 단계 판정 -> DecisionRecord 의 decision 값
_DECISION_OF = {
    CONTINUE: "proceed",
    MORE_RESEARCH: "iterate",
    PIVOT: "pivot",
    KILL: "kill",
}


def _addresses(record: dict, hypothesis: str | None) -> bool:
    """이 Claim 이 **지금 판정 중인 가설**을 향하는가.

    가설을 밝히지 않은 Claim 은 향하는 것으로 본다 — 예전 기록이 전부 그렇고,
    밝히지 않았다는 이유로 근거를 버리면 판정이 조용히 달라진다.
    """
    wanted = skills.normalize_hypothesis(hypothesis)
    if not wanted:
        return True
    stated = skills.hypothesis_of(record)
    return not stated or stated == wanted


def _judged(report: dict) -> list[dict]:
    """**저울에 올릴 Claim 들.** 승격분은 기록에 남고 집계에서는 빠진다.

    `report["evidence"]` 를 그대로 세면 discovery 근거가 판정을 흔든다 —
    독립 리뷰 실측: 그렇게 두면 아무것도 남지 않은 프로젝트가 KILL 이 아니라
    PIVOT 이 된다. 기록에 남기는 것과 판정에 세는 것은 다르다 (F-02).
    """
    return [c for c in (report.get("evidence") or [])
            if not c.get(PROMOTED)]


def _weigh(claims, hypothesis: str | None = None) -> tuple[list[dict], list[dict]]:
    """Claim 을 뒷받침 / 반박으로 가른다.

    양쪽 다 **뒷받침되는 것만** 센다. 관측이 없는 Claim 은 어느 쪽으로도
    무게를 싣지 못한다 - 적혀 있다는 것과 근거가 있다는 것은 다르다.

    ## 다른 가설을 향한 관측은 세지 않는다

    G0 파일럿 실측(F-02): `pricing` 에 정직한 관측 3건(전부 반박 — "타이머치고
    비싸다", "무료가 기본선")을 넣자 판정이 `validated` 에서 `invalidated` 로
    뒤집혔다. 그 관측들은 **지불 의사**에 대한 것이고 판정 중인 가설은
    "집중 세션 웹앱을 만든다" 였다. 서로 다른 물음의 답을 한 통에 넣고
    다수결하면, **성실하게 조사할수록(반박 관측을 정직하게 남길수록) 판정이
    나빠진다.** 그것은 조사를 벌하는 규칙이다.

    빠지는 것은 **집계에서**뿐이다. 그 Claim 은 `ValidationReport.evidence` 에
    그대로 남는다 — 반박하는 관측을 지우지 않는다는 규칙은 그대로다.
    """
    supporting, refuting = [], []
    for record in claims or []:
        if not evidence.is_supported(record):
            continue
        if not _addresses(record, hypothesis):
            continue
        (refuting if contracts.refutes(record) else supporting).append(record)
    return supporting, refuting


def _off_hypothesis(claims, hypothesis: str | None) -> list[dict]:
    """다른 가설을 향해 집계에서 빠진 Claim 들. **기록으로 남긴다.**

    몇 건이 빠졌는지 남지 않으면, 판정이 왜 그렇게 나왔는지 되짚을 때
    "관측이 적었나" 와 "다른 물음의 답이었나" 를 구분할 수 없다.
    """
    return [record for record in claims or []
            if evidence.is_supported(record)
            and not _addresses(record, hypothesis)]


def _verdict(supporting: int, refuting: int) -> str:
    """관측의 무게만으로 판정한다. confidence 는 들어오지 않는다."""
    validated, invalidated, inconclusive = contracts.validation.VERDICTS
    if refuting and refuting >= supporting:
        return invalidated
    if supporting >= MIN_SUPPORTED:
        return validated
    return inconclusive
