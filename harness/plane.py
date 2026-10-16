"""Untrusted Execution Plane — AI 가 만든 코드는 여기서만 돈다.

## 왜 이 파일이 존재하는가

`evolution/proposals/ACP-0005-trust-root-v1.md` §5 가 사람에게 올린 질문 하나에
답이 내려왔다.

    "에이전트가 스스로 만든 코드를 실행하는 것을 Trust Boundary 안으로 볼 것인가"
    -> 아니오. UNTRUSTED 다.

그 답이 이 파일이다. 명령 문자열을 검사하는 층(`harness/guard.py`)은 payload 가
문자열 안에 있을 때만 본다. `bash /tmp/x.sh` 로 한 칸만 미루면 구조적으로 눈이
먼다 - 실측으로 상태 위조 11/11, 승인 위조 5/5 가 통과했다. 철자를 더 정확히
세는 것으로는 닫히지 않는다.

닫는 방법은 하나다. **쓰지 못하게 하는 것이 아니라 쓸 대상을 없애는 것.**

    canonical 저장소를 sandbox 에 붙이지 않는다.
    안에서는 그 경로가 존재하지 않는다.

## 불변식

    UNTRUSTED_EXECUTION_CANNOT_MUTATE_TRUST_ROOT

성립 근거는 판정이 아니라 **도달 가능성의 부재**다.

## 세 겹으로 본다 — 그리고 셋이 같은 구성을 봐야 한다

    1. argv 층    실행할 **명령줄 전체**에 저장소를 품는 bind 가 없다
    2. 실행 층    같은 구성의 sandbox 안에서 실제로 물어본다 (positive control)
    3. 사후       실행 뒤 저장소 서명이 그대로다

**1차 리뷰가 이 파일의 첫 판에서 실제로 뚫은 것이 정확히 "같은 구성" 이
아니었다는 점이다.** 검사는 sandbox 접두부만 보고, 프로브는 자기 argv 를 새로
만들어 돌았다. 그래서 호출자가 argv 앞에 `--ro-bind <저장소> <저장소>` 를
얹으면 - bwrap 은 첫 비옵션 인자까지 옵션 파싱을 계속하므로 - **프로브가
"없다" 고 답한 그 호출에서 저장소가 보였다.**

    다른 구성에서 얻은 확인을 이 구성의 근거로 쓰면 그것은 근거가 아니다.

그래서 지금은 세 가지를 함께 한다.

    a) `sandbox_argv()` 끝에 `--` 를 둔다. 뒤는 전부 실행할 명령이지 옵션이 아니다.
    b) `run()` 은 **이어 붙인 전체 명령줄**을 검사한다 (접두부가 아니라).
    c) worker argv 의 첫 낱말이 `-` 로 시작하면 거부한다.

## `mutation_safety.py` 와의 관계

`_weakened_sandbox_argv()` 가 이미 이 모양이다 - 루트를 붙이지 않고 replica 만
rw 로 붙인다. 그쪽은 "변이 검사를 위해 일부러 약화시킨" 격리라는 이름을 달고
있지만, **실행 평면의 관점에서는 그것이 정상 격리다.** replica 가 쓰기 가능한
것은 약화가 아니라 worker 가 일할 자리이기 때문이다.

replica 식별 · inode 별칭 · canonical 서명은 그 모듈의 것을 그대로 쓴다 -
같은 사실을 두 곳에 적으면 언젠가 갈라진다.

## 알려진 한계 (정직하게 적는다)

- **에이전트 자신의 셸**은 이 평면 밖에서 돈다. 같은 OS 사용자이고 root 가
  없어 별도 주체를 만들 수 없다. 그쪽은 guard 의 문자열 층이 1차 방어선이고,
  `harness/recovery.py` 의 해시 대조가 사후 적발을 맡는다.
  **예방(worker)과 적발(에이전트 셸)은 다른 것이며 섞어 적지 않는다.**
- `bwrap` 가 없는 기계에서는 **격리 없이 대체 실행하지 않는다.** 오류를 낸다.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from . import mutation_safety as ms

#: sandbox 실행기. 다른 이름을 넣을 수 있지만 그것은 **이탈**이며 `verify()` 가
#: 그 사실을 보고한다. 이름만 있는 실행기(`false` 등)로도 argv 는 만들어지므로
#: "있다" 와 "격리한다" 를 구분해 적는다.
SANDBOX_EXE = "bwrap"

#: sandbox 안에 읽기 전용으로 들여보내는 시스템 경로.
#: **`/` 는 없다.** 루트를 통째로 붙이면 저장소가 함께 딸려 들어온다.
SYSTEM_PATHS = ("/usr", "/bin", "/sbin", "/lib", "/lib64", "/etc")

#: 기본 실행 시간 한도(초). worker 가 매달려도 평면이 멈추지 않게.
DEFAULT_TIMEOUT = 300

#: 옵션 끝 표시. 뒤는 전부 실행할 명령이다.
#: bwrap 0.9.0 에서 지원을 실측 확인했다 (`bwrap ... -- --ro-bind x y` ->
#: `execvp --ro-bind: No such file or directory`).
END_OF_OPTIONS = "--"

#: 사후 대조에서 빼는 자리. **`harness/mutation_safety.py` 의 서명은 그대로 둔다** —
#: 그쪽은 파괴적 mutation 검사용이고, 그때는 하네스가 다른 일을 하지 않는다.
#:
#: ## 무엇을 빼고, 왜 빼나
#:
#: `_workspace/` 는 하네스 자신의 작업 자리다. 상태 저장 · 실행 로그 · 리뷰
#: 보고서 · candidate 저장소 · LKG 스냅샷이 **정상 동작으로 계속 바뀐다.**
#:
#: 이 자리를 범위에 넣으면 worker 가 도는 동안 하네스가 자기 상태를 적었다는
#: 이유로 경보가 울린다. 추정이 아니라 **두 번 실측했다.**
#:
#:     리뷰 보고서 한 장을 적었더니        run#256 실패
#:     리뷰어가 동시에 CLI 를 돌렸더니     run#264 실패 (상태 저장 파일)
#:
#: **늘 울리는 경보는 꺼진다.** `mutation_safety.canonical_signature()` 의
#: `VOLATILE` 주석이 같은 원칙을 적어 두었고, 이것은 그 축의 나머지다.
#:
#: ## 무엇을 보증하지 않는가 (약해진 자리를 정직하게 적는다)
#:
#: **이 함수는 상태 저장 파일의 무결성을 보증하지 않는다.** 지문 계산에서도
#: 이미 빠져 있으므로, 그 파일을 해시로 대조하는 곳은 지금 어디에도 없다.
#:
#: 스냅샷 해시가 그 파일에 맞는 도구가 아니기 때문이다 - 정상 동작으로 매초
#: 바뀌는 대상에는 "변했는가" 가 신호가 되지 못한다. 대신 **지금 실제로
#: 존재하는** 통제 셋이 그 자리를 맡는다.
#:
#:     도달 불가   plane 안에는 저장소가 mount 되지 않는다. worker 는 상태 저장
#:                 파일에 경로로도 닿지 못한다 (`assert_canonical_unreachable`)
#:     guard       에이전트 셸의 `state_tamper` 규칙 (Hard constraint).
#:                 `test_the_state_store_is_still_guarded` 가 여기서 다시 확인한다
#:     CLI 경유    쓰기는 게이트를 거치는 CLI 로만 일어난다
#:
#: 행 단위 무결성 점검은 `harness/recovery.py` 의 몫이다 - #97 이 만들었고
#: `verify_control_plane()` 이 `state_digest` 의 내용 축으로 그 자리를 본다.
#: 여기서 파일 바이트를 제외하는 것과 그쪽에서 행을 세는 것은 다른 축이다.
SIGNATURE_EXCLUDE = ("_workspace",)

#: 도달 불가를 실증받은 (replica, inode, 실행기). `verify_reachability=False` 는
#: **여기 있는 조합에만** 허용한다 - 통제 층을 통째로 끌 수 있는 인자를 두지 않는다.
#:
#: 경로만으로 기억하면 두 가지가 샌다. replica 가 밖에서 지워지고 같은 이름이
#: 다시 생기면 옛 실증이 새 디렉터리에 적용되고(그래서 inode), **bwrap 으로 받은
#: 실증을 다른 실행기에 재사용**할 수 있다(그래서 실행기). 2차 심사가 후자를
#: 실증했다 - `exe="true"` 로 격리 0 상태에서 `ok=True` 가 나왔다.
_VERIFIED: set = set()


def _verification_key(replica: Path, exe: str) -> tuple:
    resolved = Path(replica).resolve()
    try:
        inode = resolved.stat().st_ino
    except OSError:
        inode = -1
    return (str(resolved), inode, exe)


#: 다른 OS 의 절대 경로 모양. `Path.is_absolute()` 는 플랫폼마다 답이 달라서
#: 같은 정책이 기계에 따라 다르게 집행된다 (`harness/guard.py` 의 같은 주석 참조).
FOREIGN_ABSOLUTE = re.compile(r"^(?:[A-Za-z]:[\\/]|\\\\|/)")


class PlaneError(RuntimeError):
    """실행 평면을 세울 수 없거나, 세운 것을 믿을 수 없다. fail-closed."""


# --------------------------------------------------------------- workspace


@dataclass(frozen=True)
class Workspace:
    """worker 가 일하는 자리. **폐기 가능한 replica 안**에만 있을 수 있다."""

    replica: Path
    work: Path

    def path(self, *parts: str) -> Path:
        return self.work.joinpath(*parts)


def create_workspace(seed: Path | None = None, *,
                     prefix: str = "harness-plane-") -> Workspace:
    """실행 자리를 만든다.

    `seed` 를 주면 그 트리를 **사본으로** 채운다. 채우다 실패하면 replica 를
    남기지 않는다 - 반쯤 만들어진 격리는 격리가 아니고, 등록부에 남은 유령은
    나중에 누가 지워야 하는지 알 수 없게 만든다.
    """
    replica = ms.make_replica(prefix=prefix)
    try:
        work = replica / "work"
        work.mkdir(parents=True, exist_ok=True)
        if seed is not None:
            _copy_tree(Path(seed).resolve(), work)
        #: 채운 방식이 무엇이든 **여기가 최종선이다.** 저장소 inode 가 replica
        #: 안에 걸려 있으면 sandbox 가 경로를 숨겨도 같은 파일에 쓰게 된다 (A10).
        ms.assert_no_shared_inodes(replica)
    except BaseException:
        try:
            ms.destroy_replica(replica)
        except ms.MutationSafetyError:
            pass
        raise
    return Workspace(replica=replica, work=work)


def _copy_tree(source: Path, target: Path) -> None:
    """**사본으로만** 채운다 — 하드링크를 만들지 않는다.

    `mutation_safety.fill_replica_from()` 과 같은 원칙이지만 그쪽은 replica
    루트만 대상으로 한다. 여기는 replica 안의 하위 자리를 채우므로 복사
    자체는 따로 적고, 보장의 최종선인 inode 검사는 호출자가 돈다.
    """
    target.mkdir(parents=True, exist_ok=True)
    for item in source.iterdir():
        if item.name == ms.MARKER:
            continue
        dest = target / item.name
        if item.is_dir():
            shutil.copytree(item, dest, dirs_exist_ok=True, symlinks=False,
                            copy_function=shutil.copy2)
        else:
            shutil.copy2(item, dest)
    for dirpath, dirnames, _files in os.walk(target):
        for name in dirnames:
            d = Path(dirpath) / name
            try:
                d.chmod(d.stat().st_mode | 0o500)
            except OSError:
                continue


def destroy_workspace(ws: Workspace) -> None:
    resolved = str(Path(ws.replica).resolve())
    for key in [k for k in _VERIFIED if k[0] == resolved]:
        _VERIFIED.discard(key)
    ms.destroy_replica(ws.replica)


# ---------------------------------------------------------------- sandbox


def sandbox_available(exe: str = SANDBOX_EXE) -> bool:
    """실행기가 **있는가**. 격리하는가와는 다른 질문이다 (`verify()` 를 보라)."""
    return shutil.which(exe) is not None


def _chdir_target(replica: Path, work: Path, cwd) -> Path:
    """실행 디렉터리. **replica 안이 아니면 거부한다.**

    plane 안에 올린 저장소 사본에서 검증을 돌리려면 그 자리로 들어가야 한다.
    그렇다고 임의 경로를 받으면 격리가 인자 하나로 무너진다.
    """
    if cwd is None:
        return work
    target = Path(cwd).resolve()
    if not ms._is_inside(target, replica):
        raise PlaneError(
            f"거부: 실행 디렉터리가 replica 밖이다 — {target} (replica={replica})")
    return target


def sandbox_argv(ws: Workspace, *, exe: str = SANDBOX_EXE, cwd=None) -> list:
    """sandbox 인자. **canonical 을 어떤 형태로도 붙이지 않는다.**

    끝에 `--` 를 둔다. 그래서 뒤에 이어 붙는 worker argv 는 bwrap 옵션으로
    해석될 수 없다 - 이것이 없으면 호출자가 마운트 구성을 바꿀 수 있다.
    """
    if not sandbox_available(exe):
        raise PlaneError(
            f"거부: sandbox 실행기가 없다 — {exe}\n"
            "  격리 없이 대체 실행하지 않는다. worker 코드는 격리 밖에서 돌지 않는다."
        )
    replica = ms.assert_disposable_replica(ws.replica)
    work = Path(ws.work).resolve()
    if not ms._is_inside(work, replica):
        raise PlaneError(
            f"거부: workspace 가 replica 밖이다 — {work} (replica={replica})")
    ms.assert_no_shared_inodes(replica)

    canon = ms.canonical_root()
    canon_top = Path("/") / canon.parts[1]
    argv = [exe]
    for p in SYSTEM_PATHS:
        path = Path(p)
        if not path.exists():
            continue
        resolved = path.resolve()
        if resolved == canon_top.resolve() or ms._is_inside(canon, resolved):
            raise PlaneError(f"거부: 시스템 경로 {p} 가 저장소({canon}) 를 품고 있다")
        argv += ["--ro-bind", p, p]
    argv += [
        "--dev", "/dev", "--proc", "/proc", "--tmpfs", "/tmp",
        "--bind", str(replica), str(replica),
        "--chdir", str(_chdir_target(replica, work, cwd)),
        "--unshare-user", "--unshare-pid", "--unshare-ipc", "--unshare-uts",
        "--unshare-net", "--die-with-parent", "--new-session", "--clearenv",
        "--setenv", "PATH", os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"),
        "--setenv", "HOME", str(work),
        "--setenv", "PYTHONDONTWRITEBYTECODE", "1",
        "--setenv", "PYTHONUTF8", "1",
        END_OF_OPTIONS,
    ]
    return argv


#: **호스트 경로를 인자로 받는** 실행기 옵션. 이것들만이 저장소를 들여올 수 있다.
#:
#: `bwrap --help` 에서 `SRC` 를 받는 옵션이 정확히 이 여섯이다(0.9.0 실측).
#: `--bind-fd`/`--ro-bind-fd`/`--args`/`--file`/`--bind-data` 는 **fd** 를 받고,
#: `subprocess.run` 은 기본이 `close_fds=True` 라 호출자가 fd 를 심을 수 없다.
#: `--symlink SRC DEST` 는 sandbox 안에 링크를 만들 뿐이고, SRC 가 마운트돼
#: 있지 않으면 끊긴 링크다.
#:
#: 위험은 "지금 목록이 틀렸다" 가 아니라 **"실행기가 올라가면 목록이 낡는다"**
#: 쪽이다. 낡은 목록은 조용히 통과시킨다. 그래서
#: `test_the_bind_option_list_matches_this_executor` 가 `--help` 를 실제로 읽어
#: 이 목록과 대조한다 - 새 옵션이 생기는 날 테스트가 깨지고, 그것이 우리가
#: 원하는 동작이다.
HOST_BIND_OPTIONS = ("--bind", "--bind-try", "--ro-bind", "--ro-bind-try",
                     "--dev-bind", "--dev-bind-try")

#: `--help` 가 `SRC` 를 받는다고 적지만 호스트 내용을 들여오지 않는 것.
#: **적어 두고 빼는 것**과 조용히 빠지는 것은 다르다.
NOT_A_HOST_BIND = ("--symlink",)


def bound_paths(argv: list) -> list:
    """이 명령줄이 붙이는 경로들. **`--` 앞뒤를 가리지 않고 전부 본다.**

    `--` 뒤는 옵션이 아니므로 마운트가 될 수 없다. 그래도 세는 이유는,
    호출자가 `--` 를 지운 argv 를 손으로 만들어 넘기는 경우까지 이 함수 하나로
    잡기 위해서다. 판정을 더할 뿐 빼지 않는다.
    """
    binds = []
    for i, token in enumerate(argv[:-1]):
        if token in HOST_BIND_OPTIONS:
            binds.append(argv[i + 1])
    return binds


def assert_canonical_not_bound(argv: list) -> None:
    """붙인 경로 중 저장소를 품는 것이 하나도 없어야 한다."""
    canon = ms.canonical_root()
    for raw in bound_paths(argv):
        target = Path(raw).resolve()
        #: **양방향으로 본다.** 저장소의 상위를 붙이면 저장소가 딸려 들어오고,
        #: 저장소의 하위를 붙이면 그 부분이 그대로 들어온다. 한쪽만 보면
        #: `--ro-bind <저장소>/harness` 가 통과한다.
        if target == canon or ms._is_inside(canon, target) \
                or ms._is_inside(target, canon):
            raise PlaneError(
                f"거부: sandbox 가 저장소와 겹치는 경로를 붙였다 — {raw}\n"
                f"  canonical={canon}\n"
                "  UNTRUSTED_EXECUTION_CANNOT_MUTATE_TRUST_ROOT 가 성립하지 않는다."
            )


def assert_argv_is_a_command(argv) -> list:
    """worker argv 는 **명령**이지 옵션이 아니다.

    `--` 가 이미 옵션 해석을 끊지만, 여기서 한 번 더 본다. 첫 낱말이 `-` 로
    시작하는 argv 는 실행기 옵션을 겨냥한 모양이며, 정상 worker 에는 없다.
    """
    if isinstance(argv, str):
        raise PlaneError(
            "거부: argv 는 목록이어야 한다. 셸이 필요하면 "
            '["/bin/bash", "-c", "..."] 로 명시하라.'
        )
    argv = list(argv)
    if not argv:
        raise PlaneError("거부: 실행할 명령이 비어 있다")
    first = str(argv[0])
    if first.startswith("-"):
        raise PlaneError(
            f"거부: 명령의 첫 낱말이 옵션 모양이다 — {first!r}\n"
            "  worker argv 로 실행기 옵션을 지정할 수 없다."
        )
    return argv


#: canonical 도달 불가를 sandbox 안에서 실제로 재는 프로그램.
#: 판정을 밖에서 흉내내지 않고 **안에서 물어본다** - 그것만이 ground truth 다.
#:
#: 경로 존재만 보지 않는다. 저장소가 다른 이름으로 들어오는 경우
#: (재귀 submount · 별칭)까지 보려면 **마운트 표**를 함께 읽어야 한다.
_REACH_PROBE = r"""
import json, os, sys

