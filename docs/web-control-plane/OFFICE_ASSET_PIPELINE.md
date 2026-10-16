# Real-browser baseline and licensed Office asset pipeline

Historical design record only. The 3D assets and runtime routes described here
were retired with the 2D-only Office migration.

Status: pipeline selected; one-person vertical slice integrated; real-GPU
baseline remains unavailable and user-waived for continued development.
Audited 2026-09-24. This document extends `OFFICE_RENDERER.md`; it does not
change Snapshot v1, Organization v1, Office v1, or Company authority.

## Browser baseline boundary

The host is Ubuntu Server on an Intel HD Graphics 630 machine, but it exposes no
`/dev/dri`, graphical session, or installed Chrome/Chromium/Firefox executable.
`DISPLAY` and `WAYLAND_DISPLAY` are empty and `XDG_SESSION_TYPE=tty`. There is
no Playwright, Puppeteer, or Selenium dependency. Consequently, hardware
acceleration, WebGL renderer identity, FPS, frame percentiles, JS heap, and
screenshots are `NOT_MEASURED`. Node scene tests and any future SwiftShader run
are not substitutes for a real-GPU result.

Current transfer-size baseline (uncompressed, before HTTP overhead):

| Payload | Bytes |
|---|---:|
| Initial HTML + app JS + CSS | 39,175 |
| Lazy renderer adapter | 48,871 |
| Three.js 0.186.0 split ESM | 2,120,885 |
| Pinned GLTF loader utilities | 166,856 |
| Rowan realistic GLB | 1,139,508 |
| Lazy visual JavaScript + GLB | 3,476,120 |

The renderer now exposes read-only `window.__officeDiagnostics(options)`. It
reports browser/user-agent data, WebGL strings and a conservative acceleration
classification, load/setup timing, FPS/frame-time samples, `renderer.info`,
canvas/DPR, optional Chromium heap data, visibility pause, and repeated
open/close observations. Known software names including SwiftShader and
llvmpipe are classified `SOFTWARE`; an exposed hardware-like unmasked renderer
is only `LIKELY_HARDWARE`, never an unsupported certainty.

On a GPU desktop, open the Office-first root view, wait for the renderer status
to become ready, and select **Download diagnostics**. This runs the production
scenario for ten seconds, performs five local open/close observations, and
downloads the JSON without requiring DevTools. The equivalent console command
remains available:

```js
await __officeDiagnostics({duration_ms: 10000, open_close_cycles: 5, download: true})
```

This downloads JSON locally and sends no mutation or telemetry request. For the
Active and Stress scenarios, serve the repository root only for local testing:

```bash
python -m http.server 8844 --bind 127.0.0.1
```

Open `/tests/browser/office_baseline_fixture.html`, choose the scenario, and
use its measurement button. This page is deliberately absent from the
production static allowlist. Capture 1440x900 full-office, engineering, and
test/review/approval screenshots alongside the JSON. Background-tab suspension
still requires one manual switch because a page cannot reliably make itself
backgrounded.

## Current visual review

No screenshot or real rendered frame was available on this host, so the full
visual review is `NOT_PERFORMED`. Code/scene-structure review only:

| Area | Structural finding |
|---|---|
| Office/department readability | ACCEPTABLE: ten labeled workflow zones and elevated camera |
| Camera composition | ACCEPTABLE by configuration; graphical verification pending |
| Furniture proportions/materials | NEEDS_IMPROVEMENT: procedural primitives |
| Employee/silhouette quality | NEEDS_IMPROVEMENT: procedural articulated shapes |
| Lighting/shadow | ACCEPTABLE by policy; real result pending |
| Task, blocked, approval readability | ACCEPTABLE structurally; screenshot pending |
| Game/cyberpunk risk | LOW in palette/configuration; real review pending |
| Professional realism | NEEDS_IMPROVEMENT pending licensed assets |

An empty production Office when active assignments are zero is correct, not a
visual defect.

## Provisional performance budget

Real-browser measurements must ratify these guardrails before asset rollout:

- preferred 60 FPS, acceptable BALANCED/LOW fallback 30 FPS;
- first realistic vertical slice no more than 4 MB compressed asset transfer;
- complete initial Office asset target 8–12 MB, mandatory review above 15 MB;
- 1K PBR textures by default, selective 2K face/focal material, no 4K;
- DPR remains capped at 1.5, one 1024 shadow map, no per-prop dynamic lights;
- shared skeleton, animation clips, geometry, and materials; instance repeated
  furniture where measurements justify it;
