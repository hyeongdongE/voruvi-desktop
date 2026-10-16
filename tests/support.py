"""테스트용 임시 git 저장소."""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path


class TempRepo:
    def __init__(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="harness-test-")).resolve()
        (self.root / ".claude").mkdir()
        self._git("init", "-q")
        self._git("config", "user.email", "test@example.com")
        self._git("config", "user.name", "harness-test")

    def _git(self, *args: str) -> None:
        subprocess.run(
            ["git", *args], cwd=str(self.root), check=True, capture_output=True
        )

    def write(self, rel: str, content: str) -> Path:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    def cleanup(self) -> None:
        shutil.rmtree(self.root, ignore_errors=True)
