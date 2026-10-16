# Main Brain MCP — 어느 AI 든 같은 브레인

`python -m company knowledge mcp` 는 Knowledge Gateway 를 stdio MCP 서버로 연다.
어느 클라이언트가 붙든 **같은 Vault, 같은 검증, 같은 lifecycle** 이다. 설계와
권한은 `knowledge/mcp.py` docstring 이 원본이다.

| 도구 | 하는 일 | 쓰기 |
|---|---|---|
| `brain_working_set` | 작업 한 문장 → 관련 canonical note + Experience 몇 장 | 재사용 기록만 |
| `brain_search` `brain_read` | 검색 · 읽기 (superseded 제외) | 없음 |
| `brain_candidates` `brain_learned` `brain_status` | 승인 대기 · 학습 리포트 · 상태 | 없음 |
| `brain_propose_lesson` | 교훈 제안 → harvest 와 같은 5축 판정 → 후보 | 후보까지만 |
| `brain_propose_note` | note 제안 (new/update/correction/link/synthesis) | 후보까지만 |
| `brain_mark_reuse` | 실제로 참조함(REFERENCED) · 반박됨(CONTRADICTED) | 재사용 기록만 |

승격·거부·대체 도구는 **없다.** 어떤 AI 도 MCP 로 직접 승격하지 못한다.
제안된 교훈은 자율 루프가 다른 AI 의 독립 검토와 24시간 대기를 거쳐 자동
승격하고, 보안 경계·대체 교훈·일반 note 는 사람이 승인한다 (`LEARNING.md`
「자율 성장」). `brain_mark_reuse` 가 신뢰 단계를 움직이는 피드백이다.

## 서버 안 (이 저장소)

Codex — `~/.codex/config.toml` (등록됨):

```toml
[mcp_servers.brain]
command = "/usr/bin/python3.12"
args = ["-m", "company", "knowledge", "--root", "/srv/ai-company/repo", "mcp"]
env = { PYTHONPATH = "/srv/ai-company/repo" }
```

Claude Code — 사람이 한 번 실행한다:

```bash
claude mcp add --scope user brain \
  --env PYTHONPATH=/srv/ai-company/repo -- \
  /usr/bin/python3.12 -m company knowledge --root /srv/ai-company/repo mcp
```

## PC (Windows · Mac) — SSH 위의 stdio

새 포트를 열지 않는다. Tailscale 안의 SSH 로 서버에서 같은 프로세스를 띄운다.
**키 기반 SSH 가 먼저 돼야 한다** — MCP 클라이언트는 비밀번호를 입력할 수 없다.

```
ssh aicompany@aiworker "cd /srv/ai-company/repo && /usr/bin/python3.12 -m company knowledge mcp"
```

Claude Desktop (`claude_desktop_config.json`) · Cursor (`.cursor/mcp.json`):

```json
{
  "mcpServers": {
    "brain": {
      "command": "ssh",
      "args": ["-T", "-o", "BatchMode=yes", "aicompany@aiworker",
               "cd /srv/ai-company/repo && /usr/bin/python3.12 -m company knowledge mcp"]
    }
  }
}
```

PC 의 Codex (`~/.codex/config.toml`):

```toml
[mcp_servers.brain]
command = "ssh"
args = ["-T", "-o", "BatchMode=yes", "aicompany@aiworker",
        "cd /srv/ai-company/repo && /usr/bin/python3.12 -m company knowledge mcp"]
```

## 닿지 않는 곳

claude.ai 웹·모바일의 원격 커넥터는 **공개 인터넷 HTTPS** 로 서버에 닿아야 한다.
Web Control Plane 과 같은 원칙(tailnet 전용, 공개 포트 없음)을 지키므로 지금은
연결하지 않는다. 필요해지면 인증 · 범위 · 노출을 따로 설계한다.

## 누가 썼는가

`clientInfo.name` 에 claude/codex 가 있으면 그 provider, 아니면 `external` 로
기록되고 writer 는 `mcp:<client>` 다. 신원 증명이 아니라 기록이다 — 권한은
이름과 무관하게 같다.
