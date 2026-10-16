# Read-only Live Monitor

Harness runtime-assignment start/end changes are observed through the existing
Harness watermark component. See [RUNTIME_ASSIGNMENT.md](RUNTIME_ASSIGNMENT.md).

This document owns transport and browser behavior only. Canonical source,
identity, confidence, bounds, and field semantics remain defined by
[READ_MODEL.md](READ_MODEL.md) and [SNAPSHOT_CONTRACT.md](SNAPSHOT_CONTRACT.md).

## Guarantee

The browser eventually converges to a fresh canonical Snapshot v1 after an SSE
invalidation or reconnect. The stream does **not** guarantee that every
canonical event is delivered, ordered across planes, replayed, or delivered
exactly once. SSE is an invalidation signal, not Company truth or Authority.

```text
GET Snapshot v1 + GET Organization v1 + GET Office v1 → render
        ↓
SSE connected / source watermark changes / reconnect
        ↓
mark RESYNCING → GET all fresh projections → watermark match → LIVE or PARTIAL
```

The endpoint is `GET /api/events`. It emits three small event types:

- `connected`: always requires a fresh Snapshot. This closes the initial
  Snapshot/subscribe race and makes reconnect converge without replay.
- `snapshot_invalidated`: source watermark or health changed; payload contains
  only timestamp, old/new watermark digests, changed source names, and reason.
- `heartbeat`: keeps an idle transport observable.

No SSE `id:` is emitted and `Last-Event-ID` is not used. The implementation has
a process-local condition generation only to wake subscribers; it is never sent
or represented as a Company cursor.

## Polling and coalescing

The server reads the existing descriptive composite watermark every 2 seconds
by default (`--poll-interval`). All source changes seen in one observation are
coalesced into one invalidation. A subscriber receives the latest invalidation,
then fetches the whole bounded Snapshot. The default heartbeat is 15 seconds
(`--heartbeat-interval`). Both intervals must be positive.

The browser permits one projection-set resync in flight. Additional
invalidations set one pending flag, causing at most one trailing resync after
the current request. Each resync also fetches the separately versioned Organization
projection and the pure Office projection; mismatched canonical watermarks are
STALE rather than guessed or merged. Snapshot watermark differences never drive a fetch loop. A
`consistent=false` Snapshot is rendered as STALE and awaits a later invalidation
or reconnect.

## Browser connection states

- `INITIALIZING`: no first usable Snapshot yet.
- `LIVE`: usable, consistent, complete Snapshot and connected SSE.
- `RECONNECTING`: transport lost; displayed data may be stale.
- `RESYNCING`: connected/invalidation received and fresh Snapshot is loading.
- `PARTIAL`: fresh Snapshot explicitly reports missing/degraded sources.
- `STALE`: refresh failed, schema is incompatible, or Snapshot is inconsistent.

Only `schema_version=1` is accepted. These are monitor presentation states, not
Task or Company states. Browser rendering preserves canonical Task states and
source/confidence; it does not translate RUNNING to IMPLEMENTING or create
employees from the Agent catalog.

## HTTP and security

The loopback server exposes only static GETs, `/api/health`, `/api/snapshot`,
`/api/organization`, `/api/office`, and `/api/events`. Browser query parameters
cannot change Session, Goal, Project,
repository, or database scope. Mutation verbs remain 405. Snapshot and SSE use
the same CSP, no-store, nosniff, frame-deny, and no-referrer boundary. SSE does
not carry snapshots, domain records, paths, prompts, credentials, logs, diffs,
or transcripts; unexpected exceptions remain server-side.

## Read-only behavior and limitations

Starting the monitor, observing watermarks, serving static files, opening SSE,
and rebuilding Snapshots use only the existing read-only adapters. They do not
create schema, events, Evidence, checkpoints, or Knowledge writes.

This first transport uses full bounded Snapshot refetches. It intentionally has
no JSON Patch, delta protocol, Redis, WebSocket multiplexing, section ETags, or
event-sourced client. `recent_events` remains the largest measured section and
is the first optimization candidate only if live measurements justify another
slice.
