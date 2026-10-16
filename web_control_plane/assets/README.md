# Office asset staging contract

This directory currently contains only the versioned manifest schema. It is not
served by the monitor and contains no production 3D assets. A future licensed
asset import must validate each local file against `manifest.schema.json` before
the server's explicit static allowlist is extended.

The intended local layout is `static/assets/{manifest.json,humans,animations,
furniture,materials,licenses}`. Runtime URLs, unmanifested files, and directory
serving remain forbidden.
