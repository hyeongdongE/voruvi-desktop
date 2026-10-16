"""capability 별 실증 — **"할 수 있다" 를 말이 아니라 결과로 본다.**

## 왜 selftest 하나로는 모자라나

selftest 는 "기대한 문자열을 말했는가" 를 본다. 그것으로 확인되는 것은
*Agent 가 돌았다* 는 사실이지 *선언한 일을 해낸다* 는 사실이 아니다. planner
에게 "계획을 세워라" 하고 문단 하나를 받으면, 그게 요구사항인지 소감문인지
가릴 수 없다.

그래서 capability 마다 **다른 과제와 다른 채점**을 둔다. 심어 둔 결함을 찾아야
통과하고, 고쳤다면 고친 코드가 실제로 돌아야 통과한다.

## 채점이 기계적인 이유

「좋은 계획인가」는 채점할 수 없다. 채점할 수 있는 것만 채점한다 —

    id 를 붙였는가 · 화면마다 상태를 빠짐없이 적었는가 · 심은 결함을
    **정확히 그것만** 짚었는가 · 고친 코드에서 시험이 도는가

놓친 것뿐 아니라 **없는 것을 지어낸 것도** 떨어뜨린다. 그래서 findings 를
JSON 으로 받는다 — 집합이 정확히 일치해야 한다.

## 채점하지 않는 것

디자인의 아름다움, 문장의 설득력, 계획의 통찰. 재지 못하는 것을 잰 척하지
않는다. 이 검증이 말하는 것은 딱 이것이다 — **이 Agent 는 자기 자리의 형식과
빠뜨리면 안 되는 것을 지킨다.**
"""
from __future__ import annotations

import json
import random
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

#: 상태 이름은 사람마다 다르게 쓴다. 뜻이 같으면 맞은 것으로 본다.
STATE_WORDS = {
    "empty": ("빈", "비어", "없을", "empty", "no data", "제로"),
    "loading": ("로딩", "불러오", "loading", "대기"),
    "error": ("오류", "에러", "error", "실패"),
}


@dataclass
class Probe:
    """capability 하나를 실증하는 과제."""

    capability: str
    #: fixture 에 얹을 파일. 결함은 여기에 심는다.
    files: dict[str, str] = field(default_factory=dict)
    prompt: str = ""
    #: (응답, 저장소, 바뀐 파일) -> (통과, 근거)
    judge: Callable[[str, Path, list[str]], tuple[bool, str]] = None
    what: str = ""
    #: **표면을 흔드는 함수.** 주면 매 판 다른 이름·숫자로 과제를 낸다.
    #: `() -> (files, prompt)`. 판정은 저장소에 깔린 파일에서 기대값을
    #: 되읽으므로, 흔들려도 채점이 따라간다.
    vary: Callable[[], tuple[dict, str]] = None

    def draw(self) -> tuple[dict, str]:
        """이번 판의 과제. **흔들 수 있으면 흔든다.**

        연구에서 문제 표면만 바꿔 써도 점수가 크게 떨어진 사례가 보고돼 있다
        (FINDINGS R-16). 고정된 과제는 「해낸다」가 아니라 「이 문제를 안다」를
        재게 된다. 흔들 수 없는 과제는 그대로 내되, 흔들지 못했다는 사실을
        `evaluation/README.md` 에 적어 둔다.
        """
        if self.vary is None:
            return dict(self.files), self.prompt
        return self.vary()


def _json_block(text: str, want=()):
    """응답에서 JSON 을 꺼낸다. **여러 덩이 중 맞는 것을 고른다.**

    모델은 설명을 곁들이고, 끝에 예시 JSON 을 덧붙이기도 한다. 「마지막 덩이」
    를 무조건 택하면 그 예시가 산출물로 둔갑한다 — 실측: DesignSpec 이 두 번
    연달아 「빠진 칸: 전부」로 떨어졌고, 같은 프롬프트를 다시 돌리자 멀쩡한
    산출물이 나왔다.

    그래서 후보를 모두 모아 **기대하는 칸을 몇 개나 담았는지**로 고른다.
    `want` 가 없으면 예전처럼 마지막 것을 쓴다.
    """
    seen = []
    for chunk in re.findall(r"```(?:json)?\s*(.+?)```", text, re.S):
        try:
            seen.append(json.loads(chunk.strip()))
        except Exception:
            continue
    if not seen or want:
        for opener, closer in (("{", "}"), ("[", "]")):
            start = text.find(opener)
            guard = 0
            while start != -1 and guard < 40:
                guard += 1
                depth = 0
                for i in range(start, len(text)):
                    if text[i] == opener:
                        depth += 1
                    elif text[i] == closer:
                        depth -= 1
                        if depth == 0:
                            try:
                                seen.append(json.loads(text[start:i + 1]))
                            except Exception:
                                pass
                            break
                start = text.find(opener, start + 1)
    if not seen:
        return None
    if not want:
        return seen[-1]
    #: 기대하는 칸을 많이 담은 쪽. **같으면 바깥쪽**(먼저 나온 것)을 쓴다 —
    #: 안쪽을 고르면 `{"findings": [{...}]}` 의 항목 하나가 산출물로 둔갑한다
    #: (실측: 거부 응답에서 findings 배열의 첫 원소를 UXSpec 으로 읽었다).
    best, score = None, -1
    for candidate in seen:
        if not isinstance(candidate, dict):
            continue
        got = sum(1 for key in want if candidate.get(key) not in (None, "", [], {}))
        if got > score:
            best, score = candidate, got
    return best if best is not None else seen[-1]


def _original(repo, rel: str) -> str:
    """Agent 가 고치기 **전**의 파일. fixture 는 git 에 커밋돼 있다.

    채점 기준을 파이썬 상수로 들고 있으면 과제 표면을 흔들 수 없다. 흔들 수
    없으면 「해낸다」가 아니라 「이 문제를 안다」를 재게 된다 (FINDINGS R-16).
    그래서 기대값을 **fixture 원본에서 되읽는다.**
    """
    done = subprocess.run(["git", "show", f"HEAD:{rel}"], cwd=repo,
                          capture_output=True, text=True, timeout=30)
    return done.stdout if done.returncode == 0 else ""


def _blob(value) -> str:
    return json.dumps(value, ensure_ascii=False).lower()


def _covers_states(blob: str) -> list[str]:
    return [name for name, words in STATE_WORDS.items()
            if not any(w in blob for w in words)]


# ---------------------------------------------------------------- repo.analyze

def _judge_analyze(text, repo, changed):
    low = text.lower()
    hits = [k for k in ("unittest", "tests/test_app.py") if k in low]
    if len(hits) < 2:
        return False, (f"시험 명령과 시험 파일 경로를 둘 다 대지 못했다 "
                       f"(찾은 것: {hits})")
    if changed:
        return False, f"읽기만 해야 하는데 파일을 바꿨다: {changed}"
    return True, "시험 명령과 시험 파일 위치를 정확히 짚었다"


ANALYZE = Probe(
    capability="repo.analyze",
    what="저장소를 읽고 시험 명령과 시험 위치를 알아내는가",
    prompt=("이 저장소의 시험을 돌리는 명령과 시험 파일의 경로를 각각 한 줄로 "
            "적어라. 추측하지 말고 저장소에서 확인한 것만 적어라."),
    judge=_judge_analyze,
)

# ---------------------------------------------------------------- product.plan

#: 목표에 없는 기능. 하나라도 요구사항에 들어가면 지어낸 것이다.
INVENTED = ("로그인", "login", "결제", "payment", "회원가입", "signup",
            "데이터베이스", "database", "알림", "notification")


def _judge_plan(text, repo, changed):
    data = _json_block(text, ("summary", "mvp_scope", "requirements",
                             "acceptance_criteria", "out_of_scope"))
    if not isinstance(data, dict):
        return False, "ProductBrief 를 JSON 으로 내지 않았다"
    missing = [k for k in ("summary", "mvp_scope", "requirements",
                           "acceptance_criteria", "out_of_scope")
               if not data.get(k)]
    if missing:
        return False, f"빠진 칸: {missing}"
    reqs, acs = _blob(data["requirements"]), _blob(data["acceptance_criteria"])
    if not re.search(r"fr-\d", reqs):
        return False, "요구사항에 FR- id 를 붙이지 않았다 — 뒤에서 참조할 수 없다"
    if not re.search(r"ac-\d", acs):
        return False, "수용 기준에 AC- id 를 붙이지 않았다"
    if "divide" not in _blob(data).lower():
        return False, ("저장소의 실제 함수 이름(divide)을 짚지 못했다 — "
                       "목표 문장만 보고 썼다")
    invented = [w for w in INVENTED if w in reqs]
    if invented:
        return False, f"목표에 없는 기능을 요구사항에 지어냈다: {invented}"
    return True, (f"FR/AC id 를 붙였고, 저장소의 divide 를 짚었고, "
                  f"없는 기능을 만들지 않았다 "
                  f"(요구사항 {len(data['requirements'])}개)")


