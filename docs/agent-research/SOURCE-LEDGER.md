# SOURCE LEDGER — 외부 조사 출처와 라이선스

**규칙.** 여기 적히지 않은 출처는 참고하지 않은 것이다. `usage_method` 가
`UNKNOWN` 인 것은 **코드·프롬프트·패키지를 재사용하지 않는다.**

`usage_method` 뜻:
- `OBSERVED` — 공개된 동작을 관찰만 했다. 우리 구현에 영향 없음
- `INSPIRED` — 공개 동작을 **요구사항으로 환원**한 뒤 독립 구현했다
- `ADAPTED` — 개념 구조를 가져와 우리 맥락에 맞게 다시 썼다 (코드 복사 아님)
- `REUSED` — 코드/텍스트를 실제로 가져왔다. **현재 없음**

조사일: 2026-09-16 (accessed_at 공통)

## 1. Coding / Autonomous SWE agents

| id | 이름 | URL | license | 소유자 | 상업사용 | copyleft | usage |
|---|---|---|---|---|---|---|---|
| S-01 | SWE-agent | swe-agent.com/latest/background/aci/ | MIT | J. Yang 외 | 가능 | 없음 | INSPIRED |
| S-02 | OpenHands | docs.openhands.dev/usage/architecture/backend | MIT | OpenHands contributors | 가능 | 없음 | INSPIRED |
| S-03 | Aider | aider.chat/docs/usage/lint-test.html | Apache-2.0 | Aider-AI | 가능 | 없음 | INSPIRED |
| S-04 | Continue.dev | docs.continue.dev/cli/tool-permissions | Apache-2.0 | Continue | 가능 | 없음 | INSPIRED |
| S-05 | GitHub Copilot coding agent | docs.github.com/en/copilot/concepts/agents/coding-agent | proprietary | GitHub | — | — | OBSERVED |
| S-06 | Cursor | cursor.com/docs/agent/run-modes | proprietary | Anysphere | — | — | OBSERVED |
| S-07 | Google Jules | jules.google/docs | proprietary | Google | — | — | OBSERVED |
| S-08 | Devin | docs.devin.ai/get-started/devin-intro | proprietary | Cognition | — | — | OBSERVED |
| S-09 | Kiro (ex Amazon Q Dev) | kiro.dev/docs/permissions/ | proprietary | AWS | — | — | OBSERVED |

## 2. Orchestration / multi-agent frameworks

| id | 이름 | URL | license | 소유자 | 상업사용 | copyleft | usage |
|---|---|---|---|---|---|---|---|
| S-10 | AutoGen | microsoft.github.io/autogen/stable/ | MIT (code) / CC-BY-4.0 (docs) | Microsoft | 가능 | 없음 | OBSERVED |
| S-11 | LangGraph | docs.langchain.com/oss/python/langgraph/graph-api | MIT | LangChain, Inc. | 가능 | 없음 | INSPIRED |
| S-12 | CrewAI | docs.crewai.com/en/concepts/crews | MIT | crewAI, Inc. | 가능 | 없음 | INSPIRED |
| S-13 | MetaGPT | docs.deepwisdom.ai/main/en/guide/tutorials/multi_agent_101.html | MIT | Chenglin Wu | 가능 | 없음 | INSPIRED |
| S-14 | ChatDev | github.com/OpenBMB/ChatDev | Apache-2.0 | OpenBMB | 가능 | 없음 | INSPIRED |
| S-15 | Model Context Protocol | modelcontextprotocol.io/docs/learn/architecture | Apache-2.0 + MIT + CC-BY-4.0 혼합 | LF Projects | 가능 | 없음 | OBSERVED |
| S-16 | OpenAI Agents SDK | openai.github.io/openai-agents-python/handoffs/ | MIT | OpenAI | 가능 | 없음 | INSPIRED |
| S-17 | Claude Agent SDK | code.claude.com/docs/en/agent-sdk/permissions | MIT (SDK) / 제품은 Anthropic 상업약관 | Anthropic, PBC | 조건부 | 없음 | OBSERVED |
| S-18 | Semantic Kernel | learn.microsoft.com/semantic-kernel/frameworks/agent/ | MIT | Microsoft | 가능 | 없음 | OBSERVED |

