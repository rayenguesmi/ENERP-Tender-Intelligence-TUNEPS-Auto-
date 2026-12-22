import json
import logging
import re
import sys
from datetime import UTC, datetime
from typing import Any

REDACTED = "***REDACTED***"

SENSITIVE_KEYS = frozenset(
    {
        "password",
        "current_password",
        "new_password",
        "hashed_password",
        "secret",
        "secret_key",
        "token",
        "access_token",
        "refresh_token",
        "authorization",
        "api_key",
        "apikey",
        "telegram_bot_token",
        "smtp_password",
        "database_url",
    }
)

_SENSITIVE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(Bearer\s+)[A-Za-z0-9\-._~+/]+=*", re.IGNORECASE),
    re.compile(
        r"((?:password|secret|token|api_key|apikey)\s*[=:]\s*)([^\s,;\"']+)",
        re.IGNORECASE,
    ),
    re.compile(r"(postgres(?:ql)?(?:\+\w+)?://[^:\s]+:)([^@\s]+)(@)", re.IGNORECASE),
)


def sanitize_text(value: str) -> str:
    """Mask bearer tokens, inline secrets, and DB URL passwords in log messages."""
    sanitized = value
    sanitized = _SENSITIVE_PATTERNS[0].sub(rf"\1{REDACTED}", sanitized)
    sanitized = _SENSITIVE_PATTERNS[1].sub(rf"\1{REDACTED}", sanitized)
    sanitized = _SENSITIVE_PATTERNS[2].sub(rf"\1{REDACTED}\3", sanitized)
    return sanitized


def sanitize_mapping(data: dict[str, Any]) -> dict[str, Any]:
    """Recursively redact sensitive keys from structured log payloads."""
    cleaned: dict[str, Any] = {}
    for key, val in data.items():
        if key.lower() in SENSITIVE_KEYS:
            cleaned[key] = REDACTED
        elif isinstance(val, dict):
            cleaned[key] = sanitize_mapping(val)
        elif isinstance(val, str):
            cleaned[key] = sanitize_text(val)
        else:
            cleaned[key] = val
    return cleaned


class SensitiveDataFilter(logging.Filter):
    """Logging filter that scrubs credentials from log record messages and extras."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = sanitize_text(record.msg)
        if record.args:
            if isinstance(record.args, tuple):
                record.args = tuple(
                    sanitize_text(arg) if isinstance(arg, str) else arg
                    for arg in record.args
                )
            elif isinstance(record.args, dict):
                record.args = sanitize_mapping(dict(record.args))
        extra_fields = getattr(record, "extra_fields", None)
        if isinstance(extra_fields, dict):
            record.extra_fields = sanitize_mapping(extra_fields)
        return True


class StructuredFormatter(logging.Formatter):
    """Formats log records as single-line structured JSON for observability."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": sanitize_text(record.getMessage()),
        }
        if record.exc_info:
            payload["exception"] = sanitize_text(self.formatException(record.exc_info))
        extra_fields = getattr(record, "extra_fields", None)
        if isinstance(extra_fields, dict):
            payload.update(sanitize_mapping(extra_fields))
        return json.dumps(payload, ensure_ascii=False, default=str)


def configure_logging(level: str = "INFO", json_format: bool = False) -> None:
    """Configure application-wide logging with secret redaction once at startup."""
    numeric_level = getattr(logging, level.upper(), logging.INFO)
    handler = logging.StreamHandler(sys.stdout)
    handler.addFilter(SensitiveDataFilter())
    if json_format:
        handler.setFormatter(StructuredFormatter())
    else:
        handler.setFormatter(
            logging.Formatter(
                fmt="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
                datefmt="%Y-%m-%dT%H:%M:%S",
            )
        )

    root_logger = logging.getLogger()
    root_logger.handlers.clear()
    root_logger.setLevel(numeric_level)
    root_logger.addHandler(handler)
