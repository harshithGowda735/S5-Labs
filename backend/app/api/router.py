"""Top-level API router registration."""

from fastapi import APIRouter

from app.api.auth import auth_router
from app.api.documents import documents_router
from app.api.health import health_router
from app.api.obligations import obligations_router


def build_root_router(api_v1_prefix: str) -> APIRouter:
    """Create the root router with health checks and versioned v1 namespace."""
    root_router = APIRouter()
    root_router.include_router(health_router)

    v1_router = APIRouter(prefix=api_v1_prefix)
    v1_router.include_router(auth_router)
    v1_router.include_router(documents_router)
    v1_router.include_router(obligations_router)
    # Additional domain routers will be registered here as modules are implemented.
    root_router.include_router(v1_router)

    return root_router
