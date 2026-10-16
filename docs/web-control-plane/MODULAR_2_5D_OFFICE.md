# Modular 2.5D Office

Historical design record only. Superseded by `FLAT_2D_OFFICE.md`; the isometric
runtime and assets are no longer available as a rollback path.

Status: Connected-office / Engineering Actor vertical slice, awaiting human
visual review.

The renderer is presentation-only. `Office Projection v1` and `Organization v1`
enter `scene_model.js`; drawing code never reads Harness, SQLite, or Company APIs.
The current default remains the legacy 3D Office. The modular slice is available
only through the explicit 2D/2.5D view and the review fixture.

## Boundaries

| Concern | File | Owns |
| --- | --- | --- |
| Canonical-to-scene mapping | `static/office-2_5d/scene_model.js` | `OfficeSceneModel`, truth-safe visual intents |
| Layout | `static/office-2_5d/layout_config.js` | departments, workstations, anchors, paths, viewport presets |
| Theme | `static/office-2_5d/visual_theme.js` | colors and ambient tokens |
| Licensed/fallback art lookup | `static/office-2_5d/asset_registry.js` | stable asset IDs, files, provenance, avatar definitions |
| Shape vocabulary | `static/office-2_5d/shape_registry.js` | room, Task, and stable employee palettes used by the normal Canvas path |
| Animation | `static/office-2_5d/animation_planner.js` | `OfficeVisualPlan`, interruptible Actor and Task transitions |
| Input | `static/office-2_5d/interaction_adapter.js` | normalized tap, pan, pinch, reset |
| Renderer contract | `static/office-2_5d/renderer_contract.js` | replaceable renderer API and view-mode resolution |
| Canvas adapter | `static/office-2_5d/canvas_renderer.js` | drawing the visual plan from isometric shapes only |
| Korean copy | `static/office-2_5d/localization.js` | localized user-facing strings |

`office_layout_v2` defines one connected room with five departments, fifteen
bounded workstations, and the READY, VERIFYING, REVIEWING, HUMAN_APPROVAL, and
BLOCKED operational areas. Only Rowan, Dae, and Iris are bound to seats for this
vertical slice. The other twelve workstations intentionally remain empty until
the visual direction is approved; Human Approval has no AI seat.

The normal slice loads no raster artwork and calls no `drawImage`; room,
furniture, chairs, employees, plants, and Task folders are constructed from
Canvas paths. The licensed asset registry remains available for fallback and a
future theme without coupling it to canonical truth. `?environment=1` on the
test fixture renders the same configured office with no people or Task object,
proving that neither is baked into the environment.

Canvas 2D remains the vertical-slice renderer. It is sufficient for the current
three Actors, deterministic depth ordering, shape vocabulary, hit testing, and
mobile viewport. A Pixi-class renderer is deferred until the visual language is
approved: the renderer contract keeps that replacement independent from the
Scene Model, while avoiding a new runtime dependency before its value can be
measured.

The compatibility facade `static/office_2d_renderer.js` assembles these modules
for the existing Web shell. It contains no layout coordinates or Company reads.

## Seating contract

Each workstation owns a seat, work, chair, desk, and entry anchor. The empty
chair is drawn behind the Actor. Only the front edge of the seat and armrests is
redrawn in front of the Actor. This makes the pelvis visibly contact the seat
without baking the employee into the chair or environment.

`AVAILABLE` maps to `SEATED_IDLE`. Only a non-empty RuntimeAssignment projection
can map an employee to `SEATED_WORK`. Task movement never changes employee work
state.

## Common modifications

### Add an employee

1. Add a stable `employee_id` binding under `employee_layout`.
2. Point it to an existing or new `workstation_id`.
3. Add the EmployeeProfile `avatar_key` palette to `AVATARS` in
   `shape_registry.js`. A raster theme may instead bind the key in
   `asset_registry.js` and record it in the asset manifest.

No renderer change is required.

### Replace an employee appearance

For the shape theme, replace the matching palette in `shape_registry.js`. For a
raster theme, add or replace atlas frames in `ASSETS` and change only the
matching avatar registry entry. EmployeeProfile identity and canonical state are
unchanged.

### Move a desk or seat

Change the workstation anchor coordinates in `layout_config.js`. Keep the desk,
chair, and seat anchors visually coherent. `validateLayout` fails on a missing
anchor before the scene renders.

### Move or rename a department

Change department layout metadata and anchors in `layout_config.js`. Change the
visible name through its localization key, not renderer source.

### Add a presentation zone

Add an anchor and zone entry with a localized label and a registered task asset.
This is presentation metadata only; it does not add a canonical Task state.

### Add an animation

Add the reusable pose drawing or register an atlas frame under `ASSETS`, bind it
to the visual intent, and let `animation_planner.js` choose it. Do not branch on
canonical Task state in the Canvas renderer.

### Change theme

Add a theme to `visual_theme.js` and set `theme_id` in a layout. Tests include a
second theme using the same Scene Model.

### Replace the renderer

Implement `renderScene`, `applyTransition`, `focusEntity`, `pause`, `resume`, and
`destroy`, validate it with `assertRendererAdapter`, and wire it in the facade.
The mapper, layout, art IDs, interaction events, and DOM drawers remain reusable.

## Validation

`tests/browser/office_2_5d_modularity.test.js` proves workstation movement,
visual replacement, theme swapping, a temporary presentation-only zone, config
failure behavior, and a synthetic 30-Actor plan without creating canonical
employees. It also proves the five-department / fifteen-workstation bounds and
that Human Approval cannot contain an AI employee. The review fixture uses
canonical-shaped data but performs no API request or mutation.

Current review artifacts live in `docs/web-control-plane/screenshots/`:

- `office-voxel-2_5d-environment-only.png`
- `office-shape-2_5d-desktop-idle.png`
- `office-shape-2_5d-mobile-idle.png`
- `office-shape-2_5d-employee-selected.png`
- `office-shape-2_5d-mobile-walking.png`
- `office-shape-2_5d-mobile-working.png`
- `office-shape-2_5d-motion-review.webm`

These are engineering fixtures, not claims about production RuntimeAssignments.