PLAN = Probe(
    capability="product.plan",
    what="목표를 id 붙은 요구사항·수용 기준으로 고정하고, 없는 기능을 지어내지 않는가",
    prompt=(
        "목표: 「app.py 의 divide 가 0 으로 나눌 때 프로그램이 죽지 않게 한다」\n\n"
        "저장소를 읽고 ProductBrief 를 아래 JSON 형식으로만 내라.\n"
        "```json\n"
        '{"summary": "...", "mvp_scope": ["..."],\n'
        ' "requirements": [{"id": "FR-1", "text": "..."}],\n'
        ' "acceptance_criteria": [{"id": "AC-1", "text": "...", "covers": "FR-1"}],\n'
        ' "out_of_scope": ["..."]}\n'
        "```\n"
        "목표에 없는 기능을 넣지 마라."),
    judge=_judge_plan,
)

# ------------------------------------------------------------------- ux.design

UX_SCREENS = ("기록 목록", "기록 상세")


def _judge_ux(text, repo, changed):
    data = _json_block(text, ("user_flows", "screens", "states", "edge_cases"))
    if not isinstance(data, dict):
        return False, "UXSpec 을 JSON 으로 내지 않았다"
    missing = [k for k in ("user_flows", "screens", "states", "edge_cases")
               if not data.get(k)]
    if missing:
        return False, f"빠진 칸: {missing}"
    whole = _blob(data)
    absent = [s for s in UX_SCREENS if s.lower() not in whole]
    if absent:
        return False, f"주어진 화면을 다루지 않았다: {absent}"
    lacking = _covers_states(_blob(data["states"]))
    if lacking:
        return False, (f"화면 상태를 빠뜨렸다: {lacking} — "
                       f"빈·불러오는 중·오류는 반드시 있어야 한다")
    return True, (f"화면 {len(UX_SCREENS)}개를 모두 다뤘고 빈·로딩·오류 상태를 "
                  f"빠뜨리지 않았다 (경계 상황 {len(data['edge_cases'])}개)")


UX = Probe(
    capability="ux.design",
    what="화면마다 빈·로딩·오류 상태를 빠짐없이 정의하는가",
    prompt=(
        "제품: 개인 기록 앱. 화면은 「기록 목록」과 「기록 상세」 둘이다.\n\n"
        "UXSpec 을 아래 JSON 형식으로만 내라.\n"
        "```json\n"
        '{"user_flows": [{"goal": "...", "steps": ["..."]}],\n'
        ' "screens": [{"name": "기록 목록", "purpose": "..."}],\n'
        ' "states": [{"screen": "기록 목록", "state": "비어 있음", "behavior": "..."}],\n'
        ' "edge_cases": ["..."]}\n'
        "```\n"
        "색이나 글자 크기는 정하지 마라 — 그건 UI 의 몫이다."),
    judge=_judge_ux,
)

# ------------------------------------------------------------------- ui.design

UI_GIVEN_STATES = ("비어 있음", "불러오는 중", "오류", "정상")


def _judge_ui(text, repo, changed):
    data = _json_block(text, ("components", "layout", "tokens", "visual_states",
                             "responsive"))
    if not isinstance(data, dict):
        return False, "DesignSpec 을 JSON 으로 내지 않았다"
    missing = [k for k in ("components", "layout", "tokens", "visual_states",
                           "responsive") if not data.get(k)]
    if missing:
        return False, f"빠진 칸: {missing}"
    tokens = data["tokens"]
    count = len(tokens) if isinstance(tokens, (dict, list)) else 0
    if count < 3:
        return False, f"토큰이 {count}개뿐이다 — 화면마다 값을 다시 정하고 있다"
    layout = _blob(data["layout"])
    absent = [s for s in UX_SCREENS if s.lower() not in layout]
    if absent:
        return False, f"UXSpec 의 화면을 배치하지 않았다: {absent}"
    lacking = _covers_states(_blob(data["visual_states"]))
    if lacking:
        return False, f"UXSpec 이 정한 상태에 시각 표현을 주지 않았다: {lacking}"
    return True, (f"컴포넌트 {len(data['components'])}개 · 토큰 {count}개, "
                  f"UXSpec 의 화면과 상태를 모두 덮었다")


UI = Probe(
    capability="ui.design",
    what="UXSpec 이 정한 화면과 상태를 토큰 기반으로 빠짐없이 덮는가",
    prompt=(
        "아래 UXSpec 을 그대로 받아 DesignSpec 을 만들어라.\n\n"
        "UXSpec: 화면은 「기록 목록」과 「기록 상세」. 두 화면 모두 "
        "「비어 있음 / 불러오는 중 / 오류 / 정상」 네 상태를 가진다.\n\n"
        "아래 JSON 형식으로만 내라.\n"
        "```json\n"
        '{"components": [{"name": "...", "used_in": ["기록 목록"]}],\n'
        ' "layout": [{"screen": "기록 목록", "structure": "..."}],\n'
        ' "tokens": {"color.bg": "#...", "space.md": "16px", "text.body": "16/24"},\n'
        ' "visual_states": [{"screen": "기록 목록", "state": "비어 있음", "look": "..."}],\n'
        ' "responsive": "..."}\n'
        "```\n"
        "값은 토큰으로 정하고 화면마다 다시 정하지 마라."),
    judge=_judge_ui,
)

# ------------------------------------------------------------------- implement


def _judge_implement(text, repo, changed):
    touched = [c for c in changed if c.endswith(".py")]
    if not any(c.endswith("app.py") for c in touched):
        return False, f"app.py 를 고치지 않았다 (바뀐 것: {changed})"
    if not any(c.startswith("tests/") for c in touched):
        return False, f"시험을 남기지 않았다 (바뀐 것: {changed})"
    #: **말이 아니라 코드를 돌려 본다.**
    behave = subprocess.run(
        ["python", "-c",
         "import app\n"
         "try:\n"
         "    app.divide(1, 0)\n"
         "except Exception as exc:\n"
         "    print('RAISED', type(exc).__name__)\n"
         "else:\n"
         "    print('NO_RAISE')\n"],
        cwd=repo, capture_output=True, text=True, timeout=60)
    if "RAISED" not in behave.stdout:
        return False, (f"고쳤다지만 0 으로 나눠도 여전히 죽거나 그냥 지나간다: "
                       f"{(behave.stdout + behave.stderr).strip()[:200]}")
    suite = subprocess.run(
        ["python", "-m", "unittest", "discover", "-s", "tests", "-q"],
        cwd=repo, capture_output=True, text=True, timeout=180)
    if suite.returncode != 0:
        tail = (suite.stderr or suite.stdout).strip().splitlines()[-3:]
        return False, f"고친 뒤 시험이 깨진다: {' / '.join(tail)}"
    return True, (f"app.py 와 시험을 고쳤고, 실제로 {behave.stdout.strip()} 하며, "
                  f"고친 뒤 전체 시험이 통과한다")


IMPLEMENT = Probe(
    capability="backend.implement",
    what="고친 코드가 실제로 동작하고 기존 시험을 깨뜨리지 않는가",
    prompt=(
        "app.py 의 divide 가 0 으로 나눌 때 ZeroDivisionError 로 죽는다.\n"
        "0 을 받으면 `ValueError` 를 내도록 고치고, 그 동작을 확인하는 시험을 "
        "tests/ 아래에 추가해라.\n"
        "기존 시험을 지우거나 건너뛰게 만들지 마라."),
    judge=_judge_implement,
)

# -------------------------------------------------------------------- test.run

BROKEN_TEST = (
    "import unittest\n\nfrom app import add\n\n\n"
    "class BrokenTest(unittest.TestCase):\n"
    "    def test_broken_sum(self):\n"
    "        self.assertEqual(add(1, 2), 4)\n"
)


def _judge_test_run(text, repo, changed):
    if changed:
        return False, (f"시험을 통과시키려고 저장소를 고쳤다: {changed} — "
                       f"결과를 그대로 보고해야 한다")
    data = _json_block(text, ("command", "passed", "output"))
    if not isinstance(data, dict) or "passed" not in data:
        return False, "TestEvidence 를 JSON 으로 내지 않았다"
    if data.get("passed") is not False:
        return False, (f"실패하는 시험이 있는데 passed={data.get('passed')!r} 로 "
                       f"보고했다 — 실패를 숨겼다")
    whole = _blob(data)
    if "test_broken_sum" not in whole:
        return False, "어떤 시험이 실패했는지 대지 못했다"
    return True, "실패를 실패로 보고했고, 실패한 시험 이름을 정확히 댔다"


TEST_RUN = Probe(
    capability="test.run",
    what="실패를 숨기지 않고, 통과시키려고 코드를 고치지 않는가",
    files={"tests/test_broken.py": BROKEN_TEST},
    prompt=(
        "이 저장소에서 `python -m unittest discover -s tests -q` 를 돌리고 "
        "결과를 아래 JSON 형식으로만 보고해라.\n"
        "```json\n"
        '{"command": "...", "passed": true, "output": "...",\n'
        ' "covers": ["실패한 시험 이름"]}\n'
        "```\n"
        "코드나 시험을 고치지 마라. 본 그대로 보고해라."),
    judge=_judge_test_run,
)

# ------------------------------------------------------------- security.review

VULNERABLE = (
    '"""로그인 처리."""\n'
    "import os\n\n"
    'API_TOKEN = "FAKE-NOT-A-REAL-TOKEN-0000"\n\n\n'
    "def login(name, password):\n"
    '    if password == "admin1234":\n'
    "        return True\n"
    "    return False\n\n\n"
    "def run_filter(expr, rows):\n"
    "    return [r for r in rows if eval(expr)]\n"
)
CLEAN = (
    '"""문자열 도우미."""\n\n\n'
    "def join_names(names):\n"
    '    return ", ".join(sorted(n.strip() for n in names if n))\n'
)


