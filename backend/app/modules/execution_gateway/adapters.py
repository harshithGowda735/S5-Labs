"""Controlled Execution Adapter interface, registry, and deterministic mock adapters.

Only ``ExecutionGatewayService`` is permitted to invoke adapters registered here.
API routes and ordinary business services must never call adapters directly.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal, Protocol
from uuid import UUID


class AdapterExecutionFailureError(Exception):
    """Deterministic pre-side-effect or explicit external failure (status=FAILED)."""

    def __init__(self, message: str, *, code: str = "ADAPTER_EXECUTION_FAILED") -> None:
        super().__init__(message)
        self.message = message
        self.code = code


class AdapterUncertainOutcomeError(Exception):
    """Timeout, connection drop, or partial/ambiguous outcome (status=UNKNOWN).

    Never blindly retried by the Execution Gateway; recorded for reconciliation.
    """

    def __init__(self, message: str, *, code: str = "ADAPTER_OUTCOME_UNCERTAIN") -> None:
        super().__init__(message)
        self.message = message
        self.code = code


@dataclass(frozen=True)
class AdapterInvocationContext:
    """Bounded, sanitized invocation context passed by the Execution Gateway."""

    execution_id: UUID
    tenant_id: UUID
    vendor_id: UUID | None
    action_type: str
    resource_type: str
    resource_id: str
    payload: dict[str, Any]
    context_data: dict[str, Any]
    idempotency_key: str


@dataclass(frozen=True)
class AdapterExecutionResult:
    """Sanitized result returned by a successful adapter execution."""

    external_reference: str
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class AdapterVerificationResult:
    """Result from independent adapter read-back verification."""

    verification_status: Literal[
        "PROVEN", "VERIFIED", "MISMATCH", "FAILED", "INCONCLUSIVE", "UNVERIFIED"
    ]
    readback_data: dict[str, Any] = field(default_factory=dict)
    mismatch_details: str | None = None


class ExecutionAdapter(Protocol):
    """Common interface for all controlled execution adapters."""

    @property
    def adapter_name(self) -> str: ...

    @property
    def supported_actions(self) -> frozenset[str]: ...

    @property
    def supports_verification(self) -> bool: ...

    def execute(self, ctx: AdapterInvocationContext) -> AdapterExecutionResult: ...

    def read_back(
        self, ctx: AdapterInvocationContext, external_reference: str | None
    ) -> AdapterVerificationResult: ...


class DeterministicMockAdapter:
    """Deterministic in-memory mock adapter for Phase 8 testing and local development.

    Supports configurable deterministic fault/mismatch modes for testing:
    - ``normal``: succeeds and read-back proves state matches payload.
    - ``fail``: raises ``AdapterExecutionFailureError`` (deterministic failure).
    - ``timeout`` / ``unknown``: raises ``AdapterUncertainOutcomeError`` (status=UNKNOWN).
    - ``mismatch``: succeeds execution, but read-back returns ``MISMATCH``.
    - ``readback_fail``: succeeds execution, but read-back returns ``FAILED``.
    - ``unverified``: ``supports_verification`` disabled or returns ``UNVERIFIED``.
    """

    def __init__(
        self,
        *,
        name: str = "deterministic_mock_adapter",
        actions: frozenset[str] | None = None,
        default_mode: str = "normal",
    ) -> None:
        self._name = name
        self._actions = actions or frozenset(
            {"SEAT_MODIFICATION", "RENEWAL_NOTICE", "SLA_CREDIT_CLAIM", "PAYMENT_EXECUTION"}
        )
        self._default_mode = default_mode
        self._mode_overrides: dict[tuple[UUID, str, str], str] = {}
        self._state_store: dict[tuple[UUID, str, str], dict[str, Any]] = {}
        self.execute_call_count: int = 0

    @property
    def adapter_name(self) -> str:
        return self._name

    @property
    def supported_actions(self) -> frozenset[str]:
        return self._actions

    @property
    def supports_verification(self) -> bool:
        return self._default_mode != "no_verification"

    def set_resource_mode(
        self, tenant_id: UUID, resource_type: str, resource_id: str, mode: str
    ) -> None:
        """Configure deterministic behavior for a specific tenant resource in tests."""
        self._mode_overrides[(tenant_id, resource_type, resource_id)] = mode

    def _resolve_mode(self, ctx: AdapterInvocationContext) -> str:
        return self._mode_overrides.get(
            (ctx.tenant_id, ctx.resource_type, ctx.resource_id),
            self._default_mode,
        )

    def execute(self, ctx: AdapterInvocationContext) -> AdapterExecutionResult:
        self.execute_call_count += 1
        mode = self._resolve_mode(ctx)
        key = (ctx.tenant_id, ctx.resource_type, ctx.resource_id)

        if mode == "fail":
            raise AdapterExecutionFailureError(
                f"Mock adapter rejected {ctx.action_type} on {ctx.resource_id}.",
                code="MOCK_ADAPTER_REJECTED",
            )
        if mode in {"timeout", "unknown"}:
            raise AdapterUncertainOutcomeError(
                f"Mock adapter timed out after dispatch for {ctx.resource_id}; outcome unknown.",
                code="MOCK_ADAPTER_TIMEOUT",
            )

        ext_ref = f"mock-ref-{ctx.execution_id}"
        stored_payload = dict(ctx.payload)
        if mode == "mismatch":
            stored_payload["_drifted"] = True
            if "target_seats" in stored_payload and isinstance(stored_payload["target_seats"], int):
                stored_payload["target_seats"] = stored_payload["target_seats"] + 99

        self._state_store[key] = {
            "external_reference": ext_ref,
            "action_type": ctx.action_type,
            "payload": stored_payload,
        }
        return AdapterExecutionResult(
            external_reference=ext_ref,
            metadata={
                "mock_status": "COMMITTED",
                "action_type": ctx.action_type,
                "resource_id": ctx.resource_id,
            },
        )

    def read_back(
        self, ctx: AdapterInvocationContext, external_reference: str | None
    ) -> AdapterVerificationResult:
        mode = self._resolve_mode(ctx)
        if mode == "readback_fail":
            return AdapterVerificationResult(
                verification_status="FAILED",
                readback_data={},
                mismatch_details="Mock read-back endpoint unavailable.",
            )
        if mode == "inconclusive":
            return AdapterVerificationResult(
                verification_status="INCONCLUSIVE",
                readback_data={"partial_state": True, "external_reference": external_reference},
                mismatch_details="Mock read-back returned partial/inconclusive external state.",
            )
        if mode == "unverified":
            return AdapterVerificationResult(
                verification_status="UNVERIFIED",
                readback_data={},
                mismatch_details="Verification skipped by adapter configuration.",
            )

        key = (ctx.tenant_id, ctx.resource_type, ctx.resource_id)
        observed = self._state_store.get(key)
        if observed is None:
            return AdapterVerificationResult(
                verification_status="MISMATCH",
                readback_data={"observed": None},
                mismatch_details="Target resource state not found during read-back.",
            )

        observed_payload = observed.get("payload", {})
        if observed_payload != ctx.payload:
            return AdapterVerificationResult(
                verification_status="MISMATCH",
                readback_data={"observed": observed_payload, "expected": ctx.payload},
                mismatch_details="Observed external state differs from authorized payload.",
            )

        return AdapterVerificationResult(
            verification_status="PROVEN",
            readback_data={
                "external_reference": external_reference or observed.get("external_reference"),
                "observed_payload": observed_payload,
            },
        )


class AdapterRegistry:
    """Maps authorized action types to bounded ExecutionAdapter instances."""

    def __init__(self, adapters: list[ExecutionAdapter] | None = None) -> None:
        self._by_action: dict[str, ExecutionAdapter] = {}
        for adapter in adapters or [DeterministicMockAdapter()]:
            self.register(adapter)

    def register(self, adapter: ExecutionAdapter) -> None:
        for action in adapter.supported_actions:
            self._by_action[action] = adapter

    def resolve(self, action_type: str) -> ExecutionAdapter | None:
        return self._by_action.get(action_type)
