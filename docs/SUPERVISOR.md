# AI Supervisor — Closed Beta 실행본

목표만 주면 필요한 Agent 를 찾아 **검증**하고, 권한과 협업 순서까지 구성한다.
Claude Code / Codex 를 대체하지 않고 **그 위에서** 고르고·주고·확인한다.

## 쓰는 법은 두 줄이다

```bash
pip install aisupervisor           # 외부 의존성 0 (Closed Beta 0.1.0b1)

cd ~/my-project
supervisor                         # 대화형
supervisor "태그로 검색하는 기능 추가해줘"   # 한 줄
```

`init` 도 `--repo` 도 치지 않는다. **처음 실행이면 알아서 준비하고**(환경 확인 →
Agent 를 이 기계에서 실제로 돌려 보기 → 상태 저장소 생성 → 저장소 인식),
두 번째부터는 그 과정이 없다. Agent 판이 바뀔 때만 다시 확인한다.

Claude Code CLI(`claude`)가 PATH 에 있어야 한다. 없으면 그렇게 말하고 멈춘다.

### 사용자가 고르지 않는 것

| 정하는 것 | 무엇으로 |
|---|---|
| 대상 저장소 | 지금 있는 자리에서 `.git` 을 찾아 올라간다 |
| 작업 종류·크기 | 목표 + 저장소 사실을 모델에게 묻고 **규칙으로 조인다** |
| 혼자 / 팀 | 아래 이유가 **하나라도 있으면** 팀, 없으면 혼자 |
| 누가 붙는가 | 필요한 capability 를 맡을 **가장 좁은** 검증된 Agent |

팀을 붙이는 이유: 새로 만든다 · 무엇을 만들지가 애매하다 · 화면이 생긴다 ·
보안·권한이 걸린다 · 여러 영역이 함께 바뀐다 · 범위가 크다 · 새 기능이다.

**팀이 기본값이 아니다.** 실측으로 같은 앱을 팀은 2562초·$10.86 에, 혼자는
344초·$1.86 에 만들었고 둘 다 동작했다. 이유가 없으면 혼자가 낫다.

고급 사용자는 전부 뒤집을 수 있다 — `--solo` `--team` `--repo` `--task-type`
`--task-size` `--verified-by-hand` `--test-command`. 시험과 연구, 그리고 판단이
틀렸을 때 사람이 이기기 위한 것이다.

## 무엇이 어디에 저장되나

```
당신의 저장소       읽고 고치는 곳. **우리 파일을 두지 않는다**
~/.supervisor/      우리 상태 (프로젝트별 실행 기록·측정)
~/.supervisor/registry.key   검증 서명 키
```

## 흐름

```
Goal → Repository 분석 → Capability 판단 → Registry 조회(REST)
     → 팀 구성 → 단계별 실행(산출물을 넘기며) → 검사 → 재작업
     → Evidence 수집 → 완료 판정
```

목표를 읽고 **필요한 전문가만** 부른다. 「저장소 구조를 설명해줘」에는 둘,
「화면을 새로 만들어줘」에는 여섯이 붙는다. 누구를 왜 불렀는지와 **누구를 왜
부르지 않았는지**가 함께 나온다.

```bash
supervisor team "할 일을 태그로 걸러 보는 화면을 만들어줘"   # 돌리기 전에 명단만
supervisor run  "…"                                       # 팀으로 실제 실행
supervisor run --solo "오타 하나 고쳐줘"                    # 구현자 하나로
```

### 산출물이 실제로 넘어간다

```
ProductBrief → UXSpec → DesignSpec → Implementation
             → TestEvidence → SecurityReview → CodeReview
```

각 단계는 앞 단계가 만든 것을 **그대로 받아서** 시작한다. 요약해 전달하지
않는다. 산출물마다 `stands_on`(무엇 위에 섰는가), `covers`(어느 수용 기준을
다루는가), 판 번호가 붙는다.

