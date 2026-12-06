"""Phase 9: Tamper-evident, append-only SHA-256 hash-chained Audit Ledger Service."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.auth import AuthenticatedContext
from app.database.models.audit import AuditEvent
from app.database.models.tenant import Tenant
from app.modules.authorization.tokens import compute_canonical_sha256

GENESIS_PREV_HASH = "0" * 64

_SENSITIVE_KEY_EXACT = frozenset(
    {
        "signed_token",
        "raw_token",
        "access_token",
        "refresh_token",
        "private_key",
        "private_key_pem",
        "secret",
        "client_secret",
        "password",
        "api_key",
        "authorization_header",
        "credentials",
        "bearer",
    }
)


def sanitize_audit_payload(value: Any) -> Any:
    """Recursively redact private keys, credentials, and raw tokens from audit payloads."""
    if isinstance(value, dict):
        sanitized: dict[str, Any] = {}
        for k, v in value.items():
            key_str = str(k)
            lowered = key_str.lower()
            if lowered in _SENSITIVE_KEY_EXACT or (
                any(
                    s in lowered
                    for s in ("private_key", "password", "secret", "api_key", "credential")
                )
            ):
                sanitized[key_str] = "[REDACTED]"
            else:
                sanitized[key_str] = sanitize_audit_payload(v)
        return sanitized
    if isinstance(value, list):
        return [sanitize_audit_payload(item) for item in value]
    if isinstance(value, str):
        if "PRIVATE KEY" in value:
            return "[REDACTED]"
        return value
    return value


def compute_audit_event_hash(
    *,
    tenant_id: UUID,
    seq_num: int,
    actor_id: str,
    event_type: str,
    entity_type: str,
    entity_id: str,
    payload_hash: str,
    prev_hash: str,
    occurred_at: datetime,
) -> str:
    """Compute deterministic SHA-256 hash linking an audit event to its predecessor."""
    utc_ts = occurred_at.astimezone(UTC).isoformat()
    return compute_canonical_sha256(
        {
            "tenant_id": str(tenant_id),
            "seq_num": seq_num,
            "actor_id": actor_id,
            "event_type": event_type,
            "entity_type": entity_type,
            "entity_id": entity_id,
            "payload_hash": payload_hash,
            "prev_hash": prev_hash,
            "occurred_at": utc_ts,
        }
    )


@dataclass(frozen=True)
class AuditChainVerificationResult:
    """Structured result from verifying a tenant's audit hash chain."""

    valid: bool
    checked_events: int
    head_seq_num: int | None
    head_event_hash: str | None
    failure_reason: str | None = None
    failed_seq_num: int | None = None


