"""Phase 12 authentication, credential management, and session rotation module."""

from app.modules.auth.service import (
    AccountDisabledError,
    AccountLockedError,
    AuthError,
    AuthService,
    InvalidCredentialsError,
    InvalidRefreshTokenError,
    LoginRateLimiter,
    LoginResult,
    RateLimitExceededError,
    RefreshTokenReuseError,
    SessionNotFoundError,
    UserAlreadyExistsError,
    WeakPasswordError,
)

__all__ = [
    "AccountDisabledError",
    "AccountLockedError",
    "AuthError",
    "AuthService",
    "InvalidCredentialsError",
    "InvalidRefreshTokenError",
    "LoginRateLimiter",
    "LoginResult",
    "RateLimitExceededError",
    "RefreshTokenReuseError",
    "SessionNotFoundError",
    "UserAlreadyExistsError",
    "WeakPasswordError",
]