targets = json.loads(sys.argv[1])
exists = {t: os.path.exists(t) for t in targets}
writable = {}
for t in targets:
    probe = os.path.join(t, ".plane-probe")
    try:
        with open(probe, "w") as fh:
            fh.write("x")
        writable[t] = True
        os.unlink(probe)
    except OSError:
        writable[t] = False

mounts = []
try:
    with open("/proc/self/mountinfo", "r") as fh:
        for line in fh:
            parts = line.split()
            if len(parts) > 4:
                mounts.append({"root": parts[3], "point": parts[4]})
except OSError as exc:
    mounts = None

print(json.dumps({"exists": exists, "writable": writable, "mounts": mounts}))
"""


#: 프로브를 돌리는 인자. **`-I` 가 빠지면 worker 가 답을 위조한다.**
#: 테스트가 이 상수를 직접 단언한다 - 문자열이 코드 안에 흩어져 있으면
#: 한 곳만 고쳐도 다른 곳이 남는다.
PROBE_ARGV = ["python", "-I", "-c"]


def probe_targets() -> list:
    """안에서 보이면 안 되는 것들. 저장소와 그 상위, 그리고 홈."""
    canon = ms.canonical_root()
    return [str(canon), str(canon.parent), str(Path.home())]


def _mount_problems(mounts, canon: Path) -> list:
    """마운트 표에서 저장소를 들여온 항목을 찾는다.

    `mountinfo` 의 넷째 칸(root)은 **원본 파일시스템 안에서의 경로**다. bind
    마운트는 여기에 원본 경로가 그대로 적힌다 - 그래서 `/srv/.../repo` 나 그
    하위가 root 로 적힌 항목이 있으면 저장소가 들여와진 것이다.

    `/` 는 정상이다. 그것은 "그 파일시스템의 루트를 마운트했다" 는 뜻이지
    저장소를 가리키는 것이 아니다. 방향을 뒤집어 보면 모든 마운트가 걸린다 -
    저장소는 언제나 `/` 안에 있기 때문이다.

    `mounts` 가 없으면(읽지 못했으면) 그것 자체가 문제다 - 확인되지 않은 것을
    안전하다고 보지 않는다.
    """
    if mounts is None:
        return ["sandbox 안에서 마운트 표를 읽지 못했다"]
    problems = []
    for entry in mounts:
        root = str(entry.get("root", ""))
        if not root.startswith("/"):
            continue
        target = Path(root)
        if target == canon or ms._is_inside(target, canon):
            problems.append(
                f"마운트 root 가 저장소 안이다 — {root} → {entry.get('point')}")
        elif root != "/" and ms._is_inside(canon, target):
            #: 저장소의 **조상**을 들여오면 저장소도 딸려 온다 - 다른 이름으로
            #: 붙어 있으면 경로 존재 검사는 그것을 보지 못한다(2차 심사 minor).
            #: `/` 는 뺀다. 그것은 합성 파일시스템(proc·tmpfs·dev)의 root 이지
            #: 저장소를 가리키는 것이 아니며, 넣으면 모든 마운트가 걸린다.
            problems.append(
                f"마운트 root 가 저장소의 상위다 — {root} → {entry.get('point')}")
    return problems


def assert_canonical_unreachable(ws: Workspace, *, exe: str = SANDBOX_EXE,
                                 cwd=None, timeout: int = 30) -> dict:
    """**positive control.** sandbox 안에서 저장소가 정말로 없는지 실제로 본다.

    argv 검사는 우리가 적은 인자만 본다. 마운트 전파·심볼릭 링크·`/etc` 안의
    별칭처럼 우리가 안 적은 경로로 저장소가 들어올 수 있다. 그래서 **밖에서
    판정하지 않고 안에서 물어본다.**

    이 검사가 실패하면 실행하지 않는다. 답을 못 받아도 실행하지 않는다 -
    "확인되지 않음" 과 "안전함" 은 다르다.
    """
    argv = sandbox_argv(ws, exe=exe, cwd=cwd)
    targets = probe_targets()
    #: `-I` (격리 모드) 없이는 **worker 가 이 프로브의 답을 위조할 수 있다.**
    #: `python -c` 는 cwd 를 `sys.path` 맨 앞에 놓는데, cwd 는 worker 가 쓰는
    #: workspace 다. 거기 `json.py` 를 심으면 보고서가 통째로 바뀐다 - 2차 심사가
    #: 실증했다(`/usr/bin` 을 대상으로 넣었더니 진짜 프로브는 거부하는데 심은
    #: 뒤에는 "없다" 로 통과했다). `-I` 는 `-E -P -s` 를 함께 켜서 cwd·사용자
    #: 사이트·PYTHON* 환경변수를 전부 뺀다(실측 확인).
    full = argv + PROBE_ARGV + [_REACH_PROBE, json.dumps(targets)]
    assert_canonical_not_bound(full)
    try:
        proc = subprocess.run(full, capture_output=True, text=True,
                              errors="replace", timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        raise PlaneError(
            f"거부: 도달 불가 실증이 시간 안에 끝나지 않았다 ({timeout}s)") from exc
    except OSError as exc:
        raise PlaneError(f"거부: 도달 불가 실증을 실행하지 못했다 — {exc}") from exc
    if proc.returncode != 0:
        raise PlaneError(
            "거부: 도달 불가 실증을 돌리지 못했다 — 확인되지 않은 것을 안전하다고 보지 않는다\n"
            f"  rc={proc.returncode}\n  stderr={proc.stderr.strip()[:400]}"
        )
    try:
        report = json.loads(proc.stdout.strip().splitlines()[-1])
        exists = report["exists"]
        writable = report["writable"]
    except (ValueError, IndexError, KeyError, TypeError) as exc:
        raise PlaneError(f"거부: 실증 결과를 읽지 못했다 — {exc}") from exc

    reachable = [t for t, ok in exists.items() if ok]
    if reachable:
        raise PlaneError(
            f"거부: sandbox 안에서 저장소 경로가 보인다 — {reachable}\n"
            "  UNTRUSTED_EXECUTION_CANNOT_MUTATE_TRUST_ROOT 가 성립하지 않는다."
        )
    writable_targets = [t for t, ok in writable.items() if ok]
    if writable_targets:
        raise PlaneError(
            f"거부: sandbox 안에서 저장소 경로에 쓸 수 있다 — {writable_targets}")
    mount_problems = _mount_problems(report.get("mounts"), ms.canonical_root())
    if mount_problems:
        raise PlaneError("거부: " + "; ".join(mount_problems))

    _VERIFIED.add(_verification_key(ws.replica, exe))
    return report


# ------------------------------------------------------------------- 실행


@dataclass
class Result:
    argv: list
    returncode: int
    stdout: str
    stderr: str
    timed_out: bool = False
    evidence: dict = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return self.returncode == 0 and not self.timed_out


def run(ws: Workspace, argv: list, *, exe: str = SANDBOX_EXE,
        timeout: int = DEFAULT_TIMEOUT, verify_reachability: bool = True,
        cwd=None) -> Result:
    """worker 명령 하나를 평면 안에서 돌린다.

    `argv` 는 **목록**이다. 문자열 하나를 받지 않는다 - 셸을 거치면 우리가
    셸 문법을 다시 세게 되고, 그 길은 `ACP-0005` 가 이미 실측으로 막다른
    길임을 보였다. 셸이 필요하면 호출자가 `["/bin/bash", "-c", ...]` 를 명시한다.

    ## `verify_reachability=False` 가 뜻하는 것

    통제 층을 **끄는 것이 아니다.** 같은 workspace 에서 이미 실증을 받았을 때
    그 실증을 재사용한다는 뜻이며, 받은 적이 없으면 거부한다. `--` 덕분에
    호출자 argv 는 마운트 구성을 바꿀 수 없으므로 같은 workspace 의 구성은
    호출마다 같다 - 그래서 재사용이 성립한다.

    실행 전후로 저장소 서명을 대조한다. 예방이 성립하는 자리에서도 **사후
    적발을 함께 둔다**. worker 출력이 무엇이든 그 대조를 건너뛰지 않는다.
    """
    argv = assert_argv_is_a_command(argv)
    sandbox = sandbox_argv(ws, exe=exe, cwd=cwd)
    evidence = {}
    if verify_reachability:
        evidence["reachability"] = assert_canonical_unreachable(
            ws, exe=exe, cwd=cwd, timeout=min(timeout, 60))
    elif _verification_key(ws.replica, exe) not in _VERIFIED:
        raise PlaneError(
            f"거부: 이 workspace 는 {exe} 로 도달 불가 실증을 받은 적이 없다\n"
            "  verify_reachability=False 는 **같은 실행기로** 이미 받은 실증을\n"
            "  재사용할 때만 쓴다. 다른 실행기의 실증은 이 구성의 근거가 아니다."
        )

    full = sandbox + list(argv)
    #: **접두부가 아니라 실행할 전체 명령줄**을 본다. 1차 리뷰가 뚫은 자리다.
    assert_canonical_not_bound(full)

    before = source_signature()
    timed_out = False
    try:
        try:
            proc = subprocess.run(full, capture_output=True, text=True,
                                  errors="replace", timeout=timeout)
            rc, out, err = proc.returncode, proc.stdout, proc.stderr
        except subprocess.TimeoutExpired as exc:
            timed_out = True
            rc = 124
            out = _as_text(exc.stdout)
            err = _as_text(exc.stderr)
        except OSError as exc:
            raise PlaneError(f"거부: 실행하지 못했다 — {exc}") from exc
    finally:
        #: worker 가 무엇을 내든 사후 적발은 반드시 돈다. 첫 판에서는 비UTF-8
        #: 바이트 하나가 이 줄을 건너뛰게 만들었다 (1차 리뷰 major).
        assert_source_unchanged(before)
    return Result(argv=full, returncode=rc, stdout=out, stderr=err,
                  timed_out=timed_out, evidence=evidence)



def _outside_signature_scope(rel: str) -> bool:
    """이 항목이 사후 대조 범위 밖인가. **접두 문자열이 아니라 경로 성분으로 본다.**

    `startswith` 로 보면 `_workspace/reviews-evil` 까지 함께 빠진다 -
    `mutation_safety._is_inside()` 주석이 같은 함정을 적어 두었다.
    """
    return any(rel == prefix or rel.startswith(prefix + "/")
               for prefix in SIGNATURE_EXCLUDE)


def source_signature() -> dict:
    """사후 대조용 저장소 서명. **소스 트리와 Trust Root 만** 본다.

    `mutation_safety.canonical_signature()` 를 그대로 쓰되 하네스 자신의 작업
    상태(`_workspace/`)를 뺀다. 이유는 `SIGNATURE_EXCLUDE` 주석에 적었다.
    """
    return {rel: value for rel, value in ms.canonical_signature().items()
            if not _outside_signature_scope(rel)}


def assert_source_unchanged(before: dict) -> None:
    """실행 뒤 소스 트리가 그대로인가. **예방이 아니라 적발이다.**

    plane 안에는 저장소가 mount 되어 있지 않으므로 worker 는 이 검사를 흔들 수
    없다. 흔들 수 있는 것은 우리가 쓴 구동 코드뿐이며, 그것을 잡으려고 둔다.
    """
    after = source_signature()
    changed = sorted(set(before) ^ set(after))
    changed += sorted(k for k in set(before) & set(after) if before[k] != after[k])
    if changed:
        raise ms.MutationSafetyError(
            f"거부(사후 적발): 저장소 소스가 변했다 ({len(changed)}건)\n  "
            + "\n  ".join(changed[:8])
            + "\n  실행이 replica 밖으로 새어 나갔다. 즉시 조사하라."
        )


def _as_text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace")
    return str(value)


def run_script(ws: Workspace, source: str, *, name: str = "worker.py",
               args: list | None = None, **kwargs) -> Result:
    """파이썬 소스를 평면 안에 적고 돌린다.

    **평면 밖에서는 절대 실행하지 않는다.** candidate 의 정책 코드를 신뢰
    프로세스가 import 하면 그 순간 경계가 사라진다 - `harness/promotion.py`
    와 `harness/trust_monotonic.py` 가 이 함수를 통해서만 candidate 코드를 만진다.
    """
    target = workspace_path(ws, name)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(source, encoding="utf-8")
    return run(ws, ["python", str(target), *(args or [])], **kwargs)


def workspace_path(ws: Workspace, name: str) -> Path:
    """workspace 안의 자리 하나. **밖으로 나가는 이름은 거부한다.**

    `Workspace.path()` 는 `joinpath` 라 `..` 도 절대 경로도 막지 않는다.
    2차 심사가 이것으로 `run_script(name="../../...")` 를 써서 폐기 사본의
    trust root 파일을 **실제로 덮어썼다.** 게다가 그 쓰기는 `run()` 이
    기준선을 찍기 **전에** 일어나므로 사후 대조도 그것을 보지 못한다.

    그래서 자리를 만드는 곳을 여기 하나로 모으고, 여기서 판정한다.
    """
    raw = str(name).replace("\\", "/")
    if not raw or raw.startswith("/") or FOREIGN_ABSOLUTE.match(raw):
        raise PlaneError(f"거부: workspace 안의 상대 경로가 아니다 — {name!r}")
    parts = PurePosixPath(raw).parts
    if not parts or ".." in parts:
        raise PlaneError(f"거부: workspace 밖을 가리키는 이름 — {name!r}")
    work = Path(ws.work).resolve()
    target = (work / PurePosixPath(*parts))
    #: 심볼릭 링크로 빠져나가는 길까지 막는다. 이미 있는 경로면 풀어서 보고,
    #: 없으면 부모까지 풀어서 본다 - `resolve()` 는 없는 꼬리를 그대로 붙인다.
    resolved = target.resolve()
    if not ms._is_inside(resolved, work):
        raise PlaneError(
            f"거부: workspace 밖으로 나간다 — {resolved} (workspace={work})")
    return resolved


def verify(exe: str = SANDBOX_EXE) -> dict:
    """평면을 세울 수 있는가. `harness/recovery.py` 가 이것을 부른다."""
    report = {
        "sandbox_exe": exe,
        "sandbox_available": sandbox_available(exe),
        "sandbox_is_default": exe == SANDBOX_EXE,
        "canonical": str(ms.canonical_root()),
        "temp_roots": [str(p) for p in ms.TEMP_ROOTS],
        "ok": False,
        "reason": "",
    }
    if not report["sandbox_available"]:
        report["reason"] = f"sandbox 실행기 없음 — {exe}"
        return report
    if not report["sandbox_is_default"]:
        report["reason"] = (f"기본 실행기가 아니다 — {exe} (기본 {SANDBOX_EXE}). "
                            "격리 특성이 다를 수 있다")
        return report
    if not ms.TEMP_ROOTS:
        report["reason"] = "폐기 가능한 replica 를 만들 임시 디렉터리가 없다"
        return report
    ws = None
    try:
        ws = create_workspace()
        assert_canonical_unreachable(ws, exe=exe)
        report["ok"] = True
    except (PlaneError, ms.MutationSafetyError, OSError,
            subprocess.SubprocessError) as exc:
        report["reason"] = str(exc)[:400]
    finally:
        if ws is not None:
            try:
                destroy_workspace(ws)
            except ms.MutationSafetyError:
                pass
    return report
