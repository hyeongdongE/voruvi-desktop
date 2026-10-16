"""Registry REST API — **stdlib 만으로.**

## 왜 프레임워크를 안 쓰나

이 저장소의 규약이 「외부 의존성 0」이고, Registry 가 하는 일은 JSON 을
읽어 주는 것뿐이다. Flask 를 넣으면 Closed Beta 사용자가 설치할 것이 하나
늘고, 얻는 것은 없다.

## 무엇을 열어 두나

읽기만 연다. 등록과 검증은 CLI 로 한다 — HTTP 로 등록을 열면 아무나 Agent 를
밀어 넣을 수 있고, 그러면 Registry 가 신뢰의 근거가 아니게 된다.

    GET /api/agents            목록 (?capability=... 로 좁힌다)
    GET /api/agents/<id>       하나
    GET /api/capabilities      capability·permission 어휘
    GET /                      Web Agent Catalog (읽기 전용 화면)
"""
from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .models import CAPABILITIES, HUMAN_ONLY_PERMISSIONS, PERMISSIONS
from .store import Store

WEB = Path(__file__).resolve().parent / "web"


class Handler(BaseHTTPRequestHandler):
    store: Store = None  # type: ignore[assignment]

    def _send(self, code: int, body: bytes, content_type: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        #: 카탈로그가 다른 자리에서 열려도 읽을 수 있게. 읽기 전용이라 안전하다.
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, code: int, payload) -> None:
        self._send(code, json.dumps(payload, ensure_ascii=False, indent=2)
                   .encode("utf-8"), "application/json; charset=utf-8")

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/") or "/"

        if path == "/":
            page = WEB / "index.html"
            if page.is_file():
                self._send(200, page.read_bytes(), "text/html; charset=utf-8")
            else:
                self._json(404, {"error": "카탈로그 화면이 없다"})
            return

        if path == "/api/capabilities":
            self._json(200, {
                "capabilities": list(CAPABILITIES),
                "permissions": list(PERMISSIONS),
                "human_only": list(HUMAN_ONLY_PERMISSIONS),
            })
            return

        if path == "/api/agents":
            want = parse_qs(parsed.query).get("capability", [None])[0]
            usable_only = parse_qs(parsed.query).get("usable", ["0"])[0] == "1"
            agents = self.store.usable(want) if usable_only else self.store.all()
            if want and not usable_only:
                agents = [a for a in agents if a.covers(want)]
            self._json(200, {"agents": [a.as_dict() for a in agents]})
            return

        if path.startswith("/api/agents/"):
            agent = self.store.get(path.rsplit("/", 1)[-1])
            if agent is None:
                self._json(404, {"error": "없는 agent"})
            else:
                self._json(200, agent.as_dict())
            return

        self._json(404, {"error": f"모르는 경로: {path}"})

    def log_message(self, fmt, *args) -> None:
        #: 기본 로거는 stderr 를 어지럽힌다. 조용히 둔다.
        pass


def serve(host: str = "127.0.0.1", port: int = 8787,
          home: Path | str | None = None) -> ThreadingHTTPServer:
    handler = type("BoundHandler", (Handler,), {"store": Store(home)})
    return ThreadingHTTPServer((host, port), handler)
