# ContractGuard

<p align="center">
  <strong>AI-Powered Multi-Agent Contract Risk Auditing Platform</strong><br />
  Automated clause extraction, semantic policy RAG, deterministic verbatim citation verification, and human-in-the-loop review orchestration.
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=white" alt="Python 3.12+" />
  <img src="https://img.shields.io/badge/FastAPI-0.115%2B-009688?logo=fastapi&logoColor=white" alt="FastAPI" />
  <img src="https://img.shields.io/badge/LangGraph-Orchestration-1C3C3C?logo=langchain&logoColor=white" alt="LangGraph" />
  <img src="https://img.shields.io/badge/Qdrant-Vector%20RAG-DC244C" alt="Qdrant" />
  <img src="https://img.shields.io/badge/PostgreSQL-16-4169E1?logo=postgresql&logoColor=white" alt="PostgreSQL 16" />
  <img src="https://img.shields.io/badge/React-18%20%2B%20TypeScript-61DAFB?logo=react&logoColor=black" alt="React 18 + TypeScript" />
  <img src="https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white" alt="Docker Compose" />
</p>

---

## Why ContractGuard?

Reviewing legal agreements (MSAs, NDAs, Vendor Contracts, Employment Agreements) manually takes hours, while pasting raw PDFs into a generic LLM introduces context degradation, zero auditability, ignorance of internal corporate rules, and hallucinated legal citations.

**ContractGuard** solves this with a production-style multi-agent pipeline:

- **Deterministic Anti-Hallucination Engine**: Every extracted clause and risk finding is matched deterministically against the ingested document's text map (exact page numbers and character offsets). Any candidate whose `source_text` cannot be located verbatim is rejected or routed back for bounded correction retries.
- **Internal Policy Vector RAG (Qdrant)**: Admins upload private corporate playbooks and compliance SOPs into a dedicated Qdrant collection (`company_policies`). Incoming contracts are audited against *your organization's actual rules*, not generic advice.
- **Durable LangGraph State Machine**: Orchestrates extraction, policy retrieval, concurrent risk analysis, evidence validation, automatic retry loops, and **human-in-the-loop pause/resume interrupts** backed by PostgreSQL checkpointing (`AsyncPostgresSaver`).
- **Two-Tier RBAC Separation**: Separates **Administrators** (`ADMIN_API_KEY` for managing internal policies and cross-reviewer visibility) from **Reviewers / Employees** (`WORKFLOW_REVIEW_API_KEY` + `X-Reviewer-ID` for owner-scoped contract uploads and reviews).
- **Contract Version Comparison**: Deterministically diffs clauses and risk findings across contract revisions (added, removed, modified, reclassified, resolved) with optional targeted re-analysis of affected clauses only.

---

## System Architecture

```mermaid
flowchart LR
    UI["React 18 + TypeScript Dashboard<br/>(Vite / Production Nginx Proxy)"] -->|"REST / JSON<br/>X-Request-ID, X-Reviewer-ID, X-Workflow-Key"| API["FastAPI Backend Core<br/>Auth, Rate Limiting, Timeouts, Logging"]

    subgraph Services["Domain & Agent Services"]
        direction TB
        ING["Document Ingestion<br/>(PyMuPDF / python-docx)"]
        LG["LangGraph Workflow Engine<br/>(StateGraph + Checkpointer)"]
        VAL["Deterministic Verifier<br/>(Verbatim & Offset Checks)"]
        CMP["Version Comparison<br/>(Clause & Finding Diffs)"]
    end

    API --> Services

    Services -->|"Contracts, Clauses, Findings,<br/>Audit Logs & Checkpoints"| PG[("PostgreSQL 16")]
    Services -->|"Policy Embeddings &<br/>Semantic Search"| QD[("Qdrant Vector DB")]
    Services -->|"Structured Extraction &<br/>Risk Reasoning"| LLM["Google Gemini API<br/>(or Deterministic Mock Provider)"]
```

---

## LangGraph Workflow & Human-in-the-Loop Pipeline

The core review lifecycle runs as a compiled `StateGraph` (`backend/app/services/workflow/graph.py`) with durable checkpoints, bounded retry loops, and an interactive human-review interrupt:

