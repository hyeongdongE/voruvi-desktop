"""워크트리 코드 지문.

테스트/리뷰 결과가 '어떤 코드 상태에서' 나왔는지 못박기 위해 사용한다.
지문이 바뀌면(= 코드가 변경되면) 이전 pass 기록은 자동으로 무효가 되므로,
Fix 이후 Re-test 없이 Complete로 갈 수 없다.
"""

from __future__ import annotations

import hashlib
import os
import subprocess
from pathlib import Path


def _git(*args: str, cwd: Path) -> str:
    out = subprocess.run(
        ["/usr/bin/git", "-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null", *args],
        cwd=str(cwd),
        env={"PATH": "/usr/bin:/bin", "HOME": "/nonexistent",
             "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
             "GIT_OPTIONAL_LOCKS": "0"},
        capture_output=True,
        text=True,
        check=True,
    )
    return out.stdout


#: 지문에서 제외하는 경로. **코드가 아닌 것만** 넣는다.
#:
#: Company control-plane의 memory/ 는 지식이지 코드가 아니다. 고객 Project의
#: memory/ 는 제품 소스일 수 있으므로 project_source=True 에서는 제외하지 않는다.
#: 여기 넣지 않으면 task 완료 직후 episodic memory 를 기록하는 순간 지문이 바뀌어
#: 방금 통과한 검증이 전부 STALE 이 된다.
#:
#: >>> 이 목록은 게이트의 일부다. 여기에 소스 디렉터리를 넣으면 코드를 고쳐도
#: >>> 검증이 무효화되지 않게 되어 게이트가 무력화된다. 그래서 이 파일은
#: >>> 보호 대상이며 에이전트가 수정할 수 없다.
EXCLUDED_PREFIXES = (
    "memory/",
    "_workspace/harness.db",
)


def tracked_files(root: Path, *, project_source: bool = False) -> list[str]:
    """git이 추적 중이거나 추적 예정인 파일 목록. Project에는 Company 제외 규칙 없음."""
    raw = _git("ls-files", "-c", "-o", "--exclude-standard", "-z", cwd=root)
    return sorted(
        p
        for p in raw.split("\0")
        if p and (project_source or not p.startswith(EXCLUDED_PREFIXES))
    )


def worktree_fingerprint(root: Path, *, project_source: bool = False) -> str:
    """워크트리 내용의 sha256 지문. 고객 source에는 Company-only 제외를 쓰지 않는다."""
    h = hashlib.sha256()
    for rel in tracked_files(root, project_source=project_source):
        path = root / rel
        h.update(rel.encode("utf-8"))
        h.update(b"\0")
        try:
            h.update(hashlib.sha256(path.read_bytes()).digest())
        except (OSError, IsADirectoryError):
            # 심볼릭 링크 깨짐 등 - 경로만 반영하고 넘어간다.
            h.update(b"<unreadable>")
        h.update(b"\n")
    return h.hexdigest()


def head_ref(root: Path) -> str:
    """현재 HEAD 커밋 (커밋이 없으면 'no-commits')."""
    try:
        return _git("rev-parse", "HEAD", cwd=root).strip()
    except subprocess.CalledProcessError:
        return "no-commits"
