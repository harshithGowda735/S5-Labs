# S5 Deployment & Local Development Guide

> **Status:** Docker infrastructure (`docker-compose.yml`, `backend/Dockerfile`, `frontend/Dockerfile`, `.dockerignore`, `.env.example`) is defined in Phase 0. Backend (`backend/app/`) and Frontend (`frontend/src/`) application code will be added in **Phase 1** and **Phase 9**.

---

## 1. Deployment Philosophy

S5 is deployed as a **modular monolith** using **Docker** and **Docker Compose**:
1. **PostgreSQL (`postgres`)**: Primary persistence layer with named volume `s5_postgres_data` and `pg_isready` health check.
2. **Backend (`backend`)**: Python 3.12+ / FastAPI + SQLAlchemy + Alembic, waiting on `postgres` (`service_healthy`). Agent orchestration runs inside the backend initially; a separate worker container is only added later if background execution throughput requires it (sharing the same `backend` codebase with zero duplicated business logic).
3. **Frontend (`frontend`)**: React + TypeScript + Vite, waiting on `backend` (`service_healthy`).

No Kubernetes, Kafka, or Redis is used in the MVP.

---

## 2. Local Development with Docker Compose (Phase 1+)

### 2.1 Initial Setup
```bash
cp .env.example .env
```
Review `.env` and replace placeholder dev secrets (`S5_AUTH_SIGNING_PRIVATE_KEY`, `S5_JWT_SECRET`) if needed.

### 2.2 Start Services
```bash
# Start PostgreSQL only (useful during early Phase 1 backend scaffolding)
docker compose up -d postgres

# Build and start the full stack (once Phase 1 backend & Phase 9 frontend exist)
docker compose up --build -d
```

### 2.3 Database Initialization & Alembic Migrations
Once `backend/alembic/` is initialized in Phase 1 (`P1-002`):
```bash
# Apply all migrations
docker compose exec backend alembic upgrade head

# Create a new migration after SQLAlchemy model changes
docker compose exec backend alembic revision --autogenerate -m "describe_change"
```

### 2.4 Health Checks & Logs
```bash
docker compose ps
docker compose logs -f backend
curl http://localhost:8000/health/live
curl http://localhost:8000/health/ready
```

### 2.5 Stop & Reset
```bash
# Stop containers while preserving PostgreSQL data volume
docker compose down

# Stop containers AND wipe PostgreSQL volume (destructive!)
docker compose down -v
```

---

## 3. Production Hardening Checklist (Pre-Release)

- [ ] `S5_EXECUTION_MODE` explicitly configured and audited.
- [ ] `S5_AUTH_SIGNING_PRIVATE_KEY` loaded from KMS/secret manager, never `.env` files on disk.
- [ ] PostgreSQL TLS enabled + automated backups.
- [ ] Structured JSON logging enabled with secret redaction.
- [ ] Health checks (`/health/live`, `/health/ready`) wired to orchestrator/load balancer.
