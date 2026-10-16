# Second Brain — Operations

명령과 절차만 담는다. 왜 그렇게 설계했는지는 `ARCHITECTURE.md`,
계약은 `SCHEMA.md`, 동시성은 `CONCURRENCY.md`, 장애는 `FAILURE-MODES.md`.
Harvest · Typed Experience · Working Set · 성장 지표는 `LEARNING.md`.
다른 AI·다른 기기에서 브레인을 쓰는 MCP 연결은 `MCP.md`.

---

## 1. 설정

| 환경변수 | 뜻 | 기본 |
|---|---|---|
| `AI_COMPANY_BRAIN` | Vault 경로 | `<repo>/../brain` = `/srv/ai-company/brain` |
| `AI_COMPANY_BRAIN_DISABLED` | `1` 이면 계층을 끈다 | 꺼져 있지 않음 |
| `AI_COMPANY_PROVIDER` | 기록에 남는 provider (`codex`/`claude`/`human`) | `codex` |
| `AI_COMPANY_WRITER` | 기록에 남는 작성자 | provider 이름 |

새 config framework 를 만들지 않았다 — `supervisor/workspace.py:state_home()`
이 쓰는 환경변수 override 와 같은 방식이다.

---

## 2. 첫 설치

```bash
python -m company knowledge init
python -m company knowledge status
```

`init` 은 되풀이해도 안전하다 (idempotent). 이미 있는 파일은 내용이 같으면
건드리지 않고, `wiki/concepts/overview.md` 가 없으면 스스로 다시 만든다.

---

## 3. 읽기

```bash
python -m company knowledge status
python -m company knowledge search "provider independence" [--limit 8] [--type decision]
python -m company knowledge read decision-codex-first [--section "## Decision"]
python -m company knowledge related decision-codex-first
python -m company knowledge index
python -m company knowledge revisions decision-codex-first
python -m company knowledge sources
python -m company knowledge evidence [--limit 50]
```

`read` 는 `version` 과 `content_hash` 를 함께 준다. **쓰기 전에 반드시 읽는다**
— 그 두 값이 낙관적 동시성의 전제다.

`evidence` 는 읽기 전용이다. `evidence:<id>` provenance 를 적으려면 어떤
Evidence 가 있는지 알아야 하고, agent 는 상태 DB 를 직접 열 수 없다.

---

## 4. 쓰기 — 네 단계

```bash
# 1. 최신 version / hash
python -m company knowledge read <note-id>

# 2. 후보 제출 (base 를 그대로 되돌린다)
python -m company knowledge propose \
    --file /tmp/후보.md \
    --reason "왜 이 변경이 필요한가" \
    --kind update \
    --base-version 8 --base-hash abc123…

# 3. 결정론적 검증
python -m company knowledge validate <candidate-id>

# 4. 승격
python -m company knowledge promote <candidate-id>
```

`--kind` 는 `new` `update` `correction` `link` `synthesis` `supersede`
`archive` `source-summary` 중 하나다.

### 충돌 후 재시도

```bash
python -m company knowledge read <note-id>          # 최신을 읽는다
python -m company knowledge update-candidate <candidate-id> \
    --file /tmp/후보-수정.md \
    --base-version <새 version> --base-hash <새 hash>
python -m company knowledge promote <candidate-id>
```

의도를 **다시 평가한 뒤** 제출한다. 상대의 변경 위에 자기 것을 얹는 것이
아니라, 둘 다 살려야 할 내용인지 판단하는 단계다.

### 관계와 대체

```bash
python -m company knowledge link <note-id> <target-note-id> [--reason "..."]
python -m company knowledge supersede <old-note> --by <new-note> --reason "..."
python -m company knowledge reject <candidate-id> --reason "..."
```

`link` 도 내용 변경이므로 candidate 를 지난다. `supersede` 는 page 를 지우지
않고 `status: superseded` 로 표시하며 `## Superseded Claims` 를 붙인다.

### 모순을 명시하고 승격하기

```bash
python -m company knowledge promote <candidate-id> --accept-conflict
```

후보에 `## Contradictions` / `## Competing Interpretations` /
`## Superseded Claims` 중 하나가 있을 때만 허용된다. 통과해도
`KNOWLEDGE_CONFLICT` 기록은 남는다 — 통과가 해소는 아니다.

---

## 5. Ingest

```bash
cp <파일> /srv/ai-company/brain/raw/inbox/
python -m company knowledge ingest-inbox
```

