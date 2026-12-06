"""Top-level API router registration."""

from fastapi import APIRouter

from app.api.approvals import approvals_router
from app.api.audit import audit_router
from app.api.auth import auth_router
from app.api.authorizations import authorizations_router
from app.api.decisions import decisions_router
from app.api.documents import documents_router
from app.api.executions import executions_router
from app.api.health import health_router
from app.api.obligations import obligations_router
from app.api.policies import policies_router
from app.api.reconciliation import reconciliation_router
from app.api.spend import spend_router
from app.api.usage import usage_router
from app.api.vendors import vendors_router
from app.api.workflows import workflows_router


def build_root_router(api_v1_prefix: str) -> APIRouter:
    """Create the root router with health checks and versioned v1 namespace."""
    root_router = APIRouter()
    root_router.include_router(health_router)

    v1_router = APIRouter(prefix=api_v1_prefix)
    v1_router.include_router(auth_router)
    v1_router.include_router(documents_router)
    v1_router.include_router(obligations_router)
    v1_router.include_router(decisions_router)
    v1_router.include_router(policies_router)
    v1_router.include_router(approvals_router)
    v1_router.include_router(authorizations_router)
    v1_router.include_router(executions_router)
    v1_router.include_router(audit_router)
    v1_router.include_router(vendors_router)
    v1_router.include_router(spend_router)
    v1_router.include_router(usage_router)
    v1_router.include_router(reconciliation_router)
    v1_router.include_router(workflows_router)
    root_router.include_router(v1_router)

    return root_router