## 5. Evaluation / benchmark / red-team

| id | 이름 | URL | license | usage |
|---|---|---|---|---|
| S-30 | SWE-bench | github.com/swe-bench/SWE-bench | MIT (dataset UNKNOWN) | OBSERVED |
| S-31 | SWE-Bench+ 비판 | arxiv.org/abs/2410.06992 | paper | INSPIRED |
| S-32 | SWE-bench 암기 실측 | arxiv.org/html/2512.10218v2 | paper | INSPIRED |
| S-33 | Terminal-Bench | github.com/harbor-framework/terminal-bench | Apache-2.0 | INSPIRED |
| S-34 | WebArena | arxiv.org/abs/2307.13854 | UNKNOWN | OBSERVED |
| S-35 | GAIA | arxiv.org/abs/2311.12983 | UNKNOWN | OBSERVED |
| S-36 | AgentBench | arxiv.org/abs/2308.03688 | paper CC BY 4.0 | OBSERVED |
| S-37 | τ-bench (pass^k) | arxiv.org/abs/2406.12045 | UNKNOWN | INSPIRED |
| S-38 | Aider polyglot | aider.chat/docs/leaderboards/ | UNKNOWN | INSPIRED |
| S-39 | Mutation testing (PIT) | pitest.org | 사이트 CC BY-NC-SA 3.0 | INSPIRED |
| S-40 | 등가 변이 문제 | arxiv.org/pdf/2404.09241 | paper | OBSERVED |
| S-41 | LLM-as-judge (MT-Bench) | arxiv.org/abs/2306.05685 | paper | INSPIRED |
| S-42 | LLM-judge 서베이 | arxiv.org/html/2411.15594v6 | paper | INSPIRED |
| S-43 | self-preference 편향 | arxiv.org/pdf/2410.21819 | paper | INSPIRED |
| S-44 | 오염 서베이 | arxiv.org/html/2502.14425v2 | paper | OBSERVED |
| S-45 | LiveCodeBench | arxiv.org/abs/2403.07974 | UNKNOWN | OBSERVED |
| S-46 | benchmark mutation | arxiv.org/html/2510.08996v4 | paper | INSPIRED |
| S-47 | OWASP LLM Top 10 | genai.owasp.org/llm-top-10/ | OWASP 문서 | INSPIRED |
| S-48 | AgentDojo | arxiv.org/abs/2406.13352 | code UNKNOWN | OBSERVED |

## 준법 확인

- **코드·시스템 프롬프트를 복사한 적 없다.** 전부 공개 동작 관찰 → 요구사항 환원 → 독립 구현.
- proprietary 제품(S-05~S-09)은 **공개 문서만** 읽었다. 로그인·페이월 우회 없음.
- `UNKNOWN` 라이선스 항목은 개념 참고(OBSERVED/INSPIRED)만 했고 재사용하지 않았다.
- **우리 저장소 자체에 라이선스가 없다 (L-1).** Founder 결정 대기.

## 3. 전문 검토 도구 / 표준

