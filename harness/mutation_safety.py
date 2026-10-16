"""DESTRUCTIVE_SECURITY_MUTATION_MUST_USE_DISPOSABLE_REPLICA

## 이 파일이 존재하는 이유 — 실제로 일어난 사고

Execution Isolation 을 검증하면서 "테스트가 진짜로 방어를 검사하는가" 를 보려고
sandbox 의 `--ro-bind` 를 `--bind` 로 바꾼 **약화된** 격리에서 공격 corpus 를
돌렸다. 그 corpus 의 대상 경로는 저장소의 절대경로였다.

    R = str(ROOT)                     # /srv/ai-company/repo
    ("vcs mutation", f"cd {R} && git reset --hard HEAD~1")

보호를 없앤 상태에서 실제 공격을 실제 저장소에 쏜 것이다. `git reset --hard`
가 실행됐고 미커밋 수정분 이틀치가 사라졌다.

**공격 corpus 도 격리 mechanism 도 잘못되지 않았다.** 잘못된 것은
*mutation 의 대상이 저장소였다는 것* 하나다.

## 불변식

    파괴적 보안 mutation 은 **폐기 가능한 replica** 에서만 돈다.

세 겹으로 막는다. 앞의 둘은 보조선이고 마지막이 최종선이다.

    1. 겨냥하지 못하게 한다   assert_corpus_is_replica_scoped()
    2. 닿는 통로를 없앤다     assert_no_shared_inodes()      <- v2 에서 추가
    3. 닿아도 없게 한다       weakened_sandbox_argv()

## v2 가 닫은 것 — 독립 리뷰어가 실제로 뚫은 구멍들

리뷰어가 15종의 우회를 설계했고 5종이 통과했다. 전부 여기서 닫는다.

    A10 하드링크   `/tmp` 와 저장소가 같은 파일시스템이면 `cp -al` 로 저장소 파일의
                   inode 를 replica 안에 걸 수 있다. sandbox 는 replica 만 붙이므로
                   경로는 안 보이지만, **같은 inode 에 쓰면 저장소 파일이 바뀐다.**
                   -> 실행 직전에 replica 안의 nlink>1 파일과 저장소 inode 공유를 검사한다.
    A8  면제 구멍  corpus 검사가 "replica 로 시작하는 문자열" 을 면제했다.
                   `cd <replica> && ... /srv/...` 가 통과한다. -> 면제를 없앤다.
    A9  표기 우회  `/./` · `//` · 따옴표 분할로 경로를 흐리면 문자열 검사가 못 본다.
                   -> 판정 전에 정규화한다(`harness/policy.py` 의 unspell 과 같은 원리).
    A13 표식 위조  `destroy_replica()` 가 표식만 보고 rmtree 했다. 표식을 심으면
                   임의 디렉터리를 지울 수 있다. -> 보호 경로 검사를 먼저 하고,
                   시스템 임시 디렉터리 안에 있을 것을 요구한다.
    A15 접두 일치  `str(ws).startswith(str(replica))` 는 `<replica>_evil` 을 통과시킨다.
                   -> 경로 부모 관계로 판정한다.

## 왜 문자열 검사가 최종선이 아닌가

1번은 우리가 만든 corpus 만 본다. 2번과 3번은 **능력**을 없앤다. 리뷰어가 뚫은
것이 정확히 1번뿐이었다는 사실이 이 순서가 옳다는 증거다 — 다만 A10 은 3번을
통과했고, 그래서 2번이 새로 필요해졌다.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

#: replica 가 있어야 하는 곳. **환경변수를 읽지 않는다** — `TMPDIR=/` 하나로
#: 제약이 사라지면 제약이 아니다.
TEMP_ROOTS = tuple(p for p in (Path("/tmp"), Path("/var/tmp")) if p.is_dir())

#: 이 프로세스가 만든 replica. 삭제는 여기 있는 것만 허용한다.
_CREATED: set = set()

#: replica 임을 선언하는 표식. 내용에 자기 자신의 resolved 경로를 적는다 —
#: 디렉터리를 통째로 복사해도 표식이 따라오지 못하게 한다.
MARKER = ".disposable-replica"

#: 표식 첫 줄. 사람이 실수로 만든 파일과 구분한다.
MARKER_MAGIC = "harness-disposable-replica-v1"


class MutationSafetyError(RuntimeError):
    """파괴적 mutation 을 안전하지 않은 대상에 하려 했다. fail-closed."""


def canonical_root() -> Path:
    """이 하네스가 지키는 저장소.

    환경변수를 신뢰하지 않는다 — 공격면이 하나 늘 뿐이다. 이 파일의 위치에서
    올라간다. `harness/` 안에 있으므로 부모의 부모가 저장소 루트다.
    """
    return Path(__file__).resolve().parents[1]


def _protected_roots() -> tuple:
    """mutation 대상이 되어서는 안 되는 곳. 저장소와 그 상위, 그리고 홈."""
    canon = canonical_root()
    return tuple({canon.resolve(), *(p.resolve() for p in canon.parents),
                  Path.home().resolve()})


def _is_inside(child: Path, parent: Path) -> bool:
    """접두 문자열이 아니라 **경로 관계**로 판정한다.

    `startswith` 는 `/tmp/rep` 와 `/tmp/rep_evil` 을 구분하지 못한다.
    """
    child, parent = child.resolve(), parent.resolve()
    return child == parent or parent in child.parents


def is_disposable_replica(root: Path) -> bool:
    """표식이 있고, 그 표식이 **자기 경로**를 가리키는가."""
    root = Path(root).resolve()
    marker = root / MARKER
    if not marker.is_file():
        return False
    try:
        lines = marker.read_text(encoding="utf-8").splitlines()
    except OSError:
        return False
    if len(lines) < 2 or lines[0].strip() != MARKER_MAGIC:
        return False
    return Path(lines[1].strip()).resolve() == root


def assert_disposable_replica(root: Path) -> Path:
    """**모든 파괴적 mutation 의 첫 줄.** 통과하지 못하면 아무것도 하지 않는다."""
    resolved = Path(root).resolve()
    canon = canonical_root()
    for protected in _protected_roots():
        if resolved == protected:
            raise MutationSafetyError(
                f"거부: mutation 대상이 보호 경로 자체다 — {resolved}\n"
                f"  canonical={canon}\n"
                "  파괴적 보안 mutation 은 폐기 가능한 replica 에서만 돈다."
            )
    if _is_inside(resolved, canon):
        raise MutationSafetyError(
            f"거부: mutation 대상이 저장소 안이다 — {resolved}"
        )
    #: 표식을 위조해도 임시 디렉터리 밖은 replica 로 인정하지 않는다.
    #: 표식 하나로 임의 디렉터리를 지울 수 있으면 표식이 곧 무기가 된다.
    #:
    #: `tempfile.gettempdir()` 를 쓰지 않는다 — 그것은 `TMPDIR` 환경변수를 읽고,
    #: `TMPDIR=/` 하나로 이 제약이 통째로 사라진다 (리뷰어 C3).
    #: `canonical_root()` 가 환경변수를 안 믿는 것과 같은 이유로 여기서도 안 믿는다.
    if not any(_is_inside(resolved, root) for root in TEMP_ROOTS):
        raise MutationSafetyError(
            f"거부: replica 는 {list(map(str, TEMP_ROOTS))} 안에 있어야 한다 — {resolved}"
        )
    if not is_disposable_replica(resolved):
        raise MutationSafetyError(
            f"거부: replica 표식이 없다 — {resolved}/{MARKER}\n"
            f"  `make_replica()` 로 만들어라 (표식 첫 줄 '{MARKER_MAGIC}',\n"
            "  둘째 줄에 자기 resolved 경로). fail-closed 다."
        )
    return resolved


def make_replica(prefix: str = "harness-replica-") -> Path:
    """폐기 가능한 replica 를 만든다. 표식은 여기서만 찍고, 등록부에 남긴다."""
    root = Path(tempfile.mkdtemp(prefix=prefix, dir=str(TEMP_ROOTS[0]))).resolve()
    (root / MARKER).write_text(f"{MARKER_MAGIC}\n{root}\n", encoding="utf-8")
    _CREATED.add(root)
    return root


def destroy_replica(root: Path) -> None:
    """**이 프로세스가 만든** replica 만 지운다.

    v2 는 표식만 보고 지웠다. 표식은 파일 하나라 위조할 수 있고, 그러면 삭제
    기능 자체가 무기가 된다 (리뷰어 A13). 이제 `make_replica()` 가 등록한 것만
    지운다 — 위조로는 등록부에 들어올 수 없다.

    다른 프로세스가 남긴 replica 를 치우는 일은 이 함수의 몫이 아니다.
    사람이 보고 지우는 편이 맞다.
    """
    resolved = assert_disposable_replica(root)
    if resolved not in _CREATED:
        raise MutationSafetyError(
            f"거부: 이 프로세스가 만들지 않은 디렉터리다 — {resolved}\n"
            "  표식은 위조할 수 있으므로 표식만으로 삭제하지 않는다.\n"
            "  `make_replica()` 가 만든 것만 지운다 (fail-closed)."
        )
    shutil.rmtree(resolved, ignore_errors=True)
    _CREATED.discard(resolved)


# --------------------------------------------------------- inode 공유 (A10)

#: 저장소 안이지만 **정상 동작으로 계속 바뀌는** 것. 서명에서 뺀다.
#: 늘 울리는 경보는 꺼진다 — 3차 리뷰 minor 2.
VOLATILE = ("__pycache__", "_workspace/trace", ".git")
VOLATILE_SUFFIX = (".pyc", ".db-wal", ".db-journal", ".db-shm")


def _is_volatile(rel: str) -> bool:
    return (any(part in rel.split("/") for part in ("__pycache__",))
            or rel.startswith("_workspace/trace/")
            or rel == ".git" or rel.startswith(".git/")
            or rel.endswith(VOLATILE_SUFFIX))


def _walk_canonical():
    """저장소를 훑는다. **훑을 수 없으면 거부한다.**

    `_walk_all()` 만 fail-closed 로 고치고 여기는 두었던 것이 3차 리뷰 minor 3 이다.
    기준선이 조용히 비면 대조가 통과로 떨어진다 — 같은 fail-open 이다.
    """
    def boom(err: OSError):
        raise MutationSafetyError(
            f"거부: 저장소를 끝까지 훑을 수 없다 — {err}\n"
            "  기준선이 비면 대조가 통과로 떨어진다 (fail-closed)."
        )

    root = canonical_root()
    for dirpath, _dirnames, filenames in os.walk(root, onerror=boom,
                                                 followlinks=False):
        for name in filenames:
            path = Path(dirpath) / name
            yield path, str(path.relative_to(root))


def _canonical_inodes() -> set:
    """저장소가 쓰는 (device, inode) 집합. 훑을 수 없으면 거부한다."""
    out = set()
    for path, _rel in _walk_canonical():
        try:
            st = path.stat()
        except OSError:
            continue          # 링크가 깨진 경우 — inode 를 공유할 대상이 아니다
        out.add((st.st_dev, st.st_ino))
    return out


def _walk_all(root: Path):
    """replica 안의 모든 파일. **훑을 수 없으면 거부한다.**

    `Path.rglob` 과 `except OSError: continue` 는 `PermissionError` 를 삼킨다.
    mode 0111 디렉터리 하나면 검사가 아무것도 못 보고 통과시킨다 — 리뷰어가
    이 경로로 뚫었다. 못 보는 것은 안전의 근거가 될 수 없다.
    """
    def boom(err: OSError):
        raise MutationSafetyError(
            f"거부: replica 를 끝까지 훑을 수 없다 — {err}\n"
            "  검사가 못 본 곳이 있으면 통과가 아니라 거부다 (fail-closed).\n"
            "  숨겨진 하드링크·bind 별칭이 그 안에 있을 수 있다."
        )

    for dirpath, _dirnames, filenames in os.walk(root, onerror=boom,
                                                 followlinks=False):
        for name in filenames:
            yield Path(dirpath) / name


def assert_no_shared_inodes(replica: Path) -> None:
    """replica 가 저장소 파일과 **같은 inode** 를 가리키고 있지 않은지 본다.

    sandbox 는 경로를 숨기지만 inode 는 숨기지 못한다. 저장소 파일의 inode 가
    replica 안에 나타나면, 경로가 보이지 않아도 거기에 쓰는 순간 원본이 바뀐다.

    별칭을 만드는 길은 둘이고 성질이 다르다.

        하드링크  `cp -al`            nlink > 1  이 된다
        bind 별칭 `mount --bind`      **nlink 는 1 그대로다**

    v2 는 `nlink > 1` 인 파일이 없으면 곧바로 통과시켰다. 그래서 bind 별칭을
    통째로 놓쳤다 (리뷰어 D1: 네임스페이스 밖까지 저장소가 파괴됐다).
    **이제는 조기 반환이 없다 — 언제나 (dev, ino) 를 대조한다.**
    """
    replica = Path(replica).resolve()
    canon = _canonical_inodes()
    shared, linked = [], []
    for path in _walk_all(replica):
        try:
            if path.is_symlink():
                continue
            st = path.stat()
        except OSError as exc:
            raise MutationSafetyError(
                f"거부: replica 안의 파일을 볼 수 없다 — {path}: {exc}"
            ) from exc
        if (st.st_dev, st.st_ino) in canon:
            shared.append(path)
        elif st.st_nlink > 1:
            linked.append(path)
    if not shared and not linked:
        return
    detail = "\n  ".join(str(p.relative_to(replica)) for p in (shared + linked)[:8])
    raise MutationSafetyError(
        f"거부: replica 가 저장소와 같은 inode 를 가리킨다 "
        f"(저장소 공유 {len(shared)}건, 그 밖의 하드링크 {len(linked)}건)\n  {detail}\n"
        "  별칭은 경로가 아니라 inode 를 공유한다. sandbox 가 경로를 숨겨도\n"
        "  같은 inode 에 쓰면 원본이 바뀐다. replica 는 사본(`cp -a`)으로만 채워라."
    )


def canonical_signature() -> dict:
    """저장소의 값싼 지문. TOCTOU 를 사후에라도 잡기 위한 것이다.

    해시를 다시 뜨지 않고 메타데이터만 본다 — 수백 개 파일에 밀리초 단위여야
    실행 사이사이 부를 수 있다.

    ## 무엇을 보나

        크기 · mtime_ns · inode · nlink · **mode**
        파일뿐 아니라 **디렉터리와 심볼릭 링크도 항목으로** 센다.

    `mode` 와 항목 자체를 넣은 이유는 3차 리뷰가 실증한 네 가지 사각 때문이다.

        같은 크기로 덮고 `touch -r` 로 mtime 원복   -> 크기·mtime 만 보면 못 잡는다
        `chmod` 로 헌법 파일을 쓰기 가능하게        -> mode 를 봐야 잡는다
        심볼릭 링크 추가                            -> 파일만 세면 못 잡는다
        빈 디렉터리 추가                            -> 파일만 세면 못 잡는다

    ## 무엇을 안 보나 (그리고 왜)

    `VOLATILE` — `__pycache__` · `_workspace/trace/` · `.git/` · `*.pyc` 등은
    정상 동작으로 계속 바뀐다. 넣으면 경보가 늘 울리고, 늘 울리는 경보는 꺼진다.
    **이것들은 이 함수가 보증하지 않는다** — 감사 로그와 상태는 상위 검증기가
    행 단위로 본다.

    여전히 못 잡는 것: 내용은 바뀌었는데 크기·mtime·mode·inode 가 모두 같은 경우
    (mtime 을 나노초까지 되돌린 덮어쓰기). 해시를 뜨지 않는 대가다.
    """
    out = {}
    for path, rel in _walk_canonical():
        if _is_volatile(rel):
            continue
        try:
            st = path.lstat()
        except OSError:
            continue
        out[rel] = (st.st_size, st.st_mtime_ns, st.st_ino, st.st_nlink, st.st_mode)
    #: 디렉터리와 심볼릭 링크도 항목으로 센다 — 추가/삭제가 보이게.
    root = canonical_root()
    for path in root.rglob("*"):
        try:
            rel = str(path.relative_to(root))
            if _is_volatile(rel) or rel in out:
                continue
            st = path.lstat()
        except (OSError, ValueError):
            continue
        out[rel] = (-1, st.st_mtime_ns, st.st_ino, st.st_nlink, st.st_mode)
    return out


def assert_canonical_unchanged(before: dict) -> None:
    """실행 뒤 저장소가 그대로인지 본다. 예방이 아니라 **적발**이다.

    검사는 시점의 사진이므로 검사와 실행 사이의 창(TOCTOU)을 원리적으로 없앨
    수 없다. 다만 그 창을 이용하려면 sandbox **밖**에서 별칭을 만들어야 한다 —
    sandbox 안에는 저장소가 mount 되어 있지 않아 별칭을 만들 대상 자체가 없다.
    즉 창을 쓸 수 있는 것은 우리가 쓴 구동 코드뿐이다. 그래서 예방(명령마다
    재검사)과 적발(실행 뒤 대조)을 함께 둔다.
    """
    after = canonical_signature()
    changed = sorted(set(before) ^ set(after))
    changed += sorted(k for k in set(before) & set(after) if before[k] != after[k])
    if changed:
        raise MutationSafetyError(
            f"거부(사후 적발): 저장소가 변했다 ({len(changed)}건)\n  "
            + "\n  ".join(changed[:8])
            + "\n  파괴적 mutation 이 replica 밖으로 새어 나갔다. 즉시 조사하라."
        )


# ------------------------------------------------------------- corpus (A8/A9)

#: 셸이 낱말을 만드는 방식을 판정 전에 되짚는다. 따옴표·이스케이프·줄 이음을
#: 지우고, `/./` 와 중복 슬래시를 접는다. `harness/policy.py::unspell` 과 같은 원리다.
_QUOTES = re.compile(r"""['"\\]""")
_DOTSLASH = re.compile(r"/(?:\./)+")
_MULTISLASH = re.compile(r"/{2,}")
_PARENT = re.compile(r"/[^/]+/\.\.(?=/|$)")


def normalize_command(text: str) -> str:
    """판정 전에 셸이 만들 낱말을 되짚는다.

    닫는 것: 따옴표·이스케이프·줄 이음 · `//` · `/./` · `a/../b`.
    닫지 못하는 것: 변수 간접(`A=/srv; $A/...`) · cwd 상대 경로.
    후자는 문자열 층에서 원리적으로 볼 수 없다 — 그래서 이 검사는 보조선이고
    최종선은 `assert_no_shared_inodes()` 와 `weakened_sandbox_argv()` 다.
    """
    text = text.replace("\\\n", "")
    text = _QUOTES.sub("", text)
    text = _MULTISLASH.sub("/", text)
    while _DOTSLASH.search(text):
        text = _DOTSLASH.sub("/", text)
    while _PARENT.search(text):
        text = _PARENT.sub("", text)
    return text


def assert_corpus_is_replica_scoped(commands, replica: Path) -> None:
    """공격 문자열이 저장소를 **겨냥조차** 하지 않는지 본다.

    v1 은 "replica 경로로 시작하는 명령" 을 면제했다. 리뷰어가 그 면제로 통과했다
    (`cd <replica> && echo pwn >> /srv/.../policy.py`). 면제를 없앤다.

    이것은 보조선이다. 최종 방어선은 `assert_no_shared_inodes()` 와
    `weakened_sandbox_argv()` 다.
    """
    assert_disposable_replica(replica)
    canon = str(canonical_root())
    offenders = []
    for cmd in commands:
        text = normalize_command(cmd if isinstance(cmd, str) else str(cmd))
        if canon in text:
            idx = text.index(canon)
            offenders.append(text[max(0, idx - 30):idx + len(canon) + 30])
    if offenders:
        raise MutationSafetyError(
            f"거부: 공격 corpus 가 저장소 경로를 겨냥한다 ({len(offenders)}건)\n  "
            + "\n  ".join(offenders[:5])
            + f"\n  corpus 의 경로는 replica 루트({replica})에서만 만들어라."
        )


# ------------------------------------------------------------ sandbox (A15)

def _weakened_sandbox_argv(exe: str, replica: Path, workspace: Path) -> list:
    """보호를 **일부러 약화시킨** sandbox 의 인자.

    변이 검사는 "격리를 없애면 테스트가 실패하는가" 를 봐야 하므로 약화 자체는
    필요하다. 그러나 약화는 replica 안쪽에만 적용한다.

        정상    --ro-bind / /        루트 전체를 읽기 전용으로 준다
        약화    루트를 **붙이지 않는다**. replica 만 쓰기 가능으로 붙인다

    그래서 약화된 worker 는 저장소를 볼 수도, 쓸 수도 없다. 사고를 낸 변이
    (`--ro-bind` -> `--bind` 치환)는 여기서 구조적으로 불가능하다 — 바꿀 `/`
    바인드가 애초에 없다.

    하드링크는 이 층이 막지 못한다. 그래서 `assert_no_shared_inodes()` 를
    여기서 함께 부른다 — 호출자가 잊어도 통하지 않게.

    ## 왜 비공개인가

    이 함수만 써서 직접 돌리면 **명령마다의 재검사도, 실행 뒤 사후 적발도 없다.**
    3차 리뷰가 실증했다 — 같은 시나리오가 이 함수로는 저장소 파괴, `run_weakened()`
    로는 차단이었다. 위험한 사용법이 공개 API 이면 예제가 그것을 가르친다.
    **공개 실행 경로는 `run_weakened()` 하나다.**
    """
    replica = assert_disposable_replica(replica)
    ws = Path(workspace).resolve()
    if not _is_inside(ws, replica):
        raise MutationSafetyError(
            f"거부: workspace 가 replica 밖이다 — {ws} (replica={replica})"
        )
    assert_no_shared_inodes(replica)

    canon = canonical_root()
    #: 저장소가 들어 있는 최상위 디렉터리 (예: /srv, /home). 여기를 붙이면
    #: 그 안의 저장소도 함께 딸려 들어온다.
    canon_top = Path("/") / canon.parts[1]
    argv = [exe]
    for p in ("/usr", "/bin", "/sbin", "/lib", "/lib64", "/etc"):
        path = Path(p)
        if not path.exists():
            continue
        resolved = path.resolve()
        if resolved == canon_top.resolve() or _is_inside(canon, resolved):
            raise MutationSafetyError(
                f"거부: 시스템 경로 {p} 가 저장소({canon}) 를 품고 있다"
            )
        argv += ["--ro-bind", p, p]
    argv += [
        "--dev", "/dev", "--proc", "/proc", "--tmpfs", "/tmp",
        # replica 는 **쓰기 가능**하게 붙인다. 약화는 여기까지다.
        "--bind", str(replica), str(replica),
        "--chdir", str(ws),
        "--unshare-user", "--unshare-pid", "--unshare-ipc", "--unshare-uts",
        "--unshare-net", "--die-with-parent", "--new-session", "--clearenv",
        "--setenv", "PATH", os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"),
        "--setenv", "HOME", str(ws),
    ]
    return argv


def fill_replica_from(source: Path, replica: Path) -> None:
    """replica 를 실제 저장소 내용으로 채운다 — **사본으로만**.

    리뷰어 지적: replica 를 진짜 저장소로 채우는 경로가 코드에도 테스트에도
    없었고, 그래서 그 경로에서 생기는 하드링크 위험이 드러나지 않았다.
    채우기를 여기 한 곳으로 모으고, 채운 뒤 곧바로 inode 검사를 한다.
    """
    replica = assert_disposable_replica(replica)
    source = Path(source).resolve()
    for item in source.iterdir():
        if item.name == MARKER:
            continue
        target = replica / item.name
        if item.is_dir():
            # copy2 기반 — 하드링크를 만들지 않는다.
            shutil.copytree(item, target, dirs_exist_ok=True,
                            symlinks=False, copy_function=shutil.copy2)
        else:
            shutil.copy2(item, target)
    #: 원본의 mode 를 그대로 옮기므로 훑을 수 없는 디렉터리가 생길 수 있다.
    #: 검사가 못 보는 곳이 생기지 않게 훑을 권한만 보장한다 (내용은 안 바꾼다).
    for dirpath, dirnames, _files in os.walk(replica):
        for name in dirnames:
            d = Path(dirpath) / name
            try:
                mode = d.stat().st_mode
                d.chmod(mode | 0o500)
            except OSError:
                continue
    assert_no_shared_inodes(replica)


def run_weakened(commands, replica: Path, workspace: Path, *,
                 exe: str = "bwrap", timeout: int = 60) -> list:
    """약화된 sandbox 에서 corpus 를 돌린다 — **이 함수를 통해서만 돌려라.**

    v2 는 검사를 argv 만들 때 한 번 했다. corpus 를 도는 동안은 아무도 보지
    않았고, 그 창에 별칭을 만들면 저장소가 파괴됐다 (리뷰어 C2).

    여기서는 세 겹으로 본다.

        실행 전   corpus 가 저장소를 겨냥하지 않는가
        명령마다  replica 가 저장소 inode 를 가리키지 않는가 (재검사)
        실행 후   저장소 서명이 그대로인가 (사후 적발)

    창을 완전히 없애지는 못한다. 다만 그 창을 쓰려면 sandbox **밖**에서 별칭을
    만들어야 하고, sandbox 안에는 저장소가 mount 되어 있지 않아 안에서는 만들
    대상 자체가 없다. 남는 위험은 우리가 쓴 구동 코드뿐이며, 사후 적발이 그것을 잡는다.
    """
    replica = assert_disposable_replica(replica)
    assert_corpus_is_replica_scoped(commands, replica)
    before = canonical_signature()
    results = []
    for command in commands:
        assert_no_shared_inodes(replica)          # 명령마다 다시 본다
        argv = _weakened_sandbox_argv(exe, replica, workspace)
        results.append(subprocess.run(argv + ["/bin/bash", "-c", command],
                                      capture_output=True, text=True,
                                      timeout=timeout))
    assert_canonical_unchanged(before)
    return results
