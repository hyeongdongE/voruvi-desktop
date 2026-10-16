"""Company 레이어 — 제품 회사의 진행 상태를 관리하는 별도 subsystem.

Engineering Harness(`harness/`)와 **분리돼 있다.** 상태 저장소도
`_workspace/company.db` 로 따로 쓴다.

둘을 잇는 것은 `company/adapters/engineering.py` 하나뿐이다 (Stage C2).
`company/` 안에서 `harness` 를 import 하는 파일은 그것 하나이며, 테스트가
그것을 강제한다. 반대 방향은 없다 — 하네스는 Company 를 모른다.

아직 없는 것: Product/GTM 부서, Design 부서, AI 호출, 지표 계산,
Company Evolution.
"""
