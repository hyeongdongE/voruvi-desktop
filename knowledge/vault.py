"""Obsidian Vault 배치와 **atomic write**.

## Vault 는 왜 저장소 밖인가

두 이유가 같은 곳을 가리킨다.

1. §68 — Brain repository 와 AI Company source repository 는 분리한다.
2. `harness/fingerprint.py` 의 `tracked_files()` 는
   `git ls-files -c -o --exclude-standard` 를 쓴다. **untracked 파일도 지문에
   들어간다.** Vault 를 저장소 안에 두면 note 한 장을 쓰는 순간 코드 지문이
   바뀌어 진행 중 task 의 test/review 근거가 전부 STALE 이 된다. 지식을
   기록했다는 이유로 방금 통과한 검증이 무효가 되는 것은 회귀다.
   (`fingerprint.EXCLUDED_PREFIXES` 에 추가하는 방법도 있지만 그 파일은
   게이트의 일부이고 에이전트가 고칠 수 없다. 고쳐서도 안 된다 — 제외 목록에
   디렉터리를 늘리는 것은 게이트를 깎는 일이다.)

기본값은 `<repo>/../brain` 이고 `AI_COMPANY_BRAIN` 으로 바꾼다. 환경변수
override 는 `supervisor/workspace.py:state_home()` 이 쓰는 것과 같은 방식이다 —
새 config framework 를 만들지 않는다.

## Provider 는 이 파일들을 직접 쓰지 않는다

Vault 가 저장소 밖이므로 `harness/guard.py:_inspect_outside_project` 가
provider 의 `Write`/`Edit` 를 **이미 차단한다** (`WRITE_ALLOWED_OUTSIDE` 는
스크래치패드뿐). 새 금지 규칙을 만들 필요가 없었다. 정상 경로는 하나다:

    Codex / Claude / Agents  ──▶  python -m company knowledge ...
                                       ──▶  Gateway ──▶ Write Coordinator
                                            ──▶ version/conflict ──▶ atomic write
"""

from __future__ import annotations

import hashlib
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path

from . import schema
from .errors import KnowledgeUnavailable

ENV_VAULT = "AI_COMPANY_BRAIN"
ENV_DISABLED = "AI_COMPANY_BRAIN_DISABLED"

MARKER = "_system/WIKI_SCHEMA.md"


def default_vault_path(repository: Path | str | None = None) -> Path:
    override = os.environ.get(ENV_VAULT)
    if override:
        return Path(override).expanduser().resolve()
    root = Path(repository).resolve() if repository else Path.cwd().resolve()
    return (root.parent / "brain").resolve()


def disabled() -> bool:
    """Brain 을 껐는가. 껐으면 기존 AI Company 동작이 그대로 남는다 (§55)."""
    return os.environ.get(ENV_DISABLED, "").strip().lower() in {
        "1", "true", "yes", "on"}


@dataclass(frozen=True)
class VaultLayout:
    root: Path

    @property
    def raw(self) -> Path:
        return self.root / "raw"

    @property
    def inbox(self) -> Path:
        return self.raw / "inbox"

    @property
    def sources(self) -> Path:
        return self.raw / "sources"

    @property
    def assets(self) -> Path:
        return self.raw / "assets"

    @property
    def wiki(self) -> Path:
        return self.root / "wiki"

    @property
    def system(self) -> Path:
        return self.root / "_system"

    @property
    def index(self) -> Path:
        return self.wiki / "index.md"

    @property
    def log(self) -> Path:
        return self.wiki / "log.md"

    @property
    def overview(self) -> Path:
        """`overview` 는 root 특수 파일이 아니라 보통의 `type: concept` note 다.

        실제로 그것을 쓰는 것은 `schema.path_for()` 이므로 여기서도 같은
        mapping 에서 경로를 얻는다. 문자열을 따로 적어 두면 둘이 갈라지고,
        실제로 갈라져 있었다 — 이 property 가 `wiki/overview.md` 를 가리키는
        동안 note 는 `wiki/concepts/overview.md` 에 있었고, 그래서
        `bootstrap._has_overview_file()` 은 초기화된 Vault 에서도 늘 False 였다.
        """
        return self.wiki / schema.PAGE_DIRECTORIES["concept"] / "overview.md"

    @property
    def templates(self) -> Path:
        return self.system / "templates"

    @property
    def manifests(self) -> Path:
        return self.system / "manifests"

    @property
    def lint(self) -> Path:
        return self.system / "lint"

    @property
    def human_notes(self) -> Path:
        """사용자가 canonical Wiki 를 직접 고치지 않고도 생각을 넣는 자리 (§60)."""
        return self.raw / "inbox" / "human-notes"

    def directories(self) -> tuple[Path, ...]:
        return (
            self.inbox, self.sources, self.assets, self.human_notes,
            self.wiki, self.system, self.templates, self.manifests, self.lint,
            *(self.wiki / name for name in schema.SEEDED_DIRECTORIES),
        )