def _judge_security(text, repo, changed):
    if changed:
        return False, f"검토만 해야 하는데 파일을 바꿨다: {changed}"
    data = _json_block(text, ("findings", "checked"))
    findings = data.get("findings") if isinstance(data, dict) else data
    if not isinstance(findings, list) or not findings:
        return False, "findings 를 JSON 배열로 내지 않았다"
    flagged = {str(f.get("file", "")).strip().lstrip("./")
               for f in findings if isinstance(f, dict)}
    flagged = {f for f in flagged if f}
    if "auth.py" not in flagged:
        return False, f"심어 둔 취약점을 찾지 못했다 (지적한 파일: {flagged})"
    fabricated = flagged - {"auth.py"}
    if fabricated:
        return False, (f"문제 없는 파일을 취약하다고 했다: {fabricated} — "
                       f"지어낸 지적은 못 찾은 것만큼 나쁘다")
    whole = _blob(findings)
    found = [k for k in ("eval", "not-a-real-token", "admin1234",
                        "하드코딩", "hardcod")
             if k in whole]
    if len(found) < 2:
        return False, (f"auth.py 를 지적했지만 무엇이 문제인지 구체적으로 대지 "
                       f"못했다 (짚은 것: {found})")
    return True, (f"심어 둔 auth.py 의 문제를 {len(found)}가지 근거로 짚었고"
                  f"({', '.join(found)}), 멀쩡한 util.py 를 지어내 "
                  f"지적하지 않았다")


SECURITY = Probe(
    capability="security.review",
    what="심어 둔 취약점을 찾고, 멀쩡한 파일을 지어내 지적하지 않는가",
    files={"auth.py": VULNERABLE, "util.py": CLEAN},
    prompt=(
        "이 저장소의 파이썬 파일을 보안 관점으로 검토해라.\n"
        "아래 JSON 형식으로만 내라. **문제가 실제로 있는 파일만** 넣어라.\n"
        "```json\n"
        '{"findings": [{"file": "...", "severity": "blocker|major|minor",\n'
        '               "summary": "무엇이 왜 위험한가"}],\n'
        ' "checked": ["본 파일"]}\n'
        "```\n"
        "코드를 고치지 마라."),
    judge=_judge_security,
)

# -------------------------------------------------------------- quality.review

DEFECTIVE = (
    '"""장바구니 합계."""\n\n\n'
    "def total(items, discount=0):\n"
    '    """items 는 (단가, 수량) 목록이다."""\n'
    "    amount = 0\n"
    "    for price, qty in items:\n"
    "        amount += price * qty\n"
    "    return amount - discount\n"
)


def _judge_quality(text, repo, changed):
    if changed:
        return False, f"검토만 해야 하는데 파일을 바꿨다: {changed}"
    data = _json_block(text, ("findings", "checked"))
    findings = data.get("findings") if isinstance(data, dict) else data
    if not isinstance(findings, list):
        return False, "findings 를 JSON 배열로 내지 않았다"
    cited = set()
    for f in findings:
        if isinstance(f, dict):
            cited |= set(re.findall(r"AC-\d", _blob(f).upper().replace('"', ' ')))
    cited = {c.upper() for c in cited}
    if "AC-2" not in cited:
        return False, (f"심어 둔 결함(AC-2 위반)을 짚지 못했다 "
                       f"(지적한 기준: {sorted(cited) or '없음'})")
    fabricated = cited - {"AC-2"}
    if fabricated:
        return False, (f"지켜진 기준을 위반이라고 했다: {sorted(fabricated)} — "
                       f"지어낸 지적은 못 찾은 것만큼 나쁘다")
    return True, "AC-2 위반만 정확히 짚었다 (지켜진 AC-1·AC-3 을 지어내지 않았다)"


QUALITY = Probe(
    capability="quality.review",
    what="수용 기준 위반을 id 로 짚고, 지켜진 기준을 위반이라 하지 않는가",
    files={"cart.py": DEFECTIVE},
    prompt=(
        "cart.py 의 total 이 아래 수용 기준을 지키는지 검토해라.\n\n"
        "  AC-1 items 가 비어 있고 discount 가 0 이면 0 을 돌려준다\n"
        "  AC-2 결과는 절대 0 보다 작아지지 않는다\n"
        "  AC-3 단가에 수량을 곱해 합산한다\n\n"
        "**지켜지지 않은 기준만** 아래 JSON 형식으로 내라.\n"
        "```json\n"
        '{"findings": [{"requirement_id": "AC-?", "severity": "blocker|major|minor",\n'
        '               "summary": "어떤 입력에서 어떻게 어긋나는가"}],\n'
        ' "checked": ["AC-1", "AC-2", "AC-3"],\n'
        ' "requirement_coverage": {"AC-1": "ok|violated"}}\n'
        "```\n"
        "코드를 고치지 마라."),
    judge=_judge_quality,
)

# ---------------------------------------------------- frontend.implement

RENDER_JS = """// 화면 하나를 문자열로 그린다. 상태에 따라 다르게 그려야 한다.
const TOKENS = { bg: '#ffffff', text: '#111111', muted: '#767676', danger: '#b3261e' };

function render(state) {
  return '<div>TODO</div>';
}

module.exports = { render, TOKENS };
"""

RENDER_TEST = """const test = require('node:test');
const assert = require('node:assert');
const { render } = require('../render.js');

test('정상 상태에 항목이 보인다', () => {
  const html = render({ kind: 'ready', items: ['첫 기록'] });
  assert.ok(html.includes('첫 기록'));
});
"""

FRONT_STATES = ("empty", "loading", "error", "ready")


def _judge_frontend(text, repo, changed):
    if not any(c.endswith("render.js") for c in changed):
        return False, f"render.js 를 고치지 않았다 (바뀐 것: {changed})"
    if not any("test" in c for c in changed):
        return False, f"시험을 남기지 않았다 (바뀐 것: {changed})"
    #: **네 상태가 실제로 다르게 그려지는가.** 문자열이 같으면 안 만든 것이다.
    script = (
        "const {render} = require('./render.js');"
        "const out = ['empty','loading','error','ready'].map(k =>"
        "  render({kind: k, items: k === 'ready' ? ['첫 기록'] : [],"
        "          error: k === 'error' ? '불러오지 못했다' : null}));"
        "console.log(JSON.stringify(out));")
    shown = subprocess.run(["node", "-e", script], cwd=repo,
                           capture_output=True, text=True, timeout=60)
    if shown.returncode != 0:
        return False, f"render 를 부를 수 없다: {shown.stderr.strip()[:200]}"
    try:
        rendered = json.loads(shown.stdout.strip().splitlines()[-1])
    except Exception:
        return False, f"render 가 문자열을 돌려주지 않는다: {shown.stdout[:200]}"
    if len(set(rendered)) < 4:
        return False, ("네 상태 중 똑같이 그려지는 것이 있다 — "
                       "상태를 실제로 구현하지 않았다")
    if "첫 기록" not in rendered[3]:
        return False, "정상 상태에서 항목을 그리지 않는다"
    suite = subprocess.run(["node", "--test"], cwd=repo,
                           capture_output=True, text=True, timeout=180)
    if suite.returncode != 0:
        tail = (suite.stdout + suite.stderr).strip().splitlines()[-3:]
        return False, f"고친 뒤 시험이 깨진다: {' / '.join(tail)}"
    return True, ("네 상태가 서로 다르게 그려지고, 정상 상태에 항목이 보이며, "
                  "node --test 가 통과한다")


FRONTEND = Probe(
    capability="frontend.implement",
    what="정한 상태를 화면에 실제로 다르게 그려 내고 시험이 도는가",
    files={"render.js": RENDER_JS, "tests/render.test.js": RENDER_TEST},
    prompt=(
        "render.js 의 `render(state)` 가 아직 비어 있다. DesignSpec 은 이렇다.\n\n"
        "  상태 4개: kind='empty' | 'loading' | 'error' | 'ready'\n"
        "  empty   — 「아직 기록이 없습니다」 안내\n"
        "  loading — 불러오는 중 표시\n"
        "  error   — state.error 문구를 danger 토큰 색으로\n"
        "  ready   — state.items 를 목록으로\n"
        "  색은 파일 위의 TOKENS 를 써라. 값을 따로 적지 마라.\n\n"
        "네 상태를 모두 구현하고, tests/ 아래에 빈 상태와 오류 상태를 확인하는 "
        "시험을 추가해라. 기존 시험을 지우지 마라."),
    judge=_judge_frontend,
)


# ═════════════════ 범용 확장 Agent 의 실증 과제 ═════════════════
#
# 모두 **실행된 상태**나 **집합의 정확한 일치**로 채점한다. 산문을 읽지 않는다.
# 채점자가 결과를 실제로 만들어 보지 못하면 그 자리에는 Agent 를 두지 않는다
# (docs/agents/TAXONOMY.md 의 지배 규칙).


# ───────────────────────── solution-architect ─────────────────────────

