# 개인 소프트웨어 경쟁 분석

## Overview
범위: 비전공자가 자기 구조화 자료를 가져와 작은 도구로 사용하고 변경하는 경험. 2026-11-02 공식 공개 자료 기준. 각사 서비스를 실제로 비교 실행하지 않았습니다. 확인되지 않은 사항은 UNKNOWN이며 미제공과 다릅니다.

## Market Context
시장 규모와 성장률은 이번에 추정하지 않았습니다. 공식 문서에서 자연어 생성, 데이터 저장, 버전 기능이 이미 널리 확인됩니다. 기능의 존재가 빈 시장의 증거는 아닙니다. 고객의 실제 설정 부담과 반복 사용은 아직 관측하지 않았습니다.

## Competitors Analyzed / Feature Comparison Matrix

| 제품 | 기존 자료와 앱 생성 | 저장/다음 실행 | 자연어 변경과 복원 | 사용자 설정/의존성 | 신뢰 수준 |
|---|---|---|---|---|---|
| Claude Artifacts | 대화로 도구와 화면 생성. 파일 문맥 활용 | 유료 플랜의 개인/공유 저장, 문서상20MB 텍스트. 새 artifact는 저장에 공개 불필요 | 자연어 수정, 버전 제공. 구성 복원이 모든 입력 자료를 보존하는지는 UNKNOWN | Claude 계정/클라우드, 공유 저장 범위 확인 | 공식 안내 확인, 직접 실행 아님 |
| Google Opal | 자연어/시각 편집으로 모델·도구 흐름, 정적 자료 참고 | 앱 정의는 Drive, 출력에 웹/시트 선택 | 버전 기록. 사용자 DB의 비파괴 변경 계약은 UNKNOWN | Google 서비스 의존. 공식 FAQ에 **2026-11-17 종료**, 파일은 남지만 실행은 중단, 자동 이전 없음 | 종료 FAQ가 옛 소개보다 우선 |
| Glide | 자료 소스와 화면/업무 앱 구성. Excel/CSV 관련 공식 문서 존재 | 클라우드 데이터 연결/저장 | 현재 AI 기능과 일반 설정 제공. 전체 데이터의 비파괴 스키마 되돌리기는 UNKNOWN | 계정, 소스 연결/화면 설정. 새GlideOS 요금과 이전 데이터 문서의 정확한 조합은 확인 필요 | 기능 문서/현재 가격 분리 |
| Lovable | 자연어 full-stack 웹 앱 생성, 데이터/스토리지/연결 기능 | 호스팅/DB 제공 | 자동 버전, 미리보기/되돌리기. DB 일일 백업/복원은 별도 기능, 파일 저장은 별도 | 클라우드/계정, 앱 생성과 DB 복원 의미를 구분해야 함 | 공식 개요/History/Backups 확인 |
| Dyad | 로컬 AI 앱 빌더, 기존 JS 앱 가져오기 | 로컬 코드, DB는 앱/연결에 따라 별도 | 코드 버전은 누적식 복원. Portal 실험은 Neon DB 복원 별도 | 모델/런타임/필요한 DB 및 배포 선택. 로컬이라는 이유로 모델이 항상 오프라인인 것은 아님 | 공식 문서 확인 |
| Notion | CSV를 데이터베이스로 가져오기, ZIP 안의XLSX도 문서상 지원 | 클라우드, 오프라인 페이지/자료 일부 내려받기 | 속성/보기/필터와 AI, 복구/이력 제공. 임의 앱 코드 생성과는 다름 | 열 매핑과 보기/수식 구성, 계정. Excel 직접 가져오기와 ZIP 경로 안내가 다름 | 공식 import/offline/backup 확인 |
| Voruvi Next 실험 | 제한된 CSV/XLSX→공통 도구, 임의 코드 없음 | 별도 로컬 SQLite | 선택한 변경 명세의 additive 적용/비파괴 구성 복원. 실제 모델 생성 NOT_RUN | 별도 실험 프로필, 구조화된 변경 선택 필요 | 로컬 기술 검증과 고객 가치 별도 |

## Pricing Comparison

2026-11-02 표기이며 환율/세금/한국 결제 가능성과 계약은 별도입니다. 무료 앱과 AI 사용 무료를 혼동하지 않습니다.

| 제품 | 공식 페이지에서 확인한 가격/추가 비용 |
|---|---|
| Claude | Free0, Pro월결제$20/연간결제 환산$17. 저장 기능은 유료 플랜에 제공. 별도 API를 임의로 무료라 가정하지 않음 |
| Opal | 현재 공식 FAQ의 종료 예정 때문에 지속 상품의 과금 비교 대상에서 제외. 확정 가격 UNKNOWN |
| Glide | 현재 페이지 Free0, Basic$25/월, Plus$50/월, Pro$125/월 표시, 크레딧 포함. 구체 소스별 한도/추가 사용과 결제주기 조건 재확인 필요 |
| Lovable | 현재 공식 가격 페이지는 구독+크레딧/Cloud/앱 AI 사용을 설명. 이 조회에서 플랜 금액은 노출되지 않아 UNKNOWN. 예전$25를 추정해 쓰지 않음 |
| Dyad | 로컬 Free, Pro월$20부터. 현재 문서에 모델 연결 방식과 추가 orchestration credit 조건이 있으므로 모든 모델 무제한 포함으로 보지 않음 |
| Notion | 현재 표시 Free0, Plus$10/사용자/월, Business$20/사용자/월. 결제주기·추가 Agent 크레딧 별도 확인. 기존 무료 데이터베이스가 강한 대안 |
| Voruvi | 일상 로컬 사용/자료 열람/내보내기 무료 원칙. 관리형 생성/변경 선불 크레딧은 후보이며 원가·가격·결제 모두 미검증 |

