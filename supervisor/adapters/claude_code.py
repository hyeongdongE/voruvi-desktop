"""Claude Code Adapter — manifest 의 권한을 **실제 집행**으로 옮긴다.

## 핵심 — `--allowedTools` 만으로는 막히지 않는다

처음에는 manifest 의 `permissions` 를 `--allowedTools` 로만 넘겼다. **그것은
집행이 아니었다.** 실측 (claude 2.1.239):

    --allowedTools Read Glob Grep 만 준 채 "Bash 로 git log 를 돌려라"
      -> 실제로 돌았다. 결과가 나왔고 permission_denials 는 [] 였다

읽기 전용으로 보이는 Bash 는 허용 목록과 무관하게 자동 승인된다. 즉 허용
목록은 **허용을 넓히는 축**이고 거부를 만들지 않는다.

그래서 두 축을 함께 준다:

    --allowedTools     manifest 가 요구한 것 (넓히는 축)
    --disallowedTools  **주지 않기로 한 나머지 전부** (막는 축)

같은 실측을 다시 하면:

    --allowedTools Read Glob Grep --disallowedTools Bash Edit Write ...
      -> "I don't have a Bash tool available in this session"

거부 축이 없으면 이 제품의 권한 모델 전체가 장식이다.

## 왜 `--permission-mode` 를 쓰지 않나

`acceptEdits` 를 주면 Edit 가 무조건 통과한다. 우리는 **manifest 에 Edit 가
없으면 막히기를** 원한다. 그래서 모드로 여는 대신 두 목록으로 좁힌다.
## 도구 목록으로 막지 **못하는** 것

벤더 문서가 스스로 적어 둔 한계다 — Bash 규칙은 명령 **문자열**을 맞춰 보므로
`sh -c` 나 절대 경로로 우회되고, `Read`/`Edit` 거부는 내장 도구에만 걸려
`python -c` 가 여는 파일에는 걸리지 않는다. 그래서 도구 축만으로는 Bash 를 가진
Agent 가 저장소 밖을 읽고 쓰는 것을 막을 수 없다.

막을 수 없는 것을 막는 척하지 않되, **OS 가 집행해 주는 것은 실제로 집행한다** —
자식 프로세스의 환경에서 비밀값을 지운다. 이건 모델의 협조가 필요 없다.
자세한 경계는 `docs/agent-research/PERMISSION-REALITY.md`.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import hashlib
import math
from pathlib import Path

from registry.models import PERMISSIONS

#: 이름이 이렇게 생긴 환경변수는 **자식에게 물려주지 않는다.**
#:
#: Bash 를 가진 Agent 는 `printenv` 한 줄로 사용자의 다른 자격증명을 읽을 수
#: 있다. 도구 목록으로는 그걸 막지 못하지만 **환경에서 지우는 것은 OS 가
#: 집행한다.** 막을 수 있는 것은 실제로 막는다.
#:
#: 낱말을 넓게 잡으면 `XDG_SESSION_ID`·`DBUS_SESSION_BUS_ADDRESS`·`XAUTHORITY`
#: 까지 지워 사용자 환경을 망가뜨린다(실측). 좁게 잡되 아래 `ALSO_STRIP` 으로
#: 이름에 비밀값 낱말이 없는 것들을 따로 처리한다.
SECRETISH_ENV = re.compile(
    r"(TOKEN|SECRET|PASSWORD|PASSWD|API_?KEY|CREDENTIAL|PRIVATE_KEY"
    r"|ACCESS_KEY|LICENSE_KEY|AUTH_TOKEN|AUTH_KEY|SESSION_KEY)", re.I)

#: 자식이 **자기 일을 하기 위해** 필요한 것. 이건 남긴다.
NEEDED_PREFIX = ("ANTHROPIC_", "CLAUDE_")

#: 이름에 비밀값 낱말이 없어도 자격증명인 것들.
ALSO_STRIP = (
    "AWS_ACCESS_KEY_ID", "AWS_SESSION_TOKEN", "AWS_PROFILE",
    "GOOGLE_APPLICATION_CREDENTIALS", "GH_TOKEN", "GITHUB_TOKEN",
    "NPM_TOKEN", "KUBECONFIG", "DOCKER_AUTH_CONFIG", "NETRC",
)


#: 이름은 멀쩡한데 **값에 자격증명이 박힌** 것. `DATABASE_URL=postgres://u:p@h/db`
#: 가 대표적이다 — 이름만 보면 안 걸린다.
CREDS_IN_VALUE = re.compile(r"://[^/\s:@]+:[^/\s@]+@")


def child_env(keep: tuple = (), needed_prefix: tuple = NEEDED_PREFIX) -> tuple[dict, list[str]]:
    """자식에게 줄 환경과, **지운 것의 이름**을 함께 돌려준다.

    지운 사실을 숨기지 않는다 — 증거에 남는다. 시험이 특정 변수를 필요로 하면
    사람이 `keep` 으로 되돌릴 수 있게 하되, 되돌린 것도 기록에 남는다.
    """
    env, removed = {}, []
    for name, value in os.environ.items():
        if name in keep:
            env[name] = value
            continue
        if name.startswith(needed_prefix):
            env[name] = value
            continue
        if (name in ALSO_STRIP or SECRETISH_ENV.search(name)
                or CREDS_IN_VALUE.search(value)):
            removed.append(name)
            continue
        env[name] = value
    return env, sorted(removed)

from .base import Outcome, customer_connection_options, prepare_customer_local, bounded_native_process


class ClaudeCodeAdapter:
    name = "claude-code"

    def connection_options(self) -> list[dict]:
        return customer_connection_options("claude")

    def prepare_customer_local(self, *, binary=None, package=None) -> dict:
        return prepare_customer_local('claude',binary=binary,package=package)

    def __init__(self, binary: str | None = None, model: str | None = None,
                 keep_env: tuple = (), streaming: bool = False) -> None:
        self.binary = binary or os.environ.get("CLAUDE_BIN") or "claude"
        self.model = model
        #: 시험이 꼭 필요로 하는 환경변수만 사람이 되돌릴 수 있다. 되돌린 것도 남는다.
        self.keep_env = tuple(keep_env)
        # Opt-in transport only. This does not enable customer Provider launch;
        # the current Runner profile still forbids every AI invocation.
        self.streaming = streaming

    def available(self) -> bool:
        return shutil.which(self.binary) is not None

    def unavailable_reason(self) -> str:
        if self.available():
            return ""
        return (f"`{self.binary}` 를 PATH 에서 찾지 못했다. Claude Code CLI 가 "
                f"있어야 Agent 를 실제로 돌릴 수 있다")

    def run(self, *, agent, repo: Path, prompt: str, timeout: int,
            cancelled=None, validate=None, on_progress=None) -> Outcome:
        if not self.available():
            return Outcome(ok=False, error=self.unavailable_reason(), status="NOT_RUN")

        #: **권한이 없으면 돌리지 않는다.**
        #:
        #: `--allowedTools` 를 안 붙이면 CLI 의 기본값이 적용된다 — 즉 좁히려던
        #: 것이 오히려 **전부 허용**이 된다. 권한 0개는 "제한 없음" 이 아니라
        #: "할 수 있는 일이 없음" 이다. 열리는 쪽으로 실패하지 않는다.
        if not agent.permissions:
            return Outcome(
                ok=False,
                error="이 작업에서 이 Agent 에게 줄 권한이 하나도 없다 — "
                      "권한 없이 돌리면 기본값으로 열리므로 실행하지 않는다",
                status="UNSUPPORTED")

        if not self.streaming and any(x is not None for x in (cancelled,validate,on_progress)):
            return Outcome(ok=False,error='Live callbacks require the bounded streaming transport',status='UNSUPPORTED')
        argv = ([self.binary,"-p","--output-format","stream-json","--verbose"] if self.streaming
                else [self.binary, "-p", prompt, "--output-format", "json"])
        #: 허용 축 — 요구한 것.
        argv += ["--allowedTools", *agent.permissions]
        #: **거부 축 — 주지 않기로 한 나머지 전부.** 이것이 실제 집행이다.
        #: 허용 목록만으로는 막히지 않는다는 것을 실측으로 확인했다.
        denied = [p for p in PERMISSIONS if p not in agent.permissions]
        if denied:
            argv += ["--disallowedTools", *denied]
        if agent.instructions:
            argv += ["--append-system-prompt", agent.instructions]
        if self.model:
            argv += ["--model", self.model]

        try:
            #: **stdin 을 물려주지 않는다.** 대화형 세션에서 이걸 열어 두면
            #: 자식이 사용자의 입력을 먹고, 사람이 친 다음 요청이 사라진다
            #: (실측: 첫 실행 뒤 프롬프트가 곧바로 EOF 로 닫혔다).
            env, withheld = child_env(keep=self.keep_env)
            self.last_withheld = withheld
            if self.streaming:
                sequence=0
                def progress(line):
                    nonlocal sequence
                    try:event=json.loads(line)
                    except (ValueError,TypeError):return
                    if not isinstance(event,dict):return
                    kind=event.get('type')
                    if kind not in {'system','assistant','user','result','stream_event'}:return
                    sequence+=1
                    if on_progress:on_progress({'event':kind,'sequence':sequence})
                data=prompt.encode('utf-8')
                done,status=bounded_native_process(argv,cwd=repo,env=env,input_bytes=data,
                    timeout=timeout,cancelled=cancelled,validate=validate,on_line=progress)
                outcome=self._parse(done)
                if status!='COMPLETED':
                    outcome.ok=False;outcome.status=status
                    outcome.error='Native execution stopped: '+status
                outcome.raw.update(input_transport='STDIN',input_sha256=hashlib.sha256(data).hexdigest(),
                    observed_events=sequence,usage_status=outcome.raw['cost_status'],
                    input_bytes_written=getattr(done,'native_input_bytes_written',0),
                    input_delivery='PIPE_OBSERVATION_NOT_PROVIDER_ACKNOWLEDGEMENT_OR_UTILIZATION',
                    reauthentication_required=not outcome.ok and any(x in str(outcome.error).lower()
                        for x in ('authentication_error','not logged in','oauth token expired','oauth token has expired','invalid authentication credentials')),
                    teardown='PROCESS_GROUP_ONLY_NOT_OS_ISOLATION')
                return outcome
            done = subprocess.run(argv, cwd=repo, capture_output=True,
                                  stdin=subprocess.DEVNULL, env=env,
                                  text=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            return Outcome(ok=False, exit_code=124,
                           error=f"{timeout}초 안에 끝나지 않았다", status="TIMEOUT")
        except ValueError:
            return Outcome(ok=False,error='Invalid bounded native execution input',status='BLOCKED')
        except OSError as exc:
            return Outcome(ok=False, error=f"실행할 수 없었다: {exc}", status="NOT_RUN")

        return self._parse(done)

    def _parse(self, done: subprocess.CompletedProcess) -> Outcome:
        raw: dict = {}
        for line in (done.stdout or "").splitlines():
            line = line.strip()
            if not line.startswith("{"):
                continue
            try:
                candidate = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(candidate,dict) and candidate.get("type") == "result":
                raw = candidate
        if not raw:
            try:
                raw = json.loads(done.stdout or "{}")
            except json.JSONDecodeError:
                raw = {}

        if not isinstance(raw,dict):raw={}

        denials = raw.get("permission_denials") or []
        if not isinstance(denials,list):denials=[]
        #: 거부 기록의 모양은 판마다 다를 수 있다. 사람이 읽을 문자열로만 남긴다.
        denial_names = []
        for d in denials:
            if isinstance(d, dict):
                denial_names.append(str(d.get("tool_name") or d.get("tool") or d))
            else:
                denial_names.append(str(d))

        ok = (done.returncode == 0
              and raw.get("subtype") == "success"
              and not raw.get("is_error"))
        usage = raw.get("modelUsage")
        cost = 0.0;cost_status='NOT_AVAILABLE'
        if isinstance(usage,dict) and usage:
            try:
                values=[float(entry['costUSD']) for entry in usage.values() if isinstance(entry,dict)]
                if len(values)==len(usage) and all(math.isfinite(x) and x>=0 for x in values) and math.isfinite(sum(values)):
                    cost=sum(values);cost_status='PROVIDER_ESTIMATE_NOT_BILLING_CEILING'
            except (KeyError,TypeError,ValueError,OverflowError):pass
        def count(name):
            value=raw.get(name)
            return value if isinstance(value,int) and not isinstance(value,bool) and 0<=value<=2147483647 else 0

        return Outcome(
            ok=ok,
            text=str(raw.get("result") or done.stdout or "")[:20000],
            exit_code=done.returncode,
            turns=count("num_turns"),
            duration_ms=count("duration_ms"),
            cost_usd=cost,
            permission_denials=denial_names,
            error="" if ok else str(raw.get("result") or done.stderr or "")[:800],
            raw={'cost_status':cost_status,**{k: raw.get(k) for k in
                 ("subtype", "is_error", "num_turns", "duration_ms",
                  "terminal_reason")}},
            provider_session_ref=str(raw.get("session_id") or "")[:256],
            status=_status(done.returncode, raw, done.stderr or ""),
        )


def _status(returncode: int, raw: dict, stderr: str) -> str:
    if returncode == 0 and raw.get("subtype") == "success" and not raw.get("is_error"):
        return "COMPLETED"
    text = f"{raw.get('result', '')} {raw.get('terminal_reason', '')} {stderr}".lower()
    if "usage limit" in text or "rate limit" in text or "quota" in text:
        return "USAGE_LIMIT"
    if returncode == 124:
        return "TIMEOUT"
    if "cancel" in text or returncode in (130, -2, -15):
        return "CANCELLED"
    return "FAILED"
