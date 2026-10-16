# Continuous Organizational Learning

일을 할수록 검증된 교훈이 쌓이고, 다음 일에서 필요한 것만 다시 쓰이게 하는
루프다. 계약(스키마)은 `_system/WIKI_SCHEMA.md` §6 `experience` 와
`knowledge/schema.py` 한 곳에만 있다. 이 문서는 흐름과 명령만 적는다.

```
Task COMPLETED/BLOCKED · Checkpoint           (Harness 는 여기서 끝난다)
        │  나중에, 따로 — Harness 는 이 루프를 모른다
        ▼
knowledge harvest run   (systemd timer, 10분, 멱등)
        │  명시된 lessons → 가치 판정 → 중복/모순 대조
        ▼
Gateway.submit_candidate → validate_candidate  (VALIDATED 까지만)
        ▼
knowledge autonomy run  (같은 timer)
        │  다른 AI 의 독립 검토 → 24h 대기 · 충돌 없음 → Gateway.promote
        │  SECURITY_BOUNDARY · supersedes 는 사람
        ▼
compile_working_set  ←  python -m company bootstrap · MCP brain_working_set
        │  approved/established > provisional > 후보, contested·superseded 제외
        ▼
knowledge_reuse (RETRIEVED / INCLUDED / REFERENCED / CONTRADICTED)
        │  exact revision + Project Artifact → APPLIED
        │  관련된 canonical check → SUPPORTED_BY_OUTCOME /
        │                       CONTRADICTED_BY_OUTCOME / INCONCLUSIVE
        │  서로 다른 Project·Task 의 지지 2건 → established
        │  관련된 강한 반박 1건 → contested
        └──────────────▶ 다시 autonomy
```

## 자율 성장 (`knowledge/autonomy.py`, `knowledge/review.py`)

사람 대신 **결과**가 교훈을 판정한다. 자기 승인은 여전히 없다.

| 단계 | 규칙 |
|---|---|
| 범위 | `type: experience`, `kind: new` 후보만. 일반 note·수정·대체는 사람 |
| 사람 몫 | `SECURITY_BOUNDARY`, `supersedes` 가 있는 교훈, 검토 오류 3회 |
| 독립 검토 | 교훈을 처음 적은 provider 가 아닌 AI (claude/external → codex, codex → claude). 빈 임시 디렉터리 · 읽기 전용 · 도구 없음 · 교훈과 근거 발췌만 본다. 주기당 최대 2건 |
| 판정 | FAIL → 후보 거부. ERROR → 다음 주기. 같은 provider 의 판정은 무효 |
| 승격 | PASS + 후보 생성 후 24h + 열린 충돌 없음 → `Gateway.promote` (결정론적 검사 그대로) → `trust: provisional` (WARM) |
| 신뢰 | 현재 revision 의 정확한 적용 + 관련 독립 결과가 서로 다른 Project·Task 2건에서 지지되고 강한 반박이 없을 때만 `established` (HOT). 관련된 강한 결과 반박 한 번은 `contested` 와 `KNOWLEDGE_CONFLICT` |

`RETRIEVED`/`INCLUDED`/`REFERENCED`/옛 `CONTRADICTED` 는 사용·보고 텔레메트리다.
그 자체로 옳거나 틀렸다는 판정이 아니다. 과거의 참조 횟수는 현재 revision 의
신뢰를 소급해서 높이지 않는다. `knowledge_reuse` 의 새 사건도 같은 ledger 를
사용하며, 별도의 Learning DB 나 Task 상태를 만들지 않는다.

Task Harvest 의 `NEEDS_SEMANTIC_EXTRACTION` backlog 는 명시적
`python -m company knowledge harvest run --semantic-tasks` 에서만 다시 처리한다.
읽기 전용 Codex 호출로 강한 신호가 있는 Task 최대 2건을 한 번에 보고,
Task당 최대 한 교훈을 **후보로만** 제안한다. 모델이 지정한 출처 ID 는
받지 않고 canonical Task/run 참조를 주입한다. 출력·Provider 실패는
fail-closed 하며, 기존 후보 검증·독립 Review·냉각 기간을 건너뛰지 않는다.

결과 피드백을 쓸 교훈은 선택적으로 `quality_check` 와 `quality_rule` 을 함께
선언한다 (예: `conventions` / `API_CLIENT_BOUNDARY`). 정확한 revision 이 그
Task Working Set 에 실제 포함됐고, 같은 Project 의 버전 있는 Artifact 를 만들거나
소비했을 때만 `reuse apply` 를 기록한다. 적용 설명은 메타데이터이며 성공 근거가
아니다. 그 뒤의 정확한 Artifact-bound Engineering Quality Test run 만
`reuse outcome` 으로 판정한다. 다른 rule 의 실패는 `INCONCLUSIVE` 다.
교훈에 `role` (기존 capability) 및 `stack_profile` (`react-ts` 또는
`spring-java`)을 선택적으로 지정할 수 있다. 범위가 지정된 교훈은 다른 역할의
Working Set 에 넣지 않으며, Task 의 실제 역할·스택과 다르면 적용도 거부한다.

