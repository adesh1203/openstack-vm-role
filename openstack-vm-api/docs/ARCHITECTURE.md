# Architecture & Design Decisions

## System Overview

```
┌──────────────────────────────────────────────────────────────────────┐
│                        Client (curl / SDK / UI)                      │
└────────────────────────────┬─────────────────────────────────────────┘
                             │ HTTPS
                             ▼
┌──────────────────────────────────────────────────────────────────────┐
│                    FastAPI Application (Uvicorn)                      │
│                                                                       │
│  ┌──────────────┐   ┌──────────────┐   ┌──────────────────────────┐ │
│  │  Auth        │   │  Request ID  │   │  CORS Middleware          │ │
│  │  Middleware  │   │  Middleware  │   │                          │ │
│  └──────┬───────┘   └──────────────┘   └──────────────────────────┘ │
│         │                                                             │
│  ┌──────▼──────────────────────────────────────────────────────────┐ │
│  │                        Routers (thin)                           │ │
│  │  /api/v1/vms  │  /api/v1/flavors  │  /api/v1/images  │ /health │ │
│  └──────┬──────────────────────────────────────────────────────────┘ │
│         │  Dependency Injection                                       │
│  ┌──────▼──────────────────────────────────────────────────────────┐ │
│  │                     VMService (business logic)                  │ │
│  │  create_vm │ list_vms │ start │ stop │ reboot │ resize │ snap   │ │
│  └──────┬──────────────────────────────────────────────────────────┘ │
│         │  openstacksdk                                               │
└─────────┼────────────────────────────────────────────────────────────┘
          │ HTTP / Keystone Token
          ▼
┌──────────────────────────────────────────────────────────────────────┐
│                         OpenStack Cluster                             │
│                                                                       │
│   Keystone (auth)  │  Nova (compute)  │  Glance (images)             │
│   Neutron (net)    │  Cinder (block)  │  Placement (scheduling)      │
└──────────────────────────────────────────────────────────────────────┘
```

---

## Key Design Decisions

### 1. FastAPI over Flask / Django REST Framework

**Decision**: FastAPI  
**Rationale**:
- Native async support with Starlette — critical for I/O-heavy OpenStack SDK calls
- Pydantic v2 for request/response validation with zero boilerplate
- Automatic, accurate OpenAPI 3.1 schema generation from Python type hints
- Dependency Injection system enables clean testability (swap service in tests with one line)
- Faster than Flask at the benchmark level; comparable DX to DRF without ORM coupling

**Trade-off**: Smaller ecosystem than DRF; fewer pre-built auth plugins. Acceptable given the scope.

---

### 2. Service Layer Pattern (Thin Routers)

```
Router → (validates HTTP) → Service → (translates domain) → OpenStack SDK
```

**Decision**: Routers contain *only* HTTP concerns; all OpenStack logic is in `VMService`.

**Rationale**:
- Routers are unit-testable without any network calls
- `VMService` can be reused by a CLI, a Celery worker, or a gRPC adapter
- Clear boundary makes mocking trivial: `app.dependency_overrides[get_vm_service] = lambda: MockVMService()`
- Follows the Dependency Inversion Principle — routers depend on an abstraction, not a concrete SDK

---

### 3. Typed Exception Hierarchy

```python
VMAPIError (base)
├── VMNotFoundError       → 404
├── InvalidStateTransition → 409  (e.g. start an already-running VM)
├── QuotaExceededError    → 409
├── OpenStackConnectionError → 503
└── AuthenticationError   → 401
```

**Decision**: All exceptions are domain-typed and map to HTTP status codes in a single handler.

**Rationale**:
- Callers get meaningful error codes (`VM_NOT_FOUND`) not raw HTTP integers
- New exception types add zero code to existing handlers
- Prevents accidental 500s leaking OpenStack internals to clients

---

### 4. Synchronous OpenStack SDK Calls (Intentional)

**Decision**: Keep SDK calls synchronous inside `VMService`.

**Rationale**:
- `openstacksdk` is not async-native; wrapping it with `asyncio.run_in_executor` adds complexity
- Uvicorn with multiple workers (via `--workers N`) provides the concurrency needed for a PoC
- For production scale, the correct path is a task queue (Celery + Redis) for long-running ops, not raw async

**Migration path**: Replace blocking calls with Celery tasks; router returns `202 Accepted` + task ID.

