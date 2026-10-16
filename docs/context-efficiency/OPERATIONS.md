# Context Efficiency operations

Build a HOT-only provider projection:

```bash
python -m context_efficiency --root . plan \
  --session <company_session_id> --provider codex --hot-only \
  --path context_efficiency --evidence targeted-tests --evidence full-regression
```

Omit `--hot-only` to add selected WARM context. Use the library's explicit
`ContextPlanner.expand`/`SessionLifecycle.expand` operation when more file,
symbol, dependency, history, log, evidence or decision context is required.

Summarize an existing raw log without changing Evidence:

```bash
python -m context_efficiency --root . log-summary path/to/raw.log \
  --exit-code 0 --command python --command -m --command unittest
```

The summary always includes the raw path/hash. For failures, use
`ToolOutputBroker.expand` with a pattern or line range. Never replace the raw
artifact with its summary in Evidence.

Before rotating a native provider session, persist checkpoint, decisions, tests,
evidence, Git state, completed/current/next, findings and blockers. Claude then
uses `/clear`; Codex starts a new native session. Both rebuild from the same
Company Session rather than a transcript.