```mermaid
flowchart TD
    START(["Start Review"]) --> EXTRACT["extract_clauses<br/>(Verbatim + Offset Validation)"]
    EXTRACT -->|"error"| FAIL["fail_workflow"]
    EXTRACT --> RETRIEVE["retrieve_policies<br/>(Qdrant Semantic Search)"]
    RETRIEVE -->|"error"| FAIL
    RETRIEVE --> ANALYZE["analyze_risk<br/>(Rules + Model Analysis)"]
    ANALYZE -->|"error"| FAIL
    ANALYZE --> VALIDATE["validate_evidence<br/>(Citation & Provenance Check)"]
    VALIDATE -->|"error"| FAIL

    VALIDATE -->|"unverified & under retry limit"| RETRY["prepare_retry"]
    RETRY -->|"re-retrieve"| RETRIEVE
    RETRY -->|"re-analyze"| ANALYZE

    VALIDATE -->|"verified or retry limit reached"| REPORT["review_report"]
    REPORT -->|"no findings"| FINAL["finalize_workflow"]
    REPORT -->|"findings present"| HUMAN[["human_review<br/>(Graph Pauses for UI Decision)"]]

    HUMAN -->|"Approve / Dismiss / Request Revision"| PERSIST["persist_review_decision<br/>(Append-Only Audit Trail)"]
    PERSIST -->|"approved / dismissed"| FINAL
    PERSIST -->|"revision requested & under limit"| REVISE["prepare_revision"]
    REVISE --> RETRIEVE
    REVISE --> ANALYZE

    FINAL --> DONE(["Completed"])
    FAIL --> FAILED(["Failed with Durable Error State"])
```

---

## Technology Stack

| Layer | Technologies |
|---|---|
| **Backend** | Python 3.12+, FastAPI, Pydantic v2, `pydantic-settings`, Uvicorn, SQLAlchemy 2.0 (`asyncpg`) |
| **Agent Orchestration** | LangGraph (`StateGraph`, `AsyncPostgresSaver`, `AsyncSqliteSaver`), LangChain Core |
| **AI & Embeddings** | Google Gemini (`google-genai`) + pluggable deterministic mock providers for offline/CI runs |
| **Vector Database** | Qdrant (`v1.12.0`, HTTP `6333`, gRPC `6334`) |
| **Relational Database** | PostgreSQL 16 (metadata, clauses, findings, decisions, audit logs, LangGraph checkpoints) |
| **Document Parsing** | PyMuPDF (`fitz`), `python-docx` |
| **Frontend** | React 18, TypeScript, Vite, React Router v6, Lucide React, Nginx (production container) |
| **Testing & Tooling** | Pytest, `pytest-asyncio`, Vitest, React Testing Library, Ruff, `mypy`, `tsc`, GitHub Actions CI |

---

## Quick Start (Local)

### Prerequisites
- **Docker & Docker Compose** (Docker Desktop or Docker Engine v24+ with Compose v2)
- *(Optional, for local host dev without full Docker)* **Python 3.12+** and **Node.js 20/22**

### Option A: All-in-Docker (Recommended)

1. **Create your `.env` file**:
   ```bash
   cp .env.example .env
   ```
   Edit `.env` and configure your keys:
   - Set `GEMINI_API_KEY` to your Google Gemini API key and `GEMINI_DEFAULT_MODEL=gemini-1.5-flash` (or `gemini-2.5-flash`).
   - For offline/zero-cost testing without external API calls, set `LLM_PROVIDER=mock` and `EMBEDDING_PROVIDER=mock`.

2. **Start all services (PostgreSQL, Qdrant, FastAPI Backend, React/Nginx Frontend)**:
   ```bash
   docker compose up -d --build
   ```

3. **Verify everything is healthy**:
   ```bash
   docker compose ps
   ```

4. **Access the application**:
   - **Frontend Dashboard**: `http://localhost:5173`
   - **Backend Swagger Docs**: `http://localhost:8000/docs` *(disabled when `APP_ENV=production`)*
   - **Qdrant Vector Dashboard**: `http://localhost:6333/dashboard`

---

### Option B: Hybrid Local Development (Host Backend & Frontend)

Run only PostgreSQL and Qdrant in Docker while developing Python/React natively on your machine:

```bash
# 1. Start backing databases
docker compose up -d postgres qdrant

# 2. Start Backend (Terminal 1)
cd backend
python -m venv .venv
.\.venv\Scripts\activate        # Windows (Linux/macOS: source .venv/bin/activate)
pip install -r requirements-dev.txt
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

# 3. Start Frontend (Terminal 2)
cd frontend
npm install
npm run dev -- --host 0.0.0.0
```

Open `http://localhost:5173`. The Vite dev server automatically proxies `/api` and `/health` requests to `http://localhost:8000`.

