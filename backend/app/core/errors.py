"""Structured error taxonomy (Phase 2 §6).

Errors are classified so the interface layer can map them to consistent HTTP
responses without leaking internals. Domain and application code raise these;
the FastAPI exception handlers (app.main) translate them. Business logic never
imports FastAPI to raise HTTP errors — it raises domain errors instead, keeping
the domain framework-independent.
"""

from __future__ import annotations

from enum import Enum
from typing import Any


class ErrorCategory(str, Enum):
    VALIDATION = "validation"          # bad client input        -> 422
    AUTHENTICATION = "authentication"  # not authenticated       -> 401
    AUTHORIZATION = "authorization"    # authenticated, forbidden -> 403
    NOT_FOUND = "not_found"            # resource missing        -> 404
    CONFLICT = "conflict"              # state/uniqueness clash   -> 409
    RATE_LIMIT = "rate_limit"          # throttled               -> 429
    DOMAIN_RULE = "domain_rule"        # business rule violated  -> 422
    INFRASTRUCTURE = "infrastructure"  # downstream failure      -> 503
    INTERNAL = "internal"              # unexpected              -> 500


_STATUS_MAP: dict[ErrorCategory, int] = {
    ErrorCategory.VALIDATION: 422,
    ErrorCategory.AUTHENTICATION: 401,
    ErrorCategory.AUTHORIZATION: 403,
    ErrorCategory.NOT_FOUND: 404,
    ErrorCategory.CONFLICT: 409,
    ErrorCategory.RATE_LIMIT: 429,
    ErrorCategory.DOMAIN_RULE: 422,
    ErrorCategory.INFRASTRUCTURE: 503,
    ErrorCategory.INTERNAL: 500,
}


class AppError(Exception):
    """Base application error. Carries a stable machine-readable `code`."""

    category: ErrorCategory = ErrorCategory.INTERNAL
    code: str = "internal_error"

    def __init__(
        self,
        message: str,
        *,
        code: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        if code is not None:
            self.code = code
        self.details = details or {}

    @property
    def http_status(self) -> int:
        return _STATUS_MAP[self.category]

    def to_dict(self) -> dict[str, Any]:
        return {
            "error": {
                "code": self.code,
                "category": self.category.value,
                "message": self.message,
                "details": self.details,
            }
        }


class ValidationError(AppError):
    category = ErrorCategory.VALIDATION
    code = "validation_error"


class AuthenticationError(AppError):
    category = ErrorCategory.AUTHENTICATION
    code = "authentication_error"


class AuthorizationError(AppError):
    category = ErrorCategory.AUTHORIZATION
    code = "authorization_error"


class NotFoundError(AppError):
    category = ErrorCategory.NOT_FOUND
    code = "not_found"


class ConflictError(AppError):
    category = ErrorCategory.CONFLICT
    code = "conflict"


class RateLimitError(AppError):
    category = ErrorCategory.RATE_LIMIT
    code = "rate_limited"


class DomainRuleError(AppError):
    category = ErrorCategory.DOMAIN_RULE
    code = "domain_rule_violation"


class InfrastructureError(AppError):
    category = ErrorCategory.INFRASTRUCTURE
    code = "infrastructure_error"
