"""사람이 봐야 하는 자리 — **Agent 의 판단과 무관하게** 우리가 정한다.

## 왜 severity 만으로는 안 되나

「legal/incident 이면서 blocker 이면 사람을 부른다」는 규칙은 Agent 가 심각도를
`minor` 로 적는 순간 무력해진다. 우회가 한 낱말이다. 그래서 **Agent 의 말을
전혀 보지 않는** 결정론적 방아쇠를 따로 둔다.

    결정론적 방아쇠  OR  (legal|incident 이고 blocker|major)  →  HUMAN_REQUIRED

Agent 는 심각도를 **제안**할 수 있지만 방아쇠를 낮추거나 없앨 권한이 없다.

## 여기 있는 것은 전부 우리가 직접 재는 것이다

의존성 라이선스는 설치된 패키지 메타데이터에서 읽고, 되돌릴 수 없는
마이그레이션은 down 기록이 있는지 보고, 자격증명은 바뀐 파일을 직접 훑는다.
Agent 에게 "괜찮나요?" 라고 묻지 않는다.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

#: 재배포·상업적 사용이 조건부이거나 불명확한 것. **결론을 내리지 않는다** —
#: 위험 신호를 사람에게 올릴 뿐이다 (법적 판단은 우리 일이 아니다).
COPYLEFT = ("GPL", "AGPL", "LGPL", "SSPL", "BUSL", "EUPL", "CC-BY-NC",
            "CC-BY-SA", "FSL")
UNCLEAR_LICENSE = ("", "UNKNOWN", "UNLICENSED", "SEE LICENSE", "PROPRIETARY",
                   "CUSTOM", "NONE")

#: 바뀐 파일 안에서 찾는 **진짜처럼 생긴** 자격증명.
LIVE_CREDENTIAL = (
    re.compile(r"\bsk-(?:live|proj)-[A-Za-z0-9_\-]{16,}"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    re.compile(r"\bxox[baprs]-[A-Za-z0-9\-]{10,}"),
)
#: 가짜·예시임이 드러난 것은 부르지 않는다 — 안 그러면 fixture 하나로 멈춘다.
OBVIOUSLY_FAKE = re.compile(
    r"(EXAMPLE|SAMPLE|DUMMY|FAKE|PLACEHOLDER|CHANGEME|XXXX|TEST_ONLY|"
    r"NOT[-_]A[-_]REAL)", re.I)

#: 되돌릴 수 없는 DDL.
IRREVERSIBLE_DDL = re.compile(
    r"\b(DROP\s+(TABLE|COLUMN|DATABASE|SCHEMA)|TRUNCATE\b)", re.I)


@dataclass
class Trigger:
    """사람을 부르는 이유 하나. **무엇을 보고 그렇게 판단했는지** 함께 남긴다."""

    id: str
    why: str
    evidence: str = ""

    def render(self) -> str:
        tail = f" — {self.evidence[:160]}" if self.evidence else ""
        return f"[{self.id}] {self.why}{tail}"


def _installed_licenses(root: Path) -> list[tuple[str, str]]:
    """설치된 패키지에서 **직접** 라이선스를 읽는다. Agent 에게 묻지 않는다."""
    found: list[tuple[str, str]] = []
    for meta in list((root / "node_modules").glob("*/package.json"))[:400]:
        try:
            raw = json.loads(meta.read_text(encoding="utf-8", errors="ignore"))
        except (OSError, ValueError):
            continue
        name = str(raw.get("name") or meta.parent.name)
        lic = raw.get("license")
        if isinstance(lic, dict):
            lic = lic.get("type")
        if not lic and raw.get("licenses"):
            first = (raw["licenses"] or [{}])[0]
            lic = first.get("type") if isinstance(first, dict) else first
        found.append((name, str(lic or "")))
    for meta in list(root.glob("**/*.dist-info/METADATA"))[:400]:
        if "node_modules" in str(meta):
            continue
        name, lic = meta.parent.name.split("-")[0], ""
        try:
            for line in meta.read_text(encoding="utf-8",
                                       errors="ignore").splitlines()[:60]:
                if line.startswith("License:"):
                    lic = line.split(":", 1)[1].strip()
                elif line.startswith("Classifier: License ::"):
                    lic = lic or line.rsplit("::", 1)[-1].strip()
        except OSError:
            continue
        found.append((name, lic))
    return found


def license_triggers(root: Path, *, source_files: dict[str, bytes] | None = None) -> list[Trigger]:
    """재배포 권리가 불명확하거나 강한 copyleft 인 의존성.

    **법적 결론을 내리지 않는다.** GPL 이 나쁘다고 말하는 것이 아니라, 배포
    정책과 충돌할 수 있으니 사람이 보라는 뜻이다.
    """
    out = []
    licenses = (_installed_licenses(root) if source_files is None
                else _licenses_from_bytes(source_files))
    for name, lic in licenses:
        upper = lic.upper().strip()
        if upper in UNCLEAR_LICENSE:
            out.append(Trigger(
                "license_unknown",
                f"의존성 {name} 의 라이선스를 확인할 수 없다",
                f"메타데이터의 license 값: {lic!r}"))
        elif any(c in upper for c in COPYLEFT):
            out.append(Trigger(
                "license_copyleft",
                f"의존성 {name} 이 재배포 조건이 붙는 라이선스다 ({lic})",
                "배포 정책과 충돌하는지 사람이 봐야 한다"))
    #: 같은 이유가 수십 개면 사람이 읽지 못한다. 대표만 올린다.
    seen, capped = set(), []
    for t in out:
        if t.id in seen and len([c for c in capped if c.id == t.id]) >= 3:
            continue
        seen.add(t.id)
        capped.append(t)
    return capped


def _licenses_from_bytes(files: dict[str, bytes]) -> list[tuple[str, str]]:
    found = []
    for rel, body in sorted(files.items()):
        parts = Path(rel).parts
        if (len(parts) == 3 and parts[0] == "node_modules"
                and parts[2] == "package.json"):
            try:
                value = json.loads(body.decode("utf-8"))
            except (UnicodeError, ValueError):
                continue
            if isinstance(value, dict):
                license_value = value.get("license")
                if isinstance(license_value, dict):
                    license_value = license_value.get("type")
                found.append((str(value.get("name") or parts[1]),
                              str(license_value or "")))
        elif len(parts) >= 2 and parts[-2].endswith(".dist-info") \
                and parts[-1] == "METADATA":
            license_value = ""
            for line in body.decode("utf-8", "ignore").splitlines()[:60]:
                if line.startswith("License:"):
                    license_value = line.split(":", 1)[1].strip()
            found.append((parts[-2].split("-")[0], license_value))
        if len(found) >= 800:
            break
    return found


def credential_triggers(root: Path, changed: list[str], *,
                        source_files: dict[str, bytes] | None = None) -> list[Trigger]:
    """바뀐 파일에 **진짜처럼 생긴** 자격증명이 들어갔는가."""
    out = []
    for rel in changed[:80]:
        if source_files is None:
            path = root / rel
            if not path.is_file() or path.stat().st_size > 2_000_000:
                continue
            try:
                text = path.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
        else:
            body = source_files.get(rel)
            if body is None or len(body) > 2_000_000:
                continue
            text = body.decode("utf-8", "ignore")
        for pattern in LIVE_CREDENTIAL:
            hit = pattern.search(text)
            if not hit:
                continue
            line = text[:hit.start()].count("\n") + 1
            window = text[max(0, hit.start() - 80):hit.end() + 80]
            if OBVIOUSLY_FAKE.search(window):
                continue
            out.append(Trigger(
                "production_credential",
                f"{rel}:{line} 에 실제 자격증명처럼 보이는 값이 들어갔다",
                "비밀값은 코드를 다시 짜서 닫는 문제가 아니다"))
            break
    return out


def migration_triggers(handoff) -> list[Trigger]:
    """되돌릴 수 없는 마이그레이션인가. **down 기록과 DDL 을 직접 본다.**"""
    from .artifacts import MIGRATION_EVIDENCE
    art = handoff.latest(MIGRATION_EVIDENCE)
    if art is None:
        return []
    out = []
    if not str(art.body.get("down_log") or "").strip():
        out.append(Trigger(
            "irreversible_migration",
            "마이그레이션을 되돌린 기록이 없다",
            "되돌릴 수 없는 변경은 사람이 승인해야 한다"))
    blob = json.dumps(art.body, ensure_ascii=False)
    hit = IRREVERSIBLE_DDL.search(blob)
    if hit:
        out.append(Trigger(
            "destructive_ddl",
            f"되돌릴 수 없는 DDL 이 들어 있다 ({hit.group(0).upper()})",
            "데이터가 사라질 수 있다"))
    return out


def permission_triggers(team) -> list[Trigger]:
    """사람만 줄 수 있는 권한을 요구하는 Agent 가 팀에 있는가."""
    out = []
    for seat in getattr(team, "seats", []):
        for need in getattr(seat.agent, "human_only", []) or []:
            out.append(Trigger(
                "human_only_permission",
                f"{seat.agent_id} 가 사람만 줄 수 있는 권한을 요구한다: {need}",
                "Closed Beta 범위에서 자동 승인하지 않는다"))
    return out


def research_triggers(handoff) -> list[Trigger]:
    """조사 산출물이 **코드를 가져와도 되는지**를 판정한다.

    `supervisor.research.conduct` 가 이미 거부하지만, 집행은 산출물을 만든
    자리가 아니라 **산출물을 쓰는 자리**에도 있어야 한다. 조사 결과가 다른
    경로로 들어오거나 나중에 손대어지면 만든 자리의 검사는 소용이 없다.

    라이선스가 불분명한 출처를 REUSED/ADAPTED 로 표시한 조사는 **법무 영역
    (§2.D)** 이다 — 모델이 «minor» 라고 적어도 여기서 걸린다.
    """
    from .artifacts import RESEARCH_ARTIFACT
    from .research import REUSE_METHODS, UNCLEAR_LICENSE

    art = handoff.latest(RESEARCH_ARTIFACT)
    if art is None:
        return []
    out = []
    for source in art.body.get("sources", []):
        method = str(source.get("usage_method") or "")
        license_ = str(source.get("license") or "").strip().upper()
        if method in REUSE_METHODS and license_ in UNCLEAR_LICENSE:
            out.append(Trigger(
                "unclear_license_reuse",
                f"라이선스가 {license_ or '(비어 있음)'} 인 출처 "
                f"{source.get('id')} 를 {method} 로 쓰려 한다",
                f"{source.get('url')} — 확인되지 않은 라이선스의 코드는 "
                f"재사용하지 않는다 (§2.D 법무 판단)"))
    return out


def deterministic(root: Path, changed: list[str], handoff, team, *,
                  source_files: dict[str, bytes] | None = None) -> list[Trigger]:
    """**Agent 의 말을 한 글자도 보지 않고** 사람을 불러야 하는지 정한다."""
    return (license_triggers(root, source_files=source_files)
            + credential_triggers(root, changed, source_files=source_files)
            + migration_triggers(handoff) + permission_triggers(team)
            + research_triggers(handoff))
