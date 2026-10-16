# Three.js read-only Office renderer

Historical design record only. The Three.js renderer and its Web assets were
removed from the production repository when 2D became the sole Office view.

The browser renderer turns [Office Projection v1](OFFICE_PROJECTION.md) into a
spatial view. It owns coordinates, camera state, paths, materials, and animation;
it owns no Company state. The text monitor remains the authoritative accessible
view and continues to work when WebGL or the renderer fails.

```text
Canonical sources -> Office Projection v1 -> deterministic scene plan -> Three.js
                                                 ^
Organization v1 presentation profiles ---------+
```

The scene plan accepts Office v1 for zones, Task markers, employee markers, and
coarse behavior. Organization v1 contributes stable display name, job title,
department, and avatar key. Employees present in Office v1 are rendered as
working; roster-only employees are rendered separately at renderer-owned
department home anchors as `AVAILABLE` with behavior `NONE`.
The renderer never reads Harness, Company, RuntimeAssignment, Registry files, or
any database. It exposes no mutation path.

## Dependency and loading

Three.js is pinned to `0.186.0`. The unmodified split ESM build is served locally
as `/static/vendor/three.module.js` and its required `three.core.js`; its MIT
license is served beside it. `GLTFLoader` and its two pinned Three.js utilities
are also local. There is no CDN or runtime network dependency and no
`unsafe-eval` requirement.

The Office-first shell, navigation, and text fallback load before Three.js. Once
the first matching Snapshot/Organization/Office projection set is accepted, the
shell automatically loads the small renderer adapter, which then dynamically
imports the local Three.js module. Moving to another shell view pauses the
Office render loop; `document.hidden` does the same. SSE never carries 3D state:
the normal invalidation flow fetches a matching Snapshot/Organization/Office
set and passes the fresh Office projection to the existing renderer instance.

## Scene and layout

Renderer-owned `ZONE_LAYOUT` defines the ten Office v1 zones: Work Queue,
Product & Analysis, Design Studio, Engineering Floor, Quality & Security,
Operations & Documentation, Test Lab, Review Room, Human Approval, and
Blocked/Recovery. No decorative workflow zone is added. Deterministic anchors
place Task markers and active employees within their projected zones. Stable
department home anchors place roster-only available employees. These
coordinates never enter EmployeeProfile, Task, assignment, or canonical data.

The renderer uses procedural, reusable Three.js geometry for the floor, walls,
desks, chairs, monitors, plants, meeting/approval tables, queue board, waiting
bench, Task markers, and human-proportioned avatars. Renderer v1.4.0 adds an
in-house modular architectural layer (ceiling rails, warm light panels, and a
restrained glass divider) and replaces the opaque colored floor blocks with
subtle zone tinting over a real 1K PBR wood-floor material. Avatar clothing/skin variation is a deterministic
presentation derived from the stable `avatar_key`; it cannot affect identity.
Human Approval is visibly human-only and refuses Human Governance AI avatars.
Renderer v1.5.0 aligns every production profile with a deterministic home desk,
chair, facing direction, and seated root anchor. Workstation capacity now
matches the actual department roster rather than an aesthetic placeholder.

The floor uses Poly Haven `wood_floor` diffuse, OpenGL normal, and roughness
maps by Dimitrios Savva under CC0. The three files total 1,685,550 bytes and are
local, hash-manifested, and explicitly allowlisted. Texture loading is lazy with
the Office renderer; it has no CDN/API dependency. Failure retains the prior
neutral procedural material and does not affect Office Projection or the DOM
monitor. Displacement and AO were intentionally omitted at the elevated camera
because their payload was not justified.

The renderer's shared realistic-human path loads one local, hash-manifested
1,139,508-byte GLB derived from Blender Human Base Meshes v1.4.1 and the
Quaternius CC0 universal rig vocabulary. The GLB contains one 65-bone skin and
`Office_Idle`, `Office_Walk`, `Office_Sit`, `Office_Stand`, and `Office_Type`.
All 15 production EmployeeProfiles reuse its immutable geometry and clips while
receiving an independent skeleton/mixer and a deterministic `avatar_key`
variation (shirt, skin, hair, height, and width). The asset is fetched once;
there are not 15 independent GLBs. A load, validation, or rig failure retains
the procedural avatars and does not affect the Control Plane.

The camera uses deterministic desktop, tablet, mobile portrait, and mobile
landscape presets. Desktop retains left-drag pan, right-drag orbit, and wheel
zoom. Touch uses an explicit gesture state machine: one finger orbits, two
fingers pan, pinch zooms, a tap selects, and a double tap resets to the current
viewport preset. Tap/drag/pinch thresholds prevent selection after a camera
gesture. Pan, distance, and vertical orbit are bounded; distance fog remains
disabled. Mobile caps DPR at 1.25 while BALANCED desktop caps at 1.5.

