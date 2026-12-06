"""Cryptographic Authorization Token Service (issuance, verification, atomic redemption)."""

from __future__ import annotations

import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.auth import AuthenticatedContext
from app.database.models.approval import ApprovalRequest
from app.database.models.authorization_token import (
    AuthorizationTokenRecord,
    SigningKeyRecord,
)
from app.database.models.policy import Policy, PolicyDecision
from app.database.tenant_scope import TenantScopedRepository
from app.modules.audit.service import AuditLedgerService
from app.modules.authorization.keys import (
    KeyManagementError,
    KeyManagementProvider,
    public_key_to_pem,
)
from app.modules.authorization.tokens import (
    AuthorizationClaims,
    TokenVerificationError,
    compute_canonical_sha256,
    sign_authorization_claims,
    verify_signed_authorization_token,
)


class AuthorizationTokenError(Exception):
    """Typed domain error for cryptographic authorization token operations."""

    def __init__(self, message: str, *, status_code: int, code: str = "AUTHZ_TOKEN_ERROR") -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code


class AuthorizationTokenService:
    """Issues, verifies, and atomically redeems Ed25519 single-use authorization tokens."""

    def __init__(
        self,
        *,
        session: Session,
        context: AuthenticatedContext,
        key_provider: KeyManagementProvider,
        default_ttl_seconds: int = 120,
    ) -> None:
        self._session = session
        self._context = context
        self._key_provider = key_provider
        self._default_ttl_seconds = default_ttl_seconds
        self._token_repo = TenantScopedRepository(
            session=session, model=AuthorizationTokenRecord, context=context
        )
        self._audit = AuditLedgerService(session=session, context=context)

    def _verify_policy_versions_still_active(
        self, evaluated_policies: list[dict[str, Any]]
    ) -> None:
        if not evaluated_policies:
            raise AuthorizationTokenError(
                "Decision has no active evaluated policies; fresh evaluation required.",
                status_code=409,
                code="POLICY_VERSION_STALE",
            )
        for entry in evaluated_policies:
            pid = UUID(str(entry["policy_id"]))
            vid = UUID(str(entry["policy_version_id"]))
            policy = self._session.execute(
                select(Policy).where(
                    Policy.id == pid,
                    Policy.tenant_id == self._context.tenant_id,
                )
            ).scalar_one_or_none()
            if policy is None or policy.status != "ACTIVE" or policy.active_version_id != vid:
                raise AuthorizationTokenError(
                    f"Policy '{pid}' changed or deactivated since decision; "
                    "fresh evaluation required.",
                    status_code=409,
                    code="POLICY_VERSION_STALE",
                )

    def _sync_public_key_record(self, *, key_id: str, public_key_pem: str) -> None:
        """Persist non-sensitive public key metadata so FK and status checks succeed."""
        existing = self._session.execute(
            select(SigningKeyRecord).where(SigningKeyRecord.key_id == key_id)
        ).scalar_one_or_none()
        if existing is None:
            self._session.add(
                SigningKeyRecord(
                    key_id=key_id,
                    algorithm="Ed25519",
                    public_key_pem=public_key_pem,
                    key_status="ACTIVE",
                )
            )
            self._session.flush()
        elif existing.key_status == "REVOKED":
            raise AuthorizationTokenError(
                f"Signing key '{key_id}' is revoked.",
                status_code=403,
                code="SIGNING_KEY_REVOKED",
            )

    def issue_token(
        self,
        *,
        decision_id: UUID,
        approval_id: UUID | None = None,
        ttl_seconds: int | None = None,
    ) -> tuple[AuthorizationTokenRecord, str]:
        """Issue a short-lived Ed25519 token for an eligible ALLOW or APPROVED STEP_UP decision."""
        decision = self._session.execute(
            select(PolicyDecision).where(
                PolicyDecision.id == decision_id,
                PolicyDecision.tenant_id == self._context.tenant_id,
            )
        ).scalar_one_or_none()
        if decision is None:
            raise AuthorizationTokenError(
                f"PolicyDecision '{decision_id}' not found",
                status_code=404,
                code="DECISION_NOT_FOUND",
            )

        if decision.outcome == "BLOCK":
            raise AuthorizationTokenError(
                "Cannot issue authorization token for a BLOCK decision.",
                status_code=422,
                code="BLOCK_DECISION_CANNOT_ISSUE_TOKEN",
            )
        if decision.outcome == "RETRIEVE_MORE":
            raise AuthorizationTokenError(
                "Cannot issue authorization token for a RETRIEVE_MORE decision.",
                status_code=422,
                code="RETRIEVE_MORE_DECISION_CANNOT_ISSUE_TOKEN",
            )

        now = datetime.now(UTC)

        if decision.outcome == "STEP_UP":
            if approval_id is None:
                raise AuthorizationTokenError(
                    "STEP_UP decision requires an APPROVED approval_id to issue a token.",
                    status_code=422,
                    code="APPROVAL_REQUIRED",
                )
            approval = self._session.execute(
                select(ApprovalRequest).where(
                    ApprovalRequest.id == approval_id,
                    ApprovalRequest.decision_id == decision.id,
                    ApprovalRequest.tenant_id == self._context.tenant_id,
                )
            ).scalar_one_or_none()
            if approval is None:
                raise AuthorizationTokenError(
                    f"ApprovalRequest '{approval_id}' not found for decision '{decision.id}'",
                    status_code=404,
                    code="APPROVAL_NOT_FOUND",
                )
            if approval.status != "APPROVED":
                raise AuthorizationTokenError(
                    f"ApprovalRequest must be APPROVED to issue a token (got '{approval.status}').",
                    status_code=422,
                    code="APPROVAL_NOT_APPROVED",
                )
            if approval.expires_at <= now:
                raise AuthorizationTokenError(
                    "ApprovalRequest has expired.",
                    status_code=422,
                    code="APPROVAL_EXPIRED",
                )
            already_redeemed = self._session.execute(
                select(AuthorizationTokenRecord.id).where(
                    AuthorizationTokenRecord.tenant_id == self._context.tenant_id,
                    AuthorizationTokenRecord.approval_id == approval.id,
                    AuthorizationTokenRecord.status == "REDEEMED",
                )
            ).scalar_one_or_none()
            if already_redeemed is not None:
                raise AuthorizationTokenError(
                    "ApprovalRequest has already been redeemed by a single-use "
                    "authorization token.",
                    status_code=409,
                    code="APPROVAL_ALREADY_REDEEMED",
                )
        elif decision.outcome != "ALLOW":
            raise AuthorizationTokenError(
                f"Unsupported decision outcome '{decision.outcome}'.",
                status_code=422,
                code="UNSUPPORTED_DECISION_OUTCOME",
            )

        self._verify_policy_versions_still_active(decision.evaluated_policies_json)

        try:
            key_id, private_key = self._key_provider.get_active_signing_key()
        except KeyManagementError as exc:
            raise AuthorizationTokenError(
                exc.message, status_code=exc.status_code, code=exc.code
            ) from exc

        self._sync_public_key_record(
            key_id=key_id,
            public_key_pem=public_key_to_pem(private_key.public_key()),
        )

        effective_ttl = ttl_seconds if ttl_seconds is not None else self._default_ttl_seconds
        auth_id = uuid4()
        nonce = secrets.token_hex(16)
        expires_at = now + timedelta(seconds=effective_ttl)

        proposed_params = dict(decision.request_payload_json.get("proposed_parameters", {}))
        context_data = dict(decision.request_payload_json.get("context_data", {}))
        payload_hash = compute_canonical_sha256(proposed_params)
        context_hash = compute_canonical_sha256(context_data)

        claims = AuthorizationClaims(
            authorization_id=auth_id,
            tenant_id=self._context.tenant_id,
            actor_id=decision.actor_id,
            decision_id=decision.id,
            approval_id=approval_id if decision.outcome == "STEP_UP" else None,
            action_type=decision.action_type,
            vendor_id=decision.vendor_id,
            resource_type=decision.resource_type,
            resource_id=decision.resource_id,
            payload_hash=payload_hash,
            context_hash=context_hash,
            key_id=key_id,
            nonce=nonce,
            issued_at=now,
            expires_at=expires_at,
        )
        signed_token = sign_authorization_claims(claims=claims, private_key=private_key)
        token_digest = hashlib.sha256(signed_token.encode("utf-8")).hexdigest()

        record = AuthorizationTokenRecord(
            id=auth_id,
            tenant_id=self._context.tenant_id,
            decision_id=decision.id,
            approval_id=claims.approval_id,
            vendor_id=decision.vendor_id,
            actor_id=decision.actor_id,
            action_type=decision.action_type,
            resource_type=decision.resource_type,
            resource_id=decision.resource_id,
            payload_hash=payload_hash,
            context_hash=context_hash,
            key_id=key_id,
            nonce=nonce,
            token_digest=token_digest,
            status="ISSUED",
            issued_at=now,
            expires_at=expires_at,
        )
        self._token_repo.add(record)
        self._audit.append_event(
            actor_id=str(self._context.user_id),
            event_type="TOKEN_ISSUED",
            entity_type="AUTHORIZATION_TOKEN",
            entity_id=str(auth_id),
            payload={
                "authorization_id": str(auth_id),
                "decision_id": str(decision.id),
                "approval_id": str(claims.approval_id) if claims.approval_id else None,
                "action_type": decision.action_type,
                "resource_type": decision.resource_type,
                "resource_id": decision.resource_id,
                "payload_hash": payload_hash,
                "key_id": key_id,
            },
            occurred_at=now,
        )
        self._session.commit()
        return record, signed_token

    def _validate_claims_and_scope(
        self,
        *,
        signed_token: str,
        expected_actor_id: str,
        expected_action_type: str,
        expected_vendor_id: UUID | None,
        expected_resource_type: str,
        expected_resource_id: str,
        expected_payload: dict[str, Any],
        expected_context_data: dict[str, Any] | None = None,
    ) -> tuple[AuthorizationClaims, datetime]:
        now = datetime.now(UTC)
        try:
            claims = verify_signed_authorization_token(
                signed_token=signed_token,
                key_provider=self._key_provider,
                now=now,
            )
        except TokenVerificationError as exc:
            raise AuthorizationTokenError(
                exc.message, status_code=exc.status_code, code=exc.code
            ) from exc

        key_rec = self._session.execute(
            select(SigningKeyRecord).where(SigningKeyRecord.key_id == claims.key_id)
        ).scalar_one_or_none()
        if key_rec is not None and key_rec.key_status == "REVOKED":
            raise AuthorizationTokenError(
                f"Signing key '{claims.key_id}' has been revoked.",
                status_code=403,
                code="SIGNING_KEY_REVOKED",
            )

        if claims.tenant_id != self._context.tenant_id:
            raise AuthorizationTokenError(
                "Authorization token belongs to a different tenant.",
                status_code=403,
                code="TENANT_MISMATCH",
            )
        if claims.actor_id != expected_actor_id:
            raise AuthorizationTokenError(
                "Authorization token actor_id does not match caller.",
                status_code=403,
                code="ACTOR_MISMATCH",
            )
        if (
            claims.action_type != expected_action_type
            or claims.vendor_id != expected_vendor_id
            or claims.resource_type != expected_resource_type
            or claims.resource_id != expected_resource_id
        ):
            raise AuthorizationTokenError(
                "Authorization token scope does not match the requested action or resource.",
                status_code=403,
                code="SCOPE_MISMATCH",
            )

        expected_hash = compute_canonical_sha256(expected_payload)
        if claims.payload_hash != expected_hash:
            raise AuthorizationTokenError(
                "Authorization token payload_hash does not match the provided payload.",
                status_code=403,
                code="PAYLOAD_HASH_MISMATCH",
            )
        if expected_context_data is not None:
            expected_ctx_hash = compute_canonical_sha256(expected_context_data)
            if claims.context_hash != expected_ctx_hash:
                raise AuthorizationTokenError(
                    "Authorization token context_hash does not match the provided context.",
                    status_code=403,
                    code="CONTEXT_HASH_MISMATCH",
                )

        decision = self._session.execute(
            select(PolicyDecision).where(
                PolicyDecision.id == claims.decision_id,
                PolicyDecision.tenant_id == self._context.tenant_id,
            )
        ).scalar_one_or_none()
        if decision is None:
            raise AuthorizationTokenError(
                f"PolicyDecision '{claims.decision_id}' not found",
                status_code=403,
                code="DECISION_NOT_FOUND",
            )
        self._verify_policy_versions_still_active(decision.evaluated_policies_json)

        if claims.approval_id is not None:
            approval = self._session.execute(
                select(ApprovalRequest).where(
                    ApprovalRequest.id == claims.approval_id,
                    ApprovalRequest.decision_id == decision.id,
                    ApprovalRequest.tenant_id == self._context.tenant_id,
                )
            ).scalar_one_or_none()
            if approval is None or approval.status != "APPROVED":
                raise AuthorizationTokenError(
                    "ApprovalRequest is no longer APPROVED; fresh evaluation required.",
                    status_code=409,
                    code="APPROVAL_STALE",
                )
            if approval.expires_at <= now:
                raise AuthorizationTokenError(
                    "ApprovalRequest expired before token redemption.",
                    status_code=409,
                    code="APPROVAL_EXPIRED",
                )
        return claims, now

    def verify_token(
        self,
        *,
        signed_token: str,
        expected_actor_id: str,
        expected_action_type: str,
        expected_vendor_id: UUID | None,
        expected_resource_type: str,
        expected_resource_id: str,
        expected_payload: dict[str, Any],
        expected_context_data: dict[str, Any] | None = None,
    ) -> AuthorizationTokenRecord:
        """Verify cryptographic signature, scope, payload hash, and ISSUED state."""
        claims, now = self._validate_claims_and_scope(
            signed_token=signed_token,
            expected_actor_id=expected_actor_id,
            expected_action_type=expected_action_type,
            expected_vendor_id=expected_vendor_id,
            expected_resource_type=expected_resource_type,
            expected_resource_id=expected_resource_id,
            expected_payload=expected_payload,
            expected_context_data=expected_context_data,
        )
        record = self._token_repo.get_by_id(claims.authorization_id)
        token_digest = hashlib.sha256(signed_token.encode("utf-8")).hexdigest()
        if record is None or record.token_digest != token_digest:
            raise AuthorizationTokenError(
                "Authorization token record not found.",
                status_code=403,
                code="TOKEN_NOT_FOUND",
            )
        if record.status == "REDEEMED":
            raise AuthorizationTokenError(
                "Authorization token has already been redeemed.",
                status_code=403,
                code="TOKEN_REPLAY_DETECTED",
            )
        if record.status != "ISSUED" or record.expires_at <= now:
            raise AuthorizationTokenError(
                f"Authorization token is not active (status='{record.status}').",
                status_code=403,
                code="TOKEN_NOT_ACTIVE",
            )
        return record

    def redeem_token(
        self,
        *,
        signed_token: str,
        expected_actor_id: str,
        expected_action_type: str,
        expected_vendor_id: UUID | None,
        expected_resource_type: str,
        expected_resource_id: str,
        expected_payload: dict[str, Any],
        expected_context_data: dict[str, Any] | None = None,
    ) -> AuthorizationTokenRecord:
        """Verify and atomically redeem a single-use token (ISSUED -> REDEEMED)."""
        claims, now = self._validate_claims_and_scope(
            signed_token=signed_token,
            expected_actor_id=expected_actor_id,
            expected_action_type=expected_action_type,
            expected_vendor_id=expected_vendor_id,
            expected_resource_type=expected_resource_type,
            expected_resource_id=expected_resource_id,
            expected_payload=expected_payload,
            expected_context_data=expected_context_data,
        )

        token_digest = hashlib.sha256(signed_token.encode("utf-8")).hexdigest()
        stmt = (
            update(AuthorizationTokenRecord)
            .where(
                AuthorizationTokenRecord.id == claims.authorization_id,
                AuthorizationTokenRecord.tenant_id == self._context.tenant_id,
                AuthorizationTokenRecord.token_digest == token_digest,
                AuthorizationTokenRecord.status == "ISSUED",
                AuthorizationTokenRecord.expires_at > now,
            )
            .values(
                status="REDEEMED",
                redeemed_at=now,
                redeemed_by_actor_id=expected_actor_id,
            )
            .returning(AuthorizationTokenRecord)
        )
        try:
            redeemed = self._session.execute(stmt).scalar_one_or_none()
        except IntegrityError as exc:
            self._session.rollback()
            raise AuthorizationTokenError(
                "Approval has already been redeemed by another authorization token.",
                status_code=403,
                code="TOKEN_REPLAY_DETECTED",
            ) from exc

        if redeemed is None:
            self._session.rollback()
            existing = self._token_repo.get_by_id(claims.authorization_id)
            if existing is None:
                raise AuthorizationTokenError(
                    "Authorization token record not found.",
                    status_code=403,
                    code="TOKEN_NOT_FOUND",
                )
            if existing.status == "REDEEMED":
                raise AuthorizationTokenError(
                    "Authorization token replay rejected: already redeemed.",
                    status_code=403,
                    code="TOKEN_REPLAY_DETECTED",
                )
            if existing.expires_at <= now or existing.status == "EXPIRED":
                raise AuthorizationTokenError(
                    "Authorization token has expired.",
                    status_code=403,
                    code="TOKEN_EXPIRED",
                )
            raise AuthorizationTokenError(
                f"Authorization token cannot be redeemed (status='{existing.status}').",
                status_code=403,
                code="TOKEN_NOT_ACTIVE",
            )

        self._audit.append_event(
            actor_id=expected_actor_id,
            event_type="TOKEN_REDEEMED",
            entity_type="AUTHORIZATION_TOKEN",
            entity_id=str(redeemed.id),
            payload={
                "authorization_id": str(redeemed.id),
                "decision_id": str(redeemed.decision_id),
                "approval_id": str(redeemed.approval_id) if redeemed.approval_id else None,
                "action_type": redeemed.action_type,
                "resource_type": redeemed.resource_type,
                "resource_id": redeemed.resource_id,
                "payload_hash": redeemed.payload_hash,
            },
            occurred_at=now,
        )
        self._session.commit()
        return redeemed

    def get_token_metadata(self, authorization_id: UUID) -> AuthorizationTokenRecord:
        record = self._token_repo.get_by_id(authorization_id)
        if record is None:
            raise AuthorizationTokenError(
                f"Authorization token '{authorization_id}' not found",
                status_code=404,
                code="TOKEN_NOT_FOUND",
            )
        return record
