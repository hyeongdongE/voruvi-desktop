"""Web projection over canonical AI Company sources.

This package is deliberately not a Company authority.  It owns no business
tables.  Its default monitor surface is read-only; an optional authenticated
command plane delegates only to explicit sanctioned canonical adapters.
"""

# Projection imports are lazy so pure request contracts remain usable by the
# native desktop without importing the POSIX execution authority.
from importlib import import_module

_EXPORTS = {
    "SnapshotBuilder": "snapshot", "SnapshotLimits": "snapshot", "SnapshotScope": "snapshot",
    "OrganizationBuilder": "organization", "ProfileRegistry": "organization",
    "OfficeBuilder": "office_projection", "OfficeLimits": "office_projection",
}
__all__ = list(_EXPORTS)


def __getattr__(name):
    if name not in _EXPORTS:
        raise AttributeError(name)
    value = getattr(import_module(f"{__name__}.{_EXPORTS[name]}"), name)
    globals()[name] = value
    return value