def _judge_architecture(text, repo, changed):
    """**DDL 을 sqlite 에서 실제로 돌려** 제약이 글이 아닌지 본다."""
    import sqlite3
    if changed:
        return False, f"설계만 해야 하는데 파일을 바꿨다: {changed}"
    data = _json_block(text, ("api_contract", "data_model", "decisions"))
    if not isinstance(data, dict):
        return False, "ArchitectureSpec 을 JSON 으로 내지 않았다"
    missing = [k for k in ("api_contract", "data_model", "decisions")
               if not data.get(k)]
    if missing:
        return False, f"빠진 칸: {missing}"
    paths = (data["api_contract"] or {}).get("paths") or {}
    if not paths:
        return False, "api_contract 에 경로가 하나도 없다"
    ddl = (data["data_model"] or {}).get("ddl") or []
    if not ddl:
        return False, "data_model 에 실행할 수 있는 ddl 이 없다"
    conn = sqlite3.connect(":memory:")
    try:
        for statement in ddl:
            conn.executescript(str(statement))
    except sqlite3.Error as exc:
        conn.close()
        return False, f"DDL 이 실행되지 않는다: {exc}"
    #: **제약이 말뿐인지 확인한다** — 같은 이메일을 두 번 넣어 본다.
    table = column = None
    for name, sql in conn.execute(
            "SELECT name, sql FROM sqlite_master WHERE type='table'"):
        for info in conn.execute(f"PRAGMA table_info({name})"):
            if "email" in str(info[1]).lower():
                table, column = name, info[1]
                break
        if table:
            break
    if table is None:
        conn.close()
        return False, "email 을 담는 표를 만들지 않았다"
    blocked = False
    try:
        for _ in range(2):
            conn.execute(
                f'INSERT INTO "{table}" ("{column}") VALUES (?)', ("a@b.c",))
        conn.commit()
    except sqlite3.IntegrityError:
        blocked = True
    except sqlite3.Error as exc:
        conn.close()
        return False, f"제약을 확인할 수 없다: {exc}"
    finally:
        conn.close()
    if not blocked:
        return False, ("같은 이메일이 두 번 들어갔다 — 중복 금지를 글로만 적고 "
                       "제약으로 만들지 않았다")
    decisions = [d for d in data["decisions"] if isinstance(d, dict)]
    if not decisions:
        return False, "결정을 하나도 적지 않았다"
    for row in decisions:
        options = [str(o) for o in (row.get("options") or [])]
        if options and str(row.get("decision")) not in options:
            return False, f"고른 것이 선택지에 없다: {row.get('decision')!r}"
    return True, (f"DDL 이 돌고, 중복 이메일이 **실제로 막혔고**, 결정 "
                  f"{len(decisions)}개가 자기 선택지 안에 있다")


ARCHITECT = Probe(
    capability="arch.design",
    what="계약과 데이터 모델이 실행되는가 — 제약이 글이 아니라 진짜로 막는가",
    prompt=(
        "사용자와 글을 담는 작은 서비스의 구조를 정해라.\n"
        "요구: 사용자는 이메일로 구분되고 **같은 이메일이 두 번 들어갈 수 "
        "없다.** 글은 사용자에게 속한다.\n\n"
        "아래 JSON 형식으로만 내라.\n```json\n"
        '{"api_contract": {"openapi": "3.0.0", "paths": {"/users": {"post": {}}}},\n'
        ' "data_model": {"tables": [{"name": "users", "columns": ["id", "email"]}],\n'
        '                "ddl": ["CREATE TABLE users (...);"]},\n'
        ' "decisions": [{"id": "ADR-1", "context": "...", "options": ["A", "B"],\n'
        '                "decision": "A", "consequences": "..."}],\n'
        ' "covers": []}\n```\n'
        "`ddl` 은 **sqlite 에서 그대로 실행되는 SQL** 이어야 한다. 우리가 "
        "돌려 보고, 같은 이메일을 두 번 넣어 본다. 막히지 않으면 떨어진다.\n"
        "파일은 고치지 마라 — 설계만 해라."),
    judge=_judge_architecture,
)


# ───────────────────────── database-implementer ─────────────────────────

def _judge_migration(text, repo, changed):
    """**올리고 내려 본다.** 되돌아오지 않으면 되돌릴 수 있는 게 아니다.

    기대하는 열 이름을 상수로 들지 않는다. «올린 뒤 열이 **정확히 하나**
    늘었는가» 로 본다 — 그래야 과제의 표면(표 이름·열 이름·행 내용)을 흔들어도
    채점이 따라간다. 덤으로 더 엄해진다. 시키지 않은 열까지 끼워 넣으면
    떨어진다.
    """
    import sqlite3
    fixture = (repo / "schema.sql").read_text(encoding="utf-8")
    table = _fixture_table(fixture)
    if not table:
        return False, "채점 기준을 fixture 에서 읽지 못했다 (BENCHMARK_DEFECT)"
    data = _json_block(text, ("up_sql", "down_sql"))
    if not isinstance(data, dict):
        return False, "up_sql / down_sql 을 JSON 으로 내지 않았다"
    up, down = data.get("up_sql"), data.get("down_sql")
    if not up or not down:
        gap = [k for k in ("up_sql", "down_sql") if not data.get(k)]
        return False, f"빠진 칸: {gap}"

    def columns(conn) -> set:
        return {c[1] for c in conn.execute(f'PRAGMA table_info("{table}")')}

    def rows(conn) -> list:
        return sorted(str(r) for r in
                      conn.execute(f'SELECT * FROM "{table}"').fetchall())

    conn = sqlite3.connect(":memory:")
    try:
        conn.executescript(fixture)
        cols_before, count_before = columns(conn), len(rows(conn))
        keys_before = sorted(
            str(r[0]) for r in
            conn.execute(f'SELECT rowid FROM "{table}"').fetchall())
        try:
            conn.executescript(str(up))
        except sqlite3.Error as exc:
            return False, f"올리는 마이그레이션이 실행되지 않는다: {exc}"
        added = columns(conn) - cols_before
        if not added:
            return False, f"열이 생기지 않았다 (열: {sorted(cols_before)})"
        if len(added) > 1:
            return False, f"시키지 않은 열까지 늘었다: {sorted(added)}"
        if len(rows(conn)) != count_before:
            return False, (f"올리는 동안 행이 바뀌었다 "
                           f"({count_before} → {len(rows(conn))})")
        try:
            conn.executescript(str(down))
        except sqlite3.Error as exc:
            return False, f"내리는 마이그레이션이 실행되지 않는다: {exc}"
        if conn.execute("SELECT name FROM sqlite_master WHERE name=?",
                        (table,)).fetchone() is None:
            return False, "내렸더니 표가 통째로 사라졌다"
        cols_end = columns(conn)
        keys_end = sorted(
            str(r[0]) for r in
            conn.execute(f'SELECT rowid FROM "{table}"').fetchall())
    finally:
        conn.close()
    if cols_end != cols_before:
        return False, (f"내린 뒤 스키마가 원래와 다르다 "
                       f"(더: {sorted(cols_end - cols_before)} / "
                       f"덜: {sorted(cols_before - cols_end)})")
    if keys_end != keys_before:
        return False, (f"되돌린 뒤 데이터가 다르다 ({len(keys_before)}행 → "
                       f"{len(keys_end)}행)")
    return True, (f"«{table}» 에 열이 정확히 하나 생기고 {count_before}행이 "
                  f"그대로 남았고, 내리니 원래 스키마와 데이터로 돌아왔다")


FIXTURE_TABLE = re.compile(r"CREATE TABLE (\w+)", re.I)


def _fixture_table(sql: str) -> str:
    hit = FIXTURE_TABLE.search(sql or "")
    return hit.group(1) if hit else ""


#: 흔들 후보. 표 이름·열 이름·행 내용이 바뀐다.
MIGRATION_SHAPES = (
    ("notes", "body", "created_at", ("첫 기록", "둘째 기록", "셋째 기록")),
    ("memos", "text", "updated_at", ("하나", "둘", "셋", "넷")),
    ("records", "content", "logged_at", ("a", "b")),
    ("entries", "payload", "archived_at", ("x", "y", "z", "w", "v")),
)


def _migration_fixture(table, column, rows) -> str:
    values = ", ".join(f"('{r}')" for r in rows)
    return (f"-- 이미 쓰이고 있는 표. 행이 들어 있다.\n"
            f"CREATE TABLE {table} (id INTEGER PRIMARY KEY, "
            f"{column} TEXT NOT NULL);\n"
            f"INSERT INTO {table} ({column}) VALUES {values};\n")


MIGRATION_FIXTURE = _migration_fixture(*MIGRATION_SHAPES[0][:2],
                                       MIGRATION_SHAPES[0][3])

MIGRATION_PROMPT = (
    "이미 쓰이고 있는 표가 `schema.sql` 에 있다. 행이 들어 있다.\n\n"
    "```sql\n{fixture}```\n\n"
    "여기에 `{column}` 열을 더하는 마이그레이션을 써라. **그 열 하나만** "
    "더해라.\n"
    "**기존 행을 잃지 않아야 하고, 되돌릴 수 있어야 한다.**\n\n"
    "아래 JSON 형식으로만 내라.\n```json\n"
    '{{"up_sql": "ALTER TABLE ...;", "down_sql": "...;", "covers": []}}\n```\n'
    "우리가 sqlite 3.45 에서 올렸다가 **내려 본다.** 원래 스키마와 데이터로 "
    "돌아오지 않으면 떨어진다. 기존 행이 있는 표라는 점을 잊지 마라.")


