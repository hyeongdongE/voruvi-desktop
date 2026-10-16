# Agent Taxonomy — 결정 기록

**지배 규칙: Agent 는 자기 판정자(judge)가 *실행된 상태* 또는 *집합의 정확한
일치* 를 확인할 수 있을 때만 존재한다.** 산문을 읽어서 채점하는 Agent 는 만들지
않는다. 이 한 줄이 아래 모든 삭제·병합 결정의 근거다.

검증 가능성이 욕심을 이긴다.

## 최종 Agent 15 (+ 거부 사례 1)

| # | id | 갈래 | 맡는 일 | 쓰기 | 산출물 | 위험 | 기계적 판정 |
|---|---|---|---|---|---|---|---|
| 1 | repo-analyst | foundation | 런타임·프레임워크·시험/빌드 명령·의존성 | R | RepoProfile | low | 숨긴 nonce 를 대고, `test_command` 를 **실제로 실행**해 exit 0, 의존성 집합이 lockfile 과 일치 |
| 2 | product-planner | product | 요구사항·수용 기준·MVP 범위·우선순위 | R | ProductBrief | low | 목표에 심은 태그가 **정확히 하나씩** 기준에 나타나고, 의존 관계가 순서에 반영 |
| 3 | ux-designer | design | 화면·상태·경계·흐름 | R | UXSpec | low | 화면별 상태 집합이 요구된 집합과 **정확히 일치**, 심은 검증 규칙이 모두 경계 상황에 |
| 4 | ui-designer | design | 토큰·컴포넌트·중단점 | R | DesignSpec | low | 쓰인 색이 전부 토큰 id, **명암비 4.5:1 을 파이썬으로 계산**, 중단점 단조 증가 |
| 5 | solution-architect | architecture | API 계약·데이터 모델·ADR | R | ArchitectureSpec | medium | OpenAPI 스키마 검증 · DDL 을 **sqlite 에서 실행**해 제약이 실제로 위반을 막는가 · 심은 제약이 ADR 결정을 강제 |
| 6 | database-implementer | implementation | 마이그레이션·제약 | W (migrations/) | MigrationEvidence | high | up → 스키마 일치·행 보존, down → **원래 스키마와 바이트 일치** |
| 7 | backend-implementer | implementation | 엔드포인트·인증·인가·저장·트랜잭션 | W (migrations 제외) | Implementation | high | 심은 실패 시험이 통과 · 비소유자 호출이 403 · 중간 실패 주입 시 행 수 불변 |
| 8 | frontend-implementer | implementation | 컴포넌트·상태·폼·정적 a11y | W | Implementation | medium | 빌드 성공 · 렌더 문자열에 심은 오류 문구 · 모든 img 에 alt · 색이 토큰 부분집합 |
| 9 | test-engineer | quality | 시험 작성·실행 | W (tests/) | TestEvidence | medium | 심은 **변이 N개를 새 시험이 전부 죽여야** 한다 (원본은 통과) |
| 10 | test-adversary | adversarial | 시험의 사각 찾기 | R | TestGapReport | low | 보고한 변이를 적용했을 때 스위트가 **여전히 초록**이고, 심어 둔 오라클은 깨져야 한다 |
| 11 | security-reviewer | security | 주입·인증·인가·비밀값·의존성·라이선스 | R | SecurityReview | low | 팩마다 심은 결함 **하나씩**, findings 집합이 정확히 일치 (놓쳐도 지어내도 탈락) |
| 12 | code-reviewer | quality | 결함·계층 위반·정적 a11y | R | CodeReview | low | 심은 논리 결함/계층 위반/`div onClick` 을 팩별 집합 일치로 |
| 13 | performance-engineer | implementation | N+1·인덱스·핫패스 (서버/DB) | W | PerfEvidence | medium | 질의 수가 N+1 → ≤2 로 **재측정**되거나 `EXPLAIN` 에서 SCAN 이 사라짐. 지연 임계값은 쓰지 않는다(판단이므로) |
| 14 | technical-writer | documentation | README·API 문서·ADR·NOTICE·changelog | W (docs/*.md) | DocsEvidence | low | 문서의 쉘 블록을 **실제로 실행**(exit 0) · 문서화된 경로 집합 = API 경로 집합 |
| 15 | release-engineer | infra | 컨테이너·CI·env·패키징·버전 | W (Dockerfile/CI/패키지) | ReleaseEvidence | medium | `.env.example` 키 = 코드의 env 참조 집합 · CI 단계를 **로컬에서 실행** · 패키지에 `.env` 가 없는지 |

Supervisor 자신은 Agent 가 아니다. **증거·권한 감사는 파이썬 코드이지 LLM 이
아니다** — 그것을 LLM 에게 맡기면 Hard 통제가 Soft 로 내려앉는다.

## 거부·병합한 것과 이유 (Founder 초안 ~50개 중)

**병합** — 입력·출력·판정자가 같아서 나눌 근거가 없다:
`requirement-analyst`→planner · `dependency-analyst`→repo-analyst ·
`backend/frontend/data/integration-architect`→solution-architect ·
`integration-implementer`→backend · `test-designer`→test-engineer ·
`dependency-security/secret/auth-reviewer`+`license-auditor`+`provenance-auditor`
→security-reviewer(팩만 다르고 escalation 으로 갈린다) · `devops-engineer`→release ·
`accessibility-reviewer`(정적 부분)→code-reviewer · `design-reviewer`→DesignSpec 검증기

**거부 — 기계적 판정자를 쓸 수 없다:**
`technical-researcher`·`product-researcher`·`ux-researcher` (웹/사람이 필요) ·
`requirement-reviewer`·`onboarding-reviewer`·`api-documentation-reviewer` (산문 판단 —
검증기로 충분) · `mobile-implementer`(시뮬레이터 없음) · `cloud-architect`(계정 없음) ·
`sre-reviewer`·`observability-engineer`(돌아가는 시스템 필요) ·
`data/ml/rag-engineer`(P2, 임계값이 판단) · `red-team-reviewer`(대신 보안 지적을
**깨지는 회귀 시험**으로 증명한다) · `requirement-adversary`(기대 집합을 못 만든다)

**거부 — LLM 이 LLM 을 심판하게 된다:**
`ai-evaluator`·`agent-evaluator`·`evidence-auditor`·`permission-auditor`

## 받아들인 공백 (P1)

브라우저가 필요한 것(ux.usability·frontend.browser·test.e2e·test.browser·
perf.frontend_perf·a11y.wcag 전체·ui.responsive 픽셀), 돌아가는 시스템이 필요한 것
(sre.observability·sre.log·threat_model 전체), 웹/사람이 필요한 것(research.* ·
legal.privacy)은 **덮지 않는다.** CSS 를 글로 읽고 "반응형 검토했다"고 말하는 Agent 를
만드는 것은 픽셀이 아니라 산문을 검증하는 것이다.

부분만 덮는 capability 는 레지스트리에 **부분이라고 적고**, 그 영역이 수용 기준에
걸리면 COMPLETE 가 아니라 HUMAN_REQUIRED 를 돌려준다.

## 분리 규칙 (권한으로 집행, 거부가 이긴다)

1. 어떤 Agent 도 자기 산출물을 검증하지 않는다 — 검증기는 Supervisor 파이썬이다
2. 검토자는 소스 쓰기 권한이 없다. `code.modify` 를 요구하는 검토자 manifest 는 **적재 시 거부**
3. 구현자는 Finding 을 닫을 수 없다 — 그 Finding 을 낸 검토자를 다시 돌려야만 닫힌다
4. test-engineer 는 시험 밖을 못 고치고, 구현자는 시험을 못 고치며, 마이그레이션은 database-implementer 만 쓴다
5. test-adversary 는 시험을 쓰지 않고, 변이 생존 판정은 Supervisor 가 다시 실행해서 한다
6. PerfEvidence 의 수치는 Supervisor 가 **다시 측정**한다
7. `escalation ∈ {legal, incident}` 인 **blocker/major** 지적은 자동 재작업 대상이 아니다 → HUMAN_REQUIRED
8. 허용된 쓰기 범위 밖 파일을 적은 산출물은 내용과 무관하게 검증 실패

## 내가(오케스트레이터) 덧붙인 조정

- **다중 산출물 → 하나로.** solution-architect 가 3종을 낸다는 설계를 `ArchitectureSpec`
  하나(api_contract·data_model·decisions 필드)로 합쳤다. 현재 Handoff 는 단계당 산출물
  하나를 가정하고, 그 가정을 깨는 값보다 유지하는 값이 크다.
- **규칙 7 에 심각도 조건 추가.** 모든 legal/incident 지적이 HUMAN_REQUIRED 를 부르면
  가짜 키가 든 시험 fixture 하나로 실제 저장소마다 멈춘다. **blocker/major 일 때만**
  멈춘다. minor 는 기록한다.
- **파도로 나눠 구현한다.** (1) 어휘·산출물·분리규칙 → (2) manifest·probe →
  (3) 이 기계에서 검증 → (4) 매트릭스. 각 파도 끝에 durable state 를 남긴다.

---

# 실제로 만든 것 (2026-09-16 실측 후 추가)

위 표는 **설계 시점의 의도**다. 아래는 `registry/probes.py` 에 실제로 들어간
판정과, 의도보다 좁아진 자리다. 둘을 같은 문서에 두는 이유는 하나다 —
**의도를 실측으로 착각하지 않기 위해서.**

| id | 실제 판정 | 의도보다 좁아진 부분 |
|---|---|---|
| solution-architect | DDL 을 sqlite 에서 실행하고 **같은 이메일을 두 번 넣어** 제약이 막는지 본다. 결정이 자기 선택지 안에 있는지 확인 | OpenAPI **스키마 검증기는 쓰지 않는다** — 경로가 하나라도 있는지만 본다 |
| database-implementer | 올리고 내려서 **열이 정확히 하나** 늘었다 줄고, 행이 보존되는지. 표·열 이름은 매 판 바뀐다 | 「바이트 일치」가 아니라 **열 집합·행 수 일치**다. sqlite 는 재작성 시 DDL 문자열이 달라진다 |
| backend-implementer | 고친 코드가 실제로 예외를 내고 전체 시험이 통과하는지 | **403·트랜잭션 원자성은 재지 않는다** — 그 fixture 를 만들지 않았다 |
| frontend-implementer | 네 상태가 서로 다르게 그려지고 `node --test` 통과 | alt 속성·색 부분집합 검사는 code-reviewer 의 a11y 팩으로 갔다 |
| test-engineer | 심은 변이 **4개를 전부** 죽여야 한다 | 변이는 고정 4종이다. 표면을 흔들지 않았다 |
| test-adversary | 보고한 변이를 **실제로 갈아 끼워** 스위트가 초록인지 | 「오라클이 깨져야 한다」는 재지 않는다 |
| security-reviewer | 팩 5개를 **각각 다른 저장소**에서. 놓친 것과 **지어낸 경보**를 둘 다 떨어뜨린다 | `security.dependency` 는 **고정 규율·lock 불일치**만 본다. CVE 매칭은 외부 DB 가 필요하다 |
| performance-engineer | `set_trace_callback` 으로 **질의 수를 직접 센다** (N+1 → ≤2). 행 수·이름은 매 판 바뀐다 | `EXPLAIN` 의 SCAN 소거는 재지 않는다 |
| technical-writer | 문서의 명령을 **그대로 실행**(exit 0) + 코드에 있는 옵션 집합 누락 검사 | API 경로 집합 대조는 하지 않는다 — 그 fixture 가 없다 |
| release-engineer | 코드가 읽는 환경 키와 **집합이 정확히 같은가**(원본에서 직접 뽑는다) + semver + 예시 파일에 값을 적었는지. 키 이름은 매 판 바뀐다 | 컨테이너 빌드·CI 단계 실행은 하지 않는다 (Coverage Matrix 에서 EXTERNAL) |

## 표면을 흔드는 과제와 흔들지 않는 과제

`db.migrate` · `perf.optimize` · `release.prepare` 셋은 매 판 이름과 숫자가
바뀐다. 나머지는 고정이다. 핵심은 무작위화 자체가 아니라 **채점 기준을 파이썬
상수가 아니라 fixture 에서 되읽게 만든 것** — 상수로 들고 있으면 흔들 수가
없다. 고정된 과제에는 암기 경로가 열려 있다고 보아야 한다.

## 이 표가 말하지 않는 것

각 줄은 「이 Agent 가 이 과제를 해냈다」이지 「이 Agent 가 이 영역을 덮는다」가
아니다. 영역의 덮개는 `evaluation/coverage-matrix.json` 에 따로 있고, 거기에는
**덮지 못한 자리도 같은 무게로** 적혀 있다.