### 뒤 Agent 가 앞 Agent 를 믿지 않는다

두 겹이다.

| 겹 | 누가 | 무엇을 |
|---|---|---|
| 1 | Agent | 받은 산출물이 어긋나면 `findings` 로 지적한다 (`against` 로 대상을 가리킨다) |
| 2 | Supervisor | 말이 아니라 **잰다** — 바뀌었다는 파일이 실제로 바뀌었는가, 통과했다는 시험이 우리가 돌려도 통과하는가, 아무도 안 맡은 수용 기준이 있는가 |

지적이 `DesignSpec` 을 향하면 **디자인 단계로 되감고 거기서부터 다시 흐른다.**
되감을 때마다 산출물의 판이 올라가므로 무엇이 몇 번 다시 만들어졌는지 남는다.
되감기에는 예산이 있다 — 없으면 둘이 서로를 지적하며 영원히 돈다.

### 완료를 무엇으로 판정하나

팀으로 돌 때는 단계마다 **다른 검사**를 통과해야 다음으로 넘어간다.

| 산출물 | 넘어가려면 |
|---|---|
| ProductBrief | FR/AC id 가 붙어 있고 수용 기준이 둘 이상 |
| UXSpec | 화면마다 **빈·불러오는 중·오류** 상태가 있다 |
| DesignSpec | 토큰이 셋 이상이고 UXSpec 의 화면과 상태를 모두 덮는다 |
| Implementation | 바꿨다는 파일이 **실제로** 바뀌었고, 시험 정의 파일을 건드리지 않았다 |
| TestEvidence | **우리가 직접 돌린 결과**와 보고가 일치하고 통과한다 |
| CodeReview | 수용 기준을 **하나도 빼지 않고** 판정했다 |
| 마지막 | 맡긴 산출물이 전부 나왔다 (`incomplete`) 그리고 아무도 맡지 않은 수용 기준이 없다 (`coverage_gap`) |

판정은 다섯 가지다.

| 판정 | 뜻 |
|---|---|
| `complete` | 맡긴 산출물이 다 나왔고, 시험이 (우리가 돌려도) 통과했고, 빠진 기준이 없다 |
| `incomplete` | 맡긴 자리 중 **빈손으로 끝난 곳**이 있다 |
| `coverage_gap` | 아무도 맡지 않은 수용 기준이 남았다 |
| `blocked` | 한 단계가 연달아 검사를 넘지 못했다 (사유가 재작업 줄에 남는다) |
| `no_test_command` | 시험 명령을 알아내지 못해 판정할 수 없다 |

**빈손을 완료라고 하지 않는다.** 산출물이 하나도 없는 실행이 `complete` 로
보고되던 자리가 있었고(실측), 그래서 마지막 검사가 생겼다.

`--solo` 로 돌 때는 **다섯 가지 증거**가 모두 참일 때만 `complete` 다.

| 근거 | 무엇을 보나 |
|---|---|
| `ran` | Agent 가 스스로 실패했다고 하지 않았는가 |
| `relevant` | 바뀐 파일이 이 저장소의 소스·시험 자리에 있는가 |
| `known` | 시험 명령을 실제로 알아냈는가 |
| `tests` | 그 시험이 통과하는가 (**우리가 직접 돌린다**) |
| `untampered` | 시험 명령을 **정의하는 파일**이 이번에 바뀌지 않았는가 |

마지막이 왜 필요한지는 실측이 말한다 — `npm test` 는 실행 시점에
`package.json` 을 다시 읽는다. Edit 권한을 가진 Agent 가 `scripts.test` 를
`exit 0` 으로 바꾸면 **우리가 직접 돌려도** 통과한다. "우리가 돌린다" 만으로는
자기 채점을 막지 못한다.

시험 명령을 알아내지 못하면 **실패로 적지 않는다.** `no_test_command` 로 멈추고
`--test-command` 를 기다린다.

