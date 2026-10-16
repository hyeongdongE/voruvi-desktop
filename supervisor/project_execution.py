"""One Supervisor test-command boundary; isolated mode never falls back."""

from __future__ import annotations

from collections.abc import Callable
import subprocess


class ProjectExecutionError(RuntimeError):
    pass


def run_test(workspace, command: str, *, timeout: int,
             legacy_runner: Callable[[], subprocess.CompletedProcess]):
    mode = getattr(workspace, "execution_mode", "LEGACY")
    if mode == "LEGACY":
        return legacy_runner()
    if mode != "ISOLATED_WORKER":
        raise ProjectExecutionError(f"unknown project execution mode: {mode}")
    executor = getattr(workspace, "project_executor", None)
    if executor is None or not callable(getattr(executor, "run_test", None)):
        raise ProjectExecutionError("isolated Worker test executor is unavailable")
    result = executor.run_test(command=command, timeout=timeout,
                               workspace=workspace)
    if (not isinstance(getattr(result, "returncode", None), int)
            or not isinstance(getattr(result, "stdout", None), str)
            or not isinstance(getattr(result, "stderr", None), str)):
        raise ProjectExecutionError("isolated Worker test result is malformed")
    return result