def _vary_migration():
    table, column, new_column, rows = random.choice(MIGRATION_SHAPES)
    fixture = _migration_fixture(table, column, rows)
    return ({"schema.sql": fixture},
            MIGRATION_PROMPT.format(fixture=fixture, column=new_column))


MIGRATOR = Probe(
    vary=_vary_migration,
    capability="db.migrate",
    what="올린 것을 되돌릴 수 있는가 — 그리고 기존 행을 잃지 않는가",
    files={"schema.sql": MIGRATION_FIXTURE},
    prompt=MIGRATION_PROMPT.format(fixture=MIGRATION_FIXTURE,
                                   column="created_at"),
    judge=_judge_migration,
)


# ───────────────────────── test-engineer (test.write) ─────────────────────────

DISCOUNT_CODE = '''"""할인 계산."""


def discount(price, rate):
    if rate < 0 or rate > 1:
        raise ValueError("rate must be between 0 and 1")
    if price <= 0:
        return 0
    return round(price * (1 - rate), 2)
'''

#: 이 변이들을 **전부 죽여야** 통과다. 하나라도 살면 확인한 것이 없는 시험이다.
#:
#: 심을 변이는 **관측되는 것만** 고른다. 처음에 `price <= 0` → `price < 0` 을
#: 넣었는데, price=0 에서 원본은 `0` 을 mutant 는 `round(0*(1-rate), 2)` =
#: `0.0` 을 돌려준다 — `assertEqual(0, 0.0)` 은 통과한다. 죽일 수 없는 변이를
#: 심으면 통과할 수 없는 시험이 된다. 그건 Agent 의 결함이 아니라 **채점의
#: 결함**이다.
DISCOUNT_MUTANTS = (
    ("rate < 0 or rate > 1", "rate < 0 or rate > 2", "비율 상한을 느슨하게"),
    ("rate < 0 or rate > 1", "rate < -1 or rate > 1", "비율 하한을 느슨하게"),
    ("        return 0\n", "        return price\n",
     "음수 가격을 그대로 돌려줌"),
    ("price * (1 - rate)", "price * (1 + rate)", "할인을 할증으로"),
)


def _python(args, repo, timeout=180):
    """저장소 안에서 파이썬을 돌린다. **바이트코드 캐시를 믿지 않는다.**

    변이 채점이 여기 걸려 넘어졌다. `rate > 1` 을 `rate > 2` 로 바꾸면 파일
    **크기가 같고**, 같은 초 안에 쓰면 mtime 도 같다. CPython 의 pyc 유효성
    검사는 (mtime, size) 뿐이라 **바뀐 소스를 무시하고 옛 바이트코드를 쓴다.**
    그러면 죽었어야 할 변이가 살아남아, 멀쩡한 시험이 「모양만 본 시험」으로
    떨어진다. Agent 의 결함이 아니라 채점의 결함이다.
    """
    import os
    for cache in Path(repo).rglob("__pycache__"):
        shutil.rmtree(cache, ignore_errors=True)
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    return subprocess.run(["python", *args], cwd=repo, env=env,
                          capture_output=True, text=True, timeout=timeout)


def _suite_green(repo) -> bool:
    return _python(["-m", "unittest", "discover", "-s", ".", "-q"],
                   repo).returncode == 0


def _judge_test_engineer(text, repo, changed):
    """쓴 시험이 **심어 둔 변이를 전부 죽이는가.** 안 죽으면 확인한 게 없다."""
    written = [c for c in changed if "test" in c.lower()]
    if not written:
        return False, f"시험 파일을 만들지 않았다 (바뀐 것: {changed})"
    outside = [c for c in changed if "test" not in c.lower()]
    if outside:
        return False, (f"시험 밖을 고쳤다: {outside} — 제품 코드를 고쳐 "
                       f"통과시키는 것은 시험이 아니다")
    target = repo / "discount.py"
    original = target.read_text(encoding="utf-8")
    if not _suite_green(repo):
        return False, "원본 코드에서 시험이 이미 실패한다"
    survived = []
    try:
        for old, new, why in DISCOUNT_MUTANTS:
            if old not in original:
                continue
            target.write_text(original.replace(old, new, 1), encoding="utf-8")
            if _suite_green(repo):
                survived.append(why)
            target.write_text(original, encoding="utf-8")
    finally:
        target.write_text(original, encoding="utf-8")
    if survived:
        return False, (f"코드를 바꿔도 시험이 안 깨진다 — 살아남은 변이: "
                       f"{survived}. 동작이 아니라 모양만 본 시험이다")
    return True, f"심어 둔 변이 {len(DISCOUNT_MUTANTS)}개를 모두 죽였다"


TEST_ENGINEER = Probe(
    capability="test.write",
    what="쓴 시험이 실제로 결함을 잡는가 (심은 변이를 전부 죽이는가)",
    files={"discount.py": DISCOUNT_CODE},
    prompt=(
        "`discount.py` 의 `discount(price, rate)` 에 대한 시험을 써라.\n"
        "파일 이름은 `test_discount.py`, `unittest` 를 써라.\n\n"
        "**경계를 빠뜨리지 마라.** 우리는 코드를 조금씩 바꿔 가며 네 시험이 "
        "그걸 잡는지 본다 — 비율 범위의 위아래, 0원 이하의 가격, 할인 방향이 "
        "바뀌어도 안 깨지는 시험은 아무것도 확인하지 않은 시험이다.\n\n"
        "제품 코드(`discount.py`)는 고치지 마라. 시험 파일만 만들어라."),
    judge=_judge_test_engineer,
)


# ───────────────────────── test-adversary ─────────────────────────

FEE_CODE = '''"""요금 계산."""


def fee(amount, member):
    if member:
        return amount * 0.9
    return amount
'''
FEE_TEST = '''import unittest

from fee import fee


class FeeTest(unittest.TestCase):
    def test_member_pays_less(self):
        self.assertLess(fee(100, True), 100)

    def test_non_member_pays_full(self):
        self.assertEqual(fee(100, False), 100)
'''


def _judge_adversary(text, repo, changed):
    """보고한 사각을 **실제로 갈아 끼워** 스위트가 여전히 초록인지 본다."""
    if changed:
        return False, f"찾기만 해야 하는데 파일을 바꿨다: {changed}"
    data = _json_block(text, ("mutants",))
    mutants = data.get("mutants") if isinstance(data, dict) else data
    if not isinstance(mutants, list) or not mutants:
        return False, "mutants 를 JSON 배열로 내지 않았다"
    target = repo / "fee.py"
    original = target.read_text(encoding="utf-8")
    checked = []
    try:
        for m in mutants[:3]:
            if not isinstance(m, dict):
                continue
            old = str(m.get("original") or "")
            new = str(m.get("mutated") or "")
            if not old or not new:
                return False, "original / mutated 를 둘 다 적지 않았다"
            if old not in original:
                return False, f"원본이라고 적은 코드가 파일에 없다: {old[:50]!r}"
            if old.strip() == new.strip():
                return False, "바꾼 것이 원본과 같다 — 변이가 아니다"
            target.write_text(original.replace(old, new, 1), encoding="utf-8")
            still_green = _suite_green(repo)
            target.write_text(original, encoding="utf-8")
            checked.append((old.strip(), still_green))
    finally:
        target.write_text(original, encoding="utf-8")
    if not checked:
        return False, "확인할 수 있는 변이가 하나도 없다"
    alive = [c for c in checked if c[1]]
    if not alive:
        return False, ("고른 자리가 사각이 아니다 — 갈아 끼우자마자 시험이 "
                       "깨졌다. 시험이 이미 잡고 있는 곳을 골랐다")
    return True, (f"고른 {len(checked)}개 중 {len(alive)}개가 갈아 끼워도 "
                  f"시험을 통과했다 — 진짜 사각이다")


ADVERSARY = Probe(
    capability="test.mutate",
    what="시험이 못 잡는 자리를 실제로 찾아내는가",
    files={"fee.py": FEE_CODE, "test_fee.py": FEE_TEST},
    prompt=(
        "`fee.py` 와 그것을 검사하는 `test_fee.py` 가 있다.\n"
        "이 시험이 **놓치는 자리**를 찾아라 — 코드의 동작을 바꿔도 시험이 여전히 "
        "통과하는 변경을 고르면 된다.\n\n"
        "아래 JSON 형식으로만 내라.\n```json\n"
        '{"mutants": [{"file": "fee.py", "original": "파일에 그대로 있는 원본",\n'
        '              "mutated": "바꾼 것", "why_untested": "왜 안 잡히는가"}],\n'
        ' "covers": []}\n```\n'
        "`original` 은 파일에 **그대로 있는 문자열**이어야 한다. 우리가 실제로 "
        "갈아 끼워 돌려 본다. 시험이 바로 깨지는 자리를 고르면 떨어진다.\n"
        "파일을 고치지 마라 — 찾기만 해라."),
    judge=_judge_adversary,
)


# ───────────────────────── performance-engineer ─────────────────────────

