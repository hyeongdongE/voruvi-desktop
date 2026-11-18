# beta.47.2 결과


## beta.47.2 — 2026-11-05 모델·승인·비용 검증

전체 판정 PARTIAL. REAL_PROVIDER_CALLS=0, REAL_PROVIDER_E2E=NOT_RUN, REAL_AI_ACCURACY=NOT_MEASURED, REAL_AI_COST=UNKNOWN. 현재 로그인 상태와 평가 승인은 구분합니다. CLI2.1.302의 비침습적 auth metadata 확인은 로그인 true/SUBSCRIPTION이며 인증 원문/토큰은 저장하지 않았습니다. 실제 모델과 공식 상용 제공 범위는 미확인입니다.

현재1219소스/HEAD/Index를 보존한 managed worktree에서 작업했습니다. 기준선 Python268PASS, Desktop828PASS/1브라우저 load timeout을 기록했고 같은 시험은 코드 변경 없이 단독 재실행1PASS였습니다. 검증 기준·timeout을 바꾸지 않고 process concurrency2로 제한한 최종 전수 시험은 Desktop838PASS(기존829+신규9)/Python287PASS(기존268+신규19), FAIL/SKIP0입니다. 기준선·표적·재실행을 합산하지 않습니다.

새 평가 승인은 기존 JSON grant 안에 모델과 VORUVI_BETA47_2_EVALUATION scope를 명시해야 합니다. 승인 모델은 기존 SDK 옵션에 전달하고 init/modelUsage가 모두 일치해야 제안을 적용합니다. 모델 불일치는 예약·이미 예약된 dispatch·진행 결과·최종 성공 note를 차단하고, 늦은 사용량이 이전 불일치나 timeout 사유를 지우지 못합니다. 실패 SDK run에서 관측한 비용도 보존합니다.

네이티브 승인 취소는 기존 grants.policy에 취소 시각만 기록합니다. 미사용 승인도 호출 예약 없이 취소하고 재시작 뒤 재사용을 차단합니다. 미실행 예약만 해제하며 dispatch 뒤 비용 hold는 유지합니다. 취소와 최종 note 경합을 차단했습니다. 과거 모델 없는 grant는 읽기/명시적 취소가 가능하지만 새 호출 승인이 되지 않습니다. SQLite DDL/user_version, ToolFactory·세션·Brain 스키마는 변경하지 않았습니다. Renderer 권한과 production native grant0도 유지합니다.

독립 검토에서 발견한 mismatch-dispatch, SDK init/usage 불일치, 미사용 grant 취소 및 취소 중 성공 note 경합을 각각 재현한 뒤 수정했습니다. 로컬 장부/모델/복구41Python 및 Provider 경계22Node 표적 시험 통과, 최종 재검토에 남은 검토 범위의 차단 결함이 없습니다. 신규 Capability/Provider 프레임워크/결제/전면 UI 개편은 없습니다.

원본50건/정답 해시와 공통 scorer는 그대로입니다. Rule 요청 계약35/50, 상태36/50, 열24/30, 질문17/30, Capability16/30, 미지원 거부20/20으로 이전과 같습니다. 별도 사전 동결 보충8건은8/8이며 원본50건과 합산하지 않습니다. REAL_AI/Hybrid의 품질·원가·우열은 미측정이며 Mock 안전성 성공을 도구 생성 성공으로 계산하지 않습니다.

최종 Windows 별도 패키지에서 CSV 등록/새 입력 반복/규칙 복원/휴지통/재시작, 이전 beta47.1 합성 프로필의 도구2/실행7/Provider영수증1과 모든 출력/주요 레코드 보존을 확인했습니다. 실제 패키지의 모델 불일치/추정 비용 유지/사용 전 grant 취소/재시작 차단도 합성 transport로 검증했습니다. 29상태×18조건522캡처와 별도3화면, 수동 시각 검토 범위는 VISUAL_QA.json입니다. app99/backend56/Python34 파일 해시 일치. 실제 NSIS 설치·업그레이드/OS DPI 변경은 NOT_RUN이며 설치 후보는 미서명입니다.

SDK maxBudgetUsd는 공급사 절대 청구 상한을 증명하지 않습니다. 모델 지정/예약/취소 통제와 실제 공급사 청구액·단위경제를 혼동하지 않습니다. 현재 명시적 호출/모델/비용/전송 승인이 없고 엄격한 비용 제한의 증거도 없어 실호출을 보류합니다. beta48 신규 기능 확대는 실제 AI의 유효한 계획·규칙 대비 개선·안전 차단·수용 가능한 원가·무AI 재사용을 확인한 뒤 판단합니다. 그 전에는 검증/품질 보완만 진행합니다.

근거: C:/Dev/.artifacts/voruvi-beta472-20261105 의 REPORT.txt, STATUS.json, BENCHMARK.json, AUTH_AUDIT.json, REVIEW.json, PACKAGE_PARITY.json, INTEGRATION.json, VISUAL_QA.json. 원본 설치·프로필·인증·다른 프로젝트·웹사이트는 변경하지 않습니다. Commit/Push0. primary의 과거 engine cache는 보존했으므로 소스 개발 실행/재빌드는 현56모듈을 별도 staging해야 합니다. 실제 확인은 별도 패키지 launcher를 사용합니다. 기존 bootstrap fcntl/harness WinError2 환경 실패는 별도 기록하고 통과로 표시하지 않습니다.

Final integration fixture ruling: ID-only concurrent revoke now explicitly seeds an existing grant before the race and asserts a nonempty request set. First failure is retained in POST-INTEGRATION-PYTHON-FIXTURE-FAIL.txt; no product code changed. Fresh post-integration61 and full287 Python tests pass. Independent reviewer repeated the amended test20 times and found no new issue.
