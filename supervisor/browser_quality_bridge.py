"""Supervisor-facing adapter for Company-owned browser QA projections.

Harness dispatches work; Company owns Project render targets and Findings.
Supervisor resolves those targets at execution time without making Harness
itself depend on Company storage or policy.
"""
from company.browser_quality import (BrowserQAError,
                                     governed_image_review_package,
                                     record_failed_browser_review)

__all__ = ("BrowserQAError", "governed_image_review_package",
           "record_failed_browser_review")