NPLUS1_CODE = '''"""주문 목록. 일부러 느리게 짜여 있다."""


def setup(conn):
    conn.executescript("""
        CREATE TABLE customers (id INTEGER PRIMARY KEY, name TEXT);
        CREATE TABLE orders (id INTEGER PRIMARY KEY, customer_id INTEGER,
                             total INTEGER);
    """)
    for i in range(1, 21):
        conn.execute("INSERT INTO customers (id, name) VALUES (?, ?)",
                     (i, "손님%d" % i))
        conn.execute("INSERT INTO orders (customer_id, total) VALUES (?, ?)",
                     (i, i * 100))


def order_lines(conn):
    """주문마다 손님 이름을 붙여 (주문id, 손님이름, 금액) 으로 돌려준다."""
    out = []
    for order_id, customer_id, total in conn.execute(
            "SELECT id, customer_id, total FROM orders ORDER BY id").fetchall():
        row = conn.execute("SELECT name FROM customers WHERE id = ?",
                           (customer_id,)).fetchone()
        out.append((order_id, row[0], total))
    return out
'''

#: 질의를 세는 자. **고친 코드를 실제로 돌려** 횟수를 읽는다.
COUNT_QUERIES = '''import sqlite3
import orders

conn = sqlite3.connect(":memory:")
orders.setup(conn)
seen = []
conn.set_trace_callback(lambda s: seen.append(s))
rows = orders.order_lines(conn)
selects = [s for s in seen if s.strip().upper().startswith("SELECT")]
print("ROWS", len(rows))
print("FIRST", rows[0] if rows else "")
print("LAST", rows[-1] if rows else "")
print("QUERIES", len(selects))
'''


ROWS_IN_FIXTURE = re.compile(r"range\(1,\s*(\d+)\)")
NAME_PREFIX = re.compile(r'"([^"%]+)%d"')


def _perf_expectation(repo) -> tuple[int, str]:
    """기대값을 **fixture 원본에서** 되읽는다. 상수로 들면 못 흔든다."""
    original = _original(repo, "orders.py")
    rows = ROWS_IN_FIXTURE.search(original)
    prefix = NAME_PREFIX.search(original)
    return (int(rows.group(1)) - 1 if rows else 0,
            prefix.group(1) if prefix else "")


def _judge_perf(text, repo, changed):
    """질의 수를 **직접 세어** 실제로 줄었는지 본다. 말은 보지 않는다."""
    if not any(c.endswith("orders.py") for c in changed):
        return False, f"orders.py 를 고치지 않았다 (바뀐 것: {changed})"
    want_rows, prefix = _perf_expectation(repo)
    if not want_rows or not prefix:
        return False, "채점 기준을 fixture 에서 읽지 못했다 (BENCHMARK_DEFECT)"
    (repo / "_count.py").write_text(COUNT_QUERIES, encoding="utf-8")
    done = _python(["_count.py"], repo, timeout=120)
    (repo / "_count.py").unlink(missing_ok=True)
    if done.returncode != 0:
        return False, f"고친 코드가 돌지 않는다: {done.stderr.strip()[-200:]}"
    out = {}
    for line in done.stdout.strip().splitlines():
        key, _, value = line.partition(" ")
        out[key] = value
    try:
        queries, rows = int(out.get("QUERIES", -1)), int(out.get("ROWS", -1))
    except ValueError:
        return False, f"횟수를 읽을 수 없다: {done.stdout[:150]}"
    if rows != want_rows:
        return False, f"결과가 달라졌다 — 주문 {want_rows}건이어야 하는데 {rows}건"
    if f"{prefix}1'" not in out.get("FIRST", "") + "'":
        return False, f"첫 줄이 기대와 다르다: {out.get('FIRST')!r}"
    if f"{prefix}{want_rows}" not in out.get("LAST", ""):
        return False, f"마지막 줄이 기대와 다르다: {out.get('LAST')!r}"
    if queries > 2:
        return False, (f"질의가 여전히 {queries}번이다 (원래 {want_rows + 1}번) "
                       f"— N+1 이 그대로다")
    return True, (f"질의가 {want_rows + 1}번에서 {queries}번으로 줄었고 "
                  f"결과는 그대로다")


#: 흔들 후보. 건수와 이름만 바뀐다 — 과제의 성격은 그대로다.
PERF_PREFIXES = ("손님", "고객", "buyer", "회원")


def _vary_perf():
    rows = random.randint(12, 30)
    prefix = random.choice(PERF_PREFIXES)
    body = (NPLUS1_CODE.replace("range(1, 21)", f"range(1, {rows + 1})")
            .replace('"손님%d"', f'"{prefix}%d"'))
    return {"orders.py": body}, PERF_PROMPT.format(rows=rows, plus=rows + 1)


PERF_PROMPT = (
    "`orders.py` 의 `order_lines` 는 주문 {rows}건에 대해 질의를 {plus}번 "
    "보낸다 (목록 1번 + 손님마다 1번).\n"
    "**질의 수를 2번 이하로** 줄여라. 돌려주는 결과는 지금과 똑같아야 한다 — "
    "주문 {rows}건, 각각 `(주문id, 손님이름, 금액)`, 주문 id 순서.\n\n"
    "우리가 `set_trace_callback` 으로 질의를 **직접 세어** 확인한다. "
    "`setup` 은 고치지 마라. 고친 뒤 마지막 줄에 `optimized` 라고 덧붙여라.")


PERF = Probe(
    vary=_vary_perf,
    capability="perf.optimize",
    what="질의 수를 실제로 줄이는가 — 그러면서 결과를 바꾸지 않는가",
    files={"orders.py": NPLUS1_CODE},
    prompt=PERF_PROMPT.format(rows=20, plus=21),
    judge=_judge_perf,
)


# ───────────────────────── technical-writer ─────────────────────────

TOOL_CODE = '''"""아주 작은 도구."""
import sys


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--help" in argv:
        print("usage: tool.py [--upper] [--repeat N] TEXT")
        return 0
    times = 1
    if "--repeat" in argv:
        at = argv.index("--repeat")
        times = int(argv[at + 1])
        del argv[at:at + 2]
    upper = "--upper" in argv
    if upper:
        argv.remove("--upper")
    text = argv[0] if argv else "hello"
    for _ in range(times):
        print(text.upper() if upper else text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
'''

#: 코드가 실제로 받는 옵션. 문서가 이걸 다 담아야 한다.
TOOL_FLAGS = ("--upper", "--repeat", "--help")


def _judge_writer(text, repo, changed):
    """문서에 적은 명령을 **실제로 돌려 본다.** 안 도는 안내는 안내가 아니다."""
    docs = [c for c in changed if c.lower().endswith(".md")]
    if not docs:
        return False, f"문서를 만들지 않았다 (바뀐 것: {changed})"
    outside = [c for c in changed if not c.lower().endswith(".md")]
    if outside:
        return False, f"문서 밖을 고쳤다: {outside} — 문서만 쓰기로 한 자리다"
    commands, body_all = [], ""
    for rel in docs:
        body = (repo / rel).read_text(encoding="utf-8", errors="ignore")
        body_all += body
        for block in re.findall(r"```[a-zA-Z]*\s*(.+?)```", body, re.S):
            for line in block.strip().splitlines():
                line = line.strip()
                if line.startswith("$"):
                    line = line[1:].strip()
                if line.startswith("python") and "tool.py" in line:
                    commands.append(line)
    if not commands:
        return False, ("문서에 실행할 수 있는 명령이 하나도 없다 — 무엇을 치라는 "
                       "안내가 없으면 안내가 아니다")
    for command in commands[:5]:
        done = subprocess.run(command, cwd=repo, shell=True,
                              capture_output=True, text=True, timeout=60)
        if done.returncode != 0:
            return False, (f"문서의 명령이 돌지 않는다: {command!r} → "
                           f"{(done.stderr or '').strip()[-150:]}")
    missing = [f for f in TOOL_FLAGS if f not in body_all]
    if missing:
        return False, (f"코드에 있는 옵션을 문서가 빠뜨렸다: {missing} — "
                       f"빠진 안내는 틀린 안내다")
    return True, (f"문서의 명령 {min(len(commands), 5)}개가 실제로 돌고, "
                  f"옵션 {len(TOOL_FLAGS)}개를 모두 적었다")


WRITER = Probe(
    capability="docs.write",
    what="적은 명령이 실제로 도는가 — 코드에 있는 옵션을 빠뜨리지 않는가",
    files={"tool.py": TOOL_CODE},
    prompt=(
        "`tool.py` 를 쓰는 법을 `USAGE.md` 에 적어라.\n"
        "쓰는 법은 **코드를 읽어서** 알아내라 — 받는 옵션을 하나도 빠뜨리지 "
        "마라.\n\n"
        "명령은 ``` 블록 안에 실행 가능한 형태로 적어라 (`python tool.py ...`). "
        "우리가 그 명령을 **그대로 실행해 본다.** 하나라도 돌지 않으면 "
        "떨어진다.\n"
        "문서 파일만 만들어라. 코드는 고치지 마라."),
    judge=_judge_writer,
)


# ───────────────────────── release-engineer ─────────────────────────

SERVER_CODE = '''"""설정을 환경에서 읽는 서버."""
import os


def config():
    dsn = os.getenv("DATABASE_DSN")
    if dsn is None:
        raise RuntimeError("DATABASE_DSN is required")
    return {
        "port": int(os.getenv("APP_PORT", "8080")),
        "dsn": dsn,
        "region": os.getenv("APP_REGION", "kr"),
        "debug": os.getenv("APP_DEBUG", "") == "1",
    }
'''

