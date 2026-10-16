"""Small versioned scaffolds; preview and refuse conflicts by default."""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path


PROFILE_VERSION = 1
_FILES = {
    "spring-java": {
        "src/main/java/com/example/app/TaskController.java": "package com.example.app;\n\npublic class TaskController {\n    private final TaskService service;\n    public TaskController(TaskService service) { this.service = service; }\n}\n",
        "src/main/java/com/example/app/TaskService.java": "package com.example.app;\n\npublic class TaskService {\n    private final TaskRepository repository;\n    public TaskService(TaskRepository repository) { this.repository = repository; }\n}\n",
        "src/main/java/com/example/app/TaskRepository.java": "package com.example.app;\n\npublic interface TaskRepository {}\n",
        "src/main/java/com/example/app/TaskDto.java": "package com.example.app;\n\npublic record TaskDto(String title) {}\n",
        "src/main/java/com/example/app/ApiExceptionHandler.java": "package com.example.app;\n\npublic class ApiExceptionHandler {}\n",
        "src/test/java/com/example/app/TaskServiceTest.java": "package com.example.app;\n\npublic class TaskServiceTest {}\n",
    },
    "react-ts": {
        "src/routes/tasks.tsx": "import { TaskPage } from '../features/tasks/TaskPage';\nexport default TaskPage;\n",
        "src/features/tasks/TaskPage.tsx": "import { TaskList } from './TaskList';\nexport function TaskPage() { return <main><h1>Tasks</h1><TaskList /></main>; }\n",
        "src/features/tasks/TaskList.tsx": "export function TaskList() { return <ul aria-label=\"Tasks\" />; }\n",
        "src/api/tasks.ts": "export type Task = { id: string; title: string };\nexport async function getTasks(): Promise<Task[]> { return []; }\n",
        "src/features/tasks/TaskPage.test.tsx": "// Add a rendered TaskPage test for the chosen project test runner.\n",
    },
}


@dataclass(frozen=True)
class ScaffoldPlan:
    profile: str
    version: int
    project_id: int
    task_id: int
    files: tuple[str, ...]
    conflicts: tuple[str, ...]
    content_hash: str


def scaffold_plan(root: Path, *, profile: str, project_id: int, task_id: int) -> ScaffoldPlan:
    if profile not in _FILES:
        raise ValueError("UNKNOWN_SCAFFOLD_PROFILE")
    if project_id <= 0 or task_id <= 0:
        raise ValueError("SCAFFOLD_PROVENANCE_REQUIRED")
    root = Path(root).resolve()
    content = _FILES[profile]
    conflicts = tuple(path for path in content if (root / path).exists())
    digest = hashlib.sha256(json.dumps(content, sort_keys=True,
                                      separators=(",", ":")).encode()).hexdigest()
    return ScaffoldPlan(profile, PROFILE_VERSION, project_id, task_id,
                        tuple(content), conflicts, digest)


def generate(root: Path, plan: ScaffoldPlan) -> dict:
    """Apply only a current, conflict-free preview; no blind overwrite."""
    root = Path(root).resolve()
    current = scaffold_plan(root, profile=plan.profile, project_id=plan.project_id,
                            task_id=plan.task_id)
    if current != plan or plan.conflicts:
        raise ValueError("SCAFFOLD_PLAN_STALE_OR_CONFLICT")
    for relative, body in _FILES[plan.profile].items():
        target = root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("x", encoding="utf-8") as handle:
            handle.write(body)
    return {"profile": plan.profile, "profile_version": plan.version,
            "project_id": plan.project_id, "task_id": plan.task_id,
            "files_created": list(plan.files), "content_hash": plan.content_hash,
            "qa_status": "NOT_RUN"}
