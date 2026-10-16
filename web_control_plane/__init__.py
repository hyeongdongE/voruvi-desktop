"""Web projection over canonical AI Company sources.

This package is deliberately not a Company authority.  It owns no business
tables.  Its default monitor surface is read-only; an optional authenticated
command plane delegates only to explicit sanctioned canonical adapters.
"""

from .snapshot import SnapshotBuilder, SnapshotLimits, SnapshotScope
from .organization import OrganizationBuilder, ProfileRegistry
from .office_projection import OfficeBuilder, OfficeLimits

__all__ = ["SnapshotBuilder", "SnapshotLimits", "SnapshotScope",
           "OrganizationBuilder", "ProfileRegistry", "OfficeBuilder",
           "OfficeLimits"]
