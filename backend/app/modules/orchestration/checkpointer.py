"""PostgreSQL-backed LangGraph BaseCheckpointSaver strictly scoped by tenant."""

from __future__ import annotations

import json
from collections.abc import Iterator, Sequence
from typing import Any
from uuid import UUID

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import (
    BaseCheckpointSaver,
    ChannelVersions,
    Checkpoint,
    CheckpointMetadata,
    CheckpointTuple,
)
from sqlalchemy import Connection, Engine, select
from sqlalchemy.orm import Session

from app.database.models.workflow import WorkflowCheckpointRecord
from app.modules.orchestration.agents import sanitize_workflow_payload


class PostgresWorkflowCheckpointSaver(BaseCheckpointSaver[str]):
    """Persists LangGraph checkpoints into `workflow_checkpoints` scoped by tenant_id."""

    def __init__(self, *, bind: Engine | Connection, tenant_id: UUID, workflow_id: UUID) -> None:
        super().__init__()
        self._bind = bind
        self._tenant_id = tenant_id
        self._workflow_id = workflow_id

    @staticmethod
    def _extract_thread_and_ns(config: RunnableConfig) -> tuple[str, str, str | None]:
        configurable = config.get("configurable", {})
        thread_id = str(configurable.get("thread_id", ""))
        checkpoint_ns = str(configurable.get("checkpoint_ns", ""))
        raw_cp_id = configurable.get("checkpoint_id")
        checkpoint_id = str(raw_cp_id) if raw_cp_id else None
        return thread_id, checkpoint_ns, checkpoint_id

    def _to_tuple(self, rec: WorkflowCheckpointRecord) -> CheckpointTuple:
        config: RunnableConfig = {
            "configurable": {
                "thread_id": rec.thread_id,
                "checkpoint_ns": rec.checkpoint_ns,
                "checkpoint_id": rec.checkpoint_id,
            }
        }
        parent_config: RunnableConfig | None = (
            {
                "configurable": {
                    "thread_id": rec.thread_id,
                    "checkpoint_ns": rec.checkpoint_ns,
                    "checkpoint_id": rec.parent_checkpoint_id,
                }
            }
            if rec.parent_checkpoint_id
            else None
        )
        checkpoint: Checkpoint = rec.checkpoint_json  # type: ignore[assignment]
        metadata: CheckpointMetadata = rec.metadata_json  # type: ignore[assignment]
        pending_writes = [
            (
                str(w.get("task_id", "")),
                str(w.get("channel", "")),
                w.get("value"),
            )
            for w in rec.writes_json
        ]
        return CheckpointTuple(
            config=config,
            checkpoint=checkpoint,
            metadata=metadata,
            parent_config=parent_config,
            pending_writes=pending_writes,
        )

    def get_tuple(self, config: RunnableConfig) -> CheckpointTuple | None:
        thread_id, checkpoint_ns, checkpoint_id = self._extract_thread_and_ns(config)
        stmt = select(WorkflowCheckpointRecord).where(
            WorkflowCheckpointRecord.tenant_id == self._tenant_id,
            WorkflowCheckpointRecord.workflow_id == self._workflow_id,
            WorkflowCheckpointRecord.thread_id == thread_id,
            WorkflowCheckpointRecord.checkpoint_ns == checkpoint_ns,
        )
        if checkpoint_id is not None:
            stmt = stmt.where(WorkflowCheckpointRecord.checkpoint_id == checkpoint_id)
        else:
            stmt = stmt.order_by(WorkflowCheckpointRecord.created_at.desc()).limit(1)

        with Session(self._bind) as cp_session:
            rec = cp_session.execute(stmt).scalar_one_or_none()
            return self._to_tuple(rec) if rec is not None else None

    def put(
        self,
        config: RunnableConfig,
        checkpoint: Checkpoint,
        metadata: CheckpointMetadata,
        new_versions: ChannelVersions,
    ) -> RunnableConfig:
        _ = new_versions
        thread_id, checkpoint_ns, parent_cp_id = self._extract_thread_and_ns(config)
        cp_id = str(checkpoint["id"])
        sanitized_cp = sanitize_workflow_payload(json.loads(json.dumps(checkpoint, default=str)))
        sanitized_meta = sanitize_workflow_payload(json.loads(json.dumps(metadata, default=str)))

        with Session(self._bind) as cp_session:
            existing = cp_session.execute(
                select(WorkflowCheckpointRecord).where(
                    WorkflowCheckpointRecord.tenant_id == self._tenant_id,
                    WorkflowCheckpointRecord.thread_id == thread_id,
                    WorkflowCheckpointRecord.checkpoint_ns == checkpoint_ns,
                    WorkflowCheckpointRecord.checkpoint_id == cp_id,
                )
            ).scalar_one_or_none()
            if existing is None:
                rec = WorkflowCheckpointRecord(
                    tenant_id=self._tenant_id,
                    workflow_id=self._workflow_id,
                    thread_id=thread_id,
                    checkpoint_ns=checkpoint_ns,
                    checkpoint_id=cp_id,
                    parent_checkpoint_id=parent_cp_id,
                    checkpoint_json=sanitized_cp,
                    metadata_json=sanitized_meta,
                    writes_json=[],
                )
                cp_session.add(rec)
            else:
                existing.checkpoint_json = sanitized_cp
                existing.metadata_json = sanitized_meta
            cp_session.commit()

        return {
            "configurable": {
                "thread_id": thread_id,
                "checkpoint_ns": checkpoint_ns,
                "checkpoint_id": cp_id,
            }
        }

    def put_writes(
        self,
        config: RunnableConfig,
        writes: Sequence[tuple[str, Any]],
        task_id: str,
        task_path: str = "",
    ) -> None:
        _ = task_path
        thread_id, checkpoint_ns, cp_id = self._extract_thread_and_ns(config)
        if cp_id is None:
            return
        with Session(self._bind) as cp_session:
            rec = cp_session.execute(
                select(WorkflowCheckpointRecord).where(
                    WorkflowCheckpointRecord.tenant_id == self._tenant_id,
                    WorkflowCheckpointRecord.thread_id == thread_id,
                    WorkflowCheckpointRecord.checkpoint_ns == checkpoint_ns,
                    WorkflowCheckpointRecord.checkpoint_id == cp_id,
                )
            ).scalar_one_or_none()
            if rec is None:
                return
            serialized_writes = [
                {
                    "task_id": task_id,
                    "channel": channel,
                    "value": sanitize_workflow_payload(json.loads(json.dumps(val, default=str))),
                }
                for channel, val in writes
            ]
            rec.writes_json = [*rec.writes_json, *serialized_writes]
            cp_session.commit()

    def list(
        self,
        config: RunnableConfig | None,
        *,
        filter: dict[str, Any] | None = None,
        before: RunnableConfig | None = None,
        limit: int | None = None,
    ) -> Iterator[CheckpointTuple]:
        _ = filter
        _ = before
        stmt = select(WorkflowCheckpointRecord).where(
            WorkflowCheckpointRecord.tenant_id == self._tenant_id,
            WorkflowCheckpointRecord.workflow_id == self._workflow_id,
        )
        if config is not None:
            thread_id, checkpoint_ns, _ = self._extract_thread_and_ns(config)
            if thread_id:
                stmt = stmt.where(WorkflowCheckpointRecord.thread_id == thread_id)
            stmt = stmt.where(WorkflowCheckpointRecord.checkpoint_ns == checkpoint_ns)
        stmt = stmt.order_by(WorkflowCheckpointRecord.created_at.desc())
        if limit is not None:
            stmt = stmt.limit(limit)

        with Session(self._bind) as cp_session:
            rows = cp_session.execute(stmt).scalars().all()
            for row in rows:
                yield self._to_tuple(row)