| id | 이름 | URL | license | usage |
|---|---|---|---|---|
| S-50 | SARIF 2.1.0 | docs.oasis-open.org/sarif/sarif/v2.1.0/ | OASIS 표준 | INSPIRED |
| S-51 | Semgrep | github.com/semgrep/semgrep | LGPL-2.1 (엔진) | OBSERVED |
| S-52 | CodeQL | github.com/github/codeql | MIT (쿼리) / 엔진은 별도 약관 | OBSERVED |
| S-53 | Snyk | docs.snyk.io | proprietary | OBSERVED |
| S-54 | Trivy | github.com/aquasecurity/trivy | Apache-2.0 | OBSERVED |
| S-55 | GitGuardian | docs.gitguardian.com | proprietary | OBSERVED |
| S-56 | OWASP ASVS / Top 10 | owasp.github.io/www-project-top-ten | CC-BY-SA-4.0 | INSPIRED |
| S-57 | FOSSA | fossa.com | proprietary | OBSERVED |
| S-58 | Syft / Grype | github.com/anchore/syft, /grype | Apache-2.0 | INSPIRED |
| S-59 | ScanCode Toolkit | github.com/nexB/scancode-toolkit | Apache-2.0 (+데이터 CC-BY-4.0) | INSPIRED |
| S-60 | SPDX / CycloneDX | spdx.dev, cyclonedx.org | ISO/IEC 5962 / ECMA-424 | INSPIRED |
| S-61 | axe-core | github.com/dequelabs/axe-core | MPL-2.0 | INSPIRED |
| S-62 | WCAG 2.2 | w3.org | W3C Document License | INSPIRED |
| S-63 | Pa11y | github.com/pa11y/pa11y | LGPL-3.0 | OBSERVED |
| S-64 | Lighthouse | github.com/GoogleChrome/lighthouse | Apache-2.0 | OBSERVED |
| S-65 | Stryker / mutmut / PIT | stryker-mutator.io 등 | Apache-2.0 / BSD-3 / Apache-2.0 | INSPIRED |
| S-66 | Hypothesis / fast-check | github.com/HypothesisWorks/hypothesis | MPL-2.0 / MIT | INSPIRED |
| S-67 | Pact | docs.pact.io | MIT | OBSERVED |
| S-68 | Playwright | playwright.dev | Apache-2.0 | INSPIRED |
| S-69 | k6 | github.com/grafana/k6 | **AGPL-3.0** | OBSERVED (코드 미사용) |
| S-70 | py-spy | github.com/benfred/py-spy | MIT | OBSERVED |
| S-71 | Google SRE book | sre.google/sre-book | CC-BY-NC-ND-4.0 | OBSERVED |
| S-72 | OpenTelemetry | opentelemetry.io | Apache-2.0 | OBSERVED |
| S-73 | Alembic / Flyway / Liquibase | 각 repo | MIT / Apache-2.0 / FSL-1.1-ALv2 | OBSERVED |
| S-74 | HypoPG | github.com/HypoPG/hypopg | PostgreSQL License | OBSERVED |
| S-75 | Diátaxis | diataxis.fr | **UNKNOWN** | OBSERVED (재사용 금지) |
| S-76 | ADR (Nygard) | cognitect.com 블로그 / adr-tools | CC0 / GPL-3.0(도구) | INSPIRED (형식만) |

## 4. 권한 / 샌드박스 / 출처증명

| id | 이름 | URL | license | usage |
|---|---|---|---|---|
| S-80 | Claude Code 권한 | code.claude.com/docs/en/permissions | docs/proprietary | INSPIRED |
| S-81 | Claude Code 샌드박스 | code.claude.com/docs/en/sandboxing | docs/proprietary | INSPIRED |
| S-82 | OpenAI Codex 샌드박스 | learn.chatgpt.com/docs/sandboxing | docs/proprietary (CLI Apache-2.0) | OBSERVED |
| S-83 | MCP 보안 모델 | modelcontextprotocol.io/specification/2025-06-18 | UNKNOWN | INSPIRED |
| S-84 | SLSA | slsa.dev/spec/v1.1/levels | UNKNOWN | INSPIRED |
| S-85 | Sigstore | docs.sigstore.dev | Apache-2.0 (미검증) | OBSERVED |
| S-86 | in-toto | in-toto.io | Apache-2.0 (미검증) | OBSERVED |
| S-87 | OWASP LLM01 프롬프트 주입 | genai.owasp.org/llmrisk/llm01-prompt-injection/ | UNKNOWN | INSPIRED |
| S-88 | lethal trifecta (개인 블로그) | simonwillison.net/2025/Jun/16/the-lethal-trifecta/ | 개인 저작물 | OBSERVED |
| S-89 | Google secure AI agents | research.google/pubs/...secure-ai-agents/ | 논문 | INSPIRED |

**주의.** S-69 k6 는 **AGPL-3.0** 이다. 개념만 관찰했고 코드·스키마를 쓰지 않았다.
S-75 Diátaxis 는 라이선스 표시가 없어 **UNKNOWN** — 문서 형식을 베끼지 않는다.
