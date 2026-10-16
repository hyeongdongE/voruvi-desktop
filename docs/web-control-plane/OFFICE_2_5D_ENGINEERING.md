# Dynamic 2.5D Office — Engineering Review Slice

Historical review record only. The 2.5D runtime and Web assets were removed;
the active Office is the flat 2D renderer documented in `FLAT_2D_OFFICE.md`.

Date: 2026-09-25  
Status: implementation and automated validation complete; real-iPhone visual approval required

## Baseline and scope

The approved warm illustrated Engineering scene remains the art reference. The
previous flattened renderer was not expanded. This slice changes only Web
presentation: `Office Projection v1`, Organization, RuntimeAssignment, Task,
Authority, Dispatcher, and all Company lifecycle semantics are unchanged.

The current 3D renderer remains the default. The production 2D comparison path
still loads only on explicit selection; the review fixture is an explicitly
marked, read-only static page and never writes Company state.

## Renderer decision

Canvas 2D remains selected. Its native raster composition, deterministic
hit-testing, bounded viewport, and 19,634-byte local module are sufficient for
the three-Actor slice. PixiJS would add a dependency before measured Canvas
limits exist. React and game engines remain out of scope.

## Scene architecture

The rendering order is:

1. people-free Engineering background plate;
2. independent Employee Actors and Task Objects, sorted by screen Y plus stable ID;
3. exact source-plate foreground masks for the front partition and plant;
4. subtle ambient light pass;
5. selection-only nameplate;
6. existing DOM detail/composer surfaces outside Canvas.

The foreground masks redraw the original plate pixels through explicit polygons.
This preserves perfect perspective/material alignment without baking a person
into the environment. Rowan visibly passes behind the partition during travel.

After the first user review rejected the apparent seating, the seat contract was
recalibrated from image-bottom placement to pelvis-to-seat placement for all
three Actors. Nine chair-specific foreground masks now replay the left, center,
and right armrests plus seat-front edges above the Actor. This makes the body
visibly occupy the chair rather than float in front of it. The rejection was not
treated as approval and full-Office expansion remained stopped.

## Scene State Mapper and truth contract

`createVisualPlan(Office Projection v1, Organization v1)` is the sole state
boundary. It emits renderer-owned targets and never fetches Company data.

- no RuntimeAssignment -> all three Actors use `SEATED_IDLE`; working count zero;
- exact RuntimeAssignment -> only that employee may use `SEATED_WORK`;
- RUNNING without RuntimeAssignment -> Task moves, no Actor works;
- VERIFYING/REVIEWING without assignment -> Task moves, no employee verify/review animation;
- COMPLETED -> Task Object is removed from the active scene;
- inconsistent or partial projection -> fail closed before visual mutation.

Newest projection cancels/replans the current Actor transition. Actor transition
state and paths are presentation data, never Company state.

## Actor and Task system

Rowan is an independent multi-frame Actor with `SEATED_IDLE`, `STAND_UP`, two
WALK frames, `SIT_DOWN`, and `SEATED_WORK`. Dae and Iris are stable independent
seated Actors for this bounded slice. Their identity keys remain EmployeeProfile
`avatar_key` values; Provider/model never affects appearance.

The deterministic fixture follows:

`READY -> RUNNING + Rowan RuntimeAssignment -> VERIFYING -> REVIEWING -> BLOCKED -> COMPLETED`

The RuntimeAssignment causes Rowan to stand, take a restrained waypoint path,
sit, and perform generic work. Its removal causes a return transition. Workflow
states move the illustrated folder Task Object along a 900ms eased transition;
they do not move or activate an employee by themselves.

## Original art and derivatives

The new Rowan standing/walk/work frames, Dae idle frame, and Task folder were
generated as original project-specific transparent illustrations using the
built-in OpenAI image generation tool. Prompts preserved the existing character
identity, warm upper-left light, semi-realistic adult proportions, and 3/4 office
perspective. They explicitly excluded background, furniture, text, logos,
specific copyrighted styles, and work semantics beyond generic work.

All PNG sources are local and hash-pinned. Runtime delivery uses two local WebP
derivatives, also hash-pinned:

- people-free background: 193,840 bytes;
- 3x3 alpha Actor/Task atlas: 283,634 bytes;
- total runtime art: 477,474 bytes (97.2% below the 17,091,095-byte PNG source set).

No external runtime CDN or asset API is used.

## Mobile and interaction

iPhone portrait uses a bounded 2D transform that fills viewport height and
starts on the Engineering desk area. One-finger drag pans, pinch zooms, tap
selects, and double tap resets. Hit areas exceed visible sprite bounds. Name and
status appear only on selection. `prefers-reduced-motion` skips travel/decorative
movement while preserving visible state.

`document.hidden` stops the render loop. On application resume, the existing Web
client resyncs projections before updates reach this renderer. A renderer failure
does not remove the DOM Work, Task Result, Human Gate, Knowledge, Activity, or
System surfaces.

## Validation

- T1 complete browser/client suite: 87 PASS, 0 failures, 0 skipped.
- T2 focused Web/Organization/Office/Task suite: 79 PASS, exit 0.
- Static/asset contract: 17 manifest records validated by hash, license, byte cap,
  and explicit server allowlist.
- Production-shaped Tailscale review page: HTTP 200 through
  `https://aiworker.tailf39937.ts.net/`; CSS/CSP and both WebP assets verified.
- Backend remains one listener on `127.0.0.1:8765`.
- Headless mobile-shaped sample: 3 Actors, 2 loaded art assets, effective DPR 1.5,
  mean frame 17.33ms, p95 16.8ms. This is not a real-iPhone performance PASS.
- Runtime network transfer measured through Serve: background 194,140 bytes,
  atlas 283,934 bytes, renderer 19,934 bytes.
- T4 full regression: NOT_RUN by policy; canonical and Authority contracts were
  not modified.

## Review evidence

- `docs/web-control-plane/screenshots/office-2_5d-engineering-desktop.png`
- `docs/web-control-plane/screenshots/office-2_5d-idle-mobile.png`
- `docs/web-control-plane/screenshots/office-2_5d-rowan-walking.png`
- `docs/web-control-plane/screenshots/office-2_5d-working-mobile.png`
- `docs/web-control-plane/screenshots/office-2_5d-task-transition.png`
- `docs/web-control-plane/screenshots/office-2_5d-employee-selected-mobile.png`
- `docs/web-control-plane/screenshots/office-2_5d-engineering-motion-review.webm`

Screenshots/video are automated Chromium evidence, not a real-iPhone approval.

## Limitations and stop gate

- Only Engineering and three Actors exist.
- Dae/Iris do not yet have stand/walk animation sets.
- Test/Review/Approval/Recovery destinations are bounded scene coordinates; full
  department environments are prohibited until art-direction approval.
- Physical foreground decomposition currently uses exact polygon-masked source
  plate replay; export to separate authored atlas layers can follow after approval.
- Actual iPhone frame time, Safari suspension/resume, and visual feel remain
  NOT_RUN until the user gate.

Do not expand to 15 Actors or change the default Office before
`DYNAMIC_2_5D_ENGINEERING_REVIEW` is approved.
