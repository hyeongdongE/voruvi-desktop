# Bounded Snapshot Contract — schema version 1

`GET /api/snapshot` returns one JSON object. Query parameters cannot change its
configured Company Session, Harness Goal, or Company Project scope.

## Top-level shape

```text
schema_version
meta                 generated_at, consistent, partial, build_ms, authority
scope                configured/resolved ids and explicit join confidence
watermark            descriptive per-source cursors; never Authority
source_health        success or safe bounded failure for every adapter
company              selected Session, Harness Goal, Company Project
projects             bounded Company projects
tasks                bounded canonical Harness Tasks
runs                  bounded Harness/provider/Supervisor summaries
agents                minimal catalog; active assignments are evidence-only
reviews               Harness reviews + provider verification records
approvals / gates     actual Company rows only
attention             actual blocked/failed/provider/gate signals only
evidence_refs         references and hashes, never artifact contents
knowledge_refs        small note references, never Vault content
recent_events         bounded Session and Harness events
latest_checkpoint     latest persisted Shared Session checkpoint
```

Every list container has `items`, `total`, `returned`, and `truncated`.
Supported on-demand targets also carry a logical `detail_ref`; no server
absolute path is returned. Pagination and the detail endpoints themselves are
not introduced by this slice.

## Default bounds

| Field | Limit |
|---|---:|
| Tasks | 50 |
| Projects | 20 |
| Recent events, per source | 50 |
| Attention items | 50 |
| Evidence refs per Task | 5 |
| Review items | 50 |
| Instruction preview | 280 characters |
| Summary/title preview | 500 characters |
| Agent catalog | 50 |
| Provider/Supervisor runs, per source | 20 |
| Knowledge refs | 20 |

Long Task objectives expose `instruction_preview`, `instruction_length`,
`instruction_truncated`, and a logical `instruction_ref`. Full instructions,
Evidence bodies, diffs, raw tests/logs, provider transcripts, Knowledge pages,
manifest prompts/instructions, credentials, and provider session refs are not
part of the snapshot.

The Evidence index itself is capped at `max_tasks × max_evidence_refs_per_task`
so it can supply bounded Task joins. All string summaries are clipped before
serialization. Secret-like values receive a final defense-in-depth redaction.

## Composite watermark

The watermark describes what was observed; it is not a global version and is
never persisted:

- Session: actual `state_version`.
- Harness: actual max transition/run/event ids, selected Goal id/timestamp, and
  a content digest of the existing ExecutionUnit ledger. The digest detects
  runtime-assignment invalidation; it is not a sequence or Authority.
- Company: actual max project/transition/gate/approval/authority/department ids
  and project timestamp.
- Supervisor: actual latest telemetry file metadata, or `null`.
- Knowledge: actual latest revision id/timestamp, or `null`.
- Registry: content hash of the packaged seed catalog.

Sources without a native cursor use `null` inside a source-specific watermark;
the contract does not invent a cross-plane sequence.

## Determinism and consistency

Collections use stable ids and timestamps for deterministic order. Only
`meta.generated_at` and `meta.build_ms` intentionally vary when source state is
unchanged. The builder compares start and end composite watermarks. A change is
returned explicitly; it does not retry indefinitely or claim atomicity.

## HTTP and security

The monitor binds to loopback only and exposes:

- `GET /api/health`
- `GET /api/snapshot`
- `GET /api/organization` as a separately versioned presentation projection;
  Snapshot v1 itself is unchanged
- `GET /api/office` as a separately versioned pure presentation projection;
  Snapshot v1 and Organization v1 remain unchanged
- `GET /api/events` for invalidation-only SSE

`POST`, `PUT`, `PATCH`, and `DELETE` return `405 READ_ONLY_MONITOR`. There is no
`/api/config`, control-token distribution, shell/provider endpoint, command
dispatcher, or arbitrary scope query. Responses include no-store, nosniff,
frame-deny, no-referrer, and restrictive CSP headers. Unexpected failures return
only `INTERNAL_ERROR` and `snapshot unavailable`, never a raw exception.
