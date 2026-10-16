# Flat 2D Office

Status: production default after real iPhone visual approval; real work-request E2E remains unverified.

The flat Office follows a front-facing operational-board composition: outlined
rooms, side-view desks and monitors, small independent employee Actors, and an
explicit workflow rail. It does not use isometric projection, 3D geometry, or
raster artwork on the normal review path.

Canonical truth is unchanged:

`Office Projection v1 + Organization v1 -> Scene Model -> Visual Plan -> flat renderer`

The renderer does not read Harness, SQLite, RuntimeAssignment, or Web APIs.

## Responsive layout

`flat_layout_config.js` defines two layouts with the same IDs and truth:

- `office_flat_2d_desktop_v1`: wide room arrangement.
- `office_flat_2d_mobile_v1`: portrait room arrangement.

The application chooses a layout from viewport dimensions before mapping the
projection. Both layouts contain five departments and fifteen deterministic
workstations. All fifteen canonical EmployeeProfiles are bound by stable
employee ID and `avatar_key`; adding or moving an employee remains a layout and
registry change rather than renderer logic. Human Approval contains no
workstation or AI Actor.

## Seating

The chair, employee, and desk are separate objects. Their horizontal center is
identical. The chair back renders behind the employee; its arms and seat front
render over the employee hips; the desk edge then occludes the working plane.
This makes a seated employee visually distinct from a standing or walking Actor.

`AVAILABLE -> SEATED_IDLE`. `SEATED_WORK` requires a non-empty projected
RuntimeAssignment. Task movement alone never changes an employee animation.

## Work handoff motion

Task delivery is layout-driven rather than a direct point-to-point slide.
`flat_layout_config.js` owns the mobile and desktop handoff lanes, every
workstation owns a `task_anchor`, and `animation_planner.js` resolves an
orthogonal route through those lanes. Duration is proportional to path length,
bounded between 650 and 3,400 milliseconds.

The mapper uses the exact canonical `zone_id` emitted by Office Projection v1.
`WORK_QUEUE`, the five department zones, `TEST_LAB`, `REVIEW_ROOM`,
`HUMAN_APPROVAL`, and `BLOCKED_RECOVERY` each resolve through an explicit
fail-closed table. An unknown zone stops the renderer instead of guessing.

For `RUNNING`, the scene mapper links a Task to an employee only when the
Office projection exposes a real active assignment containing that Task ID.
The folder then targets that employee's configured desk anchor. With no active
RuntimeAssignment a RUNNING Task projected in `WORK_QUEUE` stays in 작업 대기,
and no employee is shown working.

Flat-layout home and work anchors intentionally coincide because work happens
at the employee's own desk. Such an assignment changes seated posture directly;
it does not make the employee stand, walk around the Office, and return to the
same chair. Layouts with genuinely different home and work anchors retain the
interruptible stand/walk/sit transition.

The workflow rail counts every active Task by projected visual zone instead of
following the first Task. Up to six Task objects are rendered to preserve
mobile readability; `task_total`, `task_overflow_count`, and complete per-zone
counts remain in the visual plan. Stacking is local to each destination, so an
item in one department does not displace a Task in another. A completed Task is
still removed immediately when the projection omits it; the renderer does not
keep a fake active Task solely to play an exit animation.

## Production integration

The regular Web shell loads the flat layout and renderer modules as its sole
Office view at `/`. It fetches the same Snapshot v1, Organization v1, and
Office Projection v1 used by the structural UI. Legacy 2.5D and Three.js
renderers and their production assets were retired; query parameters cannot
select them.

Production-shaped validation on 2026-09-25 rendered the current canonical
state as fifteen available employees, zero working employees, and Task #173 in
차단·복구. Employee and Task canvas selections opened the existing DOM detail
drawer; work intake and all non-renderer surfaces remained independent.

## Replaceability

- Scene truth: `scene_model.js`
- Desktop/mobile geometry: `flat_layout_config.js`
- Employee/Task transitions: `animation_planner.js`
- Input normalization: `interaction_adapter.js`
- Flat drawing: `flat_renderer.js`
- 2D renderer facade: `office_2d_renderer.js`
- Korean copy: `localization.js`

The active modules live under `static/office-2d/`. Historical Evidence and
screenshots remain as audit records, not executable Office alternatives.

## Review artifacts

- `office-flat-2d-environment-only.png`
- `office-flat-2d-desktop-idle.png`
- `office-flat-2d-mobile-idle.png`
- `office-flat-2d-employee-selected.png`
- `office-flat-2d-mobile-walking.png`
- `office-flat-2d-mobile-working.png`
- `office-flat-2d-motion-review.webm`
- `office-flat-2d-production-mobile.png`
- `office-flat-2d-production-desktop.png`

The fixture uses canonical-shaped test data but performs no API request or
Company mutation.
