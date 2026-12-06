"""Cryptographic Authorization API endpoints (Ed25519 issuance, verification, redemption)."""

from typing import Annotated, cast
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core.auth import AuthenticatedContext, get_authenticated_context
from app.core.config import Settings, get_settings
from app.database.models.authorization_token import AuthorizationTokenRecord
from app.database.session import get_db_session
from app.modules.authorization.keys import (
    EnvEd25519KeyProvider,
    KeyManagementProvider,
    UnconfiguredEd25519KeyProvider,
)
from app.modules.authorization.schemas import (
    AuthorizationTokenMetadataResponse,
    SigningKeyListResponse,
    SigningKeyMetadataResponse,
    TokenIssueRequest,
    TokenIssueResponse,
    TokenStatus,
    TokenVerificationResponse,
    TokenVerifyOrRedeemRequest,
)
from app.modules.authorization.token_service import (
    AuthorizationTokenError,
    AuthorizationTokenService,
)

authorizations_router = APIRouter(prefix="/authorizations", tags=["Cryptographic Authorization"])


def _get_app_settings(request: Request) -> Settings:
    state_settings: Settings | None = getattr(request.app.state, "settings", None)
    return state_settings if state_settings is not None else get_settings()


def get_key_management_provider(
    settings: Annotated[Settings, Depends(_get_app_settings)],
) -> KeyManagementProvider:
    """Resolve configured Ed25519 KeyManagementProvider (or fail-closed unconfigured)."""
    if settings.S5_ED25519_PRIVATE_KEY_PEM:
        return EnvEd25519KeyProvider(
            active_key_id=settings.S5_ED25519_KEY_ID,
            private_key_pem=settings.S5_ED25519_PRIVATE_KEY_PEM,
            trusted_public_keys_json=settings.S5_ED25519_TRUSTED_PUBLIC_KEYS_JSON,
        )
    return UnconfiguredEd25519KeyProvider()


def _to_token_metadata(rec: AuthorizationTokenRecord) -> AuthorizationTokenMetadataResponse:
    return AuthorizationTokenMetadataResponse(
        authorization_id=rec.id,
        tenant_id=rec.tenant_id,
        decision_id=rec.decision_id,
        approval_id=rec.approval_id,
        vendor_id=rec.vendor_id,
        actor_id=rec.actor_id,
        action_type=rec.action_type,
        resource_type=rec.resource_type,
        resource_id=rec.resource_id,
        payload_hash=rec.payload_hash,
        context_hash=rec.context_hash,
        key_id=rec.key_id,
        status=cast(TokenStatus, rec.status),
        issued_at=rec.issued_at,
        expires_at=rec.expires_at,
        redeemed_at=rec.redeemed_at,
        redeemed_by_actor_id=rec.redeemed_by_actor_id,
    )


@authorizations_router.post(
    "/tokens",
    response_model=TokenIssueResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Issue a short-lived, single-use Ed25519 authorization token",
)
def issue_authorization_token(
    payload: TokenIssueRequest,
    context: Annotated[AuthenticatedContext, Depends(get_authenticated_context)],
    session: Annotated[Session, Depends(get_db_session)],
    key_provider: Annotated[KeyManagementProvider, Depends(get_key_management_provider)],
    settings: Annotated[Settings, Depends(_get_app_settings)],
) -> TokenIssueResponse:
    service = AuthorizationTokenService(
        session=session,
        context=context,
        key_provider=key_provider,
        default_ttl_seconds=settings.S5_AUTHZ_TOKEN_TTL_SECONDS,
    )
    try:
        record, signed_token = service.issue_token(
            decision_id=payload.decision_id,
            approval_id=payload.approval_id,
            ttl_seconds=payload.ttl_seconds,
        )
    except AuthorizationTokenError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return TokenIssueResponse(signed_token=signed_token, token=_to_token_metadata(record))


