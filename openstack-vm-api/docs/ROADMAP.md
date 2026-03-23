# Roadmap & Product Backlog

> Items are ordered by priority within each epic.  
> Estimates are in story points (Fibonacci: 1, 2, 3, 5, 8, 13).

---

## 🟢 Sprint 1 — PoC (Completed in this timebox)

| # | Story | Points | Status |
|---|-------|--------|--------|
| 1 | VM CRUD endpoints (list, create, get, delete) | 5 | ✅ Done |
| 2 | Power actions (start, stop, reboot) | 3 | ✅ Done |
| 3 | Resize with confirm/revert flow | 3 | ✅ Done |
| 4 | Snapshot creation | 2 | ✅ Done |
| 5 | Console URL retrieval | 1 | ✅ Done |
| 6 | Metadata CRUD | 2 | ✅ Done |
| 7 | Flavors & Images reference endpoints | 2 | ✅ Done |
| 8 | API key authentication | 3 | ✅ Done |
| 9 | Structured logging + request IDs | 2 | ✅ Done |
| 10 | Unit test suite (80%+ coverage) | 5 | ✅ Done |
| 11 | Dockerfile + Docker Compose | 2 | ✅ Done |
| 12 | CI/CD pipeline (GitHub Actions) | 3 | ✅ Done |
| 13 | OpenAPI / Postman collection | 2 | ✅ Done |

---

## 🔵 Sprint 2 — Production Hardening

### Epic: Authentication & Authorization
| # | Story | Points |
|---|-------|--------|
| 14 | Replace API key auth with JWT (Keystone passthrough) | 8 |
| 15 | Role-based access control (admin / operator / viewer) | 5 |
| 16 | API key rotation endpoint with audit trail | 3 |
| 17 | Token refresh flow | 3 |

### Epic: Async Operations
| # | Story | Points |
|---|-------|--------|
| 18 | Integrate Celery + Redis for long-running ops | 8 |
| 19 | `GET /tasks/{task_id}` endpoint for polling status | 3 |
| 20 | Webhook callbacks on task completion | 5 |
| 21 | Replace synchronous `wait_for_server` with async polling | 5 |

### Epic: Data Persistence
| # | Story | Points |
|---|-------|--------|
| 22 | PostgreSQL integration (SQLAlchemy + Alembic) | 8 |
| 23 | Audit log table (who did what, when, from where) | 5 |
| 24 | VM metadata persistence (so it survives OpenStack metadata purge) | 3 |

### Epic: Observability
| # | Story | Points |
|---|-------|--------|
| 25 | Prometheus metrics endpoint (`/metrics`) | 3 |
| 26 | Grafana dashboard (request rate, error rate, latency) | 5 |
| 27 | Distributed tracing with OpenTelemetry + Jaeger | 8 |
| 28 | Alert rules (high error rate, OpenStack unreachable) | 3 |

---

## 🟡 Sprint 3 — Feature Completeness

### Epic: Extended VM Operations
| # | Story | Points |
|---|-------|--------|
| 29 | Floating IP association/disassociation | 5 |
| 30 | Volume attachment / detachment (Cinder) | 5 |
| 31 | Security group management | 5 |
| 32 | Live migration support | 8 |
| 33 | Rescue mode (boot from alternative image) | 5 |
| 34 | Evacuate (move off failed host) | 5 |
| 35 | Bulk actions (start/stop multiple VMs) | 3 |

### Epic: Multi-Tenancy
| # | Story | Points |
|---|-------|--------|
| 36 | Tenant scoping via JWT `project_id` claim | 5 |
| 37 | Per-tenant quotas and rate limits | 8 |
| 38 | Cross-tenant admin view (super-admin role) | 5 |

### Epic: Networking
| # | Story | Points |
|---|-------|--------|
| 39 | Network CRUD (create/delete Neutron networks) | 8 |
| 40 | Subnet management | 5 |
| 41 | Router management | 5 |
| 42 | Port management | 3 |

---

## 🔴 Sprint 4 — Platform Maturity

### Epic: Multi-Region Support
| # | Story | Points |
|---|-------|--------|
| 43 | Region-aware routing (header or path prefix) | 8 |
| 44 | Aggregate VM view across regions | 5 |
| 45 | Region health monitoring | 3 |

### Epic: Self-Service Portal
| # | Story | Points |
|---|-------|--------|
| 46 | React frontend for VM management | 13 |
| 47 | CLI tool (`vmctl`) wrapping the API | 8 |
| 48 | Terraform provider (or OpenTofu) | 13 |

### Epic: Cost & Governance
| # | Story | Points |
|---|-------|--------|
| 49 | Cost attribution via metadata tags | 5 |
| 50 | Idle VM detection and notification | 8 |
| 51 | Budget alerts | 5 |
| 52 | Compliance tagging (mandatory metadata enforcement) | 3 |

---

## 🧪 Technical Debt / Non-Functional

| # | Item | Notes |
|---|------|-------|
| TD-1 | Integration test suite against DevStack | Requires containerised OpenStack |
| TD-2 | Load testing (Locust / k6) — target p99 < 500 ms | Baseline before Sprint 3 |
| TD-3 | API versioning strategy formalisation | Decide on deprecation policy |
| TD-4 | Secret rotation runbook | Document key rotation with zero downtime |
| TD-5 | Dependency update automation (Dependabot / Renovate) | Weekly minor, manual major |
| TD-6 | SBOM generation for supply chain compliance | `syft` in CI pipeline |

---

## Definition of Done (All Stories)

- [ ] Code reviewed by ≥1 engineer
- [ ] Unit tests written (≥80% coverage of new code)
- [ ] Integration test added (where applicable)
- [ ] OpenAPI schema updated
- [ ] Postman collection updated
- [ ] `ARCHITECTURE.md` updated if design changed
- [ ] Feature flagged if risky (LaunchDarkly / env var)
- [ ] Deployed to staging and smoke-tested
- [ ] Runbook / on-call notes updated if needed
