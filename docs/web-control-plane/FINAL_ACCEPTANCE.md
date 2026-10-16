# AI Company Office/Web final acceptance

Status: `COMPLETE_WITH_NON_BLOCKING_LIMITATION`

The Office-first Web Control Plane is a projection of canonical Company truth.
Snapshot v1, Organization v1, Office Projection v1, Runtime Assignment, SSE
invalidation, the licensed local Three.js renderer, authenticated sanctioned
commands, and Human Gate decisions remain separate layers.

The only non-blocking acceptance gap is the explicitly user-waived real-GPU
browser baseline: FPS, frame time, heap, and final screenshots are
`NOT_MEASURED_USER_WAIVED_FOR_CONTINUATION`. Structural WebGL/browser-shaped
tests pass, but they are not represented as real-GPU evidence.

## Final acceptance matrix

| Scenario | Canonical input | Accepted outcome |
|---|---|---|
| Empty/idle | 15 roster, zero RuntimeAssignment | 15 available identities; zero working employees |
| Execution | live explicit assignment + RUNNING Task | one stable employee, department zone, GENERIC_WORK |
| Verification | VERIFYING | Test Lab / VERIFY |
| Review | REVIEWING | Review Room / REVIEW |
| Blocked | BLOCKED | Blocked/Recovery marker; no invented employee |
| Human approval | persisted failed Gate + authenticated scoped principal | canonical approval record; zero AI approvers |
| Completion | assignment terminal + Task omitted/completed | active employee removed/returned available |
| Disconnect | SSE loss and reconnect | STALE/RECONNECTING, then fresh matching projections |

Production readback at acceptance has Task 172 COMPLETED, Task 173 BLOCKED,
Project 9 VALIDATION, roster 15, active assignments 0, unassigned runtime 0,
Office active employees 0, human approvals 0, anomalies 0. Task 173 is the sole
active Office task marker in `BLOCKED_RECOVERY`.

## Operator activation

The current loopback process on `127.0.0.1:8765` predates the command plane and
is intentionally still read-only. After stopping that one existing process,
start exactly one command-enabled instance from the repository root:

```bash
python -m web_control_plane --root . \
  --session cs_1ee926f7be5b444f88a0bc8ab9e35f35 \
  --goal 35 --project 9 --host 127.0.0.1 --port 8765 \
  --enable-command-plane
```

Issue a one-time code only with the documented local CLI and only the scopes
and exact Project/Task bindings needed for that operator session. Never paste
the code into a URL or persist it in browser storage.

From Windows, forward local port 8765 to the Ubuntu loopback service using the
operator's existing SSH hostname or alias:

```powershell
ssh -N -L 8765:127.0.0.1:8765 aicompany@aiworker
```

Then open `http://127.0.0.1:8765/`.

