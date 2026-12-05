# Voruvi

**새 PC에서 개발을 이어갈 때**는 [인수인계 및 현재 상태](docs/development/VORUVI_HANDOFF.md)부터
읽으세요. 실제 코드의 실행 경로와 실습은 [개발 학습 가이드](docs/development/VORUVI_IMPLEMENTATION_GUIDE.md)에
있습니다.

Voruvi is evolving toward a **personal AI workspace** for tasks, files, check results and reusable knowledge. See the [product direction and development scope](docs/development/PERSONAL_AI_WORKSPACE.md). The public preview remains the Windows developer-oriented baseline below.

A free desktop workspace for running and managing your installed official Codex
and Claude Code, checking changes, and keeping useful project knowledge between
conversations. Sign in through each tool's own official flow; Voruvi does not
collect or broker your AI credentials.

Describe a task, follow its progress, review the result, and continue in the same
conversation. Voruvi separates an AI's response from the checks that actually ran.
A finished response does not automatically mean the work passed inspection.

The interface defaults to English and supports Korean. The current desktop package
targets Windows. This monorepo also contains the underlying Python control plane
and earlier experiments; those are not separate released products.

## Current features

| Area | What it provides |
| --- | --- |
| Conversations | Codex/Claude Code conversations with follow-up work and folded agent activity |
| Project access | One project execution scope, retaining existing approvals for risky actions |
| Work and checks | Final answers, actual command/review outcomes, evidence, and unverified limitations |
| Files | Changed-file review, bounded UTF-8 editing, external-edit comparison, explicit save |
| Check terminal | Run/stop approved task checks and inspect current or historical output; no unrestricted shell |
| My Knowledge | Project knowledge and graph navigation with source references; Obsidian is optional |
| Reuse | Saved verified methods and bounded schedules, subject to fresh evidence and current permissions |
| Recovery | Durable conversations/task state; uncertain interrupted work is not silently dispatched again |

Personal features are free. Voruvi does not include an AI subscription or API
credit. Your provider's authentication, supported connection methods, limits,
terms, and separate charges still apply.

## Start here

- [Windows QA baseline and release checks](docs/development/PUBLIC_RELEASE_VALIDATION.md)
- [Current readiness and what sign-in does and does not provide](docs/development/CURRENT_READINESS.md)
- [Desktop first use, tests, and build guide](desktop/README.md)
- [Documentation index](docs/README.md)
- [Repository instructions for development](AGENTS.md)
- [Source-history and operational boundaries](SNAPSHOT_NOTICE.md)

The source repository is private. The [unsigned Windows preview](https://github.com/hyeongdongE/voruvi-downloads/releases/tag/v0.4.1-beta.47.7)
is available from the separate public downloads repository. Use a separate
development folder/profile for QA and preserve the installed app.

## Repository layout

```text
desktop/              Electron app, local runtime, renderer, desktop tests
desktop_engine/       Private Python engine and desktop persistence contracts
company/              Company coordination and command entry points
company_session/      Canonical logical-session interfaces
harness/              Deterministic execution, evidence, and gate infrastructure
supervisor/           Supervisor commands and provider adapters
registry/             Agent definitions and selection
knowledge/            Knowledge storage and retrieval contracts
personal_tools/       Structured personal-tool experiments
tests/                Python and control-plane/browser regression tests
tools/                Repository maintenance and development utilities
docs/                 Current plans, architecture, operations, historical records
```

Other Python packages support these systems. Their import paths are retained for
compatibility. The marketing website lives in a separate repository.

## Development checks

Python source requires Python 3.10 or later. The Windows package embeds the
separately pinned runtime described in the desktop guide.

```powershell
# Repository root: focused packaging-contract tests, without provider calls
python -m unittest tests.test_desktop_bundle -v

# Desktop source tests, after installing the locked development dependencies
Set-Location desktop
npm ci --no-audit --no-fund
npm test
```

Browser cases need Playwright and compatible Chromium; icon reproduction needs
Sharp. Set `PLAYWRIGHT_MODULE` if Playwright is not locally resolvable, and set
`ICON_SHARP_MODULE` to enable icon reproduction. See the [test guide](desktop/README.md#tests)
before interpreting missing-dependency skips as coverage. Fixtures do not prove
actual AI quality or installation/upgrade acceptance.

`pip install -e .` does not install every monorepo component: the existing Python
distribution intentionally packages only a subset.

## Safety and current limits

- Local AI execution can transmit approved information to the selected provider.
  A desktop interface does not make provider inference offline.
- Preserve access, approval, evidence, and recovery gates. A test or Git push does
  not approve an operational task or public deployment.
- File editing uses bounded paths and explicit save tickets; changes on disk must
  be resolved before saving. Private recovery copies stay outside project Git.
- Independent execution/update handover is opt-in and guarded, not a general
  automatic installer updater.
- The original canonical operational database and trust state are not included.
  Do not copy production data or invent a passed gate to initialize local state.
- Personal-software/tool-factory experiments remain in source but are not the
  default product. Organization billing, SSO, enterprise policy, managed credits,
  and public remote access are not claimed as shipped.

## File and data hygiene

Commit reviewed source, lockfiles, tests, assets, and development documents.
Dependencies, embedded runtimes, build output, raw test captures, credentials,
local profiles, SQLite databases, and private knowledge stay outside Git. Root
and desktop `.gitignore` files encode these boundaries.

Retained old test transcripts belong under `docs/evaluation/history/` and are
labelled historical. Fresh reports should identify the command, source revision,
date, and evidence location. Old counts are not current results.
