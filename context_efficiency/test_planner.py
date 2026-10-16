from __future__ import annotations

from dataclasses import dataclass


class TestPlanError(ValueError):
    pass


@dataclass(frozen=True)
class TestStage:
    kind: str
    command: tuple[str, ...]
    required: bool = True


class TestPlanner:
    ORDER = ("targeted", "integration", "impact", "regression")

    def plan(self, *, targeted: tuple[str, ...], integration: tuple[str, ...] = (),
             impact: tuple[str, ...] = (), regression: tuple[str, ...] = (),
             full_regression_required: bool = False) -> tuple[TestStage, ...]:
        if not targeted:
            raise TestPlanError("a code change requires targeted tests")
        if full_regression_required and not regression:
            raise TestPlanError("final gate requires full regression")
        stages = [TestStage("targeted", targeted)]
        if integration: stages.append(TestStage("integration", integration))
        if impact: stages.append(TestStage("impact", impact))
        if regression: stages.append(TestStage("regression", regression))
        return tuple(stages)

    def after_failure(self, plan: tuple[TestStage, ...], failed_stage: str,
                      isolated: tuple[str, ...], related: tuple[str, ...]) -> tuple[TestStage, ...]:
        if failed_stage not in self.ORDER:
            raise TestPlanError("unknown failed stage")
        if not isolated or not related:
            raise TestPlanError("failure loop requires isolated and related tests")
        final = next((stage for stage in plan if stage.kind == "regression"), None)
        sequence = [TestStage("isolated", isolated), TestStage("related", related)]
        if final: sequence.append(final)
        return tuple(sequence)