## Behavior and movement

Only Office v1 behaviors are accepted:

| Projection behavior | Renderer intent |
|---|---|
| `NONE` | `SEATED_IDLE` at the stable home desk; no work gesture |
| `GENERIC_WORK` | `SEATED_WORK` with generic hand-work visual |
| `VERIFY` | `SEATED_VERIFY` at the projected verification station |
| `REVIEW` | `SEATED_REVIEW`; no conversation claim |
| `WAIT_BLOCKED` | `SEATED_WAIT` calm waiting visual |
| `ATTENTION` | seated base pose plus subtle attention ring |

These are visual intents, not new observations. In particular, generic work is
not a claim of coding, and verify/review does not claim a specific command or
conversation. Provider provenance never chooses identity or behavior.

The final frame of the licensed `Office_Sit` clip is held rather than looped
through repeated stand/sit transitions. Its lower-body/pelvis pose is preserved
under the shared upper-body work clip, so an employee cannot visually type while
standing through a chair. This pose mapping is renderer-only and never creates
Company `SITTING`, `TYPING`, or similar state.

When an assignment starts, an available avatar interpolates from its home anchor
to the projected work zone. Assignment end returns it to its deterministic home
anchor. A newer projection replans from the current position, so animation
cannot delay runtime truth. Reduced-motion preference turns movement and ambient
motion down. Multiple active assignments retain one EmployeeProfile/avatar and
expose an assignment count; they never create a clone. An unresolved/unknown
employee produces a warning, not an avatar.

## Failure isolation, accessibility, and security

Office activation rejects a partial/inconsistent projection, unsupported schema,
unknown zone, unavailable WebGL, or load failure with a bounded message. The
renderer panel may become unavailable, while Tasks, Organization, Attention,
Evidence, Activity, and the structural Office list remain usable.

The compact Office/Tasks/Knowledge/Activity/System navigation is keyboard
accessible and visibly focused. Status is announced as text, not color alone.
The canvas has a useful label, while all canonical content remains available in
the DOM monitor and System view. The
renderer loads only allowlisted same-origin files and never accepts a user model
URL, absolute path, prompt, command, token, PID, or provider-native session ID.
The existing loopback-only, GET-only, CSP, no-store, nosniff, frame-deny, and
no-referrer policies remain intact. On narrow/coarse-pointer layouts the detail
drawer becomes a bounded bottom sheet, technical context strips are moved out
of the hero view, diagnostics live under System, and touch-specific help replaces
desktop mouse instructions. Safari `pagehide`/`pageshow`, orientation/resize,
visibility suspension, and WebGL context loss/restore all preserve failure
isolation and reapply the latest accepted projection.

## Performance contract and limitations

There is no model call, physics engine, background daemon, per-frame request,
remote texture, or high-resolution texture. Repeated props reuse the same
construction paths; the current object count is small enough that InstancedMesh
would add complexity without a measured benefit. The renderer exposes local
diagnostics for load/setup time, FPS and frame-time samples, renderer
draw/memory counters, object counts, browser/WebGL identity, visibility, and
DPR cap. See `OFFICE_ASSET_PIPELINE.md`; software renderer names are never
reported as a verified real GPU.

Renderer v1.3.0 extends the licensed vertical slice to all 15 stable profiles
through one shared file and deterministic, provider-independent variation.
The profile-to-variation mapping is total and one-to-one for the production
roster. Real-GPU visual, FPS, heap, and screenshot acceptance is explicitly
`NOT_MEASURED`; the user authorized continued development without converting
that missing evidence into a pass. Face mesh and clothing topology remain
shared in this phase, so the visual identities differ less than a final
character-authoring pass will require.

Measured on the 2026-09-24 production-shaped projection:

| Item | Bytes / result |
|---|---:|
| Initial Control UI HTML + JS + CSS | 60,392 bytes |
| Lazy renderer adapter | 76,713 bytes |
| Pinned Three.js split ESM | 2,120,885 bytes |
| Pinned GLTFLoader utilities | 166,856 bytes |
| Rowan GLB (one skin, five clips) | 1,139,508 bytes |
| Poly Haven floor PBR maps (three 1K JPEGs) | 1,685,550 bytes |
| Office v1 JSON | 6,292 bytes |
| Office projection build | 57.82 ms |

The lazy visual load is 5,189,512 uncompressed bytes before HTTP overhead; the
stdlib server currently does not compress static files. The available host has
no installed graphical/headless browser, so GPU FPS, screenshot review, and
browser heap measurements remain environment-blocked rather than inferred from
the Node scene-construction test. That test loads real Three.js geometry with a
fake output surface and verifies construction/disposal, but it is not a GPU FPS
measurement.