또는 한 건씩:

```bash
python -m company knowledge ingest <경로> \
    [--origin "어디서 왔는가"] [--task-id 42] \
    [--classification internal] [--no-auto-promote]
```

`raw/inbox/` 에 둔 파일은 ingest 후 사라진다 (원본은
`raw/sources/<source_id>__<name>` 에 `0444` 로 남는다). 다른 경로의 파일은
복사만 하고 원본을 지우지 않는다.

`--no-auto-promote` 를 주면 후보만 만들고 멈춘다. 사람이 `validate` 와
`promote` 를 직접 한다.

사용자가 직접 남기고 싶은 생각은 `raw/inbox/human-notes/` 에 파일로 둔다 —
ingest 대상 Source 로 처리된다.

---

## 6. Query

```bash
python -m company knowledge query "HIGH risk 와 Claude 호출 조건" \
    [--limit 5] [--verify-sources] [--budget 12000]
```

돌려주는 것은 **retrieval plan** 이다 — 답이 아니다. `route` 가 실제로 무엇을
어떤 순서로 봤는지 담고(`["index","wiki"]` 또는 `["index","wiki","source"]`),
`writeback_hint` 가 이 조합이 저장할 가치가 있는지 판정한다.

`writeback_hint.suggest == true` 이면 `propose --kind synthesis` 로 후보를
만든다. 일회성 질문은 저장하지 않는다.

---

## 7. Lint

```bash
python -m company knowledge lint [--save]
python -m company knowledge lint --axis links --axis provenance
python -m company knowledge lint --note decision-codex-first
python -m company knowledge conflicts [--status OPEN|RESOLVED]
```

열 축이다.

```
links  index  provenance  schema  contradictions  stale  duplicates
external  gaps  sync
```

`sync` 는 전송 계층이 Vault 에 남긴 것을 본다 — Syncthing 충돌 사본과,
다른 장치가 만들어 동기화됐지만 ledger 에 없는 `wiki/*.md`. `--note` 로
대상을 좁힌 lint 에서는 건너뛴다 (Vault 전체를 훑는 축이기 때문이다).

`--save` 는 `_system/lint/<날짜>-lint.json` 에 report 를 남긴다.
lint 는 **Vault 를 고치지 않는다** — 보고만 한다.

종료 코드 1 은 `severity=error` 가 있다는 뜻이다.

### 충돌 queue 닫기

```bash
python -m company knowledge recheck-conflicts
python -m company knowledge resolve <conflict-id> --reason "..."
```

`recheck-conflicts` 는 열린 충돌을 **현재 내용에 대해 다시 판정**해서
재현되지 않는 것만 닫는다. 재현되는 것은 건드리지 않는다.

- `WRITE_CONFLICT` — 기록된 base 보다 note 가 앞서 있으면 지나간 경합이다
- `EXTERNAL_EDIT_DETECTED` — 디스크 hash 가 ledger 와 같아졌으면 닫는다
- `DUPLICATE_PAGE` — 겹침이 임계값 아래로 내려갔으면 닫는다
- `KNOWLEDGE_CONFLICT` — 모순 탐지를 다시 돌려 사라졌으면 닫는다

닫는 것은 **report** 이고 지식이 아니다. note 내용은 건드리지 않는다.
판정이 애매하면 `resolve` 로 사람이 이유를 적고 닫는다 — 해소할 수 없는
queue 는 queue 가 아니다.

탐지기를 고친 직후에는 `recheck-conflicts` 를 한 번 돌린다. 실측으로 초기
seed 때 옛 탐지기가 남긴 30건이 그렇게 닫혔다.

---

## 8. 외부 편집 회복

사람이 Obsidian Desktop 에서 canonical page 를 고쳤을 때:

```bash
python -m company knowledge lint --axis external     # 어느 note 인지 본다
python -m company knowledge reconcile <note-id>      # 새 revision 으로 받는다
```

`reconcile` 은 디스크 내용을 채택하고 `writer='human'` 으로 revision 을 남긴다.
그 반대(ledger 로 디스크를 덮어쓰기)는 하지 않는다.

---

## 9. 복구

```bash
python -m company knowledge reindex                # index.md 재생성
python -m company knowledge reindex --from-vault   # ledger 를 Vault 에서 재구성
```

`--from-vault` 는 ledger 를 잃었을 때 쓴다. version 은 1 로 시작하고
revision 은 `rebuild` 한 줄이다 — **이력을 복원한다고 주장하지 않는다.**

