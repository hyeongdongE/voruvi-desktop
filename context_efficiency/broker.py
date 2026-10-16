from __future__ import annotations

import hashlib
import re
import subprocess
import time
from dataclasses import asdict, dataclass
from pathlib import Path


CRITICAL = re.compile(
    r"(FAILED|FAIL:|ERROR|Exception|Traceback|timed?\s*out|TIMEOUT|killed|"
    r"permission denied|security|critical skip)", re.I)
COUNTS = re.compile(r"Ran\s+(\d+)\s+tests?|(?:(\d+)\s+passed)|(?:(\d+)\s+failed)|(?:(\d+)\s+skipped)", re.I)


@dataclass(frozen=True)
class ToolSummary:
    command: tuple[str, ...]
    exit_code: int
    duration_ms: int
    passed: int | None
    failed: int | None
    skipped: int | None
    critical_lines: tuple[str, ...]
    raw_log_path: str
    raw_sha256: str
    raw_bytes: int
    timed_out: bool = False

    def to_dict(self) -> dict:
        data = asdict(self)
        data["command"] = list(self.command)
        data["critical_lines"] = list(self.critical_lines)
        return data


class ToolOutputBroker:
    def __init__(self, repository: str | Path, log_directory: str | Path) -> None:
        self.repository = Path(repository).resolve()
        candidate = Path(log_directory)
        self.log_directory = (candidate if candidate.is_absolute()
                              else self.repository / candidate).resolve()
        if self.repository not in self.log_directory.parents:
            raise ValueError("raw logs must remain inside repository")
        self.log_directory.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def summarize(command: tuple[str, ...], exit_code: int, duration_ms: int,
                  raw: bytes, raw_path: str, *, timed_out: bool = False) -> ToolSummary:
        text = raw.decode("utf-8", errors="replace")
        critical = tuple(line[:2000] for line in text.splitlines() if CRITICAL.search(line))
        ran = passed = failed = skipped = None
        for match in COUNTS.finditer(text):
            if match.group(1): ran = int(match.group(1))
            if match.group(2): passed = int(match.group(2))
            if match.group(3): failed = int(match.group(3))
            if match.group(4): skipped = int(match.group(4))
        if passed is None and ran is not None and exit_code == 0:
            passed = ran
        if exit_code != 0 and not critical:
            critical = (f"NON_ZERO_EXIT: {exit_code}",)
        if timed_out and not any("TIMEOUT" in line.upper() for line in critical):
            critical += ("TIMEOUT: process exceeded limit",)
        return ToolSummary(command, exit_code, duration_ms, passed, failed, skipped,
                           critical, raw_path, hashlib.sha256(raw).hexdigest(),
                           len(raw), timed_out)

    def run(self, command: list[str] | tuple[str, ...], *, log_name: str,
            timeout: float | None = None, cwd: str | Path | None = None) -> ToolSummary:
        argv = tuple(str(x) for x in command)
        log_path = (self.log_directory / log_name).resolve()
        if self.log_directory not in log_path.parents:
            raise ValueError("log name escapes broker directory")
        started = time.monotonic()
        timed_out = False
        try:
            done = subprocess.run(argv, cwd=cwd or self.repository,
                                  stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT, timeout=timeout,
                                  stdin=subprocess.DEVNULL)
            code, raw = done.returncode, done.stdout or b""
        except subprocess.TimeoutExpired as exc:
            code, timed_out = 124, True
            raw = (exc.stdout or b"") + b"\nTIMEOUT: process exceeded limit\n"
        log_path.write_bytes(raw)
        relative = str(log_path.relative_to(self.repository))
        return self.summarize(argv, code,
                              int((time.monotonic() - started) * 1000),
                              raw, relative, timed_out=timed_out)

    def expand(self, summary: ToolSummary, *, pattern: str | None = None,
               line_start: int | None = None, line_end: int | None = None,
               context: int = 0, max_bytes: int = 65536) -> str:
        path = (self.repository / summary.raw_log_path).resolve()
        if self.repository not in path.parents:
            raise ValueError("log expansion escapes repository")
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        if pattern is not None:
            regex = re.compile(pattern)
            selected: set[int] = set()
            for index, line in enumerate(lines):
                if regex.search(line):
                    selected.update(range(max(0, index - context),
                                          min(len(lines), index + context + 1)))
            lines = [lines[index] for index in sorted(selected)]
        elif line_start is not None or line_end is not None:
            start = max(0, (line_start or 1) - 1)
            end = line_end if line_end is not None else len(lines)
            lines = lines[start:end]
        else:
            raise ValueError("LOG_EXPAND requires pattern or line range")
        encoded = "\n".join(lines).encode("utf-8")
        if len(encoded) > max_bytes:
            return encoded[:max_bytes].decode("utf-8", errors="ignore") + "\n[EXPANSION_TRUNCATED]"
        return encoded.decode("utf-8")
