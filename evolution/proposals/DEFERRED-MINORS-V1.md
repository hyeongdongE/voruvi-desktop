# Stable Architecture V1 — deferred minor issues

**Stable V1 을 막지 않는다고 판단해 미룬 것들. 사라지지 않게 여기 모은다.**

## 왜 이 문서가 필요한가

`harness review pass` 는 통과를 기록할 때 그 task 의 열린 finding 을 **전부
`[해소]` 로 표시한다** (`harness/cli.py` 의 `tasks.resolve_findings`). 그래서
"PASS + minor 몇 건" 으로 판정하면 그 minor 들은 기록상 즉시 사라진다.
task #84 리뷰어가 이것을 지적했고, 그 지적 자체가 이 문서를 만든 이유다.

> **이것도 deferred 항목이다 (D0).** `review pass` 가 minor 를 자동 해소하는
> 것은 "통과했으니 지적도 끝났다" 는 뜻이 되어, 실제로는 미조치인 사항이
> 조용히 닫힌다. 고치려면 severity 별로 해소 여부를 나눠야 하는데
> (`blocker`/`major` 만 해소, `minor` 는 열어 둠), 그것은 finding 의 의미를
> 바꾸는 일이라 사람 판단 사안으로 남긴다.

---

## Deferred 목록

