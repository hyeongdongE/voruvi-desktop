"""저장소 분석 — **읽어서 알아낸다. 물어보지 않는다.**

사용자가 언어나 시험 명령을 알려 주지 않아도 된다. 파일을 보고 정한다.
못 알아내면 **모른다고 말한다** — 짐작한 명령으로 시험을 돌리면 결과가
거짓이 된다.
"""
from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

#: 언어 표지. 파일이 있으면 그 언어다.
MARKERS = {
    "python": ("pyproject.toml", "setup.py", "requirements.txt", "setup.cfg"),
    "node": ("package.json",),
    "go": ("go.mod",),
    "rust": ("Cargo.toml",),
    "java": ("pom.xml", "build.gradle", "build.gradle.kts", "settings.gradle"),
}

SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv",
             "dist", "build", ".next", "target", "_workspace", ".gradle"}

#: 자바 프로젝트의 시험 자리. `tests/` 규약과 다르다.
JAVA_TEST_DIRS = ("src/test/java", "src/test/kotlin")


@dataclass
class RepoFacts:
    root: Path
    languages: list[str] = field(default_factory=list)
    test_command: str = ""
    #: 시험 명령을 어디서 알아냈는가. 짐작이면 그렇게 적는다.
    test_command_source: str = ""
    source_dirs: list[str] = field(default_factory=list)
    test_dirs: list[str] = field(default_factory=list)
    file_count: int = 0
    tracked_names: frozenset[str] = frozenset()
    head: str = ""
    readme: str = ""

    def render(self) -> str:
        lines = [
            f"저장소: {self.root}",
            f"HEAD: {self.head}",
            f"언어: {', '.join(self.languages) or '(모름)'}",
            f"소스: {', '.join(self.source_dirs) or '(모름)'}",
            f"시험 위치: {', '.join(self.test_dirs) or '(없음)'}",
            f"시험 명령: {self.test_command or '(모름)'}"
            + (f"  [{self.test_command_source}]" if self.test_command else ""),
            f"파일 수: {self.file_count}",
        ]
        return "\n".join(lines)


def _tracked(root: Path) -> list[str]:
    done = subprocess.run(["git", "ls-files"], cwd=root,
                          capture_output=True, text=True)
    return [l for l in done.stdout.splitlines() if l.strip()]


def _head(root: Path) -> str:
    done = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=root,
                          capture_output=True, text=True)
    return done.stdout.strip() or "(no-commit)"


def _node_test_command(root: Path) -> tuple[str, str]:
    pkg = root / "package.json"
    if not pkg.is_file():
        return "", ""
    try:
        scripts = json.loads(pkg.read_text(encoding="utf-8")).get("scripts") or {}
    except json.JSONDecodeError:
        return "", ""
    if "test" in scripts:
        #: **선언된 것을 쓴다.** 우리가 정하지 않는다.
        return "npm test", "package.json 의 scripts.test"
    return "", ""


def analyze(root: Path, *, trusted_files: list[str] | None = None,
            trusted_head: str | None = None) -> RepoFacts:
    # Isolated Worker clones contain Worker-writable Git metadata.  Their file
    # inventory/head must come from the trusted source snapshot, never Git.
    facts = RepoFacts(root=root, head=trusted_head if trusted_head is not None else _head(root))
    files = trusted_files if trusted_files is not None else _tracked(root)
    facts.file_count = len(files)
    facts.tracked_names = frozenset(files)

    for lang, markers in MARKERS.items():
        if any((root / m).is_file() for m in markers):
            facts.languages.append(lang)
    #: 표지 파일이 없어도 확장자로 알 수 있다.
    if "python" not in facts.languages and any(f.endswith(".py") for f in files):
        facts.languages.append("python")
    if "node" not in facts.languages and any(
            f.endswith((".ts", ".tsx", ".js", ".jsx")) for f in files):
        facts.languages.append("node")

    if "java" not in facts.languages and any(f.endswith(".java") for f in files):
        facts.languages.append("java")

    tops = {f.split("/")[0] for f in files if "/" in f}
    facts.source_dirs = sorted(
        d for d in tops if d not in SKIP_DIRS and not d.startswith("."))[:8]
    facts.test_dirs = sorted(
        d for d in tops if d in ("tests", "test", "spec", "__tests__"))
    #: 자바는 시험이 `src/test/java` 아래 있다 — 최상위만 보면 못 찾는다.
    for where in JAVA_TEST_DIRS:
        if any(f.startswith(where + "/") for f in files):
            facts.test_dirs.append(where)

    cmd, why = _node_test_command(root)
    if cmd:
        facts.test_command, facts.test_command_source = cmd, why
    elif "java" in facts.languages:
        #: 빌드 도구가 **선언한** 방식을 쓴다. 우리가 정하지 않는다.
        if (root / "pom.xml").is_file():
            facts.test_command = "mvn -q test"
            facts.test_command_source = "pom.xml 이 있다 (Maven)"
        elif any((root / g).is_file() for g in
                 ("build.gradle", "build.gradle.kts")):
            facts.test_command = "./gradlew test"
            facts.test_command_source = "build.gradle 이 있다 (Gradle)"
    elif "python" in facts.languages and facts.test_dirs:
        where = facts.test_dirs[0]
        facts.test_command = f"python -m unittest discover -s {where} -q"
        facts.test_command_source = f"{where}/ 가 있고 파이썬 저장소다"
    #: 알아내지 못하면 비워 둔다. 짐작한 명령은 거짓 결과를 만든다.

    readme = root / "README.md"
    if readme.is_file():
        facts.readme = readme.read_text(encoding="utf-8", errors="ignore")[:1200]
    return facts