class AuditLedgerService:
    """Manages per-tenant append-only SHA-256 hash-chained audit events."""

    def __init__(self, *, session: Session, context: AuthenticatedContext) -> None:
        self._session = session
        self._context = context

    def append_event(
        self,
        *,
        actor_id: str,
        event_type: str,
        entity_type: str,
        entity_id: str,
        payload: dict[str, Any],
        occurred_at: datetime | None = None,
        commit: bool = False,
    ) -> AuditEvent:
        """Append a sanitized, hash-chained audit event using per-tenant row-level locking."""
        # Lock tenant row so concurrent appends for the same tenant strictly serialize seq_num.
        self._session.execute(
            select(Tenant.id).where(Tenant.id == self._context.tenant_id).with_for_update()
        ).scalar_one()

        head = self._session.execute(
            select(AuditEvent)
            .where(AuditEvent.tenant_id == self._context.tenant_id)
            .order_by(AuditEvent.seq_num.desc())
            .limit(1)
        ).scalar_one_or_none()

        next_seq = (head.seq_num + 1) if head is not None else 1
        prev_hash = head.event_hash if head is not None else GENESIS_PREV_HASH
        ts = (occurred_at or datetime.now(UTC)).astimezone(UTC)

        sanitized_payload = sanitize_audit_payload(payload)
        payload_hash = compute_canonical_sha256(sanitized_payload)
        event_hash = compute_audit_event_hash(
            tenant_id=self._context.tenant_id,
            seq_num=next_seq,
            actor_id=actor_id,
            event_type=event_type,
            entity_type=entity_type,
            entity_id=entity_id,
            payload_hash=payload_hash,
            prev_hash=prev_hash,
            occurred_at=ts,
        )

        event = AuditEvent(
            tenant_id=self._context.tenant_id,
            seq_num=next_seq,
            actor_id=actor_id,
            event_type=event_type,
            entity_type=entity_type,
            entity_id=entity_id,
            payload_json=sanitized_payload,
            payload_hash=payload_hash,
            prev_hash=prev_hash,
            event_hash=event_hash,
            occurred_at=ts,
        )
        self._session.add(event)
        self._session.flush()
        if commit:
            self._session.commit()
            self._session.refresh(event)
        return event

    def list_events(
        self,
        *,
        entity_type: str | None = None,
        entity_id: str | None = None,
        event_type: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[AuditEvent], int]:
        """List tenant-scoped audit events in ascending sequence order."""
        filters = [AuditEvent.tenant_id == self._context.tenant_id]
        if entity_type is not None:
            filters.append(AuditEvent.entity_type == entity_type)
        if entity_id is not None:
            filters.append(AuditEvent.entity_id == entity_id)
        if event_type is not None:
            filters.append(AuditEvent.event_type == event_type)

        items = list(
            self._session.execute(
                select(AuditEvent)
                .where(*filters)
                .order_by(AuditEvent.seq_num.asc())
                .limit(limit)
                .offset(offset)
            )
            .scalars()
            .all()
        )
        total = self._session.execute(
            select(func.count()).select_from(AuditEvent).where(*filters)
        ).scalar_one()
        return items, int(total)

    def verify_chain(self) -> AuditChainVerificationResult:
        """Verify sequence continuity, payload digests, and SHA-256 hash links for tenant."""
        events = list(
            self._session.execute(
                select(AuditEvent)
                .where(AuditEvent.tenant_id == self._context.tenant_id)
                .order_by(AuditEvent.seq_num.asc())
            )
            .scalars()
            .all()
        )

        expected_seq = 1
        expected_prev = GENESIS_PREV_HASH
        head_seq: int | None = None
        head_hash: str | None = None

        for idx, ev in enumerate(events):
            if ev.seq_num != expected_seq:
                return AuditChainVerificationResult(
                    valid=False,
                    checked_events=idx + 1,
                    head_seq_num=head_seq,
                    head_event_hash=head_hash,
                    failure_reason=(
                        f"SEQUENCE_GAP_OR_REORDER: expected seq_num={expected_seq}, "
                        f"got {ev.seq_num}"
                    ),
                    failed_seq_num=ev.seq_num,
                )
            if ev.prev_hash != expected_prev:
                return AuditChainVerificationResult(
                    valid=False,
                    checked_events=idx + 1,
                    head_seq_num=head_seq,
                    head_event_hash=head_hash,
                    failure_reason="PREV_HASH_MISMATCH",
                    failed_seq_num=ev.seq_num,
                )
            recomputed_payload_hash = compute_canonical_sha256(ev.payload_json)
            if ev.payload_hash != recomputed_payload_hash:
                return AuditChainVerificationResult(
                    valid=False,
                    checked_events=idx + 1,
                    head_seq_num=head_seq,
                    head_event_hash=head_hash,
                    failure_reason="PAYLOAD_HASH_MISMATCH",
                    failed_seq_num=ev.seq_num,
                )
            recomputed_event_hash = compute_audit_event_hash(
                tenant_id=ev.tenant_id,
                seq_num=ev.seq_num,
                actor_id=ev.actor_id,
                event_type=ev.event_type,
                entity_type=ev.entity_type,
                entity_id=ev.entity_id,
                payload_hash=ev.payload_hash,
                prev_hash=ev.prev_hash,
                occurred_at=ev.occurred_at,
            )
            if ev.event_hash != recomputed_event_hash:
                return AuditChainVerificationResult(
                    valid=False,
                    checked_events=idx + 1,
                    head_seq_num=head_seq,
                    head_event_hash=head_hash,
                    failure_reason="EVENT_HASH_MISMATCH",
                    failed_seq_num=ev.seq_num,
                )
            expected_seq += 1
            expected_prev = ev.event_hash
            head_seq = ev.seq_num
            head_hash = ev.event_hash

        return AuditChainVerificationResult(
            valid=True,
            checked_events=len(events),
            head_seq_num=head_seq,
            head_event_hash=head_hash,
        )