```bash
python -m company knowledge reuse apply --note NOTE_ID --task-id TASK_ID \
  --artifact-link LINK_ID --check conventions --rule API_CLIENT_BOUNDARY \
  --action "Used the project API client"
python -m company knowledge reuse outcome --application APPLICATION_ID --test-run RUN_ID
```

이 판정은 특정 교훈이 PASS 를 **초래했다는 인과 증명**이 아니다. 독립 검사가
교훈의 목표와 일치하는 결과를 관측했다는 뜻이다. 현재 자동 피드백은
Engineering Quality의 정확한 convention/security check 범위로 제한한다.

신뢰는 lifecycle 이 아니다 — note 는 canonical 이고 `knowledge_trust` 는 사용
결과에서 나온 파생 판단이다. 되돌리는 것은 사람의 `supersede` 다.

검토 호출은 Task 체계 밖이라 Office·RuntimeAssignment 에 보이지 않는다
(자동 Task 생성 권한은 사람에게만 있다). 대신 `knowledge_reviews` 에 provider ·
소요 · 판정이 남고 대시보드에 보인다.

```bash
python -m company knowledge autonomy status          # 결정 · 신뢰 · 검토
python -m company knowledge autonomy run --max-reviews 1
# 끄기: 서비스 유닛에 Environment=AI_COMPANY_BRAIN_AUTONOMY_DISABLED=1
```

## 무엇이 무엇이 되는가

| | 무엇 | 어디 |
|---|---|---|
| Evidence | 무슨 일이 있었나 | `company_evidence_provenance` (canonical, 그대로) |
| Experience | 거기서 배운 재사용 가능한 교훈 | `type: experience` note / 후보 |
| Knowledge | 회사가 계속 알아야 할 것 | 그 밖의 canonical note |

**교훈의 입력은 관측 가능한 기록에 명시된 것뿐이다.** 지금은 Company
Checkpoint 요약의 선택 칸 `lessons` (모양: `knowledge/experience.py` docstring).
결정론적 코드는 사실에서 교훈을 지어내지 않는다. Task 는 신호(BLOCKED 사유,
보안/아키텍처 finding, 재시도 후 통과, 해소된 finding)만 기록하고, 신호가 강한데
교훈이 없으면 `NEEDS_SEMANTIC_EXTRACTION` 으로 남긴다 — 나중에 붙일 LLM 추출기
(`harvest.Extractor`)의 작업 목록이다. private reasoning·transcript 는 받는
인터페이스가 없다.

교훈을 남기려면 checkpoint 에 적는다:

```json
"lessons": [{"type": "TEST_PATTERN", "title": "...", "problem": "...",
             "observed_facts": ["..."], "lesson": "...",
             "applies_when": ["..."], "does_not_apply_when": ["..."],
             "task_refs": [12], "evidence_refs": ["ev_..."]}]
```

## 노이즈로 버리는 것 (`experience.judge`)

다섯 축 모두 예여야 후보가 된다. 확률이 아니라 예/아니오와 이유다.

- **EVIDENCE_BACKED** — `task:`/`run:`/`evidence:` 참조가 실제로 있어야 한다.
  기록한 checkpoint 만으로는 겪은 일의 근거가 아니다
- **SPECIFIC** — 일반론("테스트가 중요하다"), 구별 낱말 5개 미만, 사실을 그대로 옮긴 교훈은 아니오
- **REUSABLE** — 적용 조건과 비적용 조건이 둘 다 있어야 한다
- **DURABLE** — 교훈·제목에 Task 번호·id·날짜가 박히면 아니오 (참조는 ref 칸에)
- **NOVEL** — 같은 교훈(종류+정규화한 문장의 해시 = note id)이 이미 있으면 `DUPLICATE`

배울 것이 없는 일은 `NO_REUSABLE_KNOWLEDGE` 로 끝난다. 정상 통과다.

## Provenance · 중복 · 모순 · lifecycle

- 후보의 `sources:` 는 Gateway 가 전부 실제로 확인한다 (`task:` `run:` 추가됨, 읽기만).
- 정확히 같은 교훈 → `DUPLICATE` 기록, note 를 늘리지 않는다.
- 비슷한 canonical 이 있으면 후보는 만들되 검증이 `DUPLICATE_PAGE` 로 막고 충돌을 기록한다 — 합치지 않는다.
- 기존 canonical 과 모순 → 후보는 CANDIDATE 로 남고 `KNOWLEDGE_CONFLICT` 가 열린다. 옛 note 는 그대로다.
- `supersedes` 는 **제안**일 뿐이다. 대체는 기존 `knowledge supersede` 로 사람이 한다.
- harvester 는 `promote` 를 부르지 않는다 (테스트가 소스로 단언). 승격은
  자율 루프(독립 검토 + 대기) 또는 사람이 한다.

