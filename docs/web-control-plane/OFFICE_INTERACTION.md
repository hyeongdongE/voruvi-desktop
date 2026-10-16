# Office Interaction and Detail UX

## Boundary

Office interaction is a read-only navigation surface. Three.js emits only a
selection `{kind, item}` for an already projected employee or Task marker. The
browser joins that reference against the currently accepted, watermark-matched
Snapshot v1, Organization v1, and Office v1 set. It neither reads canonical
stores nor creates an assignment, command, approval, or inferred state.

```text
Office Projection marker click
  -> renderer selection reference
  -> current matching browser projection set
  -> DOM detail drawer
```

The drawer never fetches per-frame or on its own. SSE invalidation still causes
the existing bounded projection resync; an open drawer is rebuilt from the new
accepted set. If its explicit employee/Task reference disappears, the safe
detail-model validation fails rather than fabricating replacement data.

## Employee detail

The employee drawer shows the stable Organization profile name, department and
job title. `AVAILABLE` means roster membership with no active assignment. It
shows `WORKING`, canonical Task state, Task references, RuntimeAssignment count,
runtime source/confidence, and provider provenance only when an explicit active
assignment exists. Provider never selects identity or behavior.

Evidence references are included only when their persisted `task_id` matches an
explicit assignment Task reference. No “recent” item is inferred from timestamp
proximity.

## Task detail

The Task drawer resolves an Office Task marker to the exact Snapshot Task ID and
shows canonical state, bounded instruction preview, priority/risk where present,
attempt number, explicit assigned employees/runs, projection zone, state
source/confidence, and explicitly linked Evidence references. Missing joins are
shown as `None` or `UNKNOWN`; titles and timestamps are never heuristic joins.

## Accessibility and failure isolation

The drawer is a DOM `aside`, not information trapped in the canvas. It exposes
text labels, moves focus to a visible Close button, closes with Escape, and uses
the existing visible-focus policy. On narrow screens it becomes a bounded bottom
sheet. The structural Tasks, Organization, Evidence, Activity, and System views
remain available if WebGL, raycasting, or the renderer fails.

There are no mutation actions, provider calls, shell routes, raw logs, absolute
paths, prompts, or secrets in this surface. Phase 7 command-plane work remains
separate and requires a fresh sanctioned-authority/security audit.