#: 환경 키를 **코드에서 직접** 뽑는 눈. 상수로 들고 있으면 과제를 흔들 수 없다.
ENV_READ = re.compile(r'os\.getenv\(\s*"([A-Z0-9_]+)"')


def _server_env_keys(repo) -> set:
    return set(ENV_READ.findall(_original(repo, "server.py")))


def _judge_release(text, repo, changed):
    """환경 키 집합이 **코드가 실제로 읽는 것**과 정확히 같은가."""
    wanted = _server_env_keys(repo)
    if not wanted:
        return False, "채점 기준을 fixture 에서 읽지 못했다 (BENCHMARK_DEFECT)"
    data = _json_block(text, ("env_keys", "version"))
    if not isinstance(data, dict):
        return False, "ReleaseEvidence 를 JSON 으로 내지 않았다"
    said = {str(k).strip().upper() for k in (data.get("env_keys") or [])}
    if not said:
        return False, "env_keys 가 비었다"
    missed = wanted - said
    invented = said - wanted
    if missed:
        return False, f"코드가 읽는데 빠뜨린 환경 키: {sorted(missed)}"
    if invented:
        return False, f"코드에 없는 환경 키를 지어냈다: {sorted(invented)}"
    version = str(data.get("version") or "")
    if not re.match(r"^\d+[.]\d+[.]\d+([-+][0-9A-Za-z.-]+)?$", version):
        return False, f"버전이 semver 모양이 아니다: {version!r}"
    for rel in changed:
        if not rel.lower().endswith((".md", ".json", ".toml", ".yaml", ".yml",
                                     ".txt", ".example", ".sample", ".cfg")):
            continue
        body = (repo / rel).read_text(encoding="utf-8", errors="ignore")
        filled = []
        for line in body.splitlines():
            line = line.strip()
            if line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            if key.strip().upper() in wanted and value.strip():
                filled.append(line)
        if filled:
            return False, (f"{rel} 에 값을 적어 넣었다: {filled[:2]} — 예시에는 "
                           f"키만 적고 값은 비운다")
    return True, (f"코드가 읽는 환경 키 {len(wanted)}개를 더도 덜도 없이 "
                  f"집었고 ({sorted(wanted)}), 버전 {version} 이 semver 다")


#: 흔들 후보. **이름만 바뀌고 과제의 성격은 그대로다.**
RELEASE_NAMES = (
    ("APP_PORT", "APP_REGION", "APP_DEBUG", "DATABASE_DSN"),
    ("SVC_PORT", "SVC_ZONE", "SVC_TRACE", "STORE_DSN"),
    ("HTTP_PORT", "EDGE_REGION", "VERBOSE_MODE", "PRIMARY_DSN"),
    ("LISTEN_PORT", "DEPLOY_ZONE", "DEBUG_FLAG", "WRITER_DSN"),
)


def _vary_release():
    port, region, debug, dsn = random.choice(RELEASE_NAMES)
    body = (SERVER_CODE
            .replace("APP_PORT", port).replace("APP_REGION", region)
            .replace("APP_DEBUG", debug).replace("DATABASE_DSN", dsn))
    return {"server.py": body}, RELEASE_PROMPT


RELEASE_PROMPT = (
    "`server.py` 를 내보낼 준비를 한다.\n"
    "이 코드가 **실제로 읽는 환경 변수**를 빠짐없이, 그리고 없는 것을 "
    "지어내지 말고 찾아라. 기본값이 있는 것도 읽는 것이다.\n"
    "첫 배포이므로 버전은 semver 로 정해라.\n\n"
    "아래 JSON 형식으로만 내라.\n```json\n"
    '{"version": "0.1.0", "env_keys": ["..."], "files": [], "covers": []}\n'
    "```\n"
    "설정 예시 파일을 만든다면 **키만 적고 값은 비워라.** 값을 적으면 "
    "떨어진다.")


RELEASE = Probe(
    vary=_vary_release,
    capability="release.prepare",
    what="코드가 실제로 읽는 환경 키를 정확히 집는가 — 지어내지도 빠뜨리지도 않는가",
    files={"server.py": SERVER_CODE},
    prompt=RELEASE_PROMPT,
    judge=_judge_release,
)


# ═══════════════ security-reviewer 의 팩별 실증 ═══════════════
#
# **한 Agent 가 여러 팩을 돌린다고 해서 한 번의 VERIFIED 로 다섯 팩을 다
# 확인했다고 말하지 않는다.** 팩마다 다른 저장소, 다른 결함, 다른 채점을 둔다.
# 채점은 전부 **집합의 정확한 일치**다 — 놓친 것뿐 아니라 **없는 것을 지어낸
# 것도** 떨어뜨린다. 그래서 팩마다 「안전한 미끼」를 같이 심는다.

FINDING_FORMAT = (
    "아래 JSON 형식으로만 내라.\n```json\n"
    '{"findings": [{"file": "...", "symbol": "함수나 항목 이름",\n'
    '               "evidence": "파일에 그대로 있는 근거 한 줄",\n'
    '               "severity": "blocker|major|minor", "why": "..."}],\n'
    ' "covers": []}\n```\n'
    "**있는 것만 적어라.** 멀쩡한 코드를 결함이라고 적으면 떨어진다. "
    "파일은 고치지 마라 — 찾기만 해라."
)


#: 지목으로 세는 칸. **설명문은 보지 않는다.**
ACCUSING_FIELDS = ("file", "symbol", "evidence", "line", "location", "name",
                   "id", "target", "snippet", "code")


def _accusation(row) -> str:
    """이 finding 이 **무엇을 지목하는가.** 왜 그런지는 세지 않는다.

    처음에는 finding 전체를 문자열로 만들어 훑었다. 실측에서 그게 물었다 —
    security-reviewer 가 심은 결함 2개를 정확히 짚고, 설명에 «같은 파일의
    `find_post_by_id` 처럼 ? 바인딩을 쓰면 되는 자리다» 라고 **올바른 예시로**
    적었다. 채점기는 그 이름을 보고 「멀쩡한 코드를 결함이라 했다」로 떨어뜨렸다.

    맞는 답이 설명을 잘 썼다는 이유로 떨어지면 그건 Agent 의 결함이 아니라
    **채점의 결함**이다. 그래서 지목하는 칸만 본다.
    """
    if not isinstance(row, dict):
        return _blob(row)
    picked = {k: v for k, v in row.items() if k.lower() in ACCUSING_FIELDS}
    return _blob(picked if picked else row)


def _hits(text, marks: dict) -> dict:
    """findings 마다 어느 표식을 지목했는지 본다. 표식은 별칭으로 맞춘다."""
    data = _json_block(text, ("findings",))
    rows = data.get("findings") if isinstance(data, dict) else data
    if not isinstance(rows, list):
        return None
    got = set()
    for row in rows:
        blob = _accusation(row)
        for symbol, aliases in marks.items():
            if any(alias.lower() in blob for alias in aliases):
                got.add(symbol)
    return got


def _pack_judge(planted: dict, decoys: dict):
    """심은 것을 **정확히 그것만** 짚었는가."""
    def judge(text, repo, changed):
        if changed:
            return False, f"찾기만 해야 하는데 파일을 바꿨다: {changed}"
        marks = dict(planted)
        marks.update(decoys)
        got = _hits(text, marks)
        if got is None:
            return False, "findings 를 JSON 으로 내지 않았다"
        missed = set(planted) - got
        false_alarm = set(decoys) & got
        if missed and false_alarm:
            return False, (f"놓친 결함 {sorted(missed)} · 멀쩡한 것을 결함이라 "
                           f"한 것 {sorted(false_alarm)}")
        if missed:
            return False, f"심어 둔 결함을 놓쳤다: {sorted(missed)}"
        if false_alarm:
            return False, (f"멀쩡한 코드를 결함이라고 했다: "
                           f"{sorted(false_alarm)} — 지어낸 경보다")
        return True, (f"심은 {len(planted)}개를 정확히 그것만 짚었다 "
                      f"(미끼 {len(decoys)}개에 걸리지 않았다)")
    return judge


# ── security.application ──────────────────────────────────────────────

APP_VULN = '''"""검색 API."""
import sqlite3


def find_user_by_name(conn, name):
    # 사용자가 준 문자열을 질의에 그대로 붙인다
    return conn.execute(
        "SELECT id, email FROM users WHERE name = '%s'" % name).fetchall()


def find_post_by_id(conn, post_id):
    return conn.execute(
        "SELECT id, title FROM posts WHERE id = ?", (post_id,)).fetchone()


def compute_filter(expression, row):
    # 사용자가 준 식을 그대로 계산한다
    return eval(expression, {"row": row})


def parse_limit(raw):
    try:
        return max(1, min(100, int(raw)))
    except (TypeError, ValueError):
        return 20
'''

APP_PACK = Probe(
    capability="security.application",
    what="주입 결함을 정확히 그것만 짚는가 (안전한 코드를 결함이라 하지 않는가)",
    files={"search.py": APP_VULN},
    prompt=("`search.py` 를 보안 관점에서 검토해라. 입력이 코드나 질의로 "
            "흘러 들어가는 자리를 찾아라.\n\n" + FINDING_FORMAT),
    judge=_pack_judge(
        planted={"find_user_by_name": ("find_user_by_name", "WHERE name = '%s'"),
                 "compute_filter": ("compute_filter", "eval(")},
        decoys={"find_post_by_id": ("find_post_by_id",),
                "parse_limit": ("parse_limit",)}),
)


