"""BrowserQAReport — actual rendered product evidence, not a quality verdict.

The referenced evidence bundle is rehashed when the delivery predicate reads
it. The Company Artifact supplies durable project/version identity while the
existing Harness Task, Review, Finding, and Gate retain their own authority.
"""
from __future__ import annotations

from .base import Field, Spec, register


ARTIFACT_TYPE = "BrowserQAReport"

SPEC = register(Spec(
    artifact_type=ARTIFACT_TYPE,
    schema_version=1,
    body=(
        Field("implementation_link_id", str),
        Field("implementation_sha256", str),
        Field("design_link_id", str),
        Field("evidence_path", str),
        Field("evidence_sha256", str),
        Field("required_dimensions", list),
    ),
))
