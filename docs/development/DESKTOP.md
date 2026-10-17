# Claude desktop contract and design audit

Original archive SHA-256: `5c2c4e6fd3134e96dd8f61f8d936061d711c7be318fbbf09b72b1e463190c4bc`.
Original18 boards/DC source/PNG and uploaded handoff were read. Originals remain
read-only outside the repository; no original archive/customer store is bundled.
No existing desktop shell was found. One Electron44.8.0 shell composes the
existing Knowledge Gateway and WorkRequest parser; POSIX execution authority is
not ported, stubbed or bypassed. Native engine uses embedded Python3.13.16 with
verified official SHA256 and fixed ._pth. WSL backend remains Python3.12.

## Screen and action traceability

| Design | Actions | Actual handler / IPC | Backend and permission | Supported boundary |
|---|---|---|---|---|
| Login | 교환·세션 동기화·연결 해제 | auth.exchange/session/resync/clear | 실제 OperatorAuthStore; Cookie/CSRF main-only | 개발 Fixture만 지원; 이메일/OAuth/SSO 차단 |
| Onboarding | 시작 안내·초안 작성·자료 선택 | navigate, files.pick, draft.save | OS 프로필; 권한 상승 없음 | 로컬 안내; 조직/계정 생성 없음 |
| Dashboard | 요청·조치·지식·사용량 조회 | app.status, knowledge.list, company.project | OS 프로필 / scoped Company session | 빈 상태·UNKNOWN; 예시 지표 제거 |
| NewRequest | 원문 저장·파일 첨부·기준 미리보기·Contract 생성 | draft.save/load, files.pick, knowledge.import, plan.preview, company.draft | 기존 structure_request + VerificationAdapter.create | 로컬 초안과 Company Contract 구분; 비용/ETA UNKNOWN |
| Run | 정확한 승인·Test 요청·취소·현재 기록 | company.approve/request/cancel/task | Origin+CSRF+Principal+Project+revision+idempotency; existing Dispatcher | 격리 WSL TEST만; native execution 차단 |
| Result | 실제 결과·Test/Review/Gate·Evidence 조회 | company.task | existing TaskDetailBuilder / verification.assurance | Test PASS와 Gate DENY 분리; Review/공유/결과 Export 차단 |
| Knowledge | 동의된 자료·검색·출처·본문·Raw 영수증 | knowledge.import/list/search/read/export | existing Gateway.ingest(auto_promote=False), ledger, exact SHA256 | Raw/Candidate/Canonical 분리; managed Company Context와 자동 결속 없음 |
| Billing | 준비 상태·미지원 사유 | navigate | 실제 결제 계약 없음 | 플랜/가격/잔액/결제/영수증 차단 |
| Settings | 로컬 설정·계정/연결 상태·보호 상태 | app.preferences/save, auth.session/resync/clear | OS 프로필 / development-only auth | Provider/OAuth/Vault 임의연결/업데이트/삭제 차단 |
| States | Empty·로딩·401·403·503·network·STALE·부분 실패 | runtime.applyError; operation replies | 기존 보안 판정 유지; 변경 자동 재시도 없음 | 시안용 독립 카탈로그 대신 실제 흐름 상태로 구현 |
| Sidebar / TopBar | 탐색·접기·검색·단축키·새 요청 | navigate, app.preferences.save, knowledge.search | Ctrl+K / Ctrl+N / Ctrl+Enter; typed actions | 조직/플랜/알림 예시 제거; 미지원 항목 설명 |
| Main / IA / Flows / System / Specs / Plan | 명세·토큰·구조 참조 | Design-only | 제품 실행 액션 아님 | 실행 화면으로 위장하지 않음 |

The output `design-action-inventory.json` records each original static control
template and source line. Runtime controls declare data-action and are checked
against SupervisorActions: click/input/change/native/disabled. Disabled controls
include visible reasons. This proves declared action coverage, not that every
original business function exists. Dynamic source-template instance counts and
design-only planning links are excluded from a fabricated implementation ratio.
No blanket100% visual or functional fidelity claim is made.

## Native trust and data

`LOCAL_OS_PROFILE` is not an authenticated cloud Principal. Native local Raw
sources keep source ID, exact hash and candidate IDs across restart. CURRENT
only means current bytes match the source receipt; verification remains NOT_RUN.
The existing Gateway owns all Vault/ledger writes; no user source is promoted.
Local reference IDs stay in the local draft and never implicitly authorize a
Company Task or bypass scoped Context contracts. A new local profile is separate
from the protected Company baseline. A partial/replaced profile fails closed.

The renderer receives no generic URL/path/command interface. Native dialog and
genuine dropped File objects issue expiring selection tickets; exact selected
bytes are rechecked before consented ingest. Memory secret/name scan precedes
staging. Mixed imports return explicit sources/errors, retain failed tickets,
and require a deliberate retry. App-exported Raw receipts cannot be Company
Evidence. Cookie/CSRF stay private in main memory; redirects/remote endpoints
are refused, actual Company writes need the isolated fixture marker and existing
server authorization. All operation failures preserve drafts, with distinct
401/403/503/network/STALE states. No mutation is automatically replayed.

## Verification scope and exclusions

Focused engine tests exercise real Gateway, provenance, scope, secret rejection,
partial profile, hardlink/symlink, selected-hash mutation, large UTF8 draft,
profile swap and worst-case4MiB JSON read. Renderer mock tests are explicitly
separate from real native IPC/backend tests. Actual Company fixture tests use
the existing authenticated HTTP→Contract→Authority→Dispatcher→Test Evidence
chain and preserve independent Review NOT_RUN/Completion BLOCKED/Gate DENY.

Native Company isolation, Provider and membership remain unsupported. Source
Pilot3/Principal Adoption8 stay BLOCKED; no operational data is imported. Original
401 is NOT_REPRODUCED, and is not resolved by the separate renderer refresh fix.
SELF_INTEGRITY=TAMPERED; Task373 BLOCKED; CredentialIsolation NOT_PROVEN; LIVE0;
governed independent Review BLOCKED; fullT4 NOT_RUN; Export/Push BLOCKED.

## Beginner-first refinement (0.2.0)

See [BEGINNER_UX.md](BEGINNER_UX.md) for the approved three-level information architecture, plain-language states, exact-subject operation review, local storage and scoped unsupported contracts. Default Basic never creates Agent assignments or completion evidence. All Company writes now require an eight-question review; original typed IPC/server checks are unchanged.