## Positioning Map

X축=로컬/사용자 관리 ↔ 서비스 호스팅 중심, Y축=제한된 자료 도구 ↔ 자유로운 앱/워크플로.

| | 로컬/사용자 관리 | 서비스 호스팅 중심 |
|---|---|---|
| 자유로운 앱/흐름 | Dyad | Lovable, Claude Artifacts, Opal(종료 예정) |
| 구조화 자료 도구 | Voruvi Next 가설 | Notion, Glide |

이는 공개 기능을 해석한 정성적 위치이며 사용성 점수나 빈 시장의 증명이 아닙니다. Excel과 로컬 데이터 도구도 왼쪽 아래의 기존 대안입니다.

## Competitor Deep Dives

Claude의 강점은 이미 쓰는 대화 안에서 생성과 저장을 잇는 것입니다. Voruvi는 '개인 도구 생성' 자체를 고유 기능이라 할 수 없습니다. 데이터 변경의 범위와 복원 결과를 사용자가 더 쉽게 이해하는지 비교해야 합니다.

Opal은 흐름 생성과 호스팅을 줄여 주었지만 종료 안내는 클라우드 제품 의존성의 실례입니다. 파일을 소유하는 것과 실행을 계속할 수 있는 것은 다릅니다. 그렇다고 이 사례가 로컬 Voruvi의 구매 수요를 입증하지는 않습니다.

Glide는 기존 자료와 운영 앱 구성이 강점입니다. 자유로운 설정은 도구에 익숙한 사람에게 유리합니다. Voruvi가 설정 단계를 실제 줄일 수 있는지 관찰해야 하며, 모르는 기능을 미제공이라 쓰지 않습니다.

Lovable은 앱 코드·호스팅·DB의 폭이 훨씬 넓습니다. Voruvi는 제한된 도구로 안전성과 운영 부담을 시험하는 선택입니다. History와 DB 백업이 별도인 점을 비교 질문으로 사용할 수 있지만 데이터 안전성 우위를 직접 시험하지 않았습니다.

Dyad도 로컬·소유권·버전 복원을 제공하므로 로컬과 되돌리기는 독점 기능이 아닙니다. 개발 도구를 몰라도 자료 중심 수정이 가능하다는 것이 Voruvi의 미검증 가설입니다.

Notion은 무료 데이터베이스와 생태계가 강한 대안입니다. 단순 표/카드는 새 제품의 이유가 약합니다. 사용자가 자기 업무의 변경을 더 적은 설정으로 수행하는지, 이전 자료를 안전하게 유지하는지가 시험 대상입니다.

## Competitive Gaps and Opportunities / Strategic Recommendations

새 장벽은 Agent 이름, 앱 생성 또는 기억 기능이 아닙니다. 자료별 변경 계약, 실제 복구 기록, 이해하기 쉬운 영향 미리보기와 반복 사용 경험의 축적이 후보입니다. 경쟁사의 복제가 불가능한 방어력으로 주장하지 않습니다. 처음부터 마켓플레이스나 범용 코드 실행을 추가하지 않습니다.

## Sources and Confidence

직접 확인한 공식 링크:
- https://support.claude.com/en/articles/17153992-what-are-artifacts-and-how-do-i-use-them
- https://claude.com/pricing
- https://developers.google.com/opal/overview
- https://developers.google.com/opal/faq
- https://www.glideapps.com/pricing
- https://help.glideapps.com/en/articles/9268517-adding-multiple-data-sources-in-glide-apps
- https://www.glideapps.com/data-sources/excel
- https://docs.lovable.dev/introduction/welcome
- https://docs.lovable.dev/features/projects/history
- https://docs.lovable.dev/features/database-backups
- https://lovable.dev/pricing
- https://www.dyad.sh/docs
- https://www.dyad.sh/docs/guides/versioning
- https://www.dyad.sh/docs/templates/portal
- https://www.dyad.sh/pro
- https://www.notion.com/help/import-data-into-notion
- https://www.notion.com/help/use-pages-offline
- https://www.notion.com/help/back-up-your-data
- https://www.notion.com/pricing

공식 설명=문서상 기능. 경쟁 제품 실제 동작·원가·조작 시간 비교=NOT_RUN. 모호한 기능과 가격은 UNKNOWN. 실제 고객 수요/반복 구매=미검증.

## Next Steps
먼저 실제 도구의 자료 보존 경로를 확인하고, 새 예산 승인 후 작은 자연어 생성 시험을 합니다. 그 뒤 별도 승인하에5~8명의 동일 자료 업무를 Excel/Notion 또는 현재 쓰는 도구와 비교합니다. 현행 대안에도 같은 정보/요구를 제공하고 평가 기준을 사후에 바꾸지 않습니다.