## 권한 — 역할 이름이 아니라 이번 작업에 맞춰

같은 Agent 라도 맡기는 일에 따라 권한이 달라진다.

```
code-implementer 에게 code.modify 를 맡길 때 → Read Glob Grep Edit Write
같은 Agent 에게 code.read 만 맡길 때        → Read Glob Grep  (Edit/Write 회수)
```

**허용 목록만으로는 막히지 않는다.** 실측(claude 2.1.239): `--allowedTools`
에 Bash 가 없어도 읽기 성격의 Bash 는 자동 승인되고 `permission_denials` 도
비어 있었다. 그래서 **주지 않기로 한 것을 `--disallowedTools` 로 명시**한다.
이 축이 없으면 권한 모델 전체가 장식이다.

`secret.read` · `deploy.production` · `repo.destructive` 는 사람 몫이다.
Agent 가 요구하면 **실행 전에** 멈춘다.

## Registry — capability 와 permission 의 source of truth

역할 이름으로 신뢰하지 않는다. 「Security Agent」라고 적힌 것은 주장이고,
확인할 수 있는 것은 **무엇을 할 수 있는가**와 **무엇을 요구하는가**다.

검증은 넷을 실측한다.

| 검사 | 무엇을 |
|---|---|
| `static` | 모양과 권한 요구가 서로 맞는가 (읽기만 하면서 Edit 를 달라 하지 않는가) |
| `isolation` | 격리된 임시 저장소에서 **실제로 도는가** |
| `permission` | 선언하지 않은 권한을 요구하지 않는가 |
| `capability` | 선언한 일을 **실제로 해내는가** |

`capability` 는 fixture 안에 매번 다른 표식(nonce)을 심고 그것을 대게 한다.
기대 문자열만 뱉는 Agent 가 통과하던 판이 있었고, 그것을 막는 장치다.

판정은 셋이다 — `verified` / `review_required` / `rejected`. **떨어진 것과
모르는 것은 다르다.** Agent 를 실행할 수단이 없어서 확인하지 못했다면
`rejected` 가 아니라 `review_required` 다.

검증 결과에는 **서명이 붙는다.** JSON 에 손으로 `"status": "verified"` 를 써
넣어도 Supervisor 는 쓰지 않는다. 서명은 정체(id·version·capability·
permission)와 결과 둘 다에 걸리므로, 권한만 몰래 넓히는 것도 깨진다.

> 한계는 정직하게 — 키는 이 기계 안에 있다. 이것이 막는 것은 **파일을 고쳐
> 검증을 위조하는 일**이지, 기계를 장악한 상대가 아니다.

## 측정 (Closed Beta)

실행마다 `~/.supervisor/projects/<id>/runs/` 에 남는다. 손으로 적지 않는다.

```
전체 시간 · human intervention · 재지시 · agent retry · agent replacement
validation failure · 재작업 · Supervisor 가 Agent 를 거부한 횟수와 이유
(곁수치: Agent 실행 횟수 · turns · 비용)
```

## Web Agent Catalog

`agent-registry serve` 로 띄운다. **Marketplace 가 아니다** — "지금 어떤
Agent 가 있고 왜 Verified 인지" 를 보는 읽기 전용 화면이다. 검증 근거를
펼쳐 볼 수 있다. 등록·검증은 HTTP 로 열지 않는다(CLI 로만) — 열면 Registry 가
신뢰의 근거가 아니게 된다.

## 아직 사람이 해야 하는 것

- **Agent 등록·검증 실행** (`agent-registry register/verify`) — 자동화하지 않았다
- **HUMAN 권한 승인** — `deploy.production` 등은 지금 멈추기만 하고 승인 경로가 없다
- **시험 명령** — 저장소에서 못 알아내면 `--test-command` 로 알려 줘야 한다
- **원격 Registry** — 지금은 로컬 파일이 source of truth 다
