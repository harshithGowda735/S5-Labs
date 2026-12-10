"""Centralized application configuration via Pydantic Settings."""

from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=True,
    )

    APP_NAME: str = Field(default="S5 Financial Control Platform", min_length=1)
    APP_ENV: Literal["development", "test", "staging", "production"] = "development"
    APP_VERSION: str = Field(default="0.1.0", min_length=1)
    API_V1_PREFIX: str = Field(default="/api/v1", min_length=1)
    CORS_ALLOW_ORIGINS: list[str] = Field(
        default_factory=lambda: ["http://localhost:5173", "http://127.0.0.1:5173"]
    )
    LOG_LEVEL: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    DATABASE_URL: str = Field(
        default="postgresql+psycopg://s5_user:s5_dev_password@localhost:5432/s5_dev",
        min_length=1,
    )
    DATABASE_POOL_SIZE: int = Field(default=10, ge=1, le=100)
    DATABASE_MAX_OVERFLOW: int = Field(default=20, ge=0, le=100)
    DB_READINESS_TIMEOUT_SECONDS: float = Field(default=2.0, gt=0.0, le=30.0)

    # JWT Access-Token Validation (signature verification only; no IdP implemented in P1-003)
    JWT_SECRET_KEY: str | None = Field(default=None)
    JWT_ISSUER: str = Field(default="s5-auth", min_length=1)
    JWT_AUDIENCE: str = Field(default="s5-api", min_length=1)
    JWT_ALLOWED_ALGORITHMS: list[str] = Field(default_factory=lambda: ["HS256"])
    JWT_ACCESS_TOKEN_TTL_SECONDS: int = Field(default=900, ge=60, le=86400)
    REFRESH_TOKEN_TTL_SECONDS: int = Field(default=60 * 60 * 24 * 14, ge=300, le=60 * 60 * 24 * 90)
    AUTH_COOKIE_SECURE: bool = Field(default=False)
    AUTH_COOKIE_SAMESITE: Literal["lax", "strict", "none"] = "lax"
    AUTH_MAX_FAILED_ATTEMPTS: int = Field(default=5, ge=1, le=20)
    AUTH_LOCKOUT_SECONDS: int = Field(default=900, ge=60, le=86400)
    AUTH_RATE_LIMIT_MAX_ATTEMPTS: int = Field(default=20, ge=1, le=200)
    AUTH_RATE_LIMIT_WINDOW_SECONDS: int = Field(default=300, ge=10, le=3600)

    # Document Storage & Upload Validation (Phase 2)
    S5_DOCUMENT_STORAGE_BACKEND: Literal["local"] = "local"
    S5_DOCUMENT_STORAGE_PATH: str = Field(default="./var/documents", min_length=1)
    S5_MAX_UPLOAD_SIZE_MB: int = Field(default=25, ge=1, le=200)

    # PDF Structural Extraction & Quality Thresholds (P2-002)
    S5_MAX_PDF_PAGES: int = Field(default=500, ge=1, le=5000)
    S5_MAX_PAGE_TEXT_CHARS: int = Field(default=200_000, ge=1000, le=5_000_000)
    S5_PDF_MIN_MEANINGFUL_CHARS: int = Field(default=50, ge=1, le=10_000)
    S5_PDF_MAX_GARBLED_RATIO: float = Field(default=0.05, ge=0.0, le=1.0)
    S5_PDF_IMAGE_COVERAGE_THRESHOLD: float = Field(default=0.70, ge=0.0, le=1.0)

    # Conditional OCR Settings (P2-003)
    S5_OCR_ENABLED: bool = Field(default=True)
    S5_OCR_RENDER_DPI: int = Field(default=200, ge=72, le=400)
    S5_OCR_TIMEOUT_SECONDS: float = Field(default=15.0, gt=0.5, le=120.0)
    S5_OCR_MIN_CONFIDENCE: float = Field(default=0.70, ge=0.0, le=1.0)
    S5_EXTRACTION_LEASE_SECONDS: float = Field(default=300.0, gt=1.0, le=3600.0)

    # Contract Intelligence & LLM Provider Settings (P2-004)
    S5_LLM_PROVIDER: Literal["disabled", "openai_compatible", "mock"] = "disabled"
    S5_LLM_MODEL: str = Field(default="gpt-4o-mini", min_length=1)
    S5_LLM_BASE_URL: str = Field(default="https://api.openai.com/v1", min_length=1)
    S5_LLM_API_KEY: str | None = Field(default=None)
    S5_LLM_TIMEOUT_SECONDS: float = Field(default=30.0, gt=1.0, le=120.0)
    S5_LLM_MAX_RESPONSE_BYTES: int = Field(default=1_048_576, ge=1024, le=10_485_760)
    S5_OBLIGATION_MIN_CONFIDENCE: float = Field(default=0.80, ge=0.0, le=1.0)
    S5_OBLIGATION_LEASE_SECONDS: float = Field(default=120.0, gt=1.0, le=3600.0)

    # Cryptographic Authorization Settings (Phase 7)
    S5_ED25519_KEY_ID: str = Field(default="s5-dev-ed25519-1", min_length=1)
    S5_ED25519_PRIVATE_KEY_PEM: str | None = Field(default=None)
    S5_ED25519_TRUSTED_PUBLIC_KEYS_JSON: str | None = Field(default=None)
    S5_AUTHZ_TOKEN_TTL_SECONDS: int = Field(default=120, ge=5, le=900)

    @field_validator("JWT_ALLOWED_ALGORITHMS")
    @classmethod
    def validate_jwt_algorithms(cls, value: list[str]) -> list[str]:
        """Reject empty allowlists or insecure 'none' algorithm."""
        if not value:
            raise ValueError("JWT_ALLOWED_ALGORITHMS must not be empty")
        if any(alg.lower() == "none" for alg in value):
            raise ValueError("JWT algorithm 'none' is strictly prohibited")
        return value

    @field_validator("API_V1_PREFIX")
    @classmethod
    def validate_api_prefix(cls, value: str) -> str:
        """Ensure API prefix starts with a leading slash and has no trailing slash."""
        if not value.startswith("/"):
            raise ValueError("API_V1_PREFIX must start with '/'")
        return value.rstrip("/") or "/"

    @field_validator("DATABASE_URL")
    @classmethod
    def validate_database_url(cls, value: str) -> str:
        """Ensure DATABASE_URL uses a supported SQLAlchemy PostgreSQL or SQLite scheme."""
        allowed_prefixes = (
            "postgresql://",
            "postgresql+psycopg://",
            "postgresql+asyncpg://",
            "sqlite://",
            "sqlite+aiosqlite://",
        )
        if not value.startswith(allowed_prefixes):
            raise ValueError(
                "DATABASE_URL must start with a valid postgresql or sqlite SQLAlchemy URL scheme"
            )
        return value


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