---

### 5. API Versioning via URL Prefix

**Decision**: `/api/v1/` URL prefix.

**Rationale**:
- Simple, universally understood, works with all API gateways and load balancers
- `v2` can be introduced without breaking `v1` clients
- Alternative (header versioning) breaks caching and is harder to test/document

---

### 6. API Key Authentication (PoC) → JWT (Production Path)

**Decision**: Simple `X-API-Key` header for the PoC.

**Production path**:
1. Issue JWTs via `POST /auth/token` (Keystone passthrough)
2. Each JWT carries claims: `project_id`, `roles`, `exp`
3. Authorization middleware enforces role-based access (`admin` can delete; `operator` can only start/stop)

**Rationale for PoC choice**: Minimal dependencies, easy to test with curl, demonstrates the *interface point* where production auth would plug in.

---

### 7. Pydantic Settings for Configuration

**Decision**: `pydantic-settings` for all config with `.env` file support.

**Rationale**:
- Type-safe configuration with validation at startup (not at runtime)
- 12-Factor App compliant (environment variables)
- `@lru_cache` on `get_settings()` means one parse per process
- Easy to override in tests: `monkeypatch.setenv("API_KEYS", "test-key")`

---

### 8. State Machine Validation

**Decision**: Validate VM state transitions in the service layer before calling OpenStack.

```python
_STARTABLE_STATES  = {"SHUTOFF", "STOPPED", "SUSPENDED"}
_STOPPABLE_STATES  = {"ACTIVE", "PAUSED"}
```

**Rationale**:
- Fast-fail with a 409 before an expensive SDK round-trip
- Clear error messages (`Cannot start VM in status 'ACTIVE'`)
- OpenStack itself would also reject invalid transitions, but with less helpful messages

---

### 9. Structured Logging (structlog)

**Decision**: JSON logs in production, coloured console in development.

**Rationale**:
- JSON is ingestable directly by Loki, CloudWatch, Datadog, Splunk
- Request ID (from `X-Request-ID` header or generated) is bound to every log line in a request's context
- `structlog.contextvars` means you don't pass a logger through every function call

---

### 10. Two-Stage Docker Build

**Decision**: Builder stage installs deps; runtime stage copies only the installed packages.

**Rationale**:
- Final image has no `gcc`, `libffi-dev`, or pip — attack surface reduced
- Image is ~40% smaller than a naive single-stage build
- Non-root `appuser` follows least-privilege principle

---

## Data Flow: VM Create

```
POST /api/v1/vms
│
├─ Auth middleware validates X-API-Key
├─ Request ID middleware assigns trace ID
├─ Pydantic validates VMCreateRequest
│   └─ name (no spaces), count (1-10), required fields
│
├─ Router calls svc.create_vm(...)
│
├─ VMService._validate_flavor() → GET /compute/flavors/{id}
├─ VMService._validate_image()  → GET /image/images/{id}
├─ conn.compute.create_server(...)
├─ conn.compute.wait_for_server(..., wait=300)  # polls Nova every 2s
│
├─ Maps nova Server → VMDetail (Pydantic)
└─ Returns 201 Created with VMDetail JSON
```

---

## Error Envelope (Consistent across all errors)

```json
{
  "error": {
    "code": "VM_NOT_FOUND",
    "message": "VM 'abc-123' not found",
    "detail": { "vm_id": "abc-123" }
  }
}
```

---

## OpenStack SDK Connection Strategy

```python
openstack.connect(**params)  # creates session
conn.authorize()             # validates token
```

- Token is cached inside openstacksdk's Keystone session (re-auth on expiry)
- `_get_connection()` is called per-request — cheap after first auth
- Retry decorator (tenacity) wraps transient `HttpException` errors

---

## What Was Left Out (PoC Scope)

| Feature | Reason omitted | Production approach |
|---------|---------------|---------------------|
| Async OpenStack calls | SDK not async-native | Celery task queue |
| Database (audit log) | Scope | PostgreSQL + SQLAlchemy |
| Rate limiting | Scope | Redis + slowapi |
| Multi-tenancy | Scope | JWT claims → Keystone scoping |
| Floating IPs | Scope | Neutron floatingip API |
| Volume attachment | Scope | Cinder API |
| Webhooks / callbacks | Scope | Event bus (Kafka / RabbitMQ) |
| RBAC | Scope | Role claims in JWT |
