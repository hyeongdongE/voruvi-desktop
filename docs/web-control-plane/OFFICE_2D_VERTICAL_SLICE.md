# 2D Animated Office — Engineering Vertical Slice

Date: 2026-09-25  
Status: engineering proof complete; visual direction awaiting real-device review

## Baseline audit

- The Web Control Plane is a Vanilla JavaScript shell with DOM-based navigation,
  work intake, Task/Employee detail, Human Gate, and canonical read projections.
- `Office Projection v1` is the only renderer input. The renderer has no Company
  database, Harness, Provider, or mutation access.
- The current Three.js renderer is local, pinned, lazy-loaded, and remains the
  default during comparison. It is not deleted or loaded by the explicit 2D path.
- The current production truth has 15 roster profiles and zero active
  RuntimeAssignments. Therefore the production 2D slice shows zero working people.
- Existing iPhone layout already provides a bottom work composer and detail sheet.
  The 2D slice reuses those DOM surfaces rather than recreating them in Canvas.

## Renderer decision

| Option | Fit | Decision |
|---|---|---|
| Canvas 2D | Native layered raster composition, cheap bundle, deterministic hit testing, bounded pan/zoom | Selected |
| SVG | Strong accessibility but costly for painterly raster scenes and many animated layers | Rejected for scene; DOM remains the accessible truth surface |
| PixiJS | Strong atlas/GPU tooling but adds a new runtime dependency before the art slice proves value | Deferred; reconsider only if measured Canvas limits appear |
| DOM/CSS | Appropriate for drawers and composer, not for a layered authored office scene | Retained only for precision UI |

The selected renderer is a small local Canvas module. It reads validated
Organization/Office objects handed to it by the existing client. It never fetches
canonical data itself.

## Layer model

1. Painted Engineering background
2. Physical Korean department sign
3. Three independently selectable character cutouts
4. Scene-native Task folder object
5. Selection and compact status overlays
6. Existing DOM drawer and work composer

The first slice is deliberately bounded to Rowan, Dae, and Iris. It is not a
claim that the full 15-person Office is complete.

## Truth mapping

- No active RuntimeAssignment: `NONE` / `AVAILABLE` presentation, labeled `대기 중`.
- Active assignment for the exact employee: working presentation, labeled `작업 중`.
- A RUNNING Task without RuntimeAssignment never activates a character.
- Test-only Dae fixture demonstrates the working visual. It is stored only under
  `tests/browser/` and is not reachable through the production static allowlist.
- Non-Engineering Tasks do not appear in this bounded slice.
- Inconsistent or partial projections fail closed before scene mutation.

## Interaction and lifecycle

- Tap/click selects an employee or Task and routes to the existing detail drawer.
- Drag performs bounded scene movement; pinch/wheel performs limited zoom;
  double tap resets the composition.
- `document.hidden` stops the animation frame loop.
- `prefers-reduced-motion` disables non-essential breathing/pulse movement.
- Renderer failure leaves the DOM Task/work/Human Gate surfaces intact.

## Original asset provenance

The four v1 raster assets were generated specifically for this repository with
the built-in OpenAI image generation tool on 2026-09-25. They are stored locally,
hash-pinned in `static/assets/manifest.json`, and have no runtime service
dependency. The applicable output terms are recorded as
`OPENAI-TERMS-OUTPUT`; output uniqueness is not asserted.

Prompt intent:

- Background: original hand-crafted 2D animated-film-like Engineering interior,
  three usable workstations, no people, coherent 3/4 perspective, warm morning
  light, lived-in detail, no text/UI/game styling.
- Rowan: transparent full-body seated AVAILABLE pose, green overshirt, hands at
  rest, no work behavior.
- Dae: transparent full-body seated GENERIC_WORK pose, rust cardigan, hands toward
  an implied keyboard. Used as working only when RuntimeAssignment truth permits.
- Iris: transparent full-body seated AVAILABLE pose, teal blouse, relaxed gaze,
  no work behavior.

Avoid constraints included chibi, emoji, generic corporate vector art, pixel
art, voxel, cyberpunk, game HUD, photoreal cutouts, copied studio/artist styles,
logos, readable text, and watermarks.

## Payload at slice stage

- 2D renderer JavaScript: measured from repository during validation.
- Background PNG: 2,558,609 bytes.
- Rowan PNG: 1,697,545 bytes.
- Dae PNG: 1,736,706 bytes.
- Iris PNG: 1,548,363 bytes.
- Total slice artwork: 7,541,223 bytes.

This is an uncompressed art-review slice, not the final payload. Atlas and WebP
experiments are deferred until the art direction is accepted so that optimization
does not lock in rejected artwork.

## Known limitations and gate

- No graphical browser is installed on the Ubuntu host, so an actual rendered
  screenshot and iPhone performance result are not yet available.
- The generated characters use subtle transform animation rather than final
  frame-by-frame sprite loops.
- Only Engineering and three employees exist in the slice.
- The 3D renderer remains the default.

Expansion to all departments and all 15 employees is prohibited until the user
reviews the real iPhone 2D slice and accepts that it reads as an authored animated
office scene rather than a dashboard or generic AI illustration.

## Validation record

- Browser/client renderer suite: 93 PASS, 0 fail, 0 skip.
- Web projection/auth/detail focused suite: 137 PASS, 0 fail, 0 skip.
- Production-shaped loopback smoke: health PASS; renderer JS and all four PNGs
  returned from the explicit static allowlist.
- Production truth read-back: roster 15; active RuntimeAssignments 0; Office
  active employees 0; Human Approval 0; anomalies 0.
- 3D comparison path remains available and its responsive label regression test
  passes with the intended eight priority zones.
- Full repository regression: NOT_RUN; presentation-only change, canonical core
  and authentication boundaries unchanged.

Captured headless Chromium references (not real-iPhone evidence and not a real-GPU
performance baseline):

- `docs/web-control-plane/screenshots/office-2d-production-mobile-shaped.png`
- `docs/web-control-plane/screenshots/office-2d-production-desktop.png`
- `docs/web-control-plane/screenshots/office-2d-engineering-mobile-fixture.png`
- `docs/web-control-plane/screenshots/office-2d-engineering-desktop-fixture.png`

The fixture screenshot is clearly marked test-only and proves one
RuntimeAssignment-backed employee visual alongside two AVAILABLE employees.