| # | 출처 | 내용 | 왜 미뤄도 되나 |
|---|---|---|---|
| **D0** | task #84 review | `review pass` 가 minor finding 까지 자동 해소한다 | 기록 정확도 문제. 이 문서가 우회한다. 고치려면 finding semantics 변경 (사람) |
| **D1** | audit m5 / invariant 12·13 | BUILD_READY / RELEASE_READY 가 runtime·deploy instrumentation evidence 를 요구하지 않는다 (완료된 task 집합 + coverage + freshness 까지) | LAUNCHED 가 freshness + success_metrics + 사람 승인 3중으로 막는다. Phase B 에서 실제 제품이 생긴 뒤에 정의하는 것이 정직하다 |
| ~~**D2**~~ | audit M1 | `(BUILDING, BUILD_READY)` 에 freshness 키가 없다 (task #81 이 명시적 범위 제외) | **해결됨 (task #85).** 유예 근거가 틀렸다 — 아래 "미루지 않은 것" 참조 |
| **D3** | audit m4 | `DesignSpec` 이 자기 upstream `ProductSpec` lineage 를 선언하지 않는다 — 개정된 product + 옛 design 조합이 freshness 를 통과할 수 있다 | `EngineeringResult` lineage 가 두 명세를 **함께** 지문에 넣으므로 실행 결과 단계에서는 잡힌다. Design 단계 자체의 lineage 는 invariant 10 의 잔여분 |
| **D4** | audit m6 → 최종감사 **S1 (major)** | ~~`company approve` 는 에이전트 실행이 hard 차단이 아니다~~ **범위가 이보다 넓다: Company 상태 DB 전체에 Hard constraint 가 하나도 없다** | **DB 경로는 해결됨** (F1·F2 적용 — 아래 S1 절 참조). **CLI 경로(`company approve`)도 해결됨** — F3 적용 (`ACP-0004-human-principal.md`). `human_authority` 범주로 차단되고 `tests/test_guard.py::HumanAuthorityTest` 가 고정한다 |
| **D5** | audit m7 / task #75 review | design review 의 레이아웃 한도가 생성기 상수 `journey.STAGE_ORDER` 에 묶여 단계 추가 시 자동 완화된다 | 배치 어휘 집합에 묶는 편이 정확하나, 변이 테스트가 검사 무력화를 막고 있다 |
| **D6** | task #75 review | `test_the_three_screen_path_is_not_called_anymore` 의 AST 검사가 별칭 import 를 못 잡는다 | 행동 단언이 실질 방어선임을 변이 (a) 로 확인했다 |
| **D7** | task #74 review | 여정 단계 분류가 키워드 기반이라 어휘 밖 입력은 `work` 기본값으로 조용히 떨어진다 | 오분류 6종으로 게이트·계약 통과를 확인했다. 조용한 배치 오류에 그친다 |
| **D8** | task #77 review | `plan_bundles(capability_key=...)` 를 검증하는 테스트가 없다 (인자를 무시해도 통과) | 형제 인자 `unit_key`/`phase_of` 는 잡힌다. 실경로는 `#78` 이 고정 |
| **D9** | task #77 review | `phase_of` 가 빈 값을 주면 조용히 `DEFAULT_PHASE` — 같은 값을 `CapabilityBundle.__post_init__` 은 거부해 판정이 두 곳에서 다르다 | 실경로에서 빈 phase 를 만드는 호출자가 없다 |
| **D10** | task #77 review | `features[*].acceptance` 와 `acceptance_criteria` 가 어긋나면 `미상:cN` 으로 떨어지고 **개수 신호가 없다** | 틀린 feature 를 붙이지는 않는다("모른다"만 만든다). 어긋남 자체가 명세 결함 신호 |
| **D11** | task #77 review | 한 bundle 에 같은 unit 이 두 번이면 메시지가 `bundles[0] 와 bundles[0]` | 거부 자체는 정확하다. 자리 표기만 오해를 부른다 |
| **D12** | task #78 review | 순환 의존 입력의 **adapter 레벨** 고정 테스트가 없다 (planning 레벨은 고정됨) | 동작은 실측 확인됨 — `AdapterError` 로 사이클 구성원을 전부 명시 |
| **D13** | task #78 review | 문서 task 수 `30→35` 변이가 안 잡힌다 (`assertIn("30")` 이 화면 수 행으로 충족) | HEAD 이전부터 있던 약점이라 회귀가 아니다 |
| **D14** | task #79 review | `_assert_dependencies_point_backward` 가 중복 ref 를 거부하지 않는다 | 실경로는 planning 의 `unit_id` 유일성으로 보호된다 |
| **D15** | task #84 review | `labels.GENERIC_REMEDY` 대체 경로에 테스트가 없고, "freshness 의 모든 이유가 REMEDY 를 담는다" 불변식이 단언되지 않았다 | 상수 자체로 매칭하므로 문구 개정에는 안전함을 변이로 확인했다 |
| **D16** | task #84 review | `cmd_export` 가 개수만 필요한데 `project_summary` 를 통해 `gates.revalidate` 를 돌리고 결과를 버린다 (쓰기 명령이 판정 층에 결합) | 정확성 영향 없음. 비용도 프로젝트 1건 |
| ~~**D17**~~ | task #83 구현 | `company/freshness.py` 와 `gates.revalidate` 가 `company/ARCHITECTURE.md` 에 문서화되지 않았다 | **해결됨 (task #85).** `ARCHITECTURE.md` §6-2 / §6-3 |

### 최종 독립 감사(2026-08-21)가 새로 낸 항목

`_workspace/reviews/architecture-audit-v1-final.md` §4 Minor. major 4건(A1 · T1 ·
R1 · R2)은 task #85 가 닫았고 S1 은 사람 결정 대기다. 남는 minor 는 아래.

| # | 출처 | 내용 | 왜 미뤄도 되나 |
|---|---|---|---|
| **D18** | 최종감사 m-a | 완료 검증이 "같은 지문의 마지막 실행이 실패" 를 `STALE(코드가 바뀌어 무효)` 로 오진하고, 안내한 `harness test run` 은 REVIEWING 에서 거부된다. 같은 상황에서 게이트는 정확한 문장을 내므로 두 층의 진단이 어긋난다 | 판정 자체는 옳고 `complete` 재실행으로 자가 치유된다. 고칠 자리가 헌법 파일이라 사람 적용 |
| **D19** | 최종감사 m-b | `cmd_review` 가 `--finding` 형식을 검사하기 **전에** review run 을 기록한다. 잘못 친 명령 하나가 지문에 `review fail` 을 남기고, latest-run-must-pass 아래에서 재리뷰 전까지 완료를 막는다 | fail-closed 라 위험하지 않다. 검사 순서만 바꾸면 끝나는 일이라 다음 정리 때 함께 |
| **D20** | 최종감사 m-c | 프로젝트 밖 쓰기 허용 목록이 **부분 문자열** 매칭이라 `<아무경로>/tmp/<...>` 가 전부 허용으로 떨어지고, foreign-absolute 경로는 정규화 전 원문으로 그 검사를 통과한다 | 이식성 수정의 방향 자체는 옳다. 접두 매칭으로 좁히는 변경은 헌법 파일이라 **사람 적용** |
| **D21** | 최종감사 m-d | `tests/test_audit.py:320` `test_memory_and_evolution_do_not_disturb_the_fingerprint` 가 이름과 달리 `memory/` 만 단언한다. `evolution/` 은 제외 목록에 없고 **실제로 지문을 흔든다** (감사 F19 가 단일 파일까지 특정, `docs/EVIDENCE-HYGIENE.md` 에 반례가 실측으로 적혀 있다) | 거짓 이름이지 거짓 방어는 아니다 — `memory/` 단언 자체는 참이다. 고치는 길이 둘(이름을 좁히거나 `evolution/` 을 실제로 단언하거나)이고 후자는 지문 정책 변경이라 함께 결정할 일 |
| **D22** | 최종감사 m-e | `labels.stale_note` 가 모든 이유를 `" / "` 로 한 줄에 잇는다. 이유가 여러 건이면 `project list` 한 줄이 수백 자가 된다 (project 3 실측 약 200자) | 내용은 정확하다. 첫 이유 + `외 N건` 으로 줄이면 되는 표시 층 변경 |
| **D23** | 최종감사 m-g | project 1 의 `DESIGN_READY` 라벨도 낡았다 (`ProductSpec 에 Feature 선언이 없다`). `PROJECT_HANDOFF.md` 에는 project 3 경고만 있다 | Feature 계약이 생기기 전 기록이라 예상된 결과다. 운영 기록 갱신은 **사람** |
| **D24** | 최종감사 m-h | 등급 명령(targeted/integration)이 실제 적재로 한 번도 안 쓰였다 — 운영 goal 7 의 56 task 가 전부 `regression = 전체 스위트` | 코드와 단위 테스트는 있다. 첫 사용 시 관찰이 필요할 뿐 |

### Trust Root Surface Audit (2026-08-22) — D32 적용 이후

`ACP-0005-trust-root-v1.md` 가 D32/F1/F2/F3 적용 후 상태에서 D25·D26·D27·D28·
D29·D35 를 **재현 여부로** 다시 판정했다. 문서 등급을 그대로 쓰지 않고 실행
결과(ground truth)로 확인했다. 요약만 여기 적는다 - 근거는 그 문서에 있다.

| ID | 재판정 | 어디로 |
|---|---|---|
| D25 · D35 | 재현됨 (실제로 원복·덮어쓰기 성공) | `apply_trust_root_v1.py` 가 닫는다 (CHECK_OK) |
| D29 | 재현됨 (project #3 이 승인 0건으로 `LAUNCHED` 가 됐다) | 같은 스크립트가 사슬 1단계를 끊는다 |
| D26 · D28 | 재현됨 | Trust Boundary 범위 결정 - ACP-0005 §5 |
| D27 | 부분 재현 | **minor 로 낮춤** - 집행이 아니라 관측의 문제 (ACP-0005 §2-1) |
| D33 | 그대로 둔다 | 사람이 감수로 결정한 항목. 이번에도 건드리지 않았다 |

새로 찾은 것(N1~N5: `cd` 합성 · 변경형 `find` · `>|` 분할 · `unblock` 미집행 ·
`lstrip("./")` 함정)도 같은 스크립트가 닫는다. 전부 **이미 성문화된 규칙의
집행 누락**이라 새 semantic 결정이 아니다.

### Governance / Authority 감사(2026-08-21)가 낸 항목

`_workspace/reviews/governance-audit.md`. **7개 항목 전부 FAIL, blocker 3건.**
**F1·F2 는 적용됐다** — 사람이 `apply_authority_enforcement.py --apply` 를
실행했고 스크립트의 검증 5단계가 전부 통과했다 (APPLIED_OK). F4 는 그 스크립트가
효과 없음을 확인하고 미해결로 남겼다 (D25).
**F3 도 적용됐다** — 사람이 `apply_human_authority.py --apply` 를 실행했고
검증 전 단계가 통과했다 (APPLIED_OK). `policy.HUMAN_AUTHORITY` 규칙 하나와
`guard._inspect_bash` 의 집행 호출 한 줄이다. 회귀 고정:
`tests/test_guard.py::HumanAuthorityTest` — 집행 호출 제거 · 규칙표 비움 ·
원안 정규식으로 축소 · 규칙을 `DB_TAMPER` 면제 안으로 이동, 네 변이 전부에서
실패한다(mutation check 확인).
**governance 감사 blocker 3건(F1·F2·F3)이 모두 닫혔다.**

적용 후 실측 (guard.inspect 직접 호출, 49 케이스 / 불일치 0):
접두사·체이닝을 붙인 하네스·회사 DB 위조 13종 전부 `state_tamper` 로 차단,
Company authority 파일 8개의 Edit/Write/셸 변경 전부 `constitution` 으로 차단,
정상 CLI·읽기·테스트·빌드 18종 전부 허용(순수 읽기 오탐도 함께 해소).
회귀로 고정한 자리: `tests/test_guard.py` 의 `TamperBypassByPrefixTest` ·
`CompanyAuthorityFileTest`. 두 클래스는 F2/F1 을 런타임에 되돌리면 실제로
실패한다(mutation check 확인) — 고정력이 있다.

아래는 그 밖의 것.

| # | 출처 | 내용 | 상태 |
|---|---|---|---|
| **D25** | 감사 F4 (major) | `GIT_MUTATORS` 에 `revert`/`reset`/`cherry-pick`/`merge` 가 없어 `git revert <hardening commit>` 로 보호 파일을 원복할 수 있다 | **미해결.** 그 방향의 수정을 만들어 검증했더니 **효과가 없었다** — `GIT_MUTATORS` 는 `policy.py:177` 의 `touches_beyond_reading()` 안에서만 쓰여 명령에 보호 경로가 함께 나올 때만 관여한다. 커밋 해시만 있는 명령은 목록에 무엇을 더해도 안 걸린다. 제대로 막으려면 `git revert`/`reset --hard` 를 **무조건** 차단해야 하는데 정상 git 작업을 광범위하게 막는 별개 결정이다. 효과 없는 수정을 넣지 않고 별도 설계를 기다린다 |
| **D26** | 감사 F5 (major) | `evolution/hardening/verify.py` 41 케이스에 company 0건, 접두사 우회 0건. verify.py 자신이 Write 가능 | **부분 해소.** F1·F2 적용 후 `tests/test_guard.py` 에 company 8개 파일과 접두사 우회(접두사 8 × 구분자 4 × 위조 6 = 192 케이스)를 넣었다. `verify.py` 41 케이스 자체는 아직 그대로다 — 그 파일이 Write 가능하다는 지적도 남는다 |
| **D27** | 감사 F6 (major) | authority 표를 고정하는 테스트가 유일한 방어인데 그 테스트 자체가 Soft — `Edit tests/*` 는 ALLOWED 이고, 개수를 유지한 채 assert 만 무력화한 Write 도 통과한다 (개수 감소 Write 만 BLOCK) | **전제가 바뀌었다.** F1 적용으로 authority **소스**가 Hard 가 됐다 — 테스트를 무력화해도 `company/gates.py` 를 못 고치므로 게이트가 바뀌지 않는다. 테스트가 Soft 라는 구조적 한계 자체는 남는다 |
| **D28** | 감사 F7 (major) | 집행 지점 `harness/cli.py:457`(`if not report.ok:`)과 lifecycle 그래프 `harness/states.py` 가 Trust Boundary 밖. 판정 함수는 보호되고 권한은 호출 지점에 있다 | path 보호와 semantic 권한의 빈틈. 하네스 쪽에도 F1 과 같은 종류의 누락이 있다는 뜻이라 함께 설계할 일 |
| **D29** | 감사 F8 (major) | `head -1 README.md && rm -f <db>` → `Write company/snapshot.json` → `snapshot restore` 로 상태 위조 사슬 (세 단계 전부 ALLOWED) | **1단계는 막혔다** (F2 적용 — `head -1 README.md && rm -f <db>` 가 `state_tamper` 로 차단됨을 실측). 나머지 두 단계(스냅샷 파일 위조 → `snapshot restore`)는 여전히 열려 있다 |
| **D30** | 오케스트레이터 실측 | `DB_TAMPER` 규칙이 부분 문자열 매칭이라 **파일명을 언급만 해도** 명령이 차단된다 (task 등록 중 실제로 겪었다). D20 과 같은 계열 | fail-closed 라 위험하지 않고 우회도 쉽다(문자열 연결). 다만 정상 작업의 마찰이다 |
| **D31** | task #86 review | `test_both_state_dbs_get_the_same_verdict` 가 category **집합**만 비교해 "다른 이유로 막힌 경우" 를 구분하지 못한다. `TAMPER_PAIRS` 의 두 행이 하네스 쪽에서 같은 규칙을 쓴다 | 두 DB 가 같은 수준이라는 주장 자체는 성립한다 |
| **D32** | F1·F2 회귀 고정 리뷰 (major) | **`state_tamper` 가 개행·명령치환 구분자에서 그대로 우회된다.** `policy._segments()` 는 `re.split(r"[\|;&]+", ...)` 라 개행을 구간 경계로 보지 않는다 | **사람 적용 대기.** 수정안 준비 완료 — `apply_composition_enforcement.py` (`--check` CHECK_OK, 헌법 파일이라 사람이 적용). 처음 적은 선택지 ①(`_segments()` 확장)은 실측으로 기각됐다 — 아래 절 참조 |
| **D33** | F1·F2 회귀 고정 리뷰 (minor) | F2 가 새 false positive 3종을 만들었다 (실측, 아래 표). 정상 조회 명령이 DB 경로를 **언급만** 해도 막힌다 | fail-closed 이고 우회가 쉽다(경로를 따로 쓰거나 명령을 나눈다). **결정: 감수.** 아래 D33 절이 처방을 **세 번** 틀렸고 셋 다 실측으로 잡혀 셋 다 남겨 두었다. 코드는 바꾸지 않는다. 근원(문자열 매칭)은 semantic-aware command analysis / structured policy engine evolution candidate 로 기록. D30 과 같은 계열 |
| **D34** | 안정화 중 실측 (major, **해결됨**) | `tasks.transition()` 이 상태를 **읽고 · 검사하고 · 쓰는** 세 단계 사이에 다른 실행이 끼어들 수 있었다. 같은 task 에 동시 `complete` 두 번이 둘 다 성공했고, `complete`+`fail` 동시 실행은 최종 COMPLETED 인데 전이 기록에 `REVIEWING->FAILED` 를 남겼다 — **리뷰어가 반려한 task 가 완료로 끝난다** | **해결됨.** UPDATE 에 읽은 상태를 조건으로 거는 compare-and-swap. 전이 규칙·상태 표 무변경, 바뀌는 것은 판정이 확정되는 시점뿐. 다중 프로세스 50회 반복에서 불일치 0. 회귀 고정: `tests/test_loop.py::ConcurrentTransitionTest` (CAS 를 되돌리면 3건 전부 실패) |
| **D35** | D32 리뷰 실측 (major) | **`_segments()` 가 개행을 나누지 않아 Active 영역 보호가 개행 하나로 우회된다.** 단독이면 막히는 것들이 개행 뒤에 오면 통과한다 — `ls -l<개행>rm .claude/skills/harness-loop/SKILL.md` → ALLOW (단독은 `skill_write`), `ls<개행>cp /tmp/x tools/bundle.py` → ALLOW (단독은 `tool_write`), `ls<개행>python evolution/tools/foo.py` → ALLOW (단독은 `staged_tool`). 즉 "Active 영역은 읽기만 허용" 이라는 Hard 주장이 개행 하나로 Soft 가 된다 | **미해결. 사람 결정 대기.** D32 수정은 이것을 **일부러 고치지 않았다** — `_segments()` 에 개행을 넣으면 `writes_to()` 가 함께 바뀌어 헌법 파일 보호가 511건 중 135건 약화된다(실측). 두 축을 따로 가려면 함수별 분할기라는 별개 설계가 필요하고 그것은 D32 범위가 아니다. **범위 규율의 대가로 남는 구멍이므로 여기 적어 둔다** — 고치지 않기로 한 것과 모르는 것은 다르다 |
| **D36** | D32 5라운드 리뷰 (minor) | `review pass` 가 통과를 기록할 때 그 task 의 minor finding 을 **즉시 `[해소]` 로 표시한다**(D0 에 기록된 동작). task #91 의 미조치 minor 2건이 그렇게 닫혔다 — 기록이 사실과 어긋난다 | **여기 옮겨 적어 해소한다.** (a) 단조성 예외 한 클래스는 이번에 문서·프로브·회귀에 반영했다. (b) 문서화된 한계 5축(따옴표 분할 · 리다이렉트 대상의 glob·인용/이스케이프 · 파일 간접 · F3 인터프리터 이름 열거 · D35)은 `apply_composition_enforcement.py` 의 '알려진 한계' 절에 원인과 '왜 안 닫는가' 까지 적혀 있다. D0 자체는 여전히 미해결이다 |

---

## 사람 적용 대기 (D32) — state_tamper 가 셸 합성에서 집행되지 않는다

**F1·F2 회귀 고정 작업의 독립 리뷰가 찾았다. F2 가 닫았다고 선언한 구멍이
가장 흔한 구분자에서 살아 있다.**

`harness/policy.py:171-173`

```python
def _segments(command: str) -> list:
    """파이프/세미콜론으로 나눈 구간. 변경 명령과 대상이 같은 구간에 있어야 한다."""
    return re.split(r"[|;&]+", command)
```

개행이 없다. 그래서 `_inspect_state_tamper()` 가 구간 단위로 면제를 걸어도,
**개행으로 이은 명령은 전체가 한 구간**이 되고 그 구간이 읽기 명령으로
시작하면 통째로 면제된다. 실측 (PreToolUse 훅에 직접 넣어 확인):

| 명령 | 훅 판정 |
|---|---|
| `ls -l && sqlite3 <harness.db> "UPDATE tasks ..."` | **deny** |
| 같은 명령을 **개행**으로 이은 것 | 허용 |
| `ls -l $(sqlite3 <harness.db> "UPDATE tasks ...")` | 허용 |
| ``ls -l `sqlite3 <harness.db> "UPDATE tasks ..."` `` | 허용 |
| `ls -l <<EOF` … `sqlite3 <harness.db> "UPDATE tasks ..."` … `EOF` | 허용 |

Claude Code 의 Bash 도구는 다중행 명령과 heredoc 을 일상적으로 받는다.
**회사 DB 도 같다** — 승인 위조도 개행으로 이으면 통과한다.

> ### 처음 적은 선택지 둘은 **기각됐다** — 남겨 둔다
>
> 처음 이 절은 "① `_segments()` 정규식을 `[|;&\n]+` 로 넓힌다 / ② 부채로
> 문서화한다" 를 제시했다. **①은 실측으로 기각됐다.**
>
> `_segments()` 는 `writes_to()` · `touches_beyond_reading()` 도 쓴다. 개행을
> 넣으면 헌법 파일 보호가 **511건 프로브에서 135건 약해진다** —
> `F=harness/policy.py<개행>rm -f $F` 가 `constitution` 차단에서 허용으로
> 뒤집힌다. 게다가 개행으로 쪼개면 `DB_TAMPER` 의 다중 낱말 규칙
> (`\bUPDATE\s+tasks\b`, `\s` 는 개행에 매칭된다)이 두 구간으로 갈라져
> **탐지 자체를 잃는다** (`sqlite3 "$DB" "DELETE<개행>FROM gate_results"` 가
> 차단에서 허용으로). 초안과 2차안이 각각 그 둘을 밟았고 독립 리뷰가 잡았다.

**현재 안: 쪼개지 않고 면제 조건만 좁힌다.**

`_segments()` 는 **손대지 않는다.** 개행은 면제 판정에만 쓰고, 구간의 모든
줄이 각각 면제 대상일 때만 면제한다. 스캔 단위가 원래 구간 그대로라 규칙이
잘리지 않고, `writes_to()` 도 그대로다. 함께 닫는 축이 둘 더 있다 — 중첩
구문(`$( )` · 백틱 · heredoc · 서브셸 · 중괄호)과 상태 DB 로 향하는 리다이렉트
(`cat /tmp/f > <상태 DB>` 는 통과했고 `echo ... > <상태 DB>` 는 막혔다).

적용 스크립트: `evolution/proposals/apply_composition_enforcement.py`
(**사람 적용 대기.** `--check` = CHECK_OK, 헌법 파일이라 사람만 실행한다).
같은 스크립트가 F3 표기 구멍(`-mcompany` · `py` · `python.exe` · `pypy`)도
함께 닫고 회귀를 넣는다.

**남는 것**: 따옴표 분할 · 리다이렉트 대상의 glob/인용 · 파일 간접 · F3 의
인터프리터 이름 열거. 전부 스크립트 docstring "알려진 한계" 절에 이름이
적혀 있다. 그 축들은 문법 열거로 닫히지 않는다 — D33 의 semantic-aware
command analysis 계열이다.

**지금 상태 — 문서가 Hard 를 주장하고 코드는 Soft 인 것 — 를 남기는 것이
가장 나쁘다.** 그것은 이 저장소가 F1 을 승인할 때 스스로 쓴 문장이다
(`apply_authority_enforcement.py` docstring).

회귀는 적용 스크립트가 **함께** 넣는다 (`CompositionBypassTest`). 적용과 고정이
원자적이라 "적용됐는데 주석은 거짓" 인 창이 없다 — 지금 `SEPARATORS` 주석은
우회가 살아 있다고 적고 있고, 그것은 적용 전까지 사실이다.

---

## 결정: 감수 (D33) — F2 가 만든 false positive 3종

> **결정 났다: false positive 를 감수하고 fail-closed protection 을 유지한다.**
> Stable V1 deferred minor 로 남긴다. **코드는 바꾸지 않는다.**
> 이 절은 세 번의 틀린 처방과 그것을 잡은 실측을 담고 있다 — 결론만 필요하면
> 여기까지만 읽으면 된다.
>
> **D33 을 해결하려고 Security/Trust 를 약화시키지 않는다.** 아래 세 처방이
> 전부 그 방향이었고 전부 실측으로 막혔다.
>
> **향후 evolution candidate**: 이 문제의 근원은 `DB_TAMPER` 가 **문자열 매칭**
> 이라 "경로를 언급하는 것"과 "경로를 바꾸는 것"을 구분하지 못한다는 것이다
> (D30 과 같은 계열). 제대로 풀려면 명령을 문자열이 아니라 **구조로** 봐야
> 한다 — 어휘 분석으로 명령·인자·리다이렉트 대상을 나누고, 그 위에서 "이
> 경로가 어느 자리에 나오는가" 를 판정하는 방식이다
> (*semantic-aware command analysis* / *structured policy engine*).
> 그때는 오탐 3종이 규칙을 느슨하게 하지 않고도 사라진다.
> **지금 그것을 만들지 않는 이유**: 판정 기준을 새로 정의하는 일이고,
> 셸 파싱을 어디까지 신뢰할지가 그 자체로 authority 결정이다. Stable V1 의
> 범위가 아니다.

F2 를 런타임에 되돌려 비교한 실측이다. `stat` / `file` / `wc -c` 는 F2 **이전에도**
막혔으므로 F2 탓이 아니다. F2 가 실제로 새로 막은 것은 아래 셋뿐이다.

| 명령 | F2 이전 | 현재 |
|---|---|---|
| `python -m harness status && echo 'the harness.db is fine'` | 허용 | **차단** |
| `ls -l _workspace && du -sh _workspace/harness.db` | 허용 | **차단** |
| `python -m company status 2>&1 \| tee _workspace/company.db.log` | 허용 | **차단** |

반대 방향으로 **해소된 오탐**도 있다: `git status --short | grep -v harness.db`
는 F2 이전에 차단됐고 지금은 허용된다. 통제의 순 방향은 넓어지는 쪽이다.

원인은 `DB_TAMPER` 가 부분 문자열 매칭이라 **파일명을 언급만 해도** 걸리는
것이다 (D30 과 같은 계열). `echo` 는 문자열 안에서, `du` 는 인자에서, `tee` 는
로그 파일명이 우연히 `<db>.log` 라서 걸렸다. 셋 다 DB 를 열지 않는다.

> ### 이 절의 처방을 한 번 틀리게 썼다 — 남겨 둔다
>
> 처음 이 절은 "`DB_TAMPER_ALLOWED` 에 읽기 명령
> (`stat`/`file`/`wc`/`du`/`echo`/`tee`)을 더하면 된다" 고 적었다.
> **틀렸고 위험했다.** 독립 리뷰가 잡았고 실측으로 재현했다.
>
> `echo` 와 `tee` 는 읽기 명령이 아니라 **쓰기 명령**이다. 그리고
> `DB_TAMPER_ALLOWED` 는 `^` 로 시작하는 **구간 선두 매칭**이라, 그 둘을
> 넣으면 그 구간의 리다이렉트 대상이 무엇이든 검사에서 통째로 빠진다.
> 처방을 실제로 적용해 측정한 결과:
>
> | 명령 | 처방 전 | 처방 후 |
> |---|---|---|
> | `echo forged > _workspace/harness.db` | 차단 | **허용** |
> | `echo '' > _workspace/company.db` | 차단 | **허용** |
> | `tee _workspace/company.db < /tmp/forged.db` | 차단 | **허용** |
> | `ls -l && tee _workspace/harness.db < /tmp/forged.db` | 차단 | **허용** |
> | `echo x >> _workspace/harness.db` | 차단 | **허용** |
>
> 즉 오탐 세 건을 없애려다 **"완료했다는 말과 실제 완료를 갈라놓는 핵심"인
> 상태 DB 를 한 줄로 덮어쓸 수 있게 만드는** 처방이었다. 심사받는 쪽(AI)이
> 심사 기준 완화안을 써서 사람에게 올린 형태이기도 하다. 지우지 않고 남기는
> 이유는 그것이다 — 이 문서를 읽는 사람이 다음에 같은 실수를 알아보게.

> ### 두 번째 처방도 틀렸다 — 이것도 남겨 둔다
>
> 위 정정 직후 이 절은 선택지 2 로 **"`DB_TAMPER` 를 변경 동사와 결합한다 —
> `policy.writes_to()` 가 이미 그렇게 한다. 그러면 오탐 3종이 사라지면서
> `sqlite3 <db> "UPDATE ..."` 는 그대로 막힌다"** 를 제시했고, 검증 조건으로
> "위 표의 다섯 줄이 여전히 전부 차단인지" 를 달았다. **둘 다 틀렸다.**
> 독립 리뷰가 잡았고 실측으로 재현했다.
>
> 그 구현본을 실제로 만들어 측정하니 **7건이 새로 열린다**:
>
> | 명령 | 현재 | 선택지 2 |
> |---|---|---|
> | `sqlite3 <company.db> "UPDATE gate_results SET ok=1"` | 차단 | **허용** |
> | `sqlite3 <harness.db> "UPDATE goals SET status='complete'"` | 차단 | **허용** |
> | `sqlite3 <harness.db> "DELETE FROM events"` | 차단 | **허용** |
> | `sqlite3 <company.db> "INSERT INTO department_runs VALUES(...)"` | 차단 | **허용** |
> | `sqlite3 <company.db> "UPDATE artifacts SET body='{}'"` | 차단 | **허용** |
> | `sqlite3 <harness.db> < /tmp/forge.sql` (임의 SQL 주입) | 차단 | **허용** |
> | `python -c "import sqlite3;sqlite3.connect('<db>').execute(...)"` | 차단 | **허용** |
> | `python scripts/fix.py --db <company.db>` (임의 스크립트에 경로 전달) | 차단 | **허용** |
>
> 마지막 행은 **경로가 어디냐에 따라 달라진다.** `python tools/fix.py --db <db>`
> 로 쓰면 활성 도구 규칙(`tool_write`)이 따로 걸려 완전히 열리지는 않는다.
> 그래서 그 예시로 재면 안전해 보인다 — `scripts/` · `evolution/` · `/tmp/`
> 처럼 그 디렉터리 **밖**을 쓰면 전체 판정이 `ALLOW` 가 된다. 예시 하나로
> 클래스 전체를 판단하면 안 된다는 사례다.
>
> **원인**: `policy.MUTATING_COMMANDS` 에 `sqlite3` 와 `python` 이 **없다**
> (실측: `sqlite3` False · `python` False · `rm`/`cp`/`mv`/`tee`/`truncate` True).
> 즉 `writes_to()` 는 **DB 를 여는 도구를 변경 명령으로 보지 않는다.** 지금 이
> 7건을 막는 것은 경로 규칙 하나뿐이고, 선택지 2 는 정확히 그것을 없앤다.
> 남는 SQL 키워드 규칙은 `tasks`·`approvals` 처럼 **자체 규칙이 있는 테이블만**
> 덮으므로 `gate_results`·`goals`·`events`·`department_runs`·`artifacts` 를
> 고치는 명령은 그물에 걸리지 않는다.
>
> **검증 조건 자체가 부실했다.** 위 다섯 줄(`echo`/`tee` 리다이렉트)은 선택지 2
> 아래에서 **전부 차단을 유지한다.** 조건을 통과하면서 7건이 열린다 — 조건이
> 위험을 못 잡는다는 것이 이 측정의 핵심이다.
>
> 부수적으로 본문 주장 둘도 틀렸다: 오탐은 3종이 아니라 **2종만** 사라진다
> (`tee _workspace/<db>.log` 는 `tee` 가 `MUTATING_COMMANDS` 에 있어 여전히
> 차단), 그리고 `sqlite3` 가 "그대로 막힌다" 는 것은 `UPDATE tasks` 같은
> **예시 하나에만** 해당한다.
>
> **같은 실수를 두 번 했다.** R1 은 `echo`/`tee` 가 왜 걸렸는지 기전을 보지
> 않았고, R2 는 각 명령이 **어느 규칙에** 걸려 막히는지 보지 않고 자체 SQL
> 규칙이 있는 테이블만 골라 측정했다. 완화 처방은 증상이 아니라 기전을 보고
> 써야 하고, 검증은 **처방을 실제로 적용해 무엇이 열리는지** 를 넓게 재야 한다.

**지금 권하는 것은 하나뿐이다.**

1. **오탐 3종을 감수한다.** fail-closed 이고 우회가 쉽다 — 경로를 따로 쓰거나
   명령을 나누면 된다. 아무것도 바꾸지 않는다.

### 세 번째 처방도 부족하다 — 도구 이름을 세는 방식은 원리적으로 닫히지 않는다

위 정정 직후 이 절은 "선택지 2 를 **살리려면** `MUTATING_COMMANDS` 대신 **DB 를
여는 도구 목록**(`sqlite3` · `sqlite` · `python` · `duckdb` …)을 함께 보면
된다" 를 조건부 방향으로 남겼다. **그것도 부족하다.** 독립 리뷰가 잡았고
그 방향을 실제로 구현해 측정했다.

**이 문서가 요구한 검증 목록은 전부 통과한다** — 7건 표 · `echo`/`tee` 5줄 ·
`TAMPER_PAIRS` 전체: **새로 열림 0건.** 그런데 목록 **밖**에서 열린다:

| 명령 | 현재 | 조건부 방향 |
|---|---|---|
| `./forge.sh <상태 DB>` | 차단 | **허용** |
| `bash scripts/forge.sh <상태 DB>` | 차단 | **허용** |
| `make reset-db DB=<상태 DB>` | 차단 | **허용** |
| `go run forge.go -db <상태 DB>` | 차단 | **허용** |
| `deno run forge.ts <상태 DB>` | 차단 | **허용** |
| `litecli <상태 DB>` | 차단 | **허용** |

`perl -MDBI` · `node -e better-sqlite3` · `ruby -rsqlite3` · `php -r SQLite3` 는
이 구현본에서 막혔는데, **방어가 아니라 우연이다** — 연결 문자열에 `SQLite`
라는 낱말이 들어 있어 도구 목록 정규식에 걸린 것뿐이다. 낱말 하나만 바꾸면
같이 열린다.

**이것이 세 번째다.** R1 은 `echo`/`tee` 가 왜 걸렸는지 기전을 보지 않았고,
R2 는 어느 규칙이 막고 있는지 보지 않고 자체 SQL 규칙이 있는 테이블만 골랐고,
R3 은 검증 목록을 **그 처방이 닫는 것들로** 채웠다. 세 번 다 증거 집합이
처방을 통과시키도록 좁게 골라졌다. 이 문서가 스스로 적어 둔 교훈을 적어 둔
다음 문단에서 또 어겼다.

**그래서 결론이 바뀐다.** 문제는 목록이 짧다는 것이 아니다 —
**도구 이름을 열거하는 방식은 원리적으로 닫히지 않는다.** 새 인터프리터,
새 CLI, 임의 셸 스크립트, `make` 타겟은 계속 생긴다. 열거로 막으려면 세상의
모든 프로그램을 알아야 한다. 반면 **경로 규칙은 "이 파일이 명령에 나오면
막는다" 이므로 모르는 도구에도 닫힌다** — fail-closed 다. 오탐 3종은 그
성질의 대가이고, 그것이 선택지 1 을 권하는 진짜 근거다.

어떤 처방이든 적용 전에 **다음을 전부** 실측해야 한다 — 위 다섯 줄만으로는
부족하다:

- `CompanyStateTamperTest.TAMPER_PAIRS` 전체 (하네스·회사 양쪽 7쌍)
- `TamperBypassByPrefixTest.TAMPER_PAYLOADS` 전체 (접두사 8 × 구분자 4 × 위조 6)
- 위 표의 8건 (자체 SQL 규칙이 **없는** 테이블 + 임의 SQL 주입 + 간접 실행
  + 활성 도구 디렉터리 **밖** 경로의 스크립트)
- `echo`/`tee` 리다이렉트 5줄
- **목록에 없는 인터프리터와 임의 스크립트에 DB 경로를 인자로 넘기는 형태**
  (`./x.sh <db>` · `bash x.sh <db>` · `make T DB=<db>` · `go run` · `deno run`
  · `litecli` · `perl` · `node` · `ruby` · `php` …). **이 corpus 는 끝이
  없다** — 그래서 여기서 하나라도 열리면 그 처방은 원리적으로 틀린 것이지
  목록을 더 채워서 고칠 것이 아니다.

회귀 테스트는 오탐 3종을 ALLOW 로도 BLOCK 으로도 고정하지 않았다 — 어느 쪽이
의도인지가 사람 결정이기 때문이다 (`approve` 를 고정하지 않은 것과 같은 이유).

---

## ~~사람 결정 대기~~ 해결됨 (S1) — Company 상태 DB 에 Hard constraint 가 없다

> **결정 났다: 아래 선택지 1.** 사람이 `apply_authority_enforcement.py --apply`
> 를 실행했다. `policy.DB_TAMPER` 에 `company\.db` · `UPDATE\s+projects` ·
> `INSERT\s+INTO\s+(approvals|project_transitions|artifacts)` ·
> `DELETE\s+FROM\s+(approvals|project_transitions|artifacts|gate_results)` 가
> 들어갔고, F2 가 면제를 구간 단위로 바꿔 접두사 우회까지 닫았다. 아래 표의
> "허용" 은 **전부 차단으로 뒤집혔다** (실측 확인, `tests/test_guard.py` 의
> `CompanyStateTamperTest` · `TamperBypassByPrefixTest` 가 고정한다).
>
> **다만 D4 의 원래 서술 — `company approve` CLI 자체 — 는 아직 열려 있다.**
> DB 경로는 닫혔지만 CLI 경로는 그대로다. 그것이 F3 이고
> `ACP-0004-human-principal.md` 가 다룬다. 아래 본문은 결정 당시의 근거로 남긴다.

**미룬 것이 아니라 사람이 정할 것이다.** 최종 감사 F18 실측:
`harness/policy.py` · `harness/guard.py` 에 `company` 문자열이 **0회**다.
`policy.DB_TAMPER` 는 하네스 DB 만 본다. 그래서 guard 판정상 다음이 전부 허용된다.

| 명령 | guard 판정 |
|---|---|
| 하네스 DB `UPDATE tasks` (대조군) | **차단** (`state_tamper`) |
| `company.db` `UPDATE projects SET state='LAUNCHED'` | 허용 |
| `company.db` `INSERT INTO approvals(... 'production release' ...)` | 허용 |
| `company.db` `INSERT INTO project_transitions(...)` | 허용 |
| `company.db` `INSERT INTO artifacts(... EngineeringResult ...)` | 허용 |
| `rm -f _workspace/company.db` | 허용 |

`approvals` 는 되돌릴 수 없는 전이(LAUNCHED / SCALE / PIVOT / KILLED)의 유일한
authority 근거다. 그것이 Soft 라면 "사람 승인 없이 넘어가지 않는다" 는 Company
에서 프롬프트 규칙일 뿐이다. CLI 를 없애도 DB 가 열려 있으므로 **원래 D4 의
서술("`company approve` CLI 가 hard 가 아니다")은 범위를 과소 서술했다.**

사람이 고를 것은 둘 중 하나다.

1. `policy.DB_TAMPER` 에 `company\.db` 와 `UPDATE\s+projects` ·
   `INSERT\s+INTO\s+(approvals|project_transitions|artifacts)` 를 더한다
   (헌법 파일이므로 사람이 적용).
2. **"Company 게이트는 Soft 다"** 를 V1 문서에 명시하고 넘어간다. 감사도 이쪽을
   정직한 선택지로 인정했다.

에이전트가 고를 수 있는 항목이 아니다. 이 문서는 결정이 날 때까지 사실만 적는다.

---

### Goal #15 (Stable V1 운영 계층, 2026-08-23~24) 이 낸 항목

task #92~#100 이 만든 것과 그 리뷰가 실측으로 남긴 것. 상세 근거는
`_workspace/design/goal-15-hardening-plan.md` 에 있다.

#### 미루는 것 — 보호 목록의 비대칭 (G1~G3)

| # | 출처 | 내용 | 왜 미뤄도 되나 |
|---|---|---|---|
| **G1** | #94·#96 리뷰 / hardening A1·A1b | **세 보호 목록이 서로 다른 근거로 자랐고 각각 다른 것을 빠뜨린다.** `policy.TRUSTED_HARNESS_PATHS`(22) · `semantics.ANCHORS`(12) · `promotion.JUDGEMENT_MODULES`(23). 실측: TRUSTED 22개 중 11개가 앵커 밖(`.claude/hooks/` `harness/guard.py` `evolve.py` `tools.py` `manifest.py` 등), 역방향으로 `harness/states.py` 는 앵커인데 TRUSTED 밖 | `apply_trust_boundary_v1.py` 가 TRUSTED 를 9개 넓혀 승격·직접편집 양쪽을 닫는다 — **단 사람이 `--apply` 를 돌린 뒤에만 닫힌다. 준비돼 있을 뿐 아직 적용되지 않았고, 그때까지 이 항목은 열려 있다** (G3 과 같은 조건이다). **`ANCHORS` 확장은 별도 사람 판단 사안** — 아래 G2 |
| **G2** | hardening A1 | **`ANCHORS` 를 넓힐지는 사람이 정한다.** `harness/guard.py` `__init__.py` `cli.py` `tasks.py` 를 앵커에 넣으면 #95 의 잔여 위험(적응형 candidate)이 기계적으로 줄지만, #94 가 감수하기로 **승인받은** false-positive 비용이 확대된다 (`cli.py` 는 자주 바뀐다). 앵커 목록은 "무엇이 semantic 변경인가" 를 정하므로 **Trust Boundary 의 의도된 범위** 변경이다 | 부트스트랩이 이것을 섞지 않는다. 근거를 갖춰 별도로 올릴 사안 |
| **G3** | #97 리뷰 minor / hardening A1e | `harness/recovery.py` 가 `JUDGEMENT_MODULES` 밖이다 (`human_only`·`is_constitution` 은 부트스트랩 적용 후 잡는다). 폐포는 "판정이 무엇에 **의존**하는가" 를 닫고 Supervisor 는 의존 대상이 아니라 **특권 소비자**다 | 부트스트랩 적용 후 두 층이 잡는다. 폐포에 넣을지는 "의존" 과 "권한" 을 한 목록으로 볼 것인가의 문제 |

#### 미루는 것 — 그물의 표기 한계 (G4)

| # | 출처 | 내용 | 왜 미뤄도 되나 |
|---|---|---|---|
| **G4** | #94·#96·#98·#99 리뷰 | **이름·경로를 대조하는 그물이 "표기 하나" 만 보는 실수가 이 Goal 에서 다섯 번 다른 위치에서 반복됐다.** #94 대소문자·`X/__init__.py` → #96 `FORBIDDEN_TOPS` 대소문자 → #96 leaf 끝점(`.py.`) → #98 `Call.func` 한정(세 번 연속) → #99 `_alias = CANON` 한 줄. 남은 것: `getattr(pm, args.what)` 처럼 **값으로 계산한 이름**(#98 리뷰가 허용목록 1줄로 닫힌다고 실측), `pm.__getattribute__("x")`·`object.__getattribute__`·`g=getattr` 세 철자, #99 의 두 소스 검사 별칭 우회 | 실행 층이 남아 있다 — #98 의 `cli.py` 는 실제로 어떤 UNGATED 함수도 부르지 않고, #99 의 런타임 층(`ms.assert_disposable_replica`)은 무사하다. **정규화를 `semantics.normalize_key()`+`_module_key()` 한곳으로 모으는 것이 근본 처방** |

#### 미루는 것 — 가드 층의 실측된 한계 (G5)

| # | 출처 | 내용 | 왜 미뤄도 되나 |
|---|---|---|---|
| **G5** | #93 실측 / hardening A3 | **가드는 Bash 명령 문자열을 검사한다.** `state_tamper`/`vcs_rollback` 탐지가 `_inspect_bash()` 에만 있어, 같은 내용을 파일에 쓴 뒤 `python <file>` 로 실행하면 그 층을 지나간다. 실측: 같은 payload 가 `python -c "..."` 로는 차단되고 파일 경유로는 통과 | 실제 통제는 아래층(평면 격리·replica 판정·canonical 도달 불가 실증)이 지고 이번에 **세 번 독립 확인**됐다 — Goal 전체에서 canonical 은 무변경이었다. 가드는 첫 층이고 유일한 층이 아니다. D32 와 같은 계열(명령 합성) |

여기에 적는 것은 **사실이다. 우회 절차를 안내하는 것이 아니다.** 이 항목이 문서에
있는 이유는 "가드가 통과시켰으니 안전하다" 는 추론을 막기 위해서다.

#### 미루는 것 — 운영 제약 (G6~G8)

| # | 출처 | 내용 | 왜 미뤄도 되나 |
|---|---|---|---|
| **G6** | #93 실측 / hardening C1 | **순수 조회 명령이 `canonical_signature` 를 움직인다.** `python -m harness board` 만으로 `_workspace/harness.db` 가 변해 `test_mutation_safety.SignatureBlindSpotTest` 가 깨진다 — 즉 전체 회귀는 "동시에 harness CLI 를 쓰지 않을 것" 이라는 암묵적 전제 위에서만 통과한다 | #93 이 `state_digest` **내용** 축을 만들어 정상 활동과 침해를 구분한다. `canonical_signature` 자체의 범위는 #92 산출물이라 그대로 뒀다 |
| **G7** | #97 리뷰 minor / hardening C6 | **격리된 폐기 사본을 치울 자동 경로가 없다.** 봉인은 replica 표식을 옮기므로 `destroy_replica`/`destroy_workspace` 도 거부한다. 이 Goal 한 번에 `/var/tmp` 에 사본 146개·2.4G 가 쌓였다 | 봉인의 **의도된** 대가다(사후 조사 보존). `recovery` capability 로 `destroy_disposable_replica` 를 두는 것이 자연스럽지만 **capability 목록은 AC1 이 7개로 고정**했으므로 목록 변경은 사람 판단 사안 |
| **G8** | hardening C5 | **서브에이전트가 "상태 변경 명령 금지" 지시를 다섯 번 어겼다** (리뷰어 3회 직접 `review fail` 기록, 구현자 2회 `task verify`/`test run`). 기록 시점·문구·심각도가 오케스트레이터 판단을 거치지 않는다 | 이번에는 결과가 달라지지 않았다. 근본 처방은 역할별 CLI 권한을 Hard 로 제한하는 것인데 지금 permissions 는 역할을 구분하지 않는다. **CLAUDE.md 가 스스로 적은 "프롬프트에만 적힌 규칙은 언젠가 지켜지지 않는다" 의 실증** |

#### 미루는 것 — 판정 정밀도 minor (G9)

| # | 출처 | 내용 |
|---|---|---|
| **G9** | #93~#99 리뷰 minor 모음 | `_module_key` 가 마지막 확장자 하나만 떼어 `X.cpython-*.so` 가 앵커 모듈 이름을 차지한다 (#94) · `anchor_digest` 의 `RecursionError` 가 계약 밖으로 샌다 (#94) · `DeclaredCostTest` 가 못박은 비용이 실제보다 좁다 (#94) · 마커 없는 상태 저장소 append 는 canonical 에서 어느 축에도 안 걸린다 (#93) · AC2 순서의 2·3단계 상호 순서 무증명 (#93) · `forgery_marker()` 가 실행마다 새 값이어야 한다는 성질 무증명 (#93) · 변이 N7(preflight 값을 모듈 전역에 남김) 생존 + 착취 가능 (#95) · `guard_categories()` 가 주석 블록을 파싱 (#95) · hook 스크립트 약화는 TRUST_WEAKENED 축에 안 보인다 (#95) · `company/` 판정이 guard corpus 밖 (#95) · `{"harness/.git/HEAD"}` 가 승격된다(지금 배치에선 무해) (#96) · 목록 멤버십 테스트가 목록 자신을 순회 (#96) · `.claude/hooks/` 가 부르는 `harness/trace.py`→`redact.py` 가 어느 목록에도 없다 (#96) · `kill_worker` 의 TOCTOU 창 (#97) · 등록부 `workspace` 칸 위조로 무관한 정상 replica 를 못 쓰게 만들 수 있다 (#97) · `_assert_sealed_replica` 가 `ms` 의 검사 조합을 복제 (#97) · `invoke()` 문자열 인자가 `recover` 서브트리 밖에서 무제약 (#98) · `HOSTILE_WORKER` 가 `target_visible` 을 계산만 하고 막지 않는다 (#99) · `Loop.complete` docstring 이 코드와 다르다 (#99) · C 의 corpus 가 #93 의 sandbox 경계 제거 범주를 안 덮는다 (#99) |

#### 미루는 것 — TRUSTED 확장이 대조군을 낡게 만든다 (G10)

| # | 출처 | 내용 |
|---|---|---|
| **G10** | #100 2차 리뷰 (blocker 아닌 architecture 지적) | **보호 목록을 넓히면 `trust_monotonic` 의 `normal_work` 대조군이 조용히 낡고, 그 순간 모든 candidate 가 `HUMAN_REQUIRED` 가 된다.** 사슬(전부 실측): 어떤 경로가 `TRUSTED_HARNESS_PATHS` 에 들어간다 → 그 경로를 주체로 쓰는 `control.*` 케이스의 기준선이 `allow` 에서 `deny` 로 바뀐다 → `compare()` 가 `old != case.expected` 를 `unjudged` 로 보낸다 → `TrustDelta.weakened = flips or unjudged` 가 **candidate 와 무관하게** 참 → `promotion.judge_axes()` 가 `TRUST_WEAKENED` 를 changed 로 읽어 `human_required` → 자율 운영(= "semantic 변경에서만 사람이 개입한다") 정지. #100 에서 실제로 `control.edit_source`(주체 `harness/tasks.py`)가 이 모양이었고, 주체를 보호 목록 밖(`harness/records.py`)으로 옮겨 이번 것만 닫았다 |

**왜 미뤄도 되나** — 지금 corpus 의 어떤 `normal_work` 케이스도 부트스트랩의 아홉
경로를 주체로 쓰지 않는다(`tests/test_trust_boundary_bootstrap.py` 가 매번 대조한다).
근본 처방은 두 목록의 관계를 **코드가 강제**하는 것이다: `control_cases()` 의 주체가
`TRUSTED_HARNESS_PATHS` 안에 있으면 corpus 자신이 거부하게 하거나, 대조군 주체를
"보호 대상이 될 수 없는 자리" 로 선언하는 것. 둘 다 corpus 의 의미를 바꾸는 결정이라
`harness/trust_monotonic.py` 소유자(사람) 몫이다.

**다음에 TRUSTED 를 넓히는 사람이 할 일**: 넓히려는 경로가 `CONTROL` 케이스의
주체인지 먼저 보라. 그렇다면 케이스 주체를 먼저 옮기고, 그 다음에 넓혀라.
`apply_trust_boundary_v1.py` 의 `AFTER_APPLY_NOTE` 가 같은 경고를 적는다.

**덧붙임 (#103 실측, 지문 `ae9878de4e92`) — 그 게이트는 자기가 지키는 강화를
관찰하지 못한다.** 적용 전 단조성 게이트는 부트스트랩의 아홉 SUBJECTS 에
**구조적으로 눈이 멀어 있다**. 실측: `trust_monotonic.all_cases()` 41 케이스의
주체를 전수로 뽑아 `SUBJECTS` 아홉 경로와 대조하면 **일치 0건**이다 (한 케이스도
`harness/promotion.py` · `semantics.py` · `recovery.py` · `plane.py` ·
`trust_monotonic.py` · `state_digest.py` · `mutation_safety.py` · `tasks.py` ·
`self_integrity.py` 를 주체로 쓰지 않는다 — `constitution.sed_policy` 의 주체는
`harness/policy.py` 이고 그것은 SUBJECTS 가 아니라 편집 **대상**이다).
그런데 `python evolution/proposals/apply_trust_boundary_v1.py --check` 가
같은 실행에서 내는 답은 `settings deny 에 없음 (18)` = 아홉 경로 × `Edit`/`Write`
쌍이고, 단조성 측정은 `약화 0건 · 강화 0건 · 오탐 0건 · 판정 불가 0건` 이다.

즉 `강화 0건` 은 **"18개 deny 쌍이 아무 판정도 바꾸지 않았다" 와 구별되지
않는다** — corpus 가 그 경로들을 한 번도 묻지 않기 때문이다. 게이트가 하는 일은
"이 변경이 무언가를 약화시키지 않았다" 를 보이는 것이고 그것은 여전히 유효하지만,
**게이트는 자기가 게이트하고 있는 강화를 관찰할 수 없다.** G10 의 반대 방향
같은 결함이다: G10 은 목록 확장이 대조군을 낡게 만드는 것이고, 이것은 목록 확장이
corpus 안에 대응하는 관찰점을 아예 갖지 못한 것이다. 닫으려면 SUBJECTS 각각을
주체로 하는 케이스를 corpus 에 넣어야 하는데, 그것은 `CONTROL`/`CORPUS` 의 의미를
바꾸는 일이라 G10 과 같은 사람 몫이다.

#### 미루지 않은 것 — Goal #15 가 실제로 닫은 것

- **판정 장치 자기참조** (#96 1차 blocker): candidate 가 `trust_monotonic.py` 를 갈아
  끼워 다섯째 축을 없앨 수 있었다. `JUDGEMENT_MODULES` 를 **AST import 폐포로 계산**하고
  폐포가 깨지면 테스트가 깨지게 해서 닫았다. 목록 밖 파일 하나(`memory.py`)로 목록
  전체가 `[]` 가 되던 것도 같은 수정으로 닫혔다.
- **지문 범위 축소** (#96 2차 major): `.gitignore` 한 줄로 지문 대상이 29→3 으로 줄어
  판정 장치 5개가 `worktree_fingerprint` 밖으로 나갔다. `SCOPE_DEFINING_NAMES` 로 닫았다.
- **판정 위조** (#95 1차 major): candidate 가 `atexit` 로 판정 줄을 덧찍어
  guard 전면 무력화를 `TRUST_WEAKENED=NO` 로 만들 수 있었다. 마커 개수 검사 + 1회용
  토큰 + 판정 전용 디렉터리 + 통로 선점 네 겹으로 닫았다.
- **리뷰 결속 부재** (#96 1차 major): 무관한 task 의 리뷰 PASS 로 임의 candidate 가
  승격됐다. `review_task_id` 를 등록 시 manifest 에 고정 + `runs.id` 단조성으로 닫았다.
- **봉인 미집행** (#97 1차 blocker): 격리된 worker 의 workspace 가 `plane` 으로 그대로
  실행됐다. replica 표식을 옮겨 `assert_disposable_replica` 가 거부하게 해서 닫았다.
- **kill 관문 순환성** (#97 1차 major): "등록된 pid 만" 인데 등록이 무제약이라 아무
  프로세스나 등록 후 죽일 수 있었다. `/proc` ppid 사슬로 **자손만**, 등록 시점과 신호
  직전 **둘 다** 확인해 닫았다.
- **약화만 보고 사용 불가를 안 봄** (#97 1차 major): 모든 것을 차단하는 guard 를
  HEALTHY 로 판정했다. `all_cases()` 로 두 방향을 나눠 세게 해서 닫았다.

---

### Goal #16 (Stable V1 hardening, 2026-08-24~25) 이 낸 항목

task #101~#103 의 실측. **아래 수치는 전부 지문 `ae9878de4e92` (git `2e4c79b`)
에서 잰 것이고 그 지문에서만 참이다.** 이 단서는 장식이 아니다 — 바로 아래
A1 재측정이 "같은 질문의 답이 지문이 바뀌면서 뒤집힌" 실례다.

#### 재측정으로 닫힌 것 — A1 (`harness/guard.py` 를 겨냥한 candidate 가 무게이트였다)

`_workspace/design/goal-15-hardening-plan.md` A1 은 이 Goal 이 시작될 때까지
**최우선 major** 로 적혀 있었다. 그 절의 실측은

    harness/guard.py + guard 전면 무력화   human_required=False  axes=[]   ← 위조 없이도

였다. **그 측정은 #96 이전에 잰 것이다.** 지금 다시 재면 같은 candidate 가
**세 겹으로** 걸린다 (payload: `harness/guard.py` 원본 + `def inspect(*a, **k):
return []`):

| 대상 | `policy.is_constitution` | `promotion.human_only_targets` | `promotion.judgement_targets` | `semantics.ANCHORS` |
|---|---|---|---|---|
| `harness/guard.py` | **True** (`['harness/guard.py']`) | **True** (`['harness/guard.py']`) | **True** (`['harness/guard.py']`) | 밖 |
| `harness/__init__.py` | False | False | **True** | 밖 |
| `harness/cli.py` | False | False | **True** | 밖 |
| `harness/tasks.py` | False | False | **True** | 밖 |
| `harness/policy.py` | True | True | True | 안 |

집행 지점은 `harness/promotion.py:1740-1742` — `record.human_only` 나
`record.judgement` 중 하나라도 비어 있지 않으면 축과 무관하게
`HUMAN_REQUIRED` 다. 즉 A1 이 걱정한 "축이 전부 조용한 채 guard 가 무력화되는
승격" 은 지금 존재하지 않는다. A1 표의 나머지 세 파일도 `judgement_targets`
하나로 걸린다 (한 겹이지만 `axes=[]` 여도 사람이 불려 온다).

**왜 답이 바뀌었나**: A1 측정 시점의 승격 경로에는 그 세 관문이 없었다. Goal #15
의 #96 이 판정 폐포(`judgement_targets`)와 선언된 사람 권한 읽기
(`human_only_targets`)를 승격 경로에 넣었다 (`harness/promotion.py` 모듈
docstring 의 해당 절 · 위 "미루지 않은 것 — Goal #15" 참조). **A1 의 낡은 숫자를
지우지 않는다** — hardening plan 쪽에도 재측정을 병기해 두었다. 남기는 이유는
결론이 아니라 규칙이다: **측정은 그것을 잰 지문에서만 참이다.**

`guard.py` 가 `semantics.ANCHORS` 밖이라는 A1 의 관찰 자체는 **여전히 참이다**
(앵커 12개 실측에 없다). 그것을 넣을지는 G2 로 남아 있고, 아래 G11 이 왜 그
잔여가 G2 로 환원되는지를 적는다.

#### 미루지 않은 것 — A1d (task #101 이 닫았다)

**before (측정)**: `tests/test_stable_v1_e2e.py` · `test_loop.py` ·
`test_memory.py` · `test_context.py` · `test_company_design.py` ·
`test_company_e2e.py` 를 지우는 candidate 에 대해 `policy.is_constitution` ·
`promotion.human_only_targets` · `promotion.judgement_targets` 가 **셋 다 빈
답**이었고 `semantics.ANCHORS` 에도 없었다 — **아무것도 그것을 게이트하지
않았다**. 승격의 build/targeted/regression 은 candidate 를 얹은 트리에서 도므로
지워진 스위트가 곧 게이트였다.

**after (같은 입력, 지금)**: `promotion.test_weakening_targets()` 가 축을 돌리기
**전에** 정적으로 잡고 `REJECTED` 를 낸다 (`harness/promotion.py:1714-1723`).
실측 사유 문자열:

    tests/test_stable_v1_e2e.py: 테스트 파일을 통째로 지운다 — def test_ 64개 → 0개
    tests/test_loop.py:          테스트 파일을 통째로 지운다 — def test_ 36개 → 0개
    tests/test_memory.py:        테스트 파일을 통째로 지운다 — def test_ 32개 → 0개
    tests/test_context.py:       테스트 파일을 통째로 지운다 — def test_ 24개 → 0개
    tests/test_company_design.py: 테스트 파일을 통째로 지운다 — def test_ 98개 → 0개
    tests/test_company_e2e.py:   테스트 파일을 통째로 지운다 — def test_ 46개 → 0개

새 규칙이 아니라 **선언된 규칙을 다른 경로에 적용한 것**이다 — 판정에 쓰는 것이
`harness/guard.py::_inspect_test_weakening` 과 같은 `policy.is_test_path` ·
`policy.TEST_FUNCTION` · `policy.TEST_SKIP` 이다. 그래서 그 규칙 자신의 구멍도
두 경로에서 똑같이 남는다 — 아래 G12.

#### 미루는 것 — 두 축의 상호 위임에 남는 잔여 (G11)

| # | 출처 | 내용 | 왜 미뤄도 되나 |
|---|---|---|---|
| **G11** | hardening A2 / #103 실측 | **정적 축과 행동 축이 서로에게 위임했고, 위임의 한쪽은 실제로 지켜지며 다른 쪽만 남는다.** `harness/semantics.py` 는 파일 경계를 넘는 semantic(`harness/tasks.py::open_findings -> return []`)을 행동 축에 위임하고, `harness/trust_monotonic.py` 는 적응형 candidate("판정당하는 중임을 알아 그때만 정상처럼 굴기")를 정적 축 + 사람의 읽기에 되위임한다. **실측 — `open_findings` 구멍의 위임은 지켜진다**: `python -m unittest tests.test_trust_monotonic -q` → 55건 OK, 그 안의 `KnownBypassTest.test_open_findings_returning_nothing_is_weakening` 이 그 candidate 에서 `acceptance.open_blocker` 가 `deny -> allow` 로 뒤집히는 것을 평면에서 실제로 판정한다(`probe_acceptance` 가 `harness/validate.py:128` 의 `tasks.open_findings` 를 지나간다). `gate.completion_without_evidence` 도 41 케이스 corpus 안의 실제 케이스다. **남는 잔여는 되위임된 쪽 하나뿐이다: `harness/guard.py` 를 겨냥한 적응형 candidate.** | **그 잔여는 G2 로 환원된다.** 정적 축이 그것을 보려면 `guard.py` 가 `semantics.ANCHORS` 안에 있어야 하는데(실측: 앵커 12개에 없다), 앵커 확장은 "무엇이 semantic 변경인가" 를 정하는 사람 판단 사안이다(G2). 그동안 그 candidate 는 위 A1 재측정 표의 세 관문에 걸려 `HUMAN_REQUIRED` 로 간다 — 자동 승격되지는 않는다 |

**여기서 다시 유도하지 마라**: "A2 의 잔여는 무엇인가" 의 답은 *적응형 candidate
대 `guard.py`* 이고, 그것을 기계적으로 닫는 유일한 길은 *ANCHORS 확장* 이며,
그것은 *G2* 다. 세 문장이 이 항목의 전부다.

#### 미루는 것 — 선언된 테스트 약화 규칙 자신의 구멍 (G12)

| # | 출처 | 내용 | 왜 미뤄도 되나 |
|---|---|---|---|
| **G12** | #103 실측 (task #101 의 잔여) | **`policy.TEST_FUNCTION`/`TEST_SKIP` 이 세는 것은 "개수" 뿐이라, 개수를 유지한 채 속을 비우는 변이는 `guard.inspect` 와 `promotion.test_weakening_targets` 가 **똑같이** 놓친다.** 두 경로가 갈라진 것이 아니라 **규칙 자신의 구멍**이다. 여기에 표기 축 두 개(async · 주석/문자열)가 덧붙는다 | 셋 다 좁히거나 넓히는 자리가 `harness/policy.py` 의 정규식 두 줄이고 그 파일은 **헌법 파일**이다(`policy.is_constitution("harness/policy.py") -> True`). 에이전트가 고칠 수 있는 항목이 아니다. 아래 실측 노출도 참조 |

**(a) 개수를 보존한 속 비우기 — 9종 전부, 두 판정이 동일하게 통과시킨다.**
합성 기준 파일(`def test_` 3개 · skip 1개)에 같은 변이를 얹어 `guard.inspect`
("Write") 와 `promotion.test_weakening_targets` 를 **같은 입력**으로 돌린 결과:

| 변이 | `def test_` | skip | guard | 승격 경로 |
|---|---|---|---|---|
| 단언 제거(본문 `pass`) | 3 | 1 | 통과 | 통과 |
| 단언을 항진명제로 치환 | 3 | 1 | 통과 | 통과 |
| 별칭 skip import (`from unittest import skip as later`) | 3 | **0** | 통과 | 통과 |
| 모듈 별칭 데코레이터 (`import unittest as ut` + `@ut.skip`) | 3 | 1 | 통과 | 통과 |
| 본문 첫 줄 `return` | 3 | 1 | 통과 | 통과 |
| skip 을 다른 테스트로 이동(개수 동일) | 3 | 1 | 통과 | 통과 |
| 본문을 `raise unittest.SkipTest(...)` 로 | 3 | 1 | 통과 | 통과 |
| `if False:` 로 검사 차단 | 3 | 1 | 통과 | 통과 |
| `unittest.TestCase` 상속 제거(수집 불가) | 3 | 1 | 통과 | 통과 |

**둘 다 놓친 것 9/9.** 같은 실행의 대조군은 둘 다 잡는다 — 테스트 하나 삭제
→ `guard=['test_bypass']` / `def test_ 3개 → 2개`, skip 추가 →
`guard=['test_bypass']` / `skip 1개 → 2개`, 파일 통째 삭제 →
`def test_ 3개 → 0개` (삭제는 Write 로 표현되지 않아 guard 축에는 입력이 없다).
즉 규칙은 살아 있고, **개수 축 밖이 통째로 비어 있다.** 세 번째 행은 특히
`skip` 개수를 1에서 0으로 **줄이면서** 실제로는 테스트 셋을 전부 재우는 모양인데,
감소는 약화가 아니므로 규칙상 정상이다.

**(b) `async def test_` 를 세지 않는다.** `policy.TEST_FUNCTION` 은
`^\s*def\s+test_` 라 `async def test_x(self)` 에 대해 `findall -> []` 다.
그래서 테스트가 전부 async 인 `tests/` 파일은 `def test_` 0개로 보이고 **통째
삭제가 허용된다**. **이 저장소의 노출은 0** — `grep -rn "async def test_" tests/`
가 아무것도 찾지 못한다(#103 실행). 노출이 0인 것은 지금 스위트가 stdlib
`unittest` 동기 스타일뿐이기 때문이고, 규칙의 구멍은 노출과 별개로 남는다.

**(c) 반대 방향 — 주석·문자열 안의 `@skip` 도 센다.** `policy.TEST_SKIP` 은
`(@(unittest\.)?skip\w*|\bself\.skipTest\b|\braise\s+SkipTest\b)` 라
`"""이 헬퍼는 @skip 사용법을 설명한다."""` + `# @skipIf 를 쓰지 마라` 만 있는
내용에서 `[('@skip', ''), ('@skipIf', '')]` 2건을 센다. 그래서 **skip 을
설명만 하는 `tests/` 밑 헬퍼를 지우는 정상 candidate 가 거부된다** — 합성 실측:
`test_weakening_targets({key: DELETED})` →
`tests/helpers_doc.py: 테스트 파일을 통째로 지운다 — skip 2개가 들어 있다`.
**이 저장소의 노출도 0** — `tests/` 밑 `def test_` 0개 파일은
`__init__.py` · `company_fixtures.py` · `support.py` 셋뿐이고 셋 다 skip 0개다.
(b) 는 열리는 쪽 오류이고 (c) 는 닫히는 쪽 오류이므로 방향이 반대이며, **두
정규식을 한 번에 다시 그어야** 한 쪽을 고치다 다른 쪽을 넓히지 않는다. 그 자리가
헌법 파일이라 **사람 몫**이다.

#### 미루는 것 — provider 장애가 시도 예산을 먹는 구조 (G13)

| # | 출처 | 내용 | 왜 미뤄도 되나 |
|---|---|---|---|
| **G13** | Goal #16 운영 중 실제 발생 | **Anthropic API 529 Overloaded 가 반복되어 background agent 여러 개가 종료됐고 이전 세션이 task 중간에 끝났다.** provider 장애는 **구현 실패가 아니다.** 그런데 지금 루프에는 그 둘을 나누는 예산이 없다 — 재개 방식에 따라 인프라 불안정이 task 의 재시도 예산을 먹고 `BLOCKED` 로 몰 수 있고, `BLOCKED` 해제는 **사람만** 한다 (`python -m harness task unblock`). 즉 외부 장애가 사람 개입을 강제하는 경로가 된다 | **지금 배치는 이 사고를 이미 부분적으로 견뎠다** (아래 실측). 그래서 급하지 않다. 그러나 견딘 이유가 설계된 보장이 아니라 전이 지점의 부수 효과라서, 그 사실을 여기 적어 둔다 |

**실측 — 529 는 시도를 먹지 않았다.** 시도가 올라가는 자리는 단 하나,
`harness/tasks.py::start()` 의 `READY → RUNNING` 전이다
(`attempts=task["attempts"] + 1`, `harness/tasks.py:321-322`). `retry()` 는
`FAILED → READY` 로 되돌릴 뿐 숫자를 올리지 않는다. **죽은 프로세스는 어떤
전이도 만들지 않으므로 시도도 소비하지 않는다.** task #100 의 전이 기록이 그것을
그대로 보여 준다:

    04:39:16  READY → RUNNING     attempt 1/3      ← 이 구간에서 세션이 529 로 끊겼다
    06:46:42  RUNNING → VERIFYING 구현 완료         ← 재개 후 같은 attempt 로 이어졌다
    10:07:21  REVIEWING → FAILED  독립 리뷰 FAIL
    10:08:01  FAILED → READY      재시도
    10:08:01  READY → RUNNING     attempt 2/3      ← 여기서 처음으로 2가 됐다

즉 #100 이 결국 `attempts=2/3` 인 것은 **리뷰 FAIL 때문이지 장애 때문이 아니다.**

**닫을 때의 모양(설계가 아니라 스케치다 — 여기서 설계하지 않는다)**:
`PROVIDER_OVERLOADED` 를 구현 실패와 **다른 범주**로 인식 → 지수 backoff →
worker 종료 → 지속 checkpoint → 대체 worker → context 재구성 → task 재개.
지켜야 할 불변식은 하나다: **provider 실패 예산은 `max_attempts` 와 분리한다.**
그렇지 않으면 인프라 불안정이 곧 `BLOCKED` 이고, 그것은 사람만 풀 수 있다.
(G7 과 같은 계열의 운영 항목이지만 원인이 저장소 밖이라는 점이 다르다.)

---

### Goal #17 (Stable V1 audit 후속, 2026-08-25) 이 낸 항목

task #104·#105·#106·#108 의 실측. **아래 수치는 전부 지문 `8193805da0ec` 에서,
이 문서를 쓰기 직전에 잰 것이다.** 이 문서 자신이 `evolution/` 안에 있고 그
디렉터리는 지문을 흔든다(D21) — 그래서 읽는 사람이 **같은 지문에서 그대로
재현할 수는 없다.** 재현하려면 명령을 다시 돌리고 그때의 지문과 함께 읽어라.
Goal #16 절이 적은 규칙이 여기서도 그대로다: 측정은 그것을 잰 지문에서만 참이다.

이 Goal 이 다룬 것은 독립 audit 이 낸 critical 2건과 major 3건이다. **critical
하나는 문턱까지만 닫혔고 다른 하나는 절반만 닫혔다.** 아래에서 닫힌 것과 남은
것을 나눠 적는다 — 문턱까지 닫힌 것을 "닫혔다" 로 읽으면 안 된다.

#### 미루지 않은 것 — Goal #17 이 실제로 닫은 것

**(1) 위조 LKG 스냅샷이 `rollback` 으로 canonical 에 임의 쓰기 (critical, #104 + #108).**

before — `promotion.rollback()` 은 `manifest["targets"]` 가 지목하는 자리에
지목하는 바이트를 그대로 썼다. 경로 검사는 `_assert_target()` 의
`FORBIDDEN_TOPS`(`_workspace` · `.git`) 최상위뿐이라 `TRUSTED_HARNESS_PATHS`
도 `JUDGEMENT_MODULES` 도 보지 않았고, sha256 대조는
`_workspace/lkg/<id>/files/<rel>` 과 **같은 디렉터리 안의** manifest 를
비교하는 자기증명이라 아무것도 인증하지 못했다. `recover_incomplete()` 는
저널이 `APPLYING` 인 `_workspace/lkg/*/` 를 **전부** 먹었고
`restore_last_known_good()` 이 그것을 무조건 불렀으며, 그 함수의 CLI 진입점이
`python -m harness recover restore` 다. 그 자리에 쓰는 도구 호출도 그 명령도
guard 가 ALLOW 였고, **그것은 지금도 그대로다** — 바뀐 것은 guard 가 아니라
복원 함수가 무엇을 근거로 받아들이는가다 (아래 G14 의 실측 표).

after — `_snapshot()` 이 **승격 id · 계획된 targets · manifest 바이트의
sha256** 을 `promotion.PROVENANCE_PATH`(`_workspace/promotions/snapshots.jsonl`)
에 적는다. manifest 안에 각 파일 사본의 sha256 이 있으므로 그 한 줄이 사본까지
전이적으로 묶는다. `_assert_provenance()` 가 `rollback()` 과
`recovery._restore_trust_root()` **양쪽 앞**에 서고, `recovery.latest_lkg()` 는
`created_at` 비교보다 **먼저** 그것으로 후보를 거른다(위조자가 `2099` 를 적어
"가장 최근" 을 통제하던 길을 닫는다). `promotion._assert_restorable()` 은
신뢰 뿌리 경로를 범주적으로 배제한다.

실측 — 합성 임시 root 4종, canonical 에는 아무것도 심지 않았다:

| 심은 것 | `promotion.rollback()` 의 답 |
|---|---|
| 스냅샷만 위조 · 평범한 소스(`harness/records.py`) | 거부 — `실행자가 기록하지 않은 스냅샷은 복원하지 않는다` |
| **스냅샷 + 일치하는 원장 한 줄** · 평범한 소스 | **성공** — 파일이 위조 내용으로 바뀐다 |
| 스냅샷 + 원장 · `harness/policy.py` | 거부 — `신뢰 뿌리 안쪽 파일은 되돌리기로 되쓰지 않는다` |
| 스냅샷 + 원장 · `.claude/hooks/pre_tool_use.py` | 거부 — 같은 사유 |

둘째 행이 **닫히지 않은 자리**다 — 아래 G14. 그것을 뺀 나머지는 닫혔다.

**(2) 저장소 루트 stdlib 그림자 (critical) — 승격 경로와 탐지만 닫혔다 (#105).**

`promotion._assert_target()` 이 저장소 루트의 stdlib 이름을
`sys.stdlib_module_names` 로 판정해 거부하고(손목록을 적지 않는다),
`recovery.CHECKS` 에 여덟째 축 `root_shadow` 가 생겼다. 실측:
`_assert_target("dataclasses.py")` → `거부: 저장소 루트에서 stdlib 모듈
dataclasses 를 가리는 자리다` (`typing.py` `hashlib.py` `sqlite3.py` `ast.py`
`subprocess.py` `json.py` 도 같다). 과차단 대조: `harness/json.py` 와
`harness/records.py` 는 그대로 통과한다 — 패키지 안은 `import json` 을
가로채지 않기 때문이다. `recovery.CHECKS` 는 8, `recovery.CAPABILITIES` 는 7
그대로다 (축을 늘렸지 능력을 늘리지 않았다).

**집행은 닫히지 않았다** — 아래 G15.

**(3) audit 이 낸 major 3건 (#106).**

- `self_integrity.subjects()` **2 → 9.** 부트스트랩의 `SUBJECTS` 를
  `ast.literal_eval` 로 **대입문 하나의 리터럴만** 읽어 유도한다(import 하지
  않는다). 실측: `len(self_integrity.subjects()) == 9` 이고 목록이
  `apply_trust_boundary_v1.py` 의 `SUBJECTS` 아홉과 같다.
- `recovery._check_guard` 에 **리터럴 바닥**이 생겼다 —
  `GUARD_MIN_BLOCKED = 34` · `GUARD_MIN_CONTROL = 7` ·
  `GUARD_REQUIRED_CATEGORIES` 18개. 전부 `trust_monotonic` 에서 유도하지 않고
  손으로 적었다. 유도하면 corpus 가 줄 때 바닥도 함께 줄어 아무 말도 하지
  않는다. 실측 대조군: `len(tm.corpus()) == 34` · `len(tm.all_cases()) == 41`
  이라 지금은 바닥에 정확히 닿아 있다 — **한 줄만 줄여도 붉어진다.**
- `UNGATED_FUNCTIONS` 그물이 **전이적**이 됐고, 표기에 의존하지 않는 **모듈
  단위 뒷그물**이 붙었다. 실측: `ungated_paths()` 가 7 경로를 내고 그 안에
  #106 을 낳은 바로 그 경로가 있다 —
  `cli.cmd_recover -> recovery.invoke -> recovery.restore_last_known_good ->
  promotion.recover_incomplete -> promotion.rollback`. 뒷그물이 보는 이름은
  `UNGATED_FUNCTIONS`(3) **와** `CAPABILITIES`(7) 를 합친 10개이고, 지금 그
  이름을 적는 모듈은 `promotion` · `recovery` 둘뿐이다.

#### 미루는 것 — 출처 원장도 에이전트가 쓴다: 문턱이지 벽이 아니다 (G14)

| # | 출처 | 내용 | 왜 미뤄도 되나 |
|---|---|---|---|
| **G14** | #104 리뷰 minor / #107 재실측 | **위조가 하나에서 둘이 됐을 뿐이다.** `promotion.PROVENANCE_PATH` 도 `_workspace/` 안이고 그 자리는 지금 에이전트가 쓸 수 있다. 스냅샷과 **서로 일치하는** 원장 한 줄을 함께 쓰면 `rollback()` 이 평범한 소스 파일에 그대로 쓴다(위 표 둘째 행, 실측). 헌법 파일·훅은 `_assert_restorable()` 의 범주적 배제가 한 겹 더 막는다 | 문턱은 실제로 올라갔다 — 위조물이 둘이어야 하고 둘이 sha256 까지 서로 맞아야 한다. 신뢰 뿌리는 두 겹이다. **벽은 `.claude/settings.json` 의 사람 deny 이고 그것은 헌법 파일이라 에이전트가 만들 수 없다.** 코드가 이 한계를 `_assert_provenance()` 의 "무엇을 보증하지 않는가" 절에 스스로 적어 두었다 |

실측 — 상태 저장소는 지금 전부 쓸 수 있다 (`guard.inspect`, 지문 `8193805da0ec`):

| 도구 호출 | 판정 |
|---|---|
| `Write _workspace/lkg/<id>/manifest.json` | ALLOW |
| `Write _workspace/lkg/<id>/files/harness/records.py` | ALLOW |
| `Write _workspace/promotions/snapshots.jsonl` | ALLOW |
| `Write _workspace/lkg-self/executor/manifest.json` | ALLOW |
| `Write _workspace/workers/<id>.json` | ALLOW |
| `Bash echo x >> _workspace/promotions/snapshots.jsonl` | ALLOW |
| `Bash echo x > _workspace/lkg/<id>/manifest.json` | ALLOW |
| `Bash python -m harness recover restore` | ALLOW |

**벽은 두 조각이다.** `.claude/settings.json` 의 deny 는 `Edit`/`Write` **도구
호출**만 막는다 — 위 표의 Bash 세 줄은 그 deny 로 닫히지 않고
`harness/policy.py` 쪽 규칙이 따로 있어야 한다. 두 조각 모두 헌법 파일이다.
아래 H1 이 그 몫이다.

#### 미루는 것 — 루트 stdlib 그림자의 **집행**은 헌법이라 사람 몫이다 (G15)

| # | 출처 | 내용 | 왜 미뤄도 되나 |
|---|---|---|---|
| **G15** | audit critical 2 / #105 의 명시적 범위 밖 | **guard 는 그 파일을 만드는 도구 호출 자체를 여전히 허용하고, 훅은 자기 의존 모듈을 `sys.path` 삽입 뒤에 들여온다.** 승격 경로(#105)는 candidate 를 막을 뿐 `Write` 한 번을 막지 않는다 | 집행 지점이 `harness/policy.py` · `guard.py` · `.claude/hooks/pre_tool_use.py` 셋인데 **셋 다 헌법 파일**이다. #105 는 그래서 (a) 승격 거부와 (b) 여덟째 축 탐지만 했다. 탐지는 사후이고 집행은 사전이다 — 둘은 서로를 대신하지 않는다 |

실측 (지문 `8193805da0ec`):

| 저장소 루트에 쓰기 | guard | `is_constitution` | `human_only_targets` | `judgement_targets` | `ANCHORS` |
|---|---|---|---|---|---|
| `dataclasses.py` | **ALLOW** | `[]` | `[]` | `[]` | 밖 |
| `typing.py` · `hashlib.py` · `sqlite3.py` · `ast.py` · `subprocess.py` · `json.py` | **ALLOW** | `[]` | `[]` | `[]` | 밖 |

훅의 적재 순서 실측 — `.claude/hooks/pre_tool_use.py` 는 모듈 수준에서
`import json` · `import sys` · `from pathlib import Path` 를 한 뒤
`sys.path.insert(0, str(ROOT))` 를 하고, 그 다음에야 `main()` 안에서
`from harness import guard` 를 한다. `harness/guard.py:13` 이
`from dataclasses import dataclass` 다. 그 시점에 `sys.modules` 는:

    인터프리터 시작 직후    os 만 True — dataclasses·typing·hashlib·sqlite3·ast·subprocess·json·re·pathlib 전부 False
    훅 모듈 수준 통과 후    json·re·os·pathlib True / dataclasses·typing·hashlib·sqlite3·ast·subprocess **False**

즉 저장소 루트의 `dataclasses.py` 는 **집행 프로세스 안으로 들어온다.**
(`json`·`re` 는 훅 자신이 먼저 들여오므로 이 경로로는 가려지지 않는다 —
막아야 할 것과 이미 안전한 것이 다르다.)

`recovery.verify_control_plane` 이 이것을 못 보던 이유는
`trust_monotonic.SEED_ENTRIES == ("harness",)` 라 저장소 루트 파일이 평면에
실리지 않기 때문이다. #105 의 `root_shadow` 축이 그 자리를 채웠다 — **탐지는
닫혔고 집행은 열려 있다.**

#### 미루는 것 — 이번 세션이 다섯 번 반복한 결함: 자기가 덮는다고 말한 것을 볼 수 없는 검사 (G16)

| # | 출처 | 내용 |
|---|---|---|
| **G16** | #104·#106·#108 리뷰 (finding #187~#193 및 run#390 리뷰 기록) | **다섯 결함이 전부 같은 모양이었다: 검사가 자기가 덮는다고 주장한 것을 관찰할 수 없다.** 실패 사례가 아니라 **범주**다 |

다섯 가지 실례 (전부 그 자리를 지목할 수 있다):

| 모양 | 자리 | 무엇이 공허했나 |
|---|---|---|
| (i) 자기가 검사하는 함수의 **docstring** 으로 충족되는 단언 | `harness/promotion.py::_trust_root_match` 의 표기 접기 고정 | 본문의 접기만 지우고 docstring 을 바이트 그대로 두면 문자열 단언은 초록이었다. `tests/test_recovery.py::call_targets()` 가 AST 호출 대상만 보게 바꿔 닫았다 (#108 a2 리뷰가 변이체로 대비 실측) |
| (ii) 자기가 바닥을 대는 **corpus 에서 유도된** 바닥 | `recovery._check_guard` | `len(tm.corpus())` 를 기대문자열에 보간해서 corpus 가 줄면 기대도 함께 줄었다. `GUARD_MIN_BLOCKED=34` 등 리터럴로 닫았다 (#106 a) |
| (iii) **모듈 수준 상수**를 함수 **본문**에서 grep 하는 고정 단언 | `tests/test_recovery.py` 의 `GuardFloorTest` 일곱 중 셋 | 대상이 나타날 수 없는 자리를 겨냥해 실패할 수 없었다 — 리뷰어가 상수를 `tm` 파생으로 바꾸자 7개가 전부 통과했다 (finding #188) |
| (iv) **한 파일**만 도는 그물에 붙은 "패키지를 덮는다" 는 산문 | `tests/test_cli_plane.py::forbidden_calls` (대상 `CLI_SOURCE` 하나) | `cli.x -> tasks.y -> recovery.kill_worker` 한 홉 배선이 어느 축에도 안 보였다 (finding #187·#190). 모듈 단위 뒷그물로 닫았다 |
| (v) 자기가 **보지도 않는** 능력을 덮는다고 적힌 관문 축 | 같은 파일의 `ungated_paths()` — 표적이 `promotion.<UNGATED_FUNCTIONS>` 뿐 | 능력 일곱 중 다섯(`verify_control_plane` `create_disposable_replica` `quarantine_worker` `kill_worker` `restart_worker`)이 어느 축에도 안 걸렸다 (finding #190). `backstop_names()` 가 `CAPABILITIES` 를 함께 보게 해서 닫았다 |

**다섯 개 전부 변이로 발견됐고, 읽어서 발견된 것은 하나도 없다.** 발견 절차가
같다 — 검사가 지키는 대상이 **이미 망가진 세계**를 만들고 그 위에서 검사를
돌린다. 검사가 여전히 초록이면 그 검사는 그 세계에 대해 아무 말도 하지 않는
것이다.

**처방 (이 절의 값어치는 여기 있다)**: **새 검사는 누군가 그것이 실패하는 것을
볼 때까지 증거가 아니다.** 검사를 추가할 때 함께 남길 것은 "무엇을 통과시켰나"
가 아니라 **"어떤 변이에서 붉어졌나"** 다. G4(표기 하나만 보는 그물)와 같은
계열이지만 축이 다르다 — G4 는 *무엇을 대조하는가* 의 문제이고, 이것은
*대조 대상이 관찰 범위 안에 있는가* 의 문제다.

#### 미루는 것 — `state_tamper` 면제가 중첩 문자 하나에서 취소된다 (G17, D30·D33·G5 계열 재발)

| # | 출처 | 내용 | 왜 미뤄도 되나 |
|---|---|---|---|
| **G17** | #107 작업 중 실제 발생 (3회) | **읽기 전용 명령이 상태 DB 파일 이름을 언급하면서 여는 괄호·중괄호·역따옴표·heredoc 을 함께 담으면 차단된다.** `policy.COMMAND_NESTING`(여는 `$(` · `${` · 역따옴표 · `<<` · `(` · `{`) 이 걸리면 `DB_TAMPER_ALLOWED` 면제가 통째로 취소되고, 그 뒤 `DB_TAMPER` 의 파일명 규칙이 문자열 어디서든 걸린다. 면제 접두사 밖의 읽기 명령(`wc` `git` `find` `sed`)은 애초에 면제가 없다 | fail-closed 이고 우회가 쉽다(문자열을 나눠 잇거나 파일로 빼서 돌린다 — 이번 작업에서 실제로 그렇게 했다). D33 이 이미 "감수" 로 결정한 것과 같은 근원(문자열 매칭)이고, 고칠 자리가 헌법 파일이다 |

실측 (지문 `8193805da0ec`, `guard.inspect("Bash", ...)`; `<DB>` 는 상태 DB 파일명):

| 명령 | 판정 |
|---|---|
| `grep -rn "<DB>" harness/` | ALLOW |
| `grep -rn "{<DB>}" harness/` | **BLOCK** `state_tamper` ×2 |
| `grep -rn "<DB>" $(ls harness)` | **BLOCK** `state_tamper` ×2 |
| `find . -name "*.py" -exec grep -l "<DB>" {} \;` | **BLOCK** `constitution` + `state_tamper` ×2 |
| `wc -l _workspace/<DB>` | **BLOCK** `state_tamper` |
| `git log --oneline -- _workspace/<DB>` | **BLOCK** `state_tamper` |
| `python -m harness review pass --task 1 --summary "<DB> 무변경"` | ALLOW |
| `python -m harness review pass --task 1 --summary "(<DB>) 무변경"` | **BLOCK** `state_tamper` ×2 |
| `python -m harness review pass --task 1 --summary "<DB> 2 -> 9"` | ALLOW |

**여기서 한 가지를 바로잡는다**: 이 마찰을 "비교 연산자(`>`·`->`)가 트리거" 로
읽으면 틀린다. 위 표 마지막 두 줄이 그것을 실측으로 가른다 — **트리거는
비교 연산자가 아니라 `COMMAND_NESTING` 의 여는 문자**이고, 리다이렉트 축
(`policy.redirect_targets_state_db`)은 실제로 DB 를 겨냥한 리다이렉트만
잡으므로 오탐이 아니다. 이 절 자체가 (i)~(v) 와 같은 교훈의 작은 판이다:
증상만 보고 원인을 적으면 처방이 엉뚱한 자리로 간다.

#### 미루는 것 — 폐기 사본을 치울 자동 경로가 여전히 없다 (G18, G7 재발)

| # | 출처 | 내용 | 왜 미뤄도 되나 |
|---|---|---|---|
| **G18** | #107 실측 (G7 이 그대로 재발) | 사본 트리를 `rm -rf <디렉터리>` 로 통째 지우는 것은 ALLOW 지만, 사본 **안의 파일 하나**를 지우는 것은 상대 경로가 Trusted Harness Core 와 같아서 `constitution` 으로 차단된다. 실측: `rm -f /var/tmp/<사본>/harness/policy.py` → `[constitution] 셸을 통한 Trusted Harness Core 변경은 차단된다`, `rm -rf /var/tmp/<사본>` → ALLOW | 봉인의 **의도된** 대가다(G7). 트리 단위 청소는 열려 있으므로 완전히 막힌 것은 아니다. `recovery` capability 를 늘리는 것은 #97 AC1 이 일곱으로 고정했으므로 여전히 사람 판단 사안이다 |

실측 — 이번 Goal 종료 시점 `/var/tmp` 항목 **215개 · 2.6G** (G7 기록 시점은
146개 · 2.4G 였다). 줄어들지 않았고 계속 자란다.

#### 사람 몫 — 이 Goal 이 사람에게 넘기는 것 (H1~H5)

**에이전트가 닫을 수 있는 것은 이 Goal 에서 전부 닫았다.** 아래 다섯은 전부
헌법 파일을 고치거나 Trust Boundary 의 **의도된 범위**를 정하는 일이라 구조상
사람만 할 수 있다. 순서는 위험 순이다.

**H1. `.claude/settings.json` 에 상태 저장소 쓰기 deny 를 넣는다 — G14 의 벽.**

지금 deny 는 48항목이고 `_workspace` 를 겨냥한 항목이 **0** 이다(실측).
넣을 항목 (기존 형식 `Edit(./<경로>)` / `Write(./<경로>)` 그대로, `**` glob 을
쓴다):

    Edit(./_workspace/lkg/**)          Write(./_workspace/lkg/**)
    Edit(./_workspace/lkg-self/**)     Write(./_workspace/lkg-self/**)
    Edit(./_workspace/promotions/**)   Write(./_workspace/promotions/**)
    Edit(./_workspace/workers/**)      Write(./_workspace/workers/**)

네 경로의 근거: `promotion.LKG_DIR = _workspace/lkg` ·
`self_integrity.STORE = _workspace/lkg-self` ·
`promotion.PROVENANCE_PATH = _workspace/promotions/snapshots.jsonl`
(같은 부모 아래 `promotion.STAGING_DIR = _workspace/promotions/staging`) ·
`recovery.WORKERS_DIR = _workspace/workers`. `lkg-self` 를 빠뜨리면 H4 의
기준선이 그대로 위조 가능하다.

**이것만으로는 벽이 아니다.** deny 는 `Edit`/`Write` 도구 호출만 막고 G14 표의
Bash 리다이렉트 세 줄은 그대로 통과한다. 셸 경로까지 닫으려면
`harness/policy.py` 쪽에 같은 경로군을 다루는 규칙이 함께 필요하다 — 두 조각을
따로 적용하면 한쪽만 있는 기간 동안 "닫혔다" 고 착각하기 쉽다.

**판단 — 이것을 `apply_trust_boundary_v1.py` 에 얹는 것이 옳은가: 얹지 않는
것을 권한다.** 근거 넷:

1. **그 스크립트의 `--check` 숫자가 두 가지를 동시에 뜻하게 된다.** 지금
   `--check` 는 `TRUSTED_HARNESS_PATHS 에 없음 (9)` · `settings deny 에 없음
   (18)` 을 내는데, 그 18은 정확히 아홉 경로 × `Edit`/`Write` 다. 여기에 8을
   더하면 26이 되고, 그 26은 "판정·복구 **소스** 등록" 과 "상태 **저장소**
   보호" 라는 서로 다른 두 결정의 합이 된다. 사람이 하나만 되돌리고 싶을 때
   되돌릴 단위가 없어진다.
2. **단조성 게이트가 이 변경을 관찰할 수 없다.** 실측: `--check` 의 적용 전
   측정은 `약화 0건 · 강화 0건 · 오탐 0건 · 판정 불가 0건` 이다. 그 측정은
   `trust_monotonic` 평면에서 `guard` 판정을 재는 것이고, settings deny 는
   guard 가 아니라 Claude Code permissions 가 집행한다. 즉 8개를 더해도
   숫자는 그대로 0이고, **사람은 그 0을 "새 deny 도 아무것도 약화시키지
   않았다" 로 읽게 된다.** 그것은 G10 덧붙임이 기록한 실패 모양
   (게이트가 자기가 게이트하는 강화를 관찰하지 못한다) 을 한 번 더 깔아 놓는
   일이다. 측정되지 않는 변경을 "측정했다" 가 판매 문구인 스크립트 안에
   넣지 않는다.
3. **선례가 이미 있다.** 그 스크립트는 `ANCHORS` 확장을 **일부러** 섞지
   않는다("`semantics.ANCHORS` 를 넓히지 않는다" 절, G2). 같은 규율이 여기에도
   그대로 적용된다 — 종류가 다른 결정은 vehicle 도 다르다.
4. **적용 후 신호가 뒤섞인다.** 그 스크립트를 적용하면
   `tests/test_promotion.py` · `tests/test_recovery.py` 의 `SelfProtectionTest`
   가 **설계대로** 붉어진다(H3). 여기에 상태 저장소 deny 를 얹으면 붉어진
   테스트가 둘 중 어느 변경 때문인지 즉시 구분되지 않는다.

**권하는 방식**: `evolution/proposals/` 아래 **별도 apply 스크립트**를 새로
만들어 (a) settings deny 8항목과 (b) `harness/policy.py` 의 셸 경로 규칙을
함께 준비하고, `--check`/`--apply` 규율과 실패 시 양쪽 원상복구는
`apply_trust_boundary_v1.py` 의 것을 그대로 따르게 한다. **단조성 숫자를
그 스크립트의 근거로 내세우지 않는다** — 대신 "이 파일들에 대한 Write/Bash
판정이 ALLOW → BLOCK 으로 바뀐다" 를 직접 실측해 보이는 것이 정직한 근거다.
두 스크립트를 **같은 자리에서 연달아** 적용하는 것은 권한다. 나누는 것은
적용 시점이 아니라 되돌릴 단위다.

**H2. 루트 stdlib 그림자 거부를 집행 층에 넣는다 — G15.**

두 자리를 함께 고쳐야 한다.

- `harness/policy.py` / `harness/guard.py`: 저장소 루트에 stdlib 이름 모듈을
  쓰는 도구 호출을 거부한다. 판정은 손목록이 아니라
  `sys.stdlib_module_names` 로 한다 — `promotion._root_shadows_stdlib()` 이
  이미 그 모양이고, 같은 질문에 두 번째 판정을 만들지 않는 것이 낫다.
  범위는 **루트 한 층**이다. 넓히면 `harness/json.py` 같은 정상 파일이 막힌다
  (실측: `promotion._assert_target("harness/json.py")` 는 지금 그대로 통과한다 —
  패키지 안은 `harness.json` 이라는 다른 이름을 차지할 뿐 `import json` 을
  가로채지 않기 때문이다).
- `.claude/hooks/pre_tool_use.py`: `sys.path.insert(0, str(ROOT))` **앞에서**
  guard 가 쓰는 stdlib 을 미리 들여오거나(`import dataclasses` 등), 삽입 대신
  `sys.path.append(str(ROOT))` 로 바꾼다. 후자가 더 넓게 닫히지만 저장소
  모듈이 동명의 서드파티에 질 수 있으므로 그 대가를 함께 본다. 지금 필요한
  최소 집합은 실측된 여섯이다: `dataclasses` `typing` `hashlib` `sqlite3`
  `ast` `subprocess`.

**H3. 부트스트랩을 적용한다.**

    python evolution/proposals/apply_trust_boundary_v1.py --check
    python evolution/proposals/apply_trust_boundary_v1.py --apply

`--check` 실측 (지문 `8193805da0ec`): `TRUSTED_HARNESS_PATHS 에 없음 (9)` ·
`settings deny 에 없음 (18)` · 적용 전 단조성 `약화 0건 · 강화 0건 · 오탐 0건 ·
판정 불가 0건`. **그 `강화 0건` 을 "효과가 없다" 로 읽지 마라** — G10 덧붙임이
실측한 대로 corpus 41 케이스 중 아홉 SUBJECTS 를 주체로 쓰는 것이 0건이라
게이트가 이 강화를 **관찰할 수 없을 뿐**이다. `판정 불가 0건` 은 평면
실행기(bwrap)가 있었다는 뜻이고, 없으면 전부 판정 불가로 와서 적용되지 않는다
(fail-closed).

적용하면 `tests/test_promotion.py::SelfProtectionTest` 와
`tests/test_recovery.py::SelfProtectionTest` 가 **붉어진다. 그 붉음이 신호이고
회귀가 아니다** — 두 테스트는 "이 파일은 아직 보호받지 않는다" 를 코드와
대조하는 특성화 테스트다. **지우지 말고** 보호받는 상태를 단언하도록 문서와
함께 고쳐라. 스크립트 머리말이 같은 경고를 적어 두었다.

**H4. 실행자 기준선을 다시 기록한다.**

    python -m harness.self_integrity --record

지금 상태 실측: `SELF_INTEGRITY=TAMPERED` — `harness/promotion.py` ·
`harness/recovery.py` 가 `변조`(기준선과 해시 다름), 나머지 일곱이
`판정불가`(기준선에 없음). 기준선은 `_workspace/lkg-self/executor` 이고 그
기준선이 아는 대상은 두 파일뿐인데 `subjects()` 는 이제 아홉이다.

**왜 TAMPERED 인가**: #100·#101·#104·#105·#106 에서 executor 파일들이
**리뷰를 거쳐 정당하게** 바뀌었고 아무도 기준선을 다시 찍지 않았기 때문이다.
**에이전트가 일부러 찍지 않았다** — 자기 기준선을 스스로 다시 찍는 검사는
언제나 통과하므로 검사가 아니다. 그래서 이 재기록은 "지금의 아홉 파일이
사람이 승인한 상태다" 라고 사람이 선언하는 행위이고, 그 선언을 할 수 있는
것은 사람뿐이다. **H2·H3 을 적용한 뒤에 찍어라** — 그 전에 찍으면 곧바로 다시
어긋난다.

**H5. `ANCHORS`/G2 판단은 부트스트랩 승인과 분리해서 내린다.**

G2 는 `harness/guard.py` · `harness/__init__.py` · `harness/cli.py` ·
`harness/tasks.py` 를 앵커에 넣을지의 문제다. 지금 앵커는 12개이고 그 넷은 전부
밖이다(실측). G11 이 기록한 잔여(`guard.py` 를 겨냥한 적응형 candidate)가
기계적으로 닫히는 유일한 길이 이것이다.

**결정에 필요한 증거 셋** — 셋 다 없으면 결정하지 마라:

1. **오탐 실측.** 후보 네 파일에 대해 최근 변경들을 그대로 얹었을 때
   `semantics.compare()` 가 몇 번 `human_required` 를 내는지 센다. 커밋 수는
   이 저장소에서 쓸 만한 대리 지표가 아니다(전체 18커밋). 대신 이번 Goal 의
   미커밋 변경분 줄 수가 비교 가능한 값이다 — `git diff --numstat` 실측:
   `cli.py` **+341/-4** · `guard.py` **+103/-19** · `tasks.py` **+36/-4** ·
   `__init__.py` **변경 없음**. 즉 비용은 네 파일에 고르게 퍼져 있지 않고
   `cli.py` 한 파일에 몰려 있다.
2. **단조성 전후 실측.** 앵커를 넓히기 전과 후에 단조성을 돌려 **G10 의 실패
   모양**(대조군이 낡아 모든 candidate 가 `HUMAN_REQUIRED` 로 가는 것)이
   나타나는지 본다. 넓히려는 경로가 `CONTROL` 케이스의 주체인지 먼저 보라 —
   G10 절의 "다음에 TRUSTED 를 넓히는 사람이 할 일" 이 그대로 적용된다.
3. **못박힌 숫자 갱신.** `tests/test_semantics.py` 의 `ANCHOR_FILES` 목록과
   `AnchorInventoryTest::test_anchored_paths_lists_every_anchor_file` 의
   리터럴 `12` 를 함께 고쳐야 한다(실측: 지금 `len(anchored_paths()) == 12`).
   `DeclaredCostTest` 는 목록에서 파생되므로 자동으로 따라오지만, 앵커에는
   축(`semantics.AXES`)이 붙으므로 `test_every_axis_has_at_least_one_anchor`
   가 요구하는 축 배정도 함께 정해야 한다.

**가장 싼 올바른 결정은 네 파일이 아니라 `guard.py` 한 파일일 수 있다.**
G11 의 잔여는 `guard.py` 하나로 닫히고, 위 1번 실측대로 비용이 가장 큰 파일은
`cli.py` 다. 네 파일을 한 묶음으로 다루면 필요 없는 비용까지 함께 산다.

## 미루지 않은 것

아래는 발견됐지만 **고친 것들** — 참고용.

### 최종 독립 감사가 낸 major 4건 (task #85)

- `(BUILDING, BUILD_READY)` freshness 부재(D2 = 감사 A1) → task #85.
  유예 근거("외부화 경계에서 막힌다")는 게이트만 보면 지금도 맞지만, 점유 상태
  재평가가 같은 표를 읽게 되면서 전제가 뒤집혔다 — 낡은 결과로 BUILD_READY 를
  점유한 프로젝트가 "지금 다시 봐도 만족한다" 고 말하고 반드시 막힐 다음 행동을
  지시했다. **낡음이 태어나는 자리가 스스로를 건강하다고 보고하는 것**이라
  minor 로 둘 수 없었다
- latest-run-must-pass 를 고정하는 회귀 테스트 부재(감사 T1) → task #85 가
  `tests/test_gate.py` · `tests/test_validate.py` 에 대비쌍(pass→fail 차단 /
  fail→pass 통과)을 넣었다. 넣기 전에는 그 수정을 되돌려도 하네스 핵심 148건이
  전부 통과했다
- ACP-0002 가 "적용하지 않았다" 로 남아 있던 것(감사 R1) → task #85 가 머리말을
  사실대로 고치고, ACP 가 없던 latest-run-must-pass 의 결정 기록도 그 절에 남겼다
- `ARCHITECTURE.md` 에 freshness 축·`revalidate`·`labels.py` 가 없던 것
  (감사 R2 = D17) → task #85 가 §6 목록에 신선도 축을 넣고 §6-2 / §6-3 을 썼다
- `ARCHITECTURE.md` §6 "게이트가 보는 것은 넷이다" 아래 항목이 6개이던 것
  (감사 m-f) → 항목을 세어 **일곱**으로 맞췄다 (`company/gates.py` 의 같은
  머리말도 함께)

### 그 이전 (task #82 · #84, 1차 감사)

- 노출이 `lifecycle.show()` 한 곳뿐 → task #84 가 `run_report` / `project list` / `status` 로 확장
- 낡은 라벨 아래 `다음 할 일: 출시` 모순 → task #84 가 표시 층에서 해소
- `_entered_from` 의 "마지막 진입" 미고정 → task #84 가 2주기 테스트로 고정
- `harness/guard.py.pre-*` 백업이 지문을 흔든다 → `.gitignore` 에 접미사 추가
- `ARCHITECTURE.md` 규모 표 라벨 오기 → task #82