@authorizations_router.post(
    "/tokens/verify",
    response_model=TokenVerificationResponse,
    status_code=status.HTTP_200_OK,
    summary="Verify an Ed25519 authorization token without consuming it",
)
def verify_authorization_token(
    payload: TokenVerifyOrRedeemRequest,
    context: Annotated[AuthenticatedContext, Depends(get_authenticated_context)],
    session: Annotated[Session, Depends(get_db_session)],
    key_provider: Annotated[KeyManagementProvider, Depends(get_key_management_provider)],
    settings: Annotated[Settings, Depends(_get_app_settings)],
) -> TokenVerificationResponse:
    service = AuthorizationTokenService(
        session=session,
        context=context,
        key_provider=key_provider,
        default_ttl_seconds=settings.S5_AUTHZ_TOKEN_TTL_SECONDS,
    )
    try:
        record = service.verify_token(
            signed_token=payload.signed_token,
            expected_actor_id=payload.expected_actor_id,
            expected_action_type=payload.expected_action_type,
            expected_vendor_id=payload.expected_vendor_id,
            expected_resource_type=payload.expected_resource_type,
            expected_resource_id=payload.expected_resource_id,
            expected_payload=payload.expected_payload,
        )
    except AuthorizationTokenError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return TokenVerificationResponse(valid=True, token=_to_token_metadata(record))


@authorizations_router.post(
    "/tokens/redeem",
    response_model=TokenVerificationResponse,
    status_code=status.HTTP_200_OK,
    summary="Atomically verify and redeem a single-use Ed25519 authorization token",
)
def redeem_authorization_token(
    payload: TokenVerifyOrRedeemRequest,
    context: Annotated[AuthenticatedContext, Depends(get_authenticated_context)],
    session: Annotated[Session, Depends(get_db_session)],
    key_provider: Annotated[KeyManagementProvider, Depends(get_key_management_provider)],
    settings: Annotated[Settings, Depends(_get_app_settings)],
) -> TokenVerificationResponse:
    service = AuthorizationTokenService(
        session=session,
        context=context,
        key_provider=key_provider,
        default_ttl_seconds=settings.S5_AUTHZ_TOKEN_TTL_SECONDS,
    )
    try:
        record = service.redeem_token(
            signed_token=payload.signed_token,
            expected_actor_id=payload.expected_actor_id,
            expected_action_type=payload.expected_action_type,
            expected_vendor_id=payload.expected_vendor_id,
            expected_resource_type=payload.expected_resource_type,
            expected_resource_id=payload.expected_resource_id,
            expected_payload=payload.expected_payload,
        )
    except AuthorizationTokenError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return TokenVerificationResponse(valid=True, token=_to_token_metadata(record))


@authorizations_router.get(
    "/tokens/{authorization_id}",
    response_model=AuthorizationTokenMetadataResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve non-sensitive metadata and redemption status for an authorization token",
)
def get_authorization_token_metadata(
    authorization_id: UUID,
    context: Annotated[AuthenticatedContext, Depends(get_authenticated_context)],
    session: Annotated[Session, Depends(get_db_session)],
    key_provider: Annotated[KeyManagementProvider, Depends(get_key_management_provider)],
    settings: Annotated[Settings, Depends(_get_app_settings)],
) -> AuthorizationTokenMetadataResponse:
    service = AuthorizationTokenService(
        session=session,
        context=context,
        key_provider=key_provider,
        default_ttl_seconds=settings.S5_AUTHZ_TOKEN_TTL_SECONDS,
    )
    try:
        record = service.get_token_metadata(authorization_id)
    except AuthorizationTokenError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return _to_token_metadata(record)


@authorizations_router.get(
    "/keys",
    response_model=SigningKeyListResponse,
    status_code=status.HTTP_200_OK,
    summary="List trusted Ed25519 public signing-key metadata (never private keys)",
)
def list_signing_keys(
    context: Annotated[AuthenticatedContext, Depends(get_authenticated_context)],
    key_provider: Annotated[KeyManagementProvider, Depends(get_key_management_provider)],
) -> SigningKeyListResponse:
    _ = context
    keys = [
        SigningKeyMetadataResponse(
            key_id=k.key_id,
            algorithm=k.algorithm,
            public_key_pem=k.public_key_pem,
            key_status=k.key_status,
        )
        for k in key_provider.list_public_keys()
    ]
    return SigningKeyListResponse(keys=keys)
