"""Top-level API router registration."""

from fastapi import APIRouter

from app.api.health import health_router


def build_root_router(api_v1_prefix: str) -> APIRouter:
    """Create the root router with health checks and versioned v1 namespace."""
    root_router = APIRouter()
    root_router.include_router(health_router)

    v1_router = APIRouter(prefix=api_v1_prefix)
    # Domain routers will be registered here as modules are implemented in Phase 1+.
    root_router.include_router(v1_router)

    return root_router
