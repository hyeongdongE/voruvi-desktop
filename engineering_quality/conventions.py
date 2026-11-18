"""Small deterministic structural checks, separate from normal unit tests."""
from __future__ import annotations

import ast
import re
import shutil
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path


CONVENTION_VERSION = 1


@dataclass(frozen=True)
class ConventionFinding:
    path: str
    rule: str
    detail: str


def check_conventions(root: Path, *, profile: str | None) -> dict:
    root = Path(root).resolve()
    if profile not in (None, "spring-java", "react-ts"):
        raise ValueError("UNKNOWN_CONVENTION_PROFILE")
    findings = []
    checked_files = []
    if profile is None:
        # The existing explicit profile opt-out means project-native source,
        # not a vacuous Java/React scan. This does not generate a scaffold.
        excluded = {".git", ".venv", "venv", "node_modules", "__pycache__"}
        paths = sorted(p for p in root.rglob("*") if p.is_file()
                       and not excluded.intersection(p.relative_to(root).parts)
                       and p.suffix in {".py", ".js"})
        for path in paths:
            relative = path.relative_to(root).as_posix()
            checked_files.append(relative)
            text = path.read_text(encoding="utf-8")
            if path.suffix == ".py":
                try:
                    tree = ast.parse(text, filename=relative)
                except SyntaxError as exc:
                    findings.append(ConventionFinding(relative, "SOURCE_SYNTAX_VALID", str(exc)))
                    continue
                for node in ast.walk(tree):
                    if isinstance(node, ast.ImportFrom) and any(a.name == "*" for a in node.names):
                        findings.append(ConventionFinding(relative, "EXPLICIT_IMPORTS_REQUIRED", "Wildcard import obscures dependencies"))
                    if isinstance(node, ast.ExceptHandler) and node.type is None:
                        findings.append(ConventionFinding(relative, "TYPED_EXCEPTION_REQUIRED", "Bare except catches process-control exceptions"))
                    if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                            and node.func.id in {"eval", "exec"}):
                        findings.append(ConventionFinding(relative, "STATIC_CODE_REQUIRED", "Avoid dynamic source execution"))
            else:
                node_binary = shutil.which("node")
                if node_binary is None:
                    findings.append(ConventionFinding(relative, "VALIDATOR_NOT_AVAILABLE", "node --check is required for native JavaScript"))
                else:
                    checked = subprocess.run([node_binary, "--check", str(path)],
                                             cwd=root, capture_output=True, text=True, timeout=30)
                    if checked.returncode:
                        findings.append(ConventionFinding(relative, "SOURCE_SYNTAX_VALID", "node --check rejected source"))
                if re.search(r"\beval\s*\(|\bnew\s+Function\s*\(", text):
                    findings.append(ConventionFinding(relative, "STATIC_CODE_REQUIRED", "Avoid dynamic source execution"))
    elif profile == "spring-java":
        for path in sorted((root / "src/main/java").rglob("*.java")):
            checked_files.append(path.relative_to(root).as_posix())
            text = path.read_text(encoding="utf-8")
            relative = path.relative_to(root).as_posix()
            if path.name.endswith("Controller.java") and "Repository" in text:
                findings.append(ConventionFinding(relative, "CONTROLLER_REPOSITORY_BOUNDARY",
                                                  "Controller must not depend directly on Repository"))
            if path.name.endswith("Repository.java") and "Controller" in text:
                findings.append(ConventionFinding(relative, "REPOSITORY_CONTROLLER_BOUNDARY",
                                                  "Repository must not depend on Controller"))
            if not re.search(r"\bpackage\s+[\w.]+\s*;", text):
                findings.append(ConventionFinding(relative, "JAVA_PACKAGE_REQUIRED",
                                                  "Java source needs an explicit package"))
    else:
        for path in sorted((root / "src").rglob("*.tsx")):
            checked_files.append(path.relative_to(root).as_posix())
            text = path.read_text(encoding="utf-8")
            relative = path.relative_to(root).as_posix()
            if "/features/" in f"/{relative}" and re.search(r"\bfetch\s*\(", text):
                findings.append(ConventionFinding(relative, "API_CLIENT_BOUNDARY",
                                                  "Feature component must use the API client"))
            if re.search(r"<img\b(?![^>]*\balt=)[^>]*>", text):
                findings.append(ConventionFinding(relative, "IMAGE_ALT_REQUIRED",
                                                  "Image requires alt text"))
            for tag in re.findall(r"<input\b[^>]*>", text):
                if re.search(r"\b(?:aria-label|aria-labelledby)\s*=\s*(['\"])(?!\s*\1)\S[^'\"]*\1",
                             tag):
                    continue
                identifier = re.search(r"\bid\s*=\s*['\"]([^'\"]+)['\"]", tag)
                if (identifier and re.search(
                        r"<label\b[^>]*\bhtmlFor\s*=\s*['\"]"
                        + re.escape(identifier.group(1)) + r"['\"]", text)):
                    continue
                findings.append(ConventionFinding(relative, "INPUT_LABEL_REQUIRED",
                                                  "Input needs an explicit accessible label"))
            if re.search(r"<(?:div|span)\b[^>]*\bonClick\s*=", text):
                findings.append(ConventionFinding(relative, "SEMANTIC_CLICK_TARGET_REQUIRED",
                                                  "Clickable non-semantic element needs a button or link"))
    if not checked_files:
        findings.append(ConventionFinding(".", "PROFILE_SOURCE_NOT_FOUND",
                                          "No source files match the selected convention profile"))
    return {"profile": profile, "convention_version": CONVENTION_VERSION,
            "checked_files": checked_files,
            "status": "FAIL" if findings else "PASS",
            "findings": [asdict(item) for item in findings]}
