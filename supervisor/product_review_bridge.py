"""Supervisor adapter for Company-owned exact ProductSpec Review input."""

from company.product_review_bridge import (ProductReviewError,
                                           governed_product_review_package,
                                           record_failed_product_review,
                                           reconcile_failed_product_reviews)

__all__ = ("ProductReviewError", "governed_product_review_package",
           "record_failed_product_review", "reconcile_failed_product_reviews")
