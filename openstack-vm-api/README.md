# OpenStack VM Lifecycle API

A production-grade REST API for managing OpenStack virtual machine lifecycle operations, built with **FastAPI** and **openstacksdk**. This is a working prototype demonstrating Python API design, DevOps practices, and software engineering fundamentals.

---

## Table of Contents

- [Features](#features)
- [Quick Start](#quick-start)
- [API Reference](#api-reference)
- [Architecture](#architecture)
- [Development Guide](#development-guide)
- [Testing](#testing)
- [Docker & Deployment](#docker--deployment)
- [Configuration](#configuration)
- [Security](#security)
- [Design Decisions](#design-decisions)
- [Roadmap](#roadmap)

---

## Features

| Category | Capability |
|----------|-----------|
| **VM CRUD** | List (paginated + filtered), Create, Get detail, Delete |
| **Power** | Start, Stop, Reboot (soft/hard) |
| **Resize** | Initiate → Confirm → Revert workflow |
| **Snapshot** | Create Glance image snapshot from running VM |
| **Console** | Retrieve noVNC / SPICE browser console URL |
| **Metadata** | Merge/update key-value tags on any VM |
| **Reference** | List flavors, list images |
| **Observability** | Structured JSON logs, request IDs, health + readiness endpoints |
| **Security** | API key auth, typed error responses, non-root Docker |
| **DX** | Auto-generated Swagger UI, ReDoc, Postman collection, Makefile |

---

## Quick Start

### Option A — Local Python (fastest)

```bash
# 1. Clone
git clone https://github.com/your-org/openstack-vm-api.git
cd openstack-vm-api

# 2. Create virtual environment
python3 -m venv .venv && source .venv/bin/activate

# 3. Install dependencies
pip install -r requirements.txt

# 4. Configure
cp .env.example .env
# Edit .env with your OpenStack credentials

# 5. Run
uvicorn app.main:app --reload --port 8000
```

Visit **http://localhost:8000/docs** for the interactive Swagger UI.

### Option B — Docker

```bash
cp .env.example .env    # edit with your OpenStack creds
docker build -t vm-api .
docker run -p 8000:8000 --env-file .env vm-api
```

### Option C — Docker Compose (with observability)

```bash
# API only
docker compose up -d api

# API + Prometheus + Grafana
docker compose --profile observability up -d
```

---

## API Reference

### Base URL
```
http://localhost:8000/api/v1
```

### Authentication
All endpoints (except `/health*`) require the `X-API-Key` header:
```bash
curl -H "X-API-Key: your-api-key" http://localhost:8000/api/v1/vms
```

### Endpoints

#### VM Lifecycle

| Method | Path | Description | Response |
|--------|------|-------------|----------|
| `GET` | `/vms` | List VMs (paginated) | `200 PaginatedVMs` |
| `POST` | `/vms` | Create a VM | `201 VMDetail` |
| `GET` | `/vms/{id}` | Get VM details | `200 VMDetail` |
| `DELETE` | `/vms/{id}` | Delete a VM | `202 ActionResponse` |
| `POST` | `/vms/{id}/start` | Start a stopped VM | `202 ActionResponse` |
| `POST` | `/vms/{id}/stop` | Stop a running VM | `202 ActionResponse` |
| `POST` | `/vms/{id}/reboot` | Reboot (SOFT/HARD) | `202 ActionResponse` |
| `POST` | `/vms/{id}/resize` | Initiate flavor resize | `202 ActionResponse` |
| `POST` | `/vms/{id}/resize/confirm` | Confirm resize | `202 ActionResponse` |
| `POST` | `/vms/{id}/resize/revert` | Revert resize | `202 ActionResponse` |
| `POST` | `/vms/{id}/snapshot` | Create image snapshot | `202 SnapshotResponse` |
| `POST` | `/vms/{id}/console` | Get console URL | `200 ConsoleResponse` |
| `PATCH` | `/vms/{id}/metadata` | Update metadata tags | `200 VMDetail` |

#### Reference Data

| Method | Path | Description |
|--------|------|-------------|
| `GET` | `/flavors` | List Nova flavors |
| `GET` | `/images` | List Glance images |

#### Health

| Method | Path | Description | Auth? |
|--------|------|-------------|-------|
| `GET` | `/health` | Liveness probe | No |
| `GET` | `/health/ready` | Readiness probe | No |

---

### Example: Create a VM

```bash
curl -X POST http://localhost:8000/api/v1/vms \
  -H "X-API-Key: dev-key-change-me-in-production" \
  -H "Content-Type: application/json" \
  -d '{
    "name": "web-server-01",
    "flavor_id": "m1.small",
    "image_id": "7a3f8b2c-1234-5678-abcd-ef0123456789",
    "network_id": "a1b2c3d4-5678-90ab-cdef-1234567890ab",
    "key_name": "my-keypair",
    "security_groups": ["default", "web-sg"],
    "metadata": {"env": "staging", "team": "platform"}
  }'
```

**Response `201`:**
```json
{
  "id": "550e8400-e29b-41d4-a716-446655440000",
  "name": "web-server-01",
  "status": "ACTIVE",
  "flavor_id": "m1.small",
  "image_id": "7a3f8b2c-...",
  "created_at": "2024-01-15T10:30:00Z",
  "addresses": [
    {
      "network": "public",
      "ip_address": "192.168.1.42",
      "ip_version": 4
    }
  ],
  "metadata": {"env": "staging", "team": "platform"},
  "key_name": "my-keypair",
  "availability_zone": "nova",
  "security_groups": ["default", "web-sg"]
}
```

### Example: Resize Workflow

```bash
# 1. Initiate
curl -X POST .../vms/550e8400.../resize \
  -d '{"flavor_id": "m1.large"}'
# → 202, VM enters VERIFY_RESIZE state

# 2. Confirm (commit the resize)
curl -X POST .../vms/550e8400.../resize/confirm
# → 202, VM becomes ACTIVE with new flavor

# OR: Revert (roll back)
curl -X POST .../vms/550e8400.../resize/revert
```

### Error Envelope

All errors share a consistent shape:
```json
{
  "error": {
    "code": "VM_NOT_FOUND",
    "message": "VM 'abc-123' not found",
    "detail": {"vm_id": "abc-123"}
  }
}
```

| HTTP | Code | Trigger |
|------|------|---------|
| 401 | `MISSING_API_KEY` | No `X-API-Key` header |
| 401 | `INVALID_API_KEY` | Key not in allowed list |
| 404 | `VM_NOT_FOUND` | VM ID doesn't exist |
| 409 | `INVALID_STATE_TRANSITION` | e.g. start an ACTIVE VM |
| 409 | `QUOTA_EXCEEDED` | Compute quota hit |
| 422 | `VALIDATION_ERROR` | Bad request body |
| 503 | `OPENSTACK_UNAVAILABLE` | Cannot reach OpenStack |

---

## Architecture

```
┌─────────────────────────────────────────────┐
│          FastAPI Application                 │
│                                             │
│  Auth MW → Router → VMService → OpenStack   │
│                                             │
│  Structured Logging (structlog/JSON)         │
│  Typed Exceptions → Consistent Error JSON   │
└─────────────────────────────────────────────┘
```

See [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) for full design write-up including all key decisions and trade-offs.

---

## Development Guide

### Project Layout

```
openstack-vm-api/
├── app/
│   ├── main.py               # App factory, middleware, exception handlers
│   ├── config.py             # Pydantic settings (env vars)
│   ├── dependencies.py       # FastAPI DI helpers
│   ├── routers/
│   │   ├── vms.py            # VM lifecycle endpoints
│   │   ├── catalog.py        # Flavors + images
│   │   └── health.py         # /health, /health/ready
│   ├── services/
│   │   └── openstack_service.py  # All SDK calls, business logic
│   ├── models/
│   │   └── schemas.py        # Pydantic request/response models
│   ├── middleware/
│   │   └── auth.py           # API key validation dependency
│   └── utils/
│       ├── exceptions.py     # Typed exception hierarchy
│       └── logging.py        # structlog configuration
├── tests/
│   ├── conftest.py           # MockVMService + fixtures
│   └── test_vms.py           # Endpoint test suite
├── docs/
│   ├── ARCHITECTURE.md       # Design decisions
│   ├── ROADMAP.md            # Backlog + sprint plan
│   └── postman_collection.json
├── .github/workflows/ci.yml  # GitHub Actions CI/CD
├── Dockerfile                # Multi-stage build
├── docker-compose.yml
├── Makefile
├── pyproject.toml            # pytest config + coverage
└── requirements.txt
```

### Developer Workflow

```bash
make install        # install deps
make dev            # run with hot reload
make test           # pytest + coverage
make lint           # ruff linter
make format         # ruff auto-format
make qa             # lint + typecheck + test
```

---

## Testing

The test suite uses **pytest** with a `MockVMService` that replaces the real OpenStack service via FastAPI's dependency injection — no live OpenStack cluster required.

```bash
# Run all tests with coverage report
pytest

# Fast run (no coverage)
pytest --no-cov -q

# Run a specific test class
pytest tests/test_vms.py::TestPowerActions -v
```

**Coverage targets**: ≥80% (enforced by `--cov-fail-under=80` in CI).

### Testing Philosophy

- **Unit tests**: Every endpoint tested in isolation with `MockVMService`
- **Auth tests**: Missing key → 401, invalid key → 401, valid key → passes
- **Validation tests**: Invalid payloads return 422 with field-level errors
- **Error path tests**: Non-existent VM → 404 with typed error code
- **State machine tests**: Invalid state transitions → 409

---

## Docker & Deployment

### Build

```bash
docker build -t vm-api:latest .
```

The Dockerfile uses a **two-stage build**:
1. `builder`: installs all Python dependencies
2. `runtime`: copies only the installed packages; no build tools, non-root user

### Kubernetes (example manifests)

```yaml
# Deployment snippet
containers:
  - name: vm-api
    image: ghcr.io/your-org/vm-api:latest
    ports:
      - containerPort: 8000
    livenessProbe:
      httpGet:
        path: /health
        port: 8000
      initialDelaySeconds: 15
    readinessProbe:
      httpGet:
        path: /health/ready
        port: 8000
      initialDelaySeconds: 10
    envFrom:
      - secretRef:
          name: vm-api-secrets
```

### CI/CD Pipeline

GitHub Actions pipeline (`.github/workflows/ci.yml`):

```
Push/PR
  │
  ├─ lint        (ruff + mypy)
  ├─ test        (pytest + coverage)
  ├─ docker      (build + smoke test)
  └─ publish     (push to GHCR, main branch only)
```

---

## Configuration

All configuration is via environment variables (12-Factor App). Copy `.env.example` to `.env`:

| Variable | Default | Description |
|----------|---------|-------------|
| `ENVIRONMENT` | `development` | `development`/`staging`/`production` |
| `API_KEYS` | (required) | Comma-separated valid API keys |
| `OS_AUTH_URL` | (required) | Keystone endpoint, e.g. `http://controller:5000/v3` |
| `OS_USERNAME` | `admin` | OpenStack username |
| `OS_PASSWORD` | (required) | OpenStack password |
| `OS_PROJECT_NAME` | `admin` | Target project/tenant |
| `OS_REGION_NAME` | `RegionOne` | OpenStack region |
| `LOG_LEVEL` | `INFO` | `DEBUG`/`INFO`/`WARNING`/`ERROR` |
| `RETRY_ATTEMPTS` | `3` | Retries on transient OpenStack errors |
| `PORT` | `8000` | Server port |

---

## Security

### Current (PoC)
- API key header (`X-API-Key`) validated against a configured list
- Non-root Docker container
- Secrets via environment variables (not baked into image)
- Error responses never leak stack traces in production (`is_production` guard)

### Production Hardening Checklist
- [ ] Replace static API keys with JWT (Keystone token passthrough)
- [ ] Store API keys hashed in PostgreSQL
- [ ] TLS termination at reverse proxy (Nginx / Traefik)
- [ ] Rate limiting (Redis + `slowapi`)
- [ ] RBAC: `admin` can delete/resize; `operator` can start/stop; `viewer` read-only
- [ ] Secrets management (HashiCorp Vault / AWS Secrets Manager)
- [ ] Network policy: API pod can only reach OpenStack control plane

---

## Design Decisions

A full write-up of all architectural decisions and trade-offs is in [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

**Summary of key choices:**

| Decision | Choice | Why |
|----------|--------|-----|
| Framework | FastAPI | Native async, Pydantic, auto OpenAPI |
| Pattern | Service Layer | Thin routers, testable business logic |
| Auth | API Key → JWT path | Simple PoC, clear upgrade path |
| Logging | structlog JSON | Loki/CloudWatch ingestable |
| Config | pydantic-settings | Type-safe, 12-Factor, test-friendly |
| Exceptions | Typed hierarchy | Consistent error envelope, no 500 leaks |
| Docker | Multi-stage | Small image, non-root, no build tools |
| Versioning | URL prefix `/api/v1` | Universal, cache-friendly, easy to route |

---

## Roadmap

See [`docs/ROADMAP.md`](docs/ROADMAP.md) for the full product backlog organised into sprints.

**Next priorities (Sprint 2):**
1. JWT authentication with Keystone passthrough
2. Celery task queue for async operations
3. PostgreSQL audit log
4. Prometheus metrics + Grafana dashboard
5. Per-tenant rate limiting

---

## Contributing

1. Branch from `develop`: `git checkout -b feature/your-feature`
2. Run `make qa` before pushing (lint + typecheck + tests)
3. Open a PR against `develop` — CI must be green
4. At least one reviewer approval required before merge

---

## License

MIT — see `LICENSE` file.