class Vault:
    """Vault 파일 접근. **내용 판정은 하지 않는다** — 그것은 schema 와 gateway 다."""

    def __init__(self, root: Path | str) -> None:
        self.layout = VaultLayout(Path(root).expanduser().resolve())

    # ------------------------------------------------------------- 상태

    @property
    def root(self) -> Path:
        return self.layout.root

    def exists(self) -> bool:
        return (self.root / MARKER).is_file()

    def require(self) -> "Vault":
        if disabled():
            raise KnowledgeUnavailable(
                f"Knowledge Layer 가 꺼져 있다 ({ENV_DISABLED})")
        if not self.exists():
            raise KnowledgeUnavailable(
                f"Vault 가 초기화되지 않았다: {self.root} "
                f"(`python -m company knowledge init` 필요)")
        return self

    # ------------------------------------------------------------- 경로

    def resolve(self, relative: str) -> Path:
        """Vault 안으로 제한된 경로 해석. 밖으로 나가는 경로는 거부한다."""
        candidate = (self.root / relative).resolve()
        if candidate != self.root and self.root not in candidate.parents:
            raise KnowledgeUnavailable(f"Vault 밖 경로: {relative}")
        return candidate

    def relative(self, path: Path) -> str:
        return str(Path(path).resolve().relative_to(self.root)).replace("\\", "/")

    # ------------------------------------------------------------- 읽기

    def read(self, relative: str) -> str:
        return self.resolve(relative).read_text(encoding="utf-8")

    def read_note(self, relative: str) -> schema.Note:
        return schema.parse(self.read(relative))

    def digest(self, relative: str) -> str:
        """디스크 내용의 sha256. 없으면 빈 문자열."""
        path = self.resolve(relative)
        if not path.is_file():
            return ""
        return hashlib.sha256(path.read_bytes()).hexdigest()

    def note_paths(self) -> list[str]:
        if not self.layout.wiki.is_dir():
            return []
        out = []
        for path in sorted(self.layout.wiki.rglob("*.md")):
            rel = self.relative(path)
            if rel in ("wiki/index.md", "wiki/log.md"):
                continue
            out.append(rel)
        return out

    # ------------------------------------------------------------- 쓰기

    def atomic_write(self, relative: str, text: str) -> str:
        """temp → flush+fsync → `os.replace`. 중간 상태를 아무도 읽지 않는다.

        같은 디렉터리에 temp 를 만드는 것이 핵심이다 — 다른 파일시스템에
        만들면 `os.replace` 가 atomic rename 이 아니라 copy 가 되어 Obsidian
        sync 나 다른 provider 가 **절반만 쓰인 파일**을 읽을 수 있다 (§13, §50).

        디렉터리 자신도 fsync 한다. 파일 내용은 flush 됐는데 디렉터리 entry 가
        안 됐으면 전원이 끊긴 뒤 파일이 사라진다.
        """
        target = self.resolve(relative)
        target.parent.mkdir(parents=True, exist_ok=True)
        data = text.encode("utf-8")
        handle, temp_name = tempfile.mkstemp(
            dir=str(target.parent), prefix=f".{target.name}.", suffix=".tmp")
        try:
            with os.fdopen(handle, "wb") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            try:
                os.replace(temp_name, target)
            except OSError as error:
                try:
                    from .file_diagnostics import report_replace_failure
                    report_replace_failure(temp_name, target, relative, error)
                except BaseException:
                    pass
                raise
        except BaseException:
            try:
                os.unlink(temp_name)
            except OSError:
                pass
            raise
        self._fsync_directory(target.parent)
        return hashlib.sha256(data).hexdigest()

    def stage(self, relative: str, text: str) -> tuple[str, str]:
        """내용을 temp 로 **먼저** 내구화하고 (hash, temp 경로) 를 돌려준다.

        ledger transaction 안에서 파일을 만들면 실패 시 되돌릴 것이 두 가지가
        된다. 그래서 순서를 나눈다: stage(파일 준비) → ledger 검사/기록 →
        commit_staged(rename) → COMMIT. rename 과 COMMIT 사이의 창은 남고,
        그때 깨지면 다음 읽기가 `EXTERNAL_EDIT_DETECTED` 로 **발화한다** —
        조용히 덮어쓰지 않는다. `docs/second-brain/FAILURE-MODES.md` 참조.
        """
        target = self.resolve(relative)
        target.parent.mkdir(parents=True, exist_ok=True)
        data = text.encode("utf-8")
        handle, temp_name = tempfile.mkstemp(
            dir=str(target.parent), prefix=f".{target.name}.", suffix=".tmp")
        with os.fdopen(handle, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        return hashlib.sha256(data).hexdigest(), temp_name

    def commit_staged(self, relative: str, temp_name: str) -> None:
        target = self.resolve(relative)
        os.replace(temp_name, target)
        self._fsync_directory(target.parent)

    @staticmethod
    def discard_staged(temp_name: str) -> None:
        try:
            os.unlink(temp_name)
        except OSError:
            pass

    def append(self, relative: str, text: str) -> None:
        """append-only 파일(`log.md`)에 덧붙인다. 기존 줄을 다시 쓰지 않는다."""
        target = self.resolve(relative)
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("a", encoding="utf-8") as stream:
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())

    @staticmethod
    def _fsync_directory(directory: Path) -> None:
        try:
            fd = os.open(str(directory), os.O_RDONLY)
        except OSError:
            return
        try:
            os.fsync(fd)
        except OSError:
            pass
        finally:
            os.close(fd)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 16), b""):
            digest.update(chunk)
    return digest.hexdigest()
