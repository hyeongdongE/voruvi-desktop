# Office-first Web shell

The root Web Control Plane view is the read-only AI Office. Its compact shell is
rendered before Three.js and exposes canonical connection status plus actual
working, blocked, and attention counts. The previous dashboard data remains
available under Tasks, Knowledge, Activity, and System; it was reorganized, not
discarded.

## Startup and navigation

```text
HTML/CSS/control shell
  -> matching Snapshot v1 + Organization v1 + Office v1
  -> lazy local renderer adapter
  -> lazy pinned Three.js ESM
  -> visual Office
```

The renderer never starts from an unmatched or unusable projection set. Leaving
the Office view pauses it, returning resumes it, and `document.hidden` retains
the renderer's existing pause behavior. SSE invalidation still converges through
fresh canonical projections; navigation has no Company-state semantics.

The shell has no “open Office” command. Office rendering starts automatically
after canonical synchronization. A renderer, asset, or WebGL failure changes
only the Office visual status: the navigation and all text views remain usable.

## Truth, accessibility, and responsive behavior

Top-bar values derive only from accepted projections. Task states are not
renamed, unavailable employees are not reported as working, and the shell adds
no mutation route. The Office is not the sole truth view: Tasks, Attention,
Organization, Sources, Evidence, Knowledge, and Activity all retain DOM output.

Navigation uses native buttons, visible focus, text status, and a skip link.
Reduced-motion policy remains active in the renderer. On narrow screens the
navigation becomes a horizontally scrollable row and detail grids collapse to
one column; the Office stage remains bounded rather than forcing page-width
overflow.

Snapshot v1, Organization v1, and Office v1 are unchanged.
