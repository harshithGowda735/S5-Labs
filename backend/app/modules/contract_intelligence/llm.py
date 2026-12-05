"""Replaceable LLM provider abstraction for structured contract extraction."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from collections.abc import Callable
from typing import Any, Protocol, TypeVar

from pydantic import BaseModel, ValidationError

SchemaT = TypeVar("SchemaT", bound=BaseModel)


class LLMProviderError(Exception):
    """Typed domain error raised when LLM configuration, transport, or output fails."""

    def __init__(self, code: str, message: str, *, status_code: int = 502) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


class LLMProvider(Protocol):
    """Model-agnostic structured-output LLM interface (ADR-005)."""

    @property
    def provider_name(self) -> str:
        """Identifier for the backing LLM provider."""
        ...

    @property
    def model_name(self) -> str:
        """Configured model identifier."""
        ...

    def extract_structured(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        response_schema: type[SchemaT],
    ) -> SchemaT:
        """Execute a structured extraction prompt and validate against response_schema."""
        ...


class UnconfiguredLLMProvider:
    """Fail-closed provider used when no LLM provider/credentials are configured."""

    def __init__(self, *, model_name: str = "unconfigured") -> None:
        self._model_name = model_name

    @property
    def provider_name(self) -> str:
        return "disabled"

    @property
    def model_name(self) -> str:
        return self._model_name

    def extract_structured(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        response_schema: type[SchemaT],
    ) -> SchemaT:
        raise LLMProviderError(
            "LLM_NOT_CONFIGURED",
            "No LLM provider is configured for contract obligation extraction.",
            status_code=503,
        )


class MockLLMProvider:
    """Deterministic LLMProvider for tests and offline verification."""

    def __init__(
        self,
        *,
        response: BaseModel | str | dict[str, Any] | Callable[[str, str], Any] | None = None,
        model_name: str = "mock-structured-v1",
    ) -> None:
        self._response = response
        self._model_name = model_name
        self.calls: int = 0
        self.last_system_prompt: str | None = None
        self.last_user_prompt: str | None = None

    @property
    def provider_name(self) -> str:
        return "mock"

    @property
    def model_name(self) -> str:
        return self._model_name

    def extract_structured(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        response_schema: type[SchemaT],
    ) -> SchemaT:
        self.calls += 1
        self.last_system_prompt = system_prompt
        self.last_user_prompt = user_prompt

        raw: Any = (
            self._response(system_prompt, user_prompt)
            if callable(self._response)
            else self._response
        )
        if raw is None:
            return response_schema.model_validate({})

        try:
            if isinstance(raw, response_schema):
                return raw
            if isinstance(raw, str):
                return response_schema.model_validate_json(raw)
            return response_schema.model_validate(raw)
        except ValidationError as exc:
            raise LLMProviderError(
                "LLM_RESPONSE_INVALID",
                f"LLM output failed schema validation: {exc.error_count()} validation error(s)",
                status_code=502,
            ) from exc


class OpenAICompatibleLLMProvider:
    """HTTP JSON-schema client for OpenAI-compatible chat completion endpoints."""

    def __init__(
        self,
        *,
        api_key: str,
        model_name: str,
        base_url: str = "https://api.openai.com/v1",
        timeout_seconds: float = 30.0,
        max_response_bytes: int = 1_048_576,
    ) -> None:
        if not api_key.strip():
            raise LLMProviderError(
                "LLM_NOT_CONFIGURED",
                "S5_LLM_API_KEY must be set when S5_LLM_PROVIDER='openai_compatible'.",
                status_code=503,
            )
        self._api_key = api_key
        self._model_name = model_name
        self._base_url = base_url.rstrip("/")
        self._timeout_seconds = timeout_seconds
        self._max_response_bytes = max_response_bytes

    @property
    def provider_name(self) -> str:
        return "openai_compatible"

    @property
    def model_name(self) -> str:
        return self._model_name

    def extract_structured(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        response_schema: type[SchemaT],
    ) -> SchemaT:
        payload = {
            "model": self._model_name,
            "temperature": 0,
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": response_schema.__name__,
                    "strict": False,
                    "schema": response_schema.model_json_schema(),
                },
            },
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        req = urllib.request.Request(
            url=f"{self._base_url}/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self._api_key}",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self._timeout_seconds) as resp:
                raw_bytes = resp.read(self._max_response_bytes + 1)
        except TimeoutError as exc:
            raise LLMProviderError(
                "LLM_TIMEOUT",
                f"LLM request timed out after {self._timeout_seconds:.1f}s",
                status_code=504,
            ) from exc
        except urllib.error.HTTPError as exc:
            raise LLMProviderError(
                "LLM_REQUEST_FAILED",
                f"LLM provider returned HTTP {exc.code}",
                status_code=502,
            ) from exc
        except urllib.error.URLError as exc:
            raise LLMProviderError(
                "LLM_REQUEST_FAILED",
                f"LLM provider connection failed: {exc.reason}",
                status_code=502,
            ) from exc

        if len(raw_bytes) > self._max_response_bytes:
            raise LLMProviderError(
                "LLM_RESPONSE_TOO_LARGE",
                f"LLM provider response exceeded maximum of {self._max_response_bytes} bytes",
                status_code=502,
            )

        try:
            body = json.loads(raw_bytes.decode("utf-8"))
            content = body["choices"][0]["message"]["content"]
            if not isinstance(content, str):
                raise ValueError("Assistant message content is not a JSON string")
            return response_schema.model_validate_json(content)
        except (
            UnicodeDecodeError,
            json.JSONDecodeError,
            KeyError,
            IndexError,
            TypeError,
            ValueError,
            ValidationError,
        ) as exc:
            raise LLMProviderError(
                "LLM_RESPONSE_INVALID",
                f"LLM provider returned malformed structured output: {exc.__class__.__name__}",
                status_code=502,
            ) from exc
