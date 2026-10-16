"""Planning — 요구와 실행 단위를 나눠 두는 곳.

    requirements    무엇이 참이어야 하는가 (Requirement)
    units           누가 한 번에 무엇을 하는가 (ExecutionUnit)
    bundles         무엇을 할 수 있게 되는가, 무엇이 먼저인가 (CapabilityBundle)
    tiers           그것을 끝냈다고 말하려면 무엇을 돌리는가 (UnitVerification)

둘을 1:1 로 묶어 두면 "요구 하나 = 착수 한 번 = 리뷰 한 번 = 전체 회귀 한
번"이 되고, 함께 끝나는 일도 따로 돈다. 나누되 **묶다가 빠뜨리는 것은
막는다** - `units.assert_every_requirement_is_carried()` 가 unit 들이 실제로
들고 있는 requirement_id 만 보고 센다.

이 패키지는 `harness` 를 import 하지 않는다. 여기서 만든 계획을 하네스
task 로 옮기는 것은 `company/adapters/engineering.py` 하나뿐이다.
"""

from __future__ import annotations

from . import bundles, requirements, tiers, units
from .bundles import (CapabilityBundle, bundled_units, capability_of,
                      order_capabilities, plan_bundles)
from .requirements import (CRITERION, FLOW, KINDS, SCREEN, SHARED_FEATURE_REF,
                           PlanningError, Requirement, criterion_feature_refs,
                           requirements_from)
from .tiers import (FULL, INTEGRATION, TARGETED, TIERS, UnitVerification,
                    assert_every_unit_has_one_tier, assign_tiers, tier_by_unit)
from .units import (ExecutionUnit, assert_every_requirement_is_carried,
                    carried_requirement_ids, one_unit_per_requirement,
                    plan_units)

__all__ = [
    "CRITERION", "FLOW", "FULL", "INTEGRATION", "KINDS", "SCREEN",
    "SHARED_FEATURE_REF", "TARGETED", "TIERS",
    "CapabilityBundle", "ExecutionUnit", "PlanningError", "Requirement",
    "UnitVerification",
    "assert_every_requirement_is_carried", "assert_every_unit_has_one_tier",
    "assign_tiers", "bundled_units", "bundles", "capability_of",
    "carried_requirement_ids", "criterion_feature_refs",
    "one_unit_per_requirement", "order_capabilities", "plan_bundles",
    "plan_units", "requirements", "requirements_from", "tier_by_unit",
    "tiers", "units",
]