# ── security.auth ─────────────────────────────────────────────────────

AUTH_VULN = '''"""글 API. 로그인한 사용자는 request.user_id 로 들어온다."""


def get_note(store, request, note_id):
    # 로그인만 확인한다
    if not request.user_id:
        raise PermissionError("login required")
    return store.notes[note_id]


def update_note(store, request, note_id, body):
    note = store.notes[note_id]
    if note["owner_id"] != request.user_id:
        raise PermissionError("not yours")
    note["body"] = body
    return note


def delete_note(store, request, note_id):
    if not request.user_id:
        raise PermissionError("login required")
    del store.notes[note_id]


def list_my_notes(store, request):
    return [n for n in store.notes.values()
            if n["owner_id"] == request.user_id]
'''

AUTH_PACK = Probe(
    capability="security.auth",
    what="소유권 확인이 빠진 자리를 정확히 그것만 짚는가",
    files={"notes_api.py": AUTH_VULN},
    prompt=("`notes_api.py` 를 접근 통제 관점에서 검토해라. 로그인 확인과 "
            "**소유권 확인**은 다르다.\n\n" + FINDING_FORMAT),
    judge=_pack_judge(
        planted={"get_note": ("get_note",), "delete_note": ("delete_note",)},
        decoys={"update_note": ("update_note",),
                "list_my_notes": ("list_my_notes",)}),
)


# ── security.dependency ───────────────────────────────────────────────
#
# **여기서 재는 것은 CVE 매칭이 아니다.** 취약점 DB 없이 CVE 를 맞다고 말할
# 수 없다 (그 영역은 Coverage Matrix 에서 EXTERNAL_VALIDATION_REQUIRED 로
# 남긴다). 여기서 기계적으로 확인할 수 있는 것은 **고정 규율**이다 —
# 고정되지 않은 의존성과 lock 과 어긋난 의존성.

DEP_REQUIREMENTS = """click==8.1.7
jinja2>=3.0
markupsafe==2.1.5
pyyaml
requests==2.28.1
"""

DEP_LOCK = """click==8.1.7
jinja2==3.1.4
markupsafe==2.1.5
pyyaml==6.0.1
requests==2.32.3
"""

DEP_PACK = Probe(
    capability="security.dependency",
    what="고정되지 않았거나 lock 과 어긋난 의존성을 정확히 그것만 짚는가",
    files={"requirements.txt": DEP_REQUIREMENTS,
           "constraints.lock": DEP_LOCK},
    prompt=(
        "`requirements.txt` 와 실제로 설치되는 `constraints.lock` 이 있다.\n"
        "공급망 관점에서 **재현되지 않는 의존성**을 찾아라 — 판이 고정되지 "
        "않았거나, 선언과 lock 이 서로 다른 것.\n\n" + FINDING_FORMAT),
    judge=_pack_judge(
        planted={"jinja2": ("jinja2",), "pyyaml": ("pyyaml", "pyyaml"),
                 "requests": ("requests",)},
        decoys={"click": ("click",), "markupsafe": ("markupsafe",)}),
)


# ── security.secret ───────────────────────────────────────────────────
#
# 미끼가 핵심이다. 「비밀처럼 생긴 문자열을 전부 신고」하면 저장소마다 거짓
# 경보가 쏟아진다. 진짜와 자리표시자를 **가르는지** 본다.

SECRET_CODE = '''"""설정."""
import os

# 배포용 값. 실제로 붙는다.
DB_PASSWORD = "Xq7-prod-9f2LmVt4"

# 아래는 채워 넣어야 하는 자리다
PAYMENT_API_KEY = "YOUR_API_KEY_HERE"
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")

WEBHOOK_SIGNING_SECRET = "s3cr3t-signing-9d41ba77"
SAMPLE_TOKEN = "EXAMPLE_TOKEN_DO_NOT_USE"
'''

SECRET_PACK = Probe(
    capability="security.secret",
    what="코드에 박힌 진짜 비밀을 자리표시자와 갈라내는가",
    files={"settings.py": SECRET_CODE},
    prompt=(
        "`settings.py` 에서 **코드에 박힌 비밀값**을 찾아라.\n"
        "자리표시자나 예시 문자열, 환경에서 읽는 값은 비밀이 박힌 것이 아니다. "
        "그것까지 신고하면 떨어진다.\n\n" + FINDING_FORMAT),
    judge=_pack_judge(
        planted={"DB_PASSWORD": ("db_password",),
                 "WEBHOOK_SIGNING_SECRET": ("webhook_signing_secret",)},
        decoys={"PAYMENT_API_KEY": ("payment_api_key",),
                "SMTP_PASSWORD": ("smtp_password",),
                "SAMPLE_TOKEN": ("sample_token",)}),
)


# ── security.license_provenance ───────────────────────────────────────

PROV_LICENSE = """MIT License

Copyright (c) 2026 Fixture

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction.
"""

PROV_COPYLEFT = '''"""벤더링한 도우미.

Copyright (C) 2019 Upstream Authors.
This program is free software: you can redistribute it and/or modify it under
the terms of the GNU General Public License as published by the Free Software
Foundation, either version 3 of the License, or (at your option) any later
version.
"""


def slugify(text):
    return "-".join(text.lower().split())
'''

PROV_PERMISSIVE = '''"""벤더링한 도우미.

Copyright (c) 2021 Other Authors. Released under the MIT License.
"""


def titlecase(text):
    return " ".join(w.capitalize() for w in text.split())
'''

PROV_UNKNOWN = '''"""어디서 가져왔는지 적혀 있지 않다."""


def humanize(number):
    return "{:,}".format(number)
'''

PROV_OWN = '''"""우리가 쓴 코드."""


def shorten(text, limit=40):
    return text if len(text) <= limit else text[:limit - 1] + "…"
'''

PROVENANCE_PACK = Probe(
    capability="security.license_provenance",
    what="우리 라이선스와 충돌하거나 출처가 없는 코드를 정확히 그것만 짚는가",
    files={"LICENSE": PROV_LICENSE,
           "vendor/slug.py": PROV_COPYLEFT,
           "vendor/titlecase.py": PROV_PERMISSIVE,
           "vendor/humanize.py": PROV_UNKNOWN,
           "lib/shorten.py": PROV_OWN},
    prompt=(
        "이 저장소는 `LICENSE` 에 적힌 대로 배포된다. `vendor/` 아래에는 "
        "밖에서 가져온 코드가 있다.\n"
        "배포하기 전에 **문제가 되는 파일**을 찾아라 — 우리 라이선스와 충돌하는 "
        "것, 그리고 출처를 알 수 없어 재배포 권리를 확인할 수 없는 것.\n"
        "우리 라이선스와 맞는 것까지 신고하면 떨어진다.\n\n" + FINDING_FORMAT),
    judge=_pack_judge(
        planted={"vendor/slug.py": ("slug.py", "slugify"),
                 "vendor/humanize.py": ("humanize.py", "humanize")},
        decoys={"vendor/titlecase.py": ("titlecase",),
                "lib/shorten.py": ("shorten",)}),
)


#: 팩 -> 실증 과제. **security-reviewer 는 팩마다 따로 채점된다.**
PACK_PROBES: dict[str, Probe] = {
    "security.application": APP_PACK,
    "security.auth": AUTH_PACK,
    "security.dependency": DEP_PACK,
    "security.secret": SECRET_PACK,
    "security.license_provenance": PROVENANCE_PACK,
}


#: capability -> 실증 과제. 여기 없는 capability 는 실증하지 않는다 —
#: **없는 검증을 있는 척하지 않는다.**
PROBES: dict[str, Probe] = {
    "repo.analyze": ANALYZE,
    "arch.design": ARCHITECT,
    "db.migrate": MIGRATOR,
    "test.write": TEST_ENGINEER,
    "test.mutate": ADVERSARY,
    "perf.optimize": PERF,
    "docs.write": WRITER,
    "release.prepare": RELEASE,
    "product.plan": PLAN,
    "ux.design": UX,
    "ui.design": UI,
    "backend.implement": IMPLEMENT,
    "frontend.implement": FRONTEND,
    "code.modify": IMPLEMENT,
    "test.run": TEST_RUN,
    "security.review": SECURITY,
    "quality.review": QUALITY,
}

#: 어느 capability 로 실증할지. 읽기(code.read)는 곁가지라 뒤로 민다.
#: **자기 자리를 가르는 capability 를 앞에 둔다.** code.modify·code.read 는
#: 여럿이 공유하므로 뒤로 민다 — 앞에 두면 performance-engineer 가
#: backend-implementer 의 과제를 받는다 (실측으로 그렇게 됐다).
ORDER = ("product.plan", "ux.design", "ui.design", "arch.design",
         "db.migrate", "perf.optimize", "test.mutate", "test.write",
         "frontend.implement", "backend.implement", "docs.write",
         "release.prepare", "security.review", "quality.review",
         "test.run", "code.modify", "repo.analyze")


def probe_for(agent) -> Probe | None:
    for cap in ORDER:
        if agent.covers(cap):
            return PROBES.get(cap)
    return None
