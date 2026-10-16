"""검증 결과가 **손으로 쓰여지지 않았는가.**

## 왜 필요한가

실측(독립 리뷰): `registry/seed/*.json` 은 평범한 JSON 파일이고, 거기에
`"verification": {"status": "verified", ...}` 를 손으로 써 넣으면 Supervisor 가
그 Agent 를 **자동으로 쓴다.** 검증을 안 거치고도 Verified 가 된다.

Registry 가 "source of truth" 라고 말하려면 그 말이 참이어야 한다.

## 어떻게

검증기가 결과에 **서명**을 붙인다. 서명은 그 Agent 의 정체(id·version·
capability·permission)와 검증 내용(상태·검사 결과)에 걸린다. 하나라도 손으로
바꾸면 서명이 맞지 않고, `is_trusted()` 가 거짓이 된다.

## 한계 — 정직하게

키는 이 기계 안(`~/.supervisor/registry.key`)에 있다. **기계를 가진 사람은
서명도 만들 수 있다.** 이것이 막는 것은 "파일을 고쳐 검증을 위조하는 일" 이지
"기계를 장악한 상대" 가 아니다. 원격 Registry 가 생기면 서명 키는 서버로
가야 하고, 그때 이 함수의 자리는 그대로 두고 키의 출처만 바뀐다.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
from pathlib import Path


def key_path() -> Path:
    override = os.environ.get("REGISTRY_KEY_FILE")
    if override:
        return Path(override)
    home = os.environ.get("SUPERVISOR_HOME")
    base = Path(home) if home else Path.home() / ".supervisor"
    return base / "registry.key"


def load_key() -> bytes:
    """없으면 만든다. 키가 바뀌면 이전 서명은 전부 무효가 된다 — 그것이 맞다."""
    path = key_path()
    if path.is_file():
        return path.read_bytes()
    path.parent.mkdir(parents=True, exist_ok=True)
    material = secrets.token_bytes(32)
    path.write_bytes(material)
    try:
        path.chmod(0o600)
    except OSError:
        pass
    return material


def payload(agent) -> bytes:
    """서명이 걸리는 내용.

    **정체와 검증 결과 둘 다**에 건다. 정체만 걸면 검증 결과를 바꿔치기할 수
    있고, 검증 결과만 걸면 다른 Agent 의 서명을 옮겨 붙일 수 있다.
    """
    v = agent.verification
    body = {
        "agent_id": agent.agent_id,
        "version": agent.version,
        "capabilities": sorted(agent.capabilities),
        "permissions": sorted(agent.permissions),
        "human_only": sorted(agent.human_only),
        "status": v.status if v else None,
        "verified_at": v.verified_at if v else None,
        "checks": dict(sorted((v.checks or {}).items())) if v else None,
        "verification_version": v.version if v else None,
    }
    return json.dumps(body, ensure_ascii=False, sort_keys=True).encode("utf-8")


def sign(agent) -> str:
    return hmac.new(load_key(), payload(agent), hashlib.sha256).hexdigest()


def is_trusted(agent) -> bool:
    """이 검증 결과가 우리 검증기에서 나온 것인가."""
    v = agent.verification
    if v is None or not getattr(v, "signature", ""):
        return False
    return hmac.compare_digest(v.signature, sign(agent))
