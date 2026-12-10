"""Central SQLAlchemy model registry for Alembic metadata discovery."""

from app.database.base import Base
from app.database.models.agent import Agent
from app.database.models.approval import ApprovalEvent, ApprovalRequest
from app.database.models.audit import AuditEvent
from app.database.models.auth import RevokedAccessToken, UserCredential, UserSession
from app.database.models.authorization_token import (
    AuthorizationTokenRecord,
    SigningKeyRecord,
)
from app.database.models.document import Document, DocumentPage, ExtractionJob
from app.database.models.execution import ExecutionEvent, ExecutionRecord, VerificationRecord
from app.database.models.obligation import ContractObligation, ObligationExtractionRun
from app.database.models.policy import Policy, PolicyDecision, PolicyVersion
from app.database.models.spend import SpendImportBatch, SpendRecord
from app.database.models.tenant import Tenant
from app.database.models.usage import UsageImportBatch, UsageSnapshot
from app.database.models.user import User
from app.database.models.vendor import Vendor
from app.database.models.workflow import (
    AgentTaskRecord,
    WorkflowCheckpointRecord,
    WorkflowRecord,
)

__all__ = [
    "Agent",
    "AgentTaskRecord",
    "ApprovalEvent",
    "ApprovalRequest",
    "AuditEvent",
    "AuthorizationTokenRecord",
    "Base",
    "SigningKeyRecord",
    "ContractObligation",
    "Document",
    "DocumentPage",
    "ExecutionEvent",
    "ExecutionRecord",
    "ExtractionJob",
    "ObligationExtractionRun",
    "Policy",
    "PolicyDecision",
    "PolicyVersion",
    "RevokedAccessToken",
    "SpendImportBatch",
    "SpendRecord",
    "Tenant",
    "UsageImportBatch",
    "UsageSnapshot",
    "User",
    "UserCredential",
    "UserSession",
    "Vendor",
    "VerificationRecord",
    "WorkflowCheckpointRecord",
    "WorkflowRecord",
]