---

## 10. Context 확인

```bash
python -m company knowledge context "provider routing" [--budget 6000]
```

HOT/WARM/COLD 배치와 계측(`knowledge_pages_scanned` ·
`knowledge_pages_selected` · `knowledge_context_bytes`)을 보여 준다.
`python -m context_efficiency plan` 은 그대로이고 Knowledge 를 넣지 않는다 —
Knowledge 는 optional 이고 호출자가 명시해야 한다.

---

## 11. tmux

기존 세션 이름은 `company` 이고 window 0-2 가 이미 있다. **깨지 않고 더한다.**

```
tmux: company

0  bash              (기존)
1  codex-worker      (기존)
2  claude-review     (기존)
3  knowledge         ← 추가
4  obsidian-sync     ← 추가 (이름만 남았다, 아래 참조)
```

```bash
tmux new-window -t company:3 -n knowledge -c /srv/ai-company/repo
tmux new-window -t company:4 -n obsidian-sync -c /srv/ai-company/brain
```

`§51` 의 초기안은 세션 이름을 `ai-company` 로 적었지만 실제 세션은 `company` 다.
실제 것을 따른다.

### window 4 는 이제 sync 를 돌리지 않는다

전송 계층이 Syncthing 으로 바뀌면서 **sync 는 tmux 가 아니라 systemd user
service 가 돌린다.** window 4 는 상태를 들여다보는 자리로만 남는다:

```bash
systemctl --user status syncthing.service
journalctl --user -u syncthing.service -f
```

tmux 에 장기 실행 프로세스를 매달아 두면 세션이 죽을 때 같이 죽는다. 그것이
§6 이 systemd 를 지정한 이유다.

---

## 12. Syncthing — 무료 전송 계층

유료 Obsidian Sync 를 쓰지 않는다. Vault 를 서버와 Windows 사이에서 나르는
일만 Syncthing 이 맡는다.

```
        AI COMPANY
             │
     Knowledge Gateway          ← canonical 판정은 전부 여기
             │
   /srv/ai-company/brain
             │
         Syncthing              ← 파일을 나르기만 한다
             │
     Windows Brain Folder
             │
          Obsidian
```

**Syncthing 은 다음에 관여하지 않는다**: Task · Evidence · Gate · Authority ·
Checkpoint · Provider routing · Knowledge validation · Knowledge conflict 판정.
파일이 도착했다는 사실은 그 내용을 canonical 로 만들지 않는다.

### 12.1 서버 설치 — root 없이

이 서버는 `sudo` 에 암호가 필요하다. 그래서 apt 패키지와
`syncthing@USER.service`(둘 다 root 필요) 대신 **사용자 수준**으로 설치했다.
`aicompany` 는 이미 `Linger=yes` 라서 로그인 없이도 부팅 시 자동 시작된다.

```bash
# 공식 release, 체크섬 검증
cd /tmp && curl -fsSLO https://github.com/syncthing/syncthing/releases/download/v2.1.5/syncthing-linux-amd64-v2.1.5.tar.gz
curl -fsSLO https://github.com/syncthing/syncthing/releases/download/v2.1.5/sha256sum.txt.asc
grep 'syncthing-linux-amd64-v2.1.5.tar.gz$' sha256sum.txt.asc | sha256sum -c -
tar xzf syncthing-linux-amd64-v2.1.5.tar.gz
install -m 0755 syncthing-linux-amd64-v2.1.5/syncthing ~/.local/bin/syncthing

# 신원 생성 (기본 folder 를 만들지 않는다)
syncthing generate

# 공식 user unit — ExecStart 경로만 바꿨다
#   원본: https://github.com/syncthing/syncthing/raw/main/etc/linux-systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now syncthing.service
```

확인:

```bash
systemctl --user is-enabled syncthing.service   # enabled
systemctl --user is-active  syncthing.service   # active
ss -ltn | grep 8384                             # 127.0.0.1:8384 만
```

`loginctl enable-linger aicompany` 는 **이미 되어 있어서 실행하지 않았다.**
다른 기계에 옮길 때는 그 한 줄만 root 가 필요하다.

### 12.2 GUI 는 절대 외부에 열지 않는다

기본값이 `127.0.0.1:8384` 이고 그대로 둔다. 서버에서 GUI 를 보려면 SSH 터널을
쓴다.

```bash
ssh -L 8384:127.0.0.1:8384 <server>
# 로컬 브라우저에서 http://127.0.0.1:8384
```

