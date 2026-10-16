from __future__ import annotations

from dataclasses import dataclass


class MissingSkillCoverage(ValueError):
    pass


@dataclass(frozen=True)
class SkillSpec:
    name: str
    triggers: frozenset[str]
    capabilities: frozenset[str]
    core_path: str
    references: tuple[str, ...] = ()
    priority: int = 0


class SkillRouter:
    def __init__(self, skills: list[SkillSpec]) -> None:
        names = [skill.name for skill in skills]
        if len(names) != len(set(names)):
            raise ValueError("duplicate skill name")
        self.skills = tuple(skills)

    def route(self, *, task_type: str, text: str,
              required_capabilities: set[str] | frozenset[str],
              active_findings: tuple[str, ...] = ()) -> tuple[SkillSpec, ...]:
        words = set(text.lower().replace("/", " ").replace("_", " ").split())
        signals = words | {task_type.lower()} | {x.lower() for x in active_findings}
        selected = [skill for skill in self.skills
                    if skill.triggers & signals or
                    skill.capabilities & set(required_capabilities)]
        covered = set().union(*(skill.capabilities for skill in selected)) if selected else set()
        missing = set(required_capabilities) - covered
        if missing:
            raise MissingSkillCoverage(f"required skill coverage missing: {sorted(missing)}")
        return tuple(sorted(selected, key=lambda skill: (-skill.priority, skill.name)))

    @staticmethod
    def provider_payload(skills: tuple[SkillSpec, ...]) -> list[dict]:
        return [{"name": skill.name, "core_path": skill.core_path,
                 "references_available": list(skill.references)} for skill in skills]