- no monotonic renderer object/RAF/listener growth across five open/close cycles.

## Candidate method and legal gate

Scoring weights are legal clarity 30%, offline/local delivery 15%, Three.js and
glTF suitability 15%, visual quality 15%, payload/performance 10%,
customization 10%, and maintenance/stability 5%. Legal booleans must be copied
from the official source into the asset manifest at import time. Marketing
terms such as “free” or “royalty free” are insufficient.

### Human candidates

| Candidate | Official terms | Technical fit | Decision |
|---|---|---|---|
| Blender Human Base Meshes v1.4.1 | 49 MB authoring bundle, CC0, commercial/public-domain use; Blender 4.2+ | realistic bases, offline Blender cleanup, new realistic skeleton is documented | **PRIMARY (91/100)** |
| Blender Studio realistic male base | 14.9 MB, CC-BY | useful fallback but attribution and single-base limitation | fallback (81/100) |
| MakeHuman official exports | official unmodified exports are CC0; individual third-party assets must be checked | configurable and offline, but provenance/quality cleanup is more complex | fallback (78/100) |
| Ready Player Me | service/account-oriented and its animation license binds clips to RPM avatars | convenient customization but external/runtime and redistribution constraints | rejected (42/100) |

Primary source evidence: Blender's official demo page labels Human Base Meshes
v1.4.1 CC0 and lists a 49 MB authoring download; Blender 5.0 documents the
realistic skeleton update. The authoring archive size is not a web payload
estimate. A future slice selects and optimizes one base; it does not ship the
whole archive or fifteen independent bodies.

### Animation candidates

| Candidate | Official terms | Technical fit | Decision |
|---|---|---|---|
| Quaternius Universal Animation Library (March 2025) | CC0, personal/educational/commercial; GLB/FBX/Blend | 120+ clips, universal humanoid rig, retargetable offline | **PRIMARY (92/100)** |
| Adobe Mixamo | royalty-free end use with Adobe ID; raw-content redistribution is not sufficiently safe for public GLB delivery | capable biped rig/animations | rejected pending legal approval (55/100) |
| Ready Player Me Animation Library | commercial use, but RPM-avatar-only and no redistribution without written consent | unsuitable for the selected Blender base and local raw delivery | rejected (32/100) |

The initial import is pruned to Idle, Walk, Sit, Stand, Type, Read/Review, Wait,
and Attention. Availability and retarget quality of every required clip is an
import gate. Missing office-specific clips will be authored in-house rather
than silently borrowed from a restricted source.

The Quaternius general license page now presents QAL v1.0, while this specific
Universal Animation Library download page, itch listing, and the downloaded
Standard archive itself explicitly state CC0 1.0. The immutable Standard
archive and its embedded license notice are the provenance used here; a future
download must re-run this item-specific license check instead of assuming all
Quaternius assets share the same terms.

### Office and material candidates

| Candidate | Official terms | Technical fit | Decision |
|---|---|---|---|
| Poly Haven selected models/materials | all original assets CC0; commercial use, modification, redistribution, and no attribution are explicitly allowed | realistic PBR, offline download, local optimization | **PRIMARY (95/100)** |
| ambientCG materials | CC0 on official asset pages | strong local PBR texture fallback, not a complete furniture system | material fallback (89/100) |
| unverified marketplaces/community reposts | unclear or item-dependent | provenance cannot be made deterministic | rejected |

The primary Office pipeline combines selected Poly Haven furniture/materials
with an in-house Blender modular floor/wall shell. It does not import a whole
pack blindly and has no runtime CDN/API dependency.

## Implemented Office environment slice

Renderer v1.4.0 imports one deliberately small Poly Haven material set:
`wood_floor` by Dimitrios Savva. Only its 1K JPEG diffuse, OpenGL normal, and
roughness maps are retained (1,685,550 bytes total). The official asset page and
API identify the asset as CC0; repository license provenance records the API
`files_hash`, individual SHA-256 values, byte sizes, author, and download date.
All maps are local and explicitly allowlisted. There is no live Poly Haven API
or CDN request at runtime.

The remainder of this environment phase is an in-house modular shell built from
shared Three.js primitives: modern wall/floor proportions, restrained glass,
ceiling rails, warm panels, workstations, meeting/review furniture, test
stations, Human Approval, and Blocked/Recovery furniture. Zone tint and label
scale were reduced to avoid the earlier CAD/game-board appearance. No decorative
workflow zone or Company state was added.

## Selected GLB/glTF pipeline