GUI 에 별도 암호를 걸지 않았다. 접근 경계는 SSH 다 — loopback 에 묶여 있으므로
서버에 로그인할 수 있는 사람만 닿는다. 그 경계를 더 좁히고 싶으면:

```bash
syncthing cli config gui user set <name>
syncthing cli config gui password set <password>
```

### 12.3 폴더 구성

```
Folder ID     ai-company-brain
Label         AI Company Brain
Path          /srv/ai-company/brain
Type          Send & Receive          (§11 — Windows 에서도 raw/inbox 에 쓸 수 있어야 한다)
Versioning    Staggered, maxAge 365일
ignorePerms   true
fsWatcher     true (즉시 감지), rescan 3600s (안전망)
```

`ignorePerms=true` 인 이유가 중요하다. ingest 된 raw source 는 `0444` 로
**의도적으로** 잠겨 있다 (§19 immutability). Windows 는 Unix 권한이 없으므로
권한을 동기화하게 두면 그 표식이 `0644` 로 풀릴 수 있다. 권한을 무시하면
서버가 자기 권한을 유지한다.

### 12.4 `.stignore`

원본은 `docs/second-brain/syncthing/stignore` 다. Syncthing 은 `.stignore` 를
**동기화하지 않으므로** 두 장치에 각각 두어야 하고, 원본을 저장소에 두지
않으면 규칙이 조용히 갈라진다.

```bash
cp docs/second-brain/syncthing/stignore /srv/ai-company/brain/.stignore
```

무엇을 빼고 무엇을 빼지 않는지는 그 파일의 주석에 있다. 요약:

- 뺀다: `.obsidian/` `.trash/` · OS/편집기 찌꺼기 · Syncthing 자기 파일
- **빼지 않는다**: `raw/` `wiki/` `_system/` `index.md` `log.md` `overview.md`

Vault 감사 결과 **Vault 안에 runtime state 가 하나도 없다** — knowledge ledger
는 저장소의 상태 DB 에 있다. 그래서 §8 이 걱정한 SQLite·lock·pid·socket 제외
규칙이 필요 없었다.

### 12.5 Windows 연결 — 사용자가 해야 하는 부분

서버 정보:

```
Device ID     IJIWC43-E67G4NK-3T7HMBX-BTM4CB6-BTNSMOJ-7KY42UW-YKHKQZG-IPEJFAW
Folder ID     ai-company-brain
Folder Label  AI Company Brain
Sync port     22000 (TCP+UDP)
```

Windows 에서:

1. https://syncthing.net/downloads/ 에서 Windows 판 설치
   (SyncTrayzor 같은 래퍼도 무방하다)
2. **Add Remote Device** → 위 Device ID 입력
3. 서버 GUI(SSH 터널)에서 들어온 연결 요청을 승인
4. **Add Folder** →
   - Folder ID 는 반드시 `ai-company-brain` (라벨이 아니라 ID 가 맞아야 한다)
   - 로컬 경로는 **비어 있는 새 디렉터리**로 지정
     (예: `C:\Users\<you>\Documents\AI-Company-Brain`)
   - Folder Type: **Send & Receive**
5. Vault 루트에 `.stignore` 를 만들고
   `docs/second-brain/syncthing/stignore` 내용을 복사
6. 초기 동기화가 **끝난 뒤에** Obsidian 에서
   *Open folder as vault* 로 그 디렉터리를 연다

초기 동기화 중에는 파일을 건드리지 않는다 (§18). 서버가 authoritative
dataset 이고 Windows 는 빈 디렉터리에서 시작한다.

### 12.6 초기 동기화 검증

```bash
# 서버 쪽 기대값
find /srv/ai-company/brain -type f -not -path '*/.st*' | wc -l
python -m company knowledge index | python -c "import json,sys;print(json.load(sys.stdin)['count'])"
sha256sum /srv/ai-company/brain/wiki/index.md
```

Windows 쪽에서 같은 파일 수와 `index.md` 해시가 나오는지 본다.
knowledge ledger 와 runtime data 까지 같을 필요는 없다 — 그것은 서버에만 있다.

Obsidian 에서 확인: `index.md` 가 열리는가 · wikilink 가 동작하는가 ·
graph view 가 그려지는가 · `_system/WIKI_SCHEMA.md` 가 읽히는가.

### 12.7 왕복 시험

