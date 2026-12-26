"""Domain errors. Services raise these; the REST layer maps them to HTTP responses and
the MCP layer maps them to tool errors (isError=true) with a stable machine code."""
from __future__ import annotations

from typing import Any


class DomainError(Exception):
    http_status = 400

    def __init__(self, code: str, message: str, details: dict[str, Any] | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details or {}

    def to_dict(self) -> dict[str, Any]:
        return {"code": self.code, "message": self.message, "details": self.details}


class NotFound(DomainError):
    http_status = 404


class GuardrailViolation(DomainError):
    """A dish/order would break the user's diet, allergens or a safety rule."""

    http_status = 422


class Conflict(DomainError):
    http_status = 409


class Unauthorized(DomainError):
    http_status = 401
