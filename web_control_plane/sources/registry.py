"""Read the packaged production AgentManifest catalog without syncing a home store."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from ..contract import bounded, DIRECT
from ..read_only import SourceReadError


EXCLUDED_AGENT_IDS = frozenset({"overreaching-reviewer"})


class RegistrySource:
    name = "registry"

    def __init__(self, seed_directory: Path | str) -> None:
        self.seed_directory = Path(seed_directory)

    def _files(self):
        if not self.seed_directory.is_dir():
            raise SourceReadError(self.name, "agent catalog unavailable")
        return [path for path in sorted(self.seed_directory.glob("*.json"))
                if path.stem not in EXCLUDED_AGENT_IDS]

    def watermark(self) -> dict:
        digest = hashlib.sha256()
        files = self._files()
        for path in files:
            digest.update(path.name.encode("utf-8"))
            digest.update(path.read_bytes())
        return {"kind": "seed_catalog_sha256", "value": digest.hexdigest()}

    def read(self, limits) -> dict:
        files = self._files()
        agents = []
        try:
            for path in files[:limits.max_agent_catalog]:
                raw = json.loads(path.read_text(encoding="utf-8"))
                agents.append({
                    "agent_id": raw["agent_id"],
                    "capabilities": sorted(raw.get("capabilities") or []),
                    "category": raw.get("category") or None,
                    "role": None,
                    "role_confidence": "UNKNOWN",
                    "source": "registry.seed", "confidence": DIRECT,
                })
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise SourceReadError(self.name, "agent catalog unavailable") from exc
        return {
            "catalog": bounded(agents, total=len(files), limit=limits.max_agent_catalog,
                               detail_ref="agent-catalog"),
            "active_assignments": bounded([], total=0, limit=limits.max_agent_catalog),
            "watermark": self.watermark(),
        }
