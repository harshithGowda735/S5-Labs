"""Structured JSON logging configuration with secret redaction."""

import json
import logging
import sys
from datetime import UTC, datetime
from typing import Any

REDACTED_KEYS = frozenset(
    {
        "authorization",
        "password",
        "secret",
        "token",
        "api_key",
        "private_key",
        "database_url",
    }
)


def _redact_mapping(data: dict[str, Any]) -> dict[str, Any]:
    """Redact sensitive keys from structured log extra fields."""
    sanitized: dict[str, Any] = {}
    for key, value in data.items():
        lowered = key.lower()
        if any(sensitive in lowered for sensitive in REDACTED_KEYS):
            sanitized[key] = "[REDACTED]"
        elif isinstance(value, dict):
            sanitized[key] = _redact_mapping(value)
        else:
            sanitized[key] = value
    return sanitized


class JsonLogFormatter(logging.Formatter):
    """Formats log records as single-line structured JSON."""

    def __init__(self, app_name: str, app_env: str) -> None:
        super().__init__()
        self._app_name = app_name
        self._app_env = app_env

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "service": self._app_name,
            "env": self._app_env,
            "message": record.getMessage(),
        }
        extra = getattr(record, "extra_fields", None)
        if isinstance(extra, dict):
            payload["context"] = _redact_mapping(extra)
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


def configure_logging(log_level: str, app_name: str, app_env: str) -> None:
    """Configure root and uvicorn loggers to emit structured JSON."""
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonLogFormatter(app_name=app_name, app_env=app_env))

    root_logger = logging.getLogger()
    root_logger.handlers.clear()
    root_logger.addHandler(handler)
    root_logger.setLevel(log_level)

    for logger_name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        uv_logger = logging.getLogger(logger_name)
        uv_logger.handlers.clear()
        uv_logger.addHandler(handler)
        uv_logger.propagate = False