## Fail-soft

Harvest 는 Task 완료 경로 밖에 있다. Vault 없음·비활성·충돌·잘못된 교훈·쓰기
중 crash 는 `knowledge_harvests` 의 `FAILED`/재시도로만 남는다 (최대 5회, lease
300초). Task 상태를 바꾸는 코드가 없다. crash 후 재시작은 같은 `harvest_id` 의
후보를 찾아 재사용한다 — 두 번 내지 않는다.

## 새 세션이 지식을 되찾는 법

```bash
python -m company bootstrap [--provider claude] [--task-id N] [--query "..."]
```

세션 부트스트랩과 같은 내용 + `working_set`. 질의는 현재 Task 목표와 최신
checkpoint 로 만든다. `ContextPlanner.plan(knowledge=...)` 을 지나므로
Authority·보안 finding·Evidence 요건 같은 assurance 항목은 예산과 무관하게
HOT 에 남는다. Vault 가 죽으면 `working_set.available=false` 와 이유만 나온다.

Working Set 선택: 일반 note 는 기존 검색(HOT 2 · WARM 4, superseded 제외),
Experience 는 문제·적용 조건·관측 사실 축으로 순위를 매기고 질의가
`Does Not Apply When` 에 더 맞으면 뺀다. canonical 은 HOT, VALIDATED 후보는
WARM 에 `lifecycle: validated-candidate` 로 표시한다. 최대 3장.

## Obsidian 에서 보기

harvest timer 가 돌 때마다 `python -m company knowledge dashboard` 가 두 페이지를
다시 만든다 (내용이 같으면 쓰지 않는다 — Syncthing 이 쉬지 않고 돌지 않게).

    _system/reports/learning.md     지금 브레인 · 이번 주에 배운 것 · 버린 교훈과 이유 ·
                                    최근 harvest · 다시 쓰인 지식
    _system/reports/candidates.md   승인 대기 교훈 본문 · 5축 판정 · 근거 · 승인 명령

`wiki/index.md` 와 같은 생성 파일이다. 고쳐도 덮어쓰이고, 고친다고 승인되지 않는다.
다른 AI 가 브레인을 쓰는 법은 `MCP.md`.

## 관측

```bash
python -m company knowledge growth          # 성장 지표 (읽기 전용)
python -m company knowledge learned --days 7  # 이번 주에 배운 것
python -m company knowledge harvest status  # 최근 harvest · 실패
python -m company knowledge reuse list
python -m company knowledge reuse mark --stage REFERENCED --candidate <id> \
    --task-id N --reason "이 교훈으로 X 를 피했다"
```

재사용 기록은 **썼다는 사실**이다. 옳았다거나 성능이 나아졌다는 뜻이 아니다.

## 끄기 · 되살리기

```bash
systemctl --user disable --now ai-company-knowledge-harvest.timer   # 끄기
AI_COMPANY_BRAIN_DISABLED=1                                         # 계층 전체
python -m company knowledge harvest run                             # 수동 1회
```

**전체 회귀(T4) 중에는 timer 를 멈춘다.** harvest 는 상태 DB 에 쓰므로
`tests.test_mutation_safety` 의 canonical 불변 검사를 깨뜨린다 — 운영 dispatcher 와
같은 이유다. T4 는 둘 다 멈추고, 에이전트 세션 밖(`systemd-run --user --wait`)에서
돌린다. 세션 안에서 돌리면 `session_anchor()` 가 살아 있는 에이전트 프로세스를
실행 주체로 잡아 dispatcher/execution_authority 회수 시험 2건이 실패한다.

```bash
systemctl --user stop ai-company-knowledge-harvest.timer ai-company-dispatcher.service
systemd-run --user --wait --pipe -p WorkingDirectory=$PWD python3 -m unittest discover -s tests -t .
systemctl --user start ai-company-dispatcher.service ai-company-knowledge-harvest.timer
```

실패한 harvest 는 다음 실행이 다시 잡는다. 추출 규칙을 바꾸면
`HARVEST_SCHEMA_VERSION` 을 올린다 — harvest_id 가 바뀌어 전부 다시 판정된다.

## 이력 backfill

한 번에 전부 넣지 않는다.

1. `harvest run --dry-run` 으로 판정만 보고 노이즈율을 검토한다.
2. 통과하면 제한된 수의 교훈을 checkpoint `lessons` 로 적고 harvest 가 Gateway 로 넣게 한다.
   Markdown 을 직접 쓰는 스크립트는 쓰지 않는다.

2026-09-26 첫 backfill: 이력 milestone 235건 판정(명시된 교훈 0, 추출 대기 82),
과거 사례 5건을 등록된 Evidence 에서 교훈으로 적어 VALIDATED 후보 5건.