```bash
# A. 서버 → Windows : Gateway 로 note 를 만들고 Obsidian 에서 보이는지
python -m company knowledge propose --file <후보.md> --reason "..." --kind new --base-version 0
python -m company knowledge promote <candidate-id>

# B. Windows → 서버 : Obsidian 에서 raw/inbox/ 에 파일을 만들고
ls /srv/ai-company/brain/raw/inbox/
python -m company knowledge ingest-inbox
```

B 는 **canonical wiki 를 직접 고치는 것보다 먼저** 한다. `raw/inbox/` 가
사람 입력의 정상 경로다.

### 12.8 외부 편집과 충돌

Windows 에서 canonical page 를 직접 고치는 것은 허용되지만 canonical 이
**되지는 않는다**. Gateway 는 디스크 해시가 ledger 와 다른 것을 보고
`EXTERNAL_EDIT_DETECTED` 를 내고 provider 의 쓰기를 거부한다.

```bash
python -m company knowledge lint --axis external
python -m company knowledge reconcile <note-id>     # 사람 편집을 새 revision 으로
```

두 장치가 같은 파일을 동시에 고치면 Syncthing 이 원본을 덮어쓰지 않고
충돌 사본을 남긴다:

```
<name>.sync-conflict-<date>-<time>-<device>.md
```

**그 파일을 지우지 않는다.** 사람이 쓴 내용이 그 안에 있다. `sync` lint 축이
찾아 준다:

```bash
python -m company knowledge lint --axis sync
```

복구 절차:

1. 충돌 사본과 원본을 **둘 다 읽는다**
2. 남길 내용을 정해 하나로 합친다
3. 합친 내용을 Gateway 로 commit 한다
   (`read` → `propose --base-version/--base-hash` → `promote`)
4. 그 다음에 충돌 사본을 지운다

`sync` 축은 다른 장치가 만든, ledger 에 없는 `wiki/*.md` 도 경고로 올린다 —
Gateway 를 지나지 않았으므로 canonical 이 아니다.

### 12.9 두 계층의 책임

```
Codex ↔ Claude 충돌          → Knowledge Gateway
                               version · base_hash · revision · WRITE_CONFLICT
                               · semantic conflict

서버 ↔ Windows 파일 충돌      → Syncthing 충돌 사본 + external edit reconcile
```

섞지 않는다. Syncthing versioning(`.stversions/`)은 Gateway 의 revision
ledger 를 **대체하지 않는다** — 추가 안전망일 뿐이다.

### 12.10 Obsidian Sync 는 쓰지 않는다

`ob` 바이너리는 설치된 채 남아 있지만 **inactive** 다 (`ob sync-list-local` →
`No vaults configured`). 같은 Vault 에 Obsidian Sync 와 Syncthing 을 동시에
쓰지 않는다. `ob login` · `ob sync` · `ob sync --continuous` 를 실행하지 않는다.

### 12.11 서비스 복구

```bash
systemctl --user status  syncthing.service
systemctl --user restart syncthing.service
journalctl --user -u syncthing.service -n 100 --no-pager
```

Syncthing 이 멈춰 있는 동안 Gateway 가 쓴 변경은 **잃지 않는다.** 재시작하면
rescan 이 밀린 변경을 집어 간다 (실측: 정지 상태에서 commit 한 note 가 재시작
뒤 자동으로 색인됐다).

---

## 13. Baseline (Phase 0 freeze)

작업 시작 시점:

```
branch          feature/context-efficiency
HEAD            ff3dd596b5b8f2d1996a906965ea02c2642c2a5c
company_session cs_1ee926f7be5b444f88a0bc8ab9e35f35
state_version   112        (사용자가 적어 준 106 보다 진행돼 있었다)
checkpoint      cp_cd620da6dc2248aeb835ef6c1e971eca
                phase TRASH_TO_TREASURE_COMPETITIVE_EXTRACTION_PARTIAL_PRE_SHOVE_HUMAN_GATE
evidence        ev_19bdf19d61574325ad13ef2d48f4c257  (VERIFIED, codex-root)
worktree        dirty (기존 상태 — 정리하지 않았다)
```

과거 commit 으로 rollback 하지 않았다. 실제 HEAD 는 사용자가 적어 준 것과
같았지만 `state_version` 은 112 로 더 진행돼 있었다.

테스트 baseline 은 `docs/second-brain/ARCHITECTURE-AUDIT.md` 가 아니라 이
문서에 숫자로 남긴다 — 작업 종료 시점의 실측과 함께 최종 보고에 적는다.