```text
official licensed source
  -> immutable source archive + license record
  -> offline Blender cleanup/retopology/UV/material consolidation
  -> one shared employee skeleton + pruned retargeted clips
  -> glTF 2.0 / GLB export
  -> Khronos glTF Validator report
  -> measured Meshopt candidate (only if it wins)
  -> optional KTX2/Basis for demonstrated texture bottleneck
  -> manifest hash/bytes/license validation
  -> explicit production static allowlist
```

Blender is an authoring tool, never a runtime dependency. Draco, Meshopt, and
KTX2 are not all introduced pre-emptively. Meshopt is the first geometry
compression candidate because it supports streaming-friendly glTF usage; KTX2
is evaluated independently when textures are actually the largest payload.

## Implemented vertical slice

Rowan (`emp_backend_implementer`, `avatar_backend_01`) established the first
validated realistic asset. Renderer v1.3.0 now maps all 15 production
`avatar_key` values to the same shared GLB, with independent skeleton/mixer
instances and stable provider-independent color/proportion/hair metadata. It
does not copy the GLB per employee. The source archives are retained outside runtime,
SHA-256 audited, and transformed by
`web_control_plane/assets/tools/build_rowan_vertical_slice.py` using Blender
4.5.9 LTS as an offline tool. The shipped GLB is 1,139,508 bytes with SHA-256
`c0602304f225a8ea0541e330147e49c5c26ef5fea8d97241608431f6ddf61596`.

Khronos glTF Validator 2.0.0-dev.3.10 reports zero errors, one warning, six
informational messages, and zero hints. The warning is
`NODE_SKINNED_MESH_NON_ROOT`; the complete model is transformed at its glTF
scene root, so runtime placement remains coherent. Browser GLTFLoader parsing
is covered directly. Real WebGL rendering and FPS remain `NOT_MEASURED`.

Absolute Quaternius T-pose rotations failed the fitted A-pose visual gate, so
they are not shipped. Five bounded target-rest clips are authored in-house on
the Quaternius-compatible 65-bone rig: Idle, Walk, Sit, Stand, and Type.
`Office_Type` is presentation intent only and is never evidence that Rowan is
coding. Procedural humans remain the bounded failure fallback for every profile.

## Asset manifest and directory policy

`web_control_plane/assets/manifest.schema.json` is the planning/validation
contract. Every asset records identity/type, official source and author,
license identifier/URL/version-or-date, commercial/modification/derivative/
redistribution/web-bundle booleans, attribution, account/runtime dependencies,
source version, relative local path, SHA-256, byte size, and modification state.

The served tree is:

```text
web_control_plane/static/assets/
  manifest.json
  humans/
  animations/
  furniture/
  materials/
  licenses/
```

Static serving remains an explicit filename allowlist: no traversal, directory
listing, arbitrary URL, user asset injection, or remote runtime model loading.

## Known limitations and decision gate

- Real GPU, WebGL identity, FPS, frame percentiles, heap, and screenshots await
  the downloadable desktop result.
- The fixture measures presentation load, not production Company truth.
- CC0/CC-BY findings are an engineering license screen, not legal advice.
- Real-GPU visual quality, FPS, frame percentiles, heap, and screenshot review
  remain unverified; continued development was explicitly user-authorized.
- All 15 profiles use the shared realistic-human path in code and browser-shaped
  tests. Real-GPU appearance, frame-rate, heap, and screenshot acceptance remain
  unverified and are not implied by that structural scale result.
- Face topology and clothing topology are still shared; the current stable
  variation is deliberately lightweight rather than a final 15-character art pass.

The next visual step may improve the Office environment without changing the
one-file/shared-skeleton contract. A real-browser baseline is still required
before claiming performance acceptance.

## Official sources reviewed

- Blender Human Base Meshes: https://www.blender.org/download/demo-files/
- Blender 5.0 asset update: https://www.blender.org/download/releases/5-0/
- Blender Studio CC-BY base: https://studio.blender.org/training/realistic-human-research/use-of-base-meshes/
- MakeHuman export licensing: https://static.makehumancommunity.org/makehuman/faq/can_i_sell_models_created_with_makehuman.html
- Quaternius Universal Animation Library: https://quaternius.com/packs/universalanimationlibrary.html
- Adobe Mixamo FAQ: https://helpx.adobe.com/creative-cloud/faq/mixamo-faq.html
- Ready Player Me animation license: https://github.com/readyplayerme/animation-library/blob/master/LICENSE.md
- Poly Haven license: https://polyhaven.com/license
- Khronos glTF Validator: https://github.com/KhronosGroup/glTF-Validator/