---

## Authentication & RBAC Roles

Protected endpoints require two HTTP headers: `X-Reviewer-ID` and `X-Workflow-Key`. You can configure these directly in the UI under **Settings**.

| Role | Default Dev Key (`X-Workflow-Key`) | Permissions |
|---|---|---|
| **Reviewer / Employee** | `dev-workflow-review-key` | Upload contracts, run audits, inspect own documents/workflows, approve/dismiss/request revisions, compare versions. |
| **Administrator** | `dev-admin-key-change-in-production` | Full **Policy Library** management (create, upload PDF/DOCX, update, delete policies) plus cross-reviewer read access. |

> [!IMPORTANT]
> **Production Guardrails**: When `APP_ENV=production`, the backend refuses to start if `SECRET_KEY`, `WORKFLOW_REVIEW_API_KEY`, or `ADMIN_API_KEY` use `dev-` defaults, are too short, or match each other; if `APP_DEBUG=true`; if wildcard CORS (`*`) is set; or if PostgreSQL uses the default password. See [docs/getting_started.md](docs/getting_started.md) for the full production checklist.

---

## Deploying to AWS EC2 (Free-Tier Docker Compose Guide)

You can deploy the entire stack (PostgreSQL + Qdrant + FastAPI + React/Nginx) on a single **Ubuntu 24.04 LTS EC2** instance (`t2.micro` / `t3.micro`):

1. **Provision EC2**:
   - **AMI**: Ubuntu Server 24.04 LTS
   - **Storage**: Allocate at least **20–25 GB gp3** (the default 8 GB volume fills up during Docker image builds).
   - **Security Group Inbound Rules**: Allow SSH (`22` from your IP), HTTP/HTTPS (`80`, `443`), and `5173` (if accessing the frontend container port directly without a front TLS proxy).

2. **Configure 2 GB Swap + Install Docker** *(prevents out-of-memory errors on 1 GB RAM instances)*:
   ```bash
   sudo fallocate -l 2G /swapfile
   sudo chmod 600 /swapfile
   sudo mkswap /swapfile
   sudo swapon /swapfile
   echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab

   sudo apt update && sudo apt install -y docker.io docker-compose-v2 git
   sudo usermod -aG docker ubuntu
   newgrp docker
   ```

3. **Transfer Project & Configure `.env`**:
   - Clone your repository or upload a clean archive (excluding `node_modules`, `.venv`, `.git`, `__pycache__`):
     ```powershell
     # From local machine
     tar --exclude="node_modules" --exclude=".venv" --exclude=".git" --exclude="__pycache__" -czf ..\contactguard.tar.gz .
     scp -i "path\to\key.pem" ..\contactguard.tar.gz ubuntu@<EC2_PUBLIC_IP>:~/
     ```
   - Extract on EC2, update `CORS_ORIGINS` with your EC2 IP or domain, and configure `GEMINI_API_KEY` / production secrets in `.env`.

4. **Build & Launch**:
   ```bash
   cd ~/ContactGuard
   docker compose up -d --build
   docker compose ps
   ```

5. **TLS & Reverse Proxy**:
   - For production traffic, place **Caddy**, **Nginx + Certbot**, or an **AWS ALB** in front of the frontend container (`5173` -> `80`) to terminate HTTPS, and set `TRUST_PROXY_HEADERS=true` only behind that trusted proxy.

---

## Frontend Review Workspace

- **Overview** — document and workflow counts, risk severity distribution, verification status, and evaluation summary.
- **Upload Contracts** — PDF/DOCX/TXT ingestion, chunking state, and document library.
- **Contract Review** — side-by-side page viewer, verbatim-cited findings, live LangGraph workflow timeline, and Approve / Dismiss / Request Revision actions.
- **Findings** — filterable, sortable risk findings view with contract quotes and matched policy citations.
- **Policy Library** *(Admin)* — create policies, upload PDF/DOCX rulebooks, track versions, and test semantic vector retrieval.
- **Review History** — append-only audit trail of reviewer decisions, retries, and revisions.
- **Version Comparison** — deterministic clause diffing, finding delta tracking, and targeted affected-clause re-analysis.
- **Settings & System Health** — configure `X-Reviewer-ID` / `X-Workflow-Key` credentials and monitor PostgreSQL & Qdrant readiness latency.

---

## Repository Structure

```text
ContactGuard/
├── backend/                     # Python 3.12+ FastAPI service
│   ├── app/
│   │   ├── api/v1/endpoints/    # health, documents, clauses, policies, risk, workflows, comparisons, evaluation
│   │   ├── core/                # config, security, errors, logging, middleware, llm/, embeddings/
│   │   ├── db/                  # SQLAlchemy async models & session management
│   │   ├── schemas/             # Pydantic v2 request/response envelopes
│   │   └── services/            # ingestion, clause, policy, vector (Qdrant), risk, workflow (LangGraph), comparison
│   ├── tests/                   # Pytest async test suite
│   ├── Dockerfile               # Production Python container
│   └── pyproject.toml           # Dependencies & Ruff/Mypy config
├── frontend/                    # React 18 + TypeScript + Vite dashboard
│   ├── src/
│   │   ├── components/          # UI primitives, Layout, FindingCard, DocumentViewer, WorkflowTimeline
│   │   ├── pages/               # Dashboard, Upload, Review, Findings, Policies, History, Comparisons, Health, Settings
│   │   ├── services/            # Typed API client & session credential storage
│   │   └── tests/               # Vitest + React Testing Library suite
│   └── Dockerfile               # Multi-stage Node build + Nginx SPA & reverse proxy
├── evaluation/                  # Versioned synthetic benchmark comparing single-LLM vs multi-agent workflow
├── docs/                        # architecture.md, api.md, workflow.md, clause_extraction.md, risk_analysis.md, getting_started.md
├── infra/                       # Container orchestration assets
├── .github/workflows/ci.yml     # Automated lint, typecheck, test, and build CI pipeline
├── .env.example                 # Safe template environment configuration
└── docker-compose.yml           # Local/single-host Compose stack (PostgreSQL, Qdrant, Backend, Frontend)
```

---

## API & Health Probes

| Endpoint | Method | Access | Purpose |
|---|---|---|---|
| `/health` | `GET` | Public | Root ping returning service version and docs link |
| `/api/v1/health/live` | `GET` | Public | Liveness probe checking FastAPI process uptime |
| `/api/v1/health/ready` | `GET` | Public | Readiness probe checking PostgreSQL & Qdrant (`503` if degraded in production) |
| `/api/v1/documents` | `POST / GET` | Reviewer | Upload and inspect contract documents |
| `/api/v1/policies` | `POST / GET` | Admin / Reviewer | Upload, vectorize, and semantically search internal company policies |
| `/api/v1/workflows` | `POST / GET` | Reviewer | Start, inspect, retrieve results, and resume LangGraph review runs |
| `/api/v1/comparisons` | `POST / GET` | Reviewer | Compare contract versions and optionally re-analyze modified clauses |
| `/api/v1/evaluation/summary` | `GET` | Reviewer | Fetch latest versioned multi-agent benchmark report |

See [docs/api.md](docs/api.md) for complete request/response schemas and `Idempotency-Key` usage.

---

## Verification & Testing

### Backend Tests & Linting
```bash
cd backend
.\.venv\Scripts\pytest tests -v
.\.venv\Scripts\ruff check app tests ../evaluation
```

### Evaluation Benchmark (Deterministic Mock Mode)
```bash
# From repository root
pytest evaluation/tests -q
python evaluation/runners/benchmark.py --format both
```

### Frontend Typecheck, Tests & Build
```bash
cd frontend
npm run typecheck
npm test
npm run build
```

---

## Security & Engineering Safeguards

- **Zero Committed Secrets**: Secrets load solely via environment variables / `.env` (`.gitignore` protected); production startup rejects weak or default credentials.
- **Input & Upload Hardening**: Bounded upload sizes, magic-byte file verification, filename sanitization, explicit CORS methods/headers, security response headers (with HSTS in production), request timeouts, and per-IP sliding-window rate limiting.
- **Distributed Request Tracing**: Every request carries a unique `X-Request-ID` propagated across structured JSON logs, workflow events, and response headers.
- **Standardized Error Envelope**: All errors return `{ "error": { "code", "message", "details" }, "request_id", "timestamp" }` without leaking internal stack traces.

---

## Documentation Index

- [Architecture Overview](docs/architecture.md)
- [Getting Started & Production Checklist](docs/getting_started.md)
- [LangGraph Workflow & Checkpointing](docs/workflow.md)
- [API Reference](docs/api.md)
- [Clause Extraction Agent](docs/clause_extraction.md)
- [Policy Retrieval & Risk Analysis](docs/risk_analysis.md)
- [Evaluation Benchmarks](evaluation/README.md)
