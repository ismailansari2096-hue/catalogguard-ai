# CatalogGuard AI 2.0

**One Product. One Source of Truth. Every Claim Backed.**

Developed by **Team BEYOND LIMMITS**.

CatalogGuard AI is an evidence-backed product listing intelligence and catalog governance platform designed to help e-commerce sellers maintain consistent, accurate, and supportable product information across marketplace listings.

Sellers often manage the same product across multiple marketplaces. Over time, product titles, descriptions, specifications, terminology, and marketing claims diverge across channels or lack verifiable backing. CatalogGuard AI introduces a seller-confirmed **Product Master** as the single source of truth and audits marketplace listings against it—combining structured product data, uploaded physical evidence, deterministic validation rules, and Google Gemini Vision assistance while keeping sellers in control of every confirmation and approval.

---

## Table of Contents

1. [The Problem We Solve](#1-the-problem-we-solve)
2. [How CatalogGuard AI Works](#2-how-catalogguard-ai-works)
3. [Product Master and Evidence Management](#3-product-master-and-evidence-management)
4. [The Five Intelligence Agents (M1–M5)](#4-the-five-intelligence-agents-m1m5)
5. [Core Features](#5-core-features)
6. [System Architecture](#6-system-architecture)
7. [Marketplace Audit Example](#7-marketplace-audit-example)
8. [Security and Data Protection](#8-security-and-data-protection)
9. [Installation and Local Development](#9-installation-and-local-development)
10. [Environment Variables](#10-environment-variables)
11. [API Documentation](#11-api-documentation)
12. [Testing and Quality Assurance](#12-testing-and-quality-assurance)
13. [Zero-Cost Project Philosophy](#13-zero-cost-project-philosophy)
14. [Deployment Status and Limitations](#14-deployment-status-and-limitations)
15. [Project Structure](#15-project-structure)
16. [Roadmap](#16-roadmap)
17. [Contribution and License](#17-contribution-and-license)

---

## 1. The Problem We Solve

Multi-channel e-commerce catalog management breaks down in predictable ways:

- **Inconsistent product information across marketplaces:** The same SKU lists different colors, materials, or dimensions on Marketplace A vs. Marketplace B.
- **Missing specifications:** Required fields such as `material`, `dimensions`, or `color` are left blank in imported CSV feeds.
- **Conflicting product attributes:** Listing values directly contradict confirmed product specs or uploaded care labels.
- **Equivalent terminology expressed differently:** One channel uses `"Navy Blue"` while another uses `"Dark Blue"` or `"100% Cotton"` vs. `"Pure Cotton"`.
- **Unsupported product claims:** Listings advertise `"Organic"`, `"Waterproof"`, `"Certified"`, or `"Pure Silk"` without any supporting certificate, care label, or supplier specification on file.
- **Repeated manual catalog reviews:** Operations teams re-audit the same SKUs across spreadsheet exports with no centralized approval trail.
- **Difficulty tracing the source of truth:** Teams cannot tell whether an attribute came from a supplier sheet, a product label, or a manual edit.
- **Risk of unapproved AI-generated changes:** Blindly auto-updating live listings with LLM output can introduce hallucinations or compliance errors.

Ordinary CSV validators only check column syntax. CatalogGuard AI solves the complete problem by pairing a **seller-confirmed Product Master** with **evidence traceability**, **deterministic audit rules**, and **human-in-the-loop AI agents**.

> **Core Philosophy:** **THE PRODUCT MASTER IS THE SOURCE OF TRUTH.** AI assists with extraction, visual comparison, and copy suggestions, but never overwrites confirmed Product Master data or auto-publishes marketplace changes without explicit seller approval.

---

## 2. How CatalogGuard AI Works

1. **Register or Sign In** *(Automated auth)*: Create an account with email/password or Google Sign-In (`POST /api/auth/register`, `POST /api/auth/login`, `POST /api/auth/google`).
2. **Create a Product** *(Manual)*: Define the SKU, name, category, description, and initial attributes.
3. **Upload Product Evidence** *(Manual + Validated storage)*: Attach product photos, care labels, supplier specs, invoices, or compliance certificates.
4. **Extract Attributes with Gemini Vision** *(AI-assisted, optional)*: Run `POST /api/evidence/{evidence_id}/extract` to parse structured attribute candidates and detected claims from uploaded images/documents.
5. **Review Extracted Values** *(Seller review)*: Inspect AI-proposed values alongside confidence scores and evidence excerpts.
6. **Confirm the Product Master** *(Seller approval required)*: Lock verified attributes into the Product Master (`POST /api/products/{product_id}/master/confirm`).
7. **Import Marketplace CSV Files** *(Automated parsing)*: Upload Marketplace A or Marketplace B CSV exports.
8. **Run Listing Audits** *(Deterministic)*: Compare CSV rows against confirmed Product Master attributes and uploaded evidence.
9. **Review Identified Issues** *(Manual)*: Inspect missing fields, exact conflicts, equivalent terminology, and unsupported claims.
10. **View AI-Generated Suggestions** *(AI-assisted / Agent workflows)*: Run Visual Intelligence (`M2`) or Listing Optimization (`M3`) for image checks and grounded copy improvements.
11. **Approve or Reject Corrections** *(Seller approval required)*: Accept, customize, or reject each audit issue or agent finding.
12. **Review Approval History** *(Deterministic audit log)*: Inspect immutable `ApprovalHistory` records (`previous_value`, `new_value`, `reviewer_note`, timestamp).
13. **Export Corrected CSV** *(Deterministic)*: Download a marketplace-ready CSV with approved fixes applied, rejected values preserved, and formula injection sanitized.
14. **Monitor Catalog Issues** *(Deterministic, on-demand)*: Run the Catalog Monitoring Agent (`M4`) to detect drift, recurring conflicts, high-risk pending items, and overdue review SLAs.
15. **Review Catalog Risk Intelligence** *(Deterministic)*: Open the Risk Command Center (`M5`) to prioritize products by explainable 0–100 risk scores.

```mermaid
flowchart TD
    A["1. Register / Sign In (Email or Google)"] --> B["2. Create Product SKU"]
    B --> C["3. Upload Evidence (Photos, Labels, Certificates)"]
    C --> D["4. Gemini Vision Extraction (Unconfirmed Suggestions)"]
    D --> E["5-6. Seller Reviews & Confirms Product Master"]
    E --> F["7-8. Import Marketplace A/B CSV & Run Deterministic Audit"]
    F --> G["9-10. Review Issues & Run M2/M3 AI Agents"]
    G --> H["11-12. Seller Approves or Rejects Corrections"]
    H --> I["13. Export Sanitized Corrected CSV"]
    E --> J["14. M4 Catalog Monitoring (On-Demand)"]
    H --> K["15. M5 Risk Command Center"]
```

---

## 3. Product Master and Evidence Management

- **Canonical Source of Truth:** Each `Product` has core fields (`brand`, `color`, `material`, `dimensions`, `weight`) plus extensible `extra_attributes` and `ProductAttribute` rows. Until `master_confirmed` is set by the seller, attributes remain unconfirmed.
- **Evidence Attachment:** Sellers upload files categorized as `product_image`, `label_tag`, `supplier_spec`, `invoice`, or `certificate`. Files are validated by MIME type/extension and size (`MAX_UPLOAD_SIZE_MB`, default `10 MB`) and stored with UUID filenames.
- **AI Extraction Without Auto-Trust:** When Gemini Vision extracts attributes from an evidence item, those rows are saved with `source="ai_extracted"` and `is_confirmed=False`. They are **never** treated as confirmed Product Master facts until a seller explicitly confirms them.
- **Evidence-Backed Audits & Claim Verification:** During CSV audits, confirmed Product Master attributes drive conflict and missing-field detection, while uploaded `certificate`, `label_tag`, and `supplier_spec` evidence determines whether detected claims are flagged as unverified (`high` severity) or downgraded to manual verification (`medium` severity).

---

## 4. The Five Intelligence Agents (M1–M5)

```mermaid
flowchart LR
    PM["Confirmed Product Master & Evidence"] --> M1["M1 Master Orchestrator"]
    M1 --> M2["M2 Visual Intelligence Agent"]
    M1 --> M3["M3 Listing Optimization Agent"]
    M1 --> M4["M4 Catalog Monitoring Agent"]
    M1 --> M5["M5 Catalog Risk Intelligence"]
    M2 --> Findings["Persisted AgentFindings (Pending Seller Review)"]
    M3 --> Findings
    M4 --> Findings
    M5 --> Findings
    Findings --> Seller["Seller Approve / Reject -> ApprovalHistory"]
```

### M1 — Master Orchestrator
- Coordinates multi-step workflows (`product_intelligence`, `catalog_audit`, `visual_audit`, `listing_optimization`, `catalog_monitoring`, `catalog_risk_intelligence`) via `backend/app/services/agent_orchestrator.py`.
- Tracks persisted execution states (`queued`, `running`, `completed`, `partial_failed`, `failed`), supports `idempotency_key` deduplication, records per-step `AgentStepLog` durations/errors, recovers interrupted runs on server restart, and logs every execution to `ActivityLog`.

### M2 — Visual Intelligence Agent
- Compares uploaded `product_image` and `label_tag` evidence against confirmed Product Master attributes using Gemini Vision (`backend/app/services/visual_intelligence_agent.py`).
- Records structured findings (`visual_match_confirmed`, `visual_color_mismatch`, `visual_design_mismatch`, `visual_product_type_mismatch`, `visual_variant_inconsistency`, `multi_image_inconsistency`, `visual_quality_inconclusive`) with expected vs. observed values, confidence, and evidence references.
- Gracefully handles missing images or unavailable Gemini API keys without crashing deterministic steps.
- **Important:** Visual Intelligence is an internal review aid; it **does not** certify product authenticity, material composition, dimensions, or regulatory compliance.

### M3 — Listing Optimization Agent
- Generates marketplace-tailored title, short description, and bullet/specification suggestions (`backend/app/services/listing_optimization_agent.py`) grounded **strictly** in confirmed Product Master attributes (unconfirmed AI extractions are excluded).
- Checks generated copy for unsupported claims, respects Marketplace A/B character/formatting constraints, provides copy-ready suggestions in the UI, and requires seller approval before any correction is recorded. It never auto-publishes to external marketplaces.

### M4 — Catalog Monitoring Agent
- Deterministic monitoring engine (`backend/app/services/catalog_monitoring_agent.py`) detecting:
  - **Catalog Drift:** Differences between confirmed Product Master attributes and imported marketplace listing values.
  - **Recurring Conflicts:** Repeated conflicts across audits for the same SKU and attribute.
  - **High-Risk Pending Alerts:** Unresolved high-risk audit issues and agent findings.
  - **Review SLA Overdue:** Pending items older than `MONITORING_SLA_HOURS` (default `24` hours).
- Deduplicates pending monitoring alerts so re-running does not spam identical alerts.
- **Note:** Monitoring runs **on-demand** via `POST /api/monitoring/runs` or `POST /api/agents/runs`; no continuous background cron/scheduler is currently enabled.

### M5 — Catalog Risk Intelligence
- Deterministic, explainable 0–100 risk-scoring engine (`backend/app/services/catalog_risk_intelligence.py`) aggregating unconfirmed master status, missing evidence, unresolved audit issues, visual mismatches, recurring conflicts, and overdue SLA items with category caps to prevent double counting.
- Computes catalog health classification (`Healthy`, `Needs Attention`, `At Risk`, `Critical`, `No Products`) and serves a prioritized product queue in the Risk Command Center.
- **Note:** Risk scores are internal prioritization indicators only and **do not** constitute official product authenticity or regulatory compliance certifications.

---

## 5. Core Features

| Area | Implemented Capabilities | Verification Status |
|---|---|---|
| **Auth & Isolation** | Email/password registration & login, PBKDF2-HMAC-SHA256 + HS256 JWT, per-user `owner_id` isolation across all user resources | Implemented & verified (pytest + Docker Playwright E2E) |
| **Google Sign-In** | `POST /api/auth/google` ID-token verification, new Google account creation, secure email account linking, GIS button UI | Implemented & unit-tested with mocked Google verifier; live OAuth awaits `GOOGLE_CLIENT_ID` |
| **Products & Master** | Product CRUD, per-owner SKU uniqueness, core + extra attributes, explicit Product Master confirmation | Implemented & verified |
| **Evidence & Gemini** | Image/document upload, preview, download, delete, Gemini Vision structured extraction with bounded timeouts/retries | Implemented & verified (live Gemini tested locally when `GEMINI_API_KEY` is set; error/timeout paths tested via mocks) |
| **Marketplace Audits** | Marketplace A & B CSV templates, missing-field, exact-conflict, equivalent-term, and unsupported-claim detection | Implemented & verified |
| **Approvals & Export** | Issue & finding approve/reject/custom-correction, immutable `ApprovalHistory`, sanitized CSV export | Implemented & verified |
| **Agents M1–M5** | Orchestrator, Visual Intelligence, Listing Optimization, On-Demand Monitoring, Risk Command Center | Implemented & verified |
| **Database & Storage** | SQLite local persistence, PostgreSQL URL normalization & pooling, Alembic `0001`–`0006`, local + S3-compatible `boto3` storage | SQLite & local storage verified live; PostgreSQL & S3 unit-tested (awaiting live cloud credentials) |

---

## 6. System Architecture

| Layer | Technologies |
|---|---|
| **Frontend** | React 18 (`^18.3.1`), TypeScript (`~5.6.2`), Vite (`^6.0.5`), Tailwind CSS (`^3.4.17`), React Router (`^6.28.0`), Lucide React (`^0.468.0`) |
| **Backend** | Python (3.12 in Docker), FastAPI (`>=0.115.0`), Uvicorn (`>=0.34.0`), SQLAlchemy (`2.0.36`), Alembic (`>=1.14.0`), Pydantic (`>=2.10.4`), Pandas (`>=2.2.3`) |
| **Authentication** | PBKDF2-HMAC-SHA256 password hashing (`600,000` iterations), PyJWT (`>=2.10.0`) HS256 tokens, `google-auth` (`>=2.35.0`) ID-token verification |
| **AI** | Google Gemini API via `google-genai` (`>=1.2.0`), default model `gemini-2.5-flash` |
| **Database** | SQLite (local/Docker development) and PostgreSQL (`psycopg[binary]>=3.2.0` with `pool_pre_ping=True`) |
| **Storage** | Local filesystem (`STORAGE_BACKEND=local`) or S3-compatible object storage via `boto3` (`STORAGE_BACKEND=s3`) |
| **Deployment** | Docker & Docker Compose, Nginx SPA container, Vercel (`frontend/vercel.json`), Render Blueprint (`render.yaml`) |

```mermaid
flowchart TD
    User["Seller / Reviewer Browser"] --> FE["React + Vite + Tailwind Frontend"]
    FE -->|HTTPS / JSON + Bearer JWT| API["FastAPI Backend"]
    API --> Auth["Auth & Authorization (JWT / PBKDF2 / Google ID Token + Rate Limiter)"]
    Auth --> Core["Product Master, Evidence & CSV Audit Services"]
    Auth --> Agents["M1 Orchestrator & M2-M5 Intelligence Agents"]
    Core --> DB["SQLAlchemy + Alembic (SQLite / PostgreSQL)"]
    Core --> Storage["Storage Abstraction (Local Disk / S3-Compatible)"]
    Agents --> DB
    Agents --> Storage
    Core -->|When Configured| Gemini["Google Gemini Vision API"]
    Agents -->|When Configured| Gemini
```

The React frontend communicates exclusively with the FastAPI REST API via `VITE_API_BASE_URL` (defaulting to `/api` behind Nginx/Vite proxy), attaching `Authorization: Bearer <jwt>` headers to requests and `?token=<jwt>` for authenticated image preview and CSV download URLs.

---

## 7. Marketplace Audit Example

Using fictional example data, suppose the seller confirms the following **Product Master**:

| Attribute | Confirmed Product Master Value |
|---|---|
| `brand` | ExampleBrand |
| `color` | Black |
| `material` | Cotton |

Now suppose an imported Marketplace CSV row contains:

| Column | Imported Marketplace Value | Audit Result |
|---|---|---|
| `brand_name` | ExampleBrand | Match |
| `color_name` | Blue | **Exact Conflict** (`Blue` vs. confirmed `Black`) |
| `material_type` | Cotton | Match |
| `item_dimensions` | *(blank)* | **Missing Field** |
| `claims` | Organic | **Unsupported Claim** (flagged if no supporting certificate/label evidence exists) |

Additionally, if a listing specifies `Navy` or `Dark Blue` against `Navy Blue`, or `100% Cotton` against `Cotton`, the deterministic terminology engine (`backend/app/services/terminology.py`) flags an **Equivalent Terminology** normalization suggestion rather than an exact conflict.

---

## 8. Security and Data Protection

Implemented in the codebase:

- **Password Hashing:** Salted PBKDF2-HMAC-SHA256 (`600,000` iterations) via `hmac.compare_digest`; plain-text passwords are never stored.
- **JWT Authentication & Expiry:** HS256 signed tokens with configurable expiration (`ACCESS_TOKEN_EXPIRE_MINUTES`, default `720`).
- **User Ownership Isolation:** Every user-owned resource (`Product`, `Evidence`, `ProductAttribute`, `ListingAudit`, `AuditIssue`, `AgentRun`, `AgentFinding`, `ActivityLog`) enforces `get_current_user` and `owner_id` filtering at the API/query layer.
- **Google ID-Token Verification:** Validates signature, issuer, `GOOGLE_CLIENT_ID` audience, expiry, `sub`, and `email_verified=True` server-side before linking or creating accounts.
- **Rate Limiting:** Thread-safe sliding-window rate limits (`backend/app/services/rate_limit.py`) on `/api/auth/register`, `/api/auth/login`, `/api/auth/google`, `/api/evidence/{id}/extract`, `/api/agents/runs`, `/api/monitoring/runs`, and `/api/risk/analyze`.
- **Upload Security:** Extension and MIME-type allowlists, `MAX_UPLOAD_SIZE_MB` enforcement (`413` on oversize), UUID-generated storage keys, and path traversal resolution guards (`_safe_resolve`).
- **CSV Formula Injection Sanitization:** Leading `=`, `+`, `-`, `@`, `\t`, `\r` characters are neutralized in exported CSVs (`audit_engine.py`).
- **CORS, Security Headers & Prod Docs:** Configurable `CORS_ORIGINS`, response headers (`X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`), and Swagger/OpenAPI disabled when `APP_ENV=production`.

> **Security Reminder:** Never commit `.env` files, API keys, `JWT_SECRET_KEY`, database files, or uploaded user evidence. Always protect production credentials in your hosting provider's secret manager.

---

## 9. Installation and Local Development

### Prerequisites
- Python 3.12+ (tested locally with Python 3.12 in Docker and Python 3.15 on Windows)
- Node.js 20+ and npm
- Docker & Docker Compose (optional, for containerized run)

### Clone the Repository

```bash
git clone https://github.com/ismailansari2096-hue/catalogguard-ai.git
cd catalogguard-ai
```

### Option A — Run with Docker Compose (Recommended for Local Full Stack)

```bash
cp .env.example .env
# Edit .env and optionally set GEMINI_API_KEY
docker compose up -d --build
```

- Frontend: `http://localhost`
- Backend Health: `http://localhost:8000/api/health`

### Option B — Manual Backend & Frontend Setup

#### 1. Backend (Windows PowerShell)

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
alembic upgrade head
uvicorn app.main:app --reload --port 8000
```

#### 1. Backend (macOS / Linux)

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
alembic upgrade head
uvicorn app.main:app --reload --port 8000
```

#### 2. Frontend (Windows / macOS / Linux)

```bash
cd frontend
npm install
npm run dev
```

- Vite dev server runs at `http://localhost:5173` and proxies `/api` requests to `http://localhost:8000` (or uses `VITE_API_BASE_URL` if configured).

---

## 10. Environment Variables

See [.env.example](.env.example) and [backend/.env.example](backend/.env.example) for templates.

| Variable | Scope | Required | Secret | Purpose |
|---|---|---|---|---|
| `APP_NAME` | Backend | No | No | Application display name (default: `CatalogGuard AI`) |
| `APP_ENV` | Backend | No | No | `development` or `production` (disables `/docs` in production) |
| `DATABASE_URL` | Backend | Yes (prod) | Yes (prod) | SQLite path or PostgreSQL URL (`postgres://` / `postgresql://` normalized to `postgresql+psycopg://`) |
| `JWT_SECRET_KEY` | Backend | Yes (prod) | **Yes** | Secret key for HS256 JWT signing |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | Backend | No | No | JWT lifetime in minutes (default `720` in config, `1440` in `.env.example`) |
| `CORS_ORIGINS` | Backend | Yes (prod) | No | Comma-separated allowed frontend origins |
| `GEMINI_API_KEY` | Backend | Optional | **Yes** | Google Gemini API key for Vision extraction, Visual Intelligence, and Listing Optimization |
| `GEMINI_MODEL` | Backend | No | No | Gemini model name (default: `gemini-2.5-flash`) |
| `GEMINI_TIMEOUT_SECONDS` | Backend | No | No | Upstream Gemini timeout (default: `45` in `.env.example`) |
| `GOOGLE_CLIENT_ID` | Backend | Optional | No | Google OAuth Web Client ID for verifying Google ID tokens |
| `STORAGE_BACKEND` | Backend | No | No | `local` (default) or `s3` |
| `UPLOAD_DIR` | Backend | No | No | Local directory for uploads when `STORAGE_BACKEND=local` |
| `MAX_UPLOAD_SIZE_MB` | Backend | No | No | Maximum upload size in MB (default: `10`) |
| `S3_BUCKET` | Backend | If `s3` | No | S3/R2 bucket name |
| `S3_ENDPOINT_URL` | Backend | If `s3` | No | Custom S3-compatible endpoint URL (e.g., R2/Supabase) |
| `S3_REGION` | Backend | If `s3` | No | Object storage region (default: `us-east-1` / `auto`) |
| `S3_ACCESS_KEY_ID` | Backend | If `s3` | **Yes** | S3-compatible access key |
| `S3_SECRET_ACCESS_KEY` | Backend | If `s3` | **Yes** | S3-compatible secret key |
| `MONITORING_SLA_HOURS` | Backend | No | No | Pending review SLA threshold in hours (default: `24`) |
| `VITE_API_BASE_URL` | Frontend | Yes (prod) | No | Public backend `/api` base URL baked into Vite build |
| `VITE_GOOGLE_CLIENT_ID` | Frontend | Optional | No | Same Google OAuth Web Client ID used by Google Identity Services |

> **Critical Rule:** Never prefix backend secrets (`JWT_SECRET_KEY`, `GEMINI_API_KEY`, `S3_SECRET_ACCESS_KEY`, `DATABASE_URL`) with `VITE_`. Variables prefixed with `VITE_` are embedded into the public browser bundle.

---

## 11. API Documentation

Interactive Swagger documentation is available at `/docs` when `APP_ENV` is not `production`, and disabled when `APP_ENV=production`.

| Group | Method & Path | Auth Required |
|---|---|---|
| **Health** | `GET /api/health` | No |
| **Authentication** | `POST /api/auth/register`, `POST /api/auth/login`, `POST /api/auth/google`, `GET /api/auth/me` | `/me` only |
| **Dashboard** | `GET /api/dashboard` | Yes |
| **Products & Master** | `GET /api/products`, `POST /api/products`, `GET /api/products/{product_id}`, `PUT /api/products/{product_id}`, `DELETE /api/products/{product_id}`, `POST /api/products/{product_id}/master/confirm` | Yes |
| **Evidence** | `POST /api/products/{product_id}/evidence`, `GET /api/evidence/{evidence_id}/file`, `DELETE /api/evidence/{evidence_id}` | Yes |
| **AI Extraction** | `POST /api/evidence/{evidence_id}/extract` | Yes |
| **Audits & Templates** | `GET /api/audits/templates`, `GET /api/audits/templates/{template_key}/sample`, `GET /api/audits`, `POST /api/audits/run`, `GET /api/audits/{audit_id}`, `GET /api/audits/{audit_id}/export` | Templates public; audits Yes |
| **Approvals & History** | `POST /api/issues/{issue_id}/approve`, `POST /api/issues/{issue_id}/reject`, `GET /api/issues/{issue_id}/history` | Yes |
| **Agents & Findings (M1–M3)** | `POST /api/agents/runs`, `GET /api/agents/runs`, `GET /api/agents/runs/{run_id}`, `POST /api/agents/findings/{finding_id}/approve`, `POST /api/agents/findings/{finding_id}/reject`, `GET /api/agents/findings/{finding_id}/history` | Yes |
| **Monitoring (M4)** | `POST /api/monitoring/runs`, `GET /api/monitoring/summary`, `GET /api/monitoring/alerts`, `GET /api/monitoring/alerts/{alert_id}`, `GET /api/monitoring/affected-products` | Yes |
| **Risk Intelligence (M5)** | `POST /api/risk/analyze`, `GET /api/risk/summary`, `GET /api/risk/products`, `GET /api/risk/products/{product_id}`, `GET /api/risk/factors/{product_id}` | Yes |

---

## 12. Testing and Quality Assurance

### Backend Test Suite

```bash
cd backend
.\.venv\Scripts\python.exe -m pytest -v
```

- **Latest verified result:** **31 passed, 0 failed** (covers Alembic migrations `0001`–`0006` and rollback, email/password auth, mocked Google ID-token verification and account linking, IDOR and cross-user isolation, mocked S3 storage roundtrip, PostgreSQL URL normalization, production persistence guard, CSV audit/export sanitization, Gemini error/timeout handling, and M1–M5 agents).

### Frontend Production Build

```bash
cd frontend
npm run build
```

- **Latest verified result:** `tsc -b && vite build` passed (`0` TypeScript errors).

### Local Docker End-to-End Verification

- **Docker Compose:** Healthy (`alembic current`: `0006_add_google_auth_fields (head)`).
- **Playwright E2E (`http://localhost`):** Verified `/login` redirect, user registration, dashboard load, navigation across `/products`, `/audits`, `/agents`, `/monitoring`, `/risk`, zero page/5xx errors, `390x844` mobile layout without horizontal overflow, and sign-out.

> **Testing Note:** Automated Google Sign-In and S3 storage tests use mocked verifiers/clients (`unittest.mock`). Live Google OAuth sign-in, live managed PostgreSQL, and live S3 object persistence have not yet been executed against external production providers.

---

## 13. Zero-Cost Project Philosophy

CatalogGuard AI 2.0 is engineered to operate at a **₹0 INR** baseline:

- **Open-Source Core:** FastAPI, React, Vite, SQLAlchemy, Alembic, Pandas, and SQLite carry zero licensing fees.
- **Free Local Development:** Runs completely locally with Docker Compose or Python + Vite at ₹0.
- **Free-Tier Public Deployment Path (Option A — ₹0, No Credit Card):**
  - **Frontend:** Vercel Hobby/free tier (`frontend/vercel.json`).
  - **Backend:** Render Free web service (`render.yaml`, `plan: free`).
  - **Database:** Neon Free PostgreSQL (`DATABASE_URL` with `?sslmode=require`; auto-scales to zero after 5 min idle without deleting data).
  - **Evidence Storage:** Backblaze B2 Private Bucket (`STORAGE_BACKEND=s3`, 10 GB free without a credit card; all downloads/previews served privately through FastAPI).
  - **AI:** Google Gemini API free quota (graceful fallback when quota is unavailable).
- **Important Caveats:** When `APP_ENV=production`, the backend enforces external PostgreSQL + `STORAGE_BACKEND=s3` at startup (`validate_production_persistence`) so Render's ephemeral filesystem is never used for persistent data. Render Free web services spin down after 15 minutes of inactivity (~1 min cold start). Do not enable paid billing without explicit project authorization.

---

## 14. Deployment Status and Limitations

- **Public Frontend (Vercel):** Deployed at `https://frontend-kappa-seven-2tf3eb5ya6.vercel.app` with Vercel SSO Deployment Protection disabled (`HTTP/1.1 200 OK`, `/login` renders publicly).
- **Current Public Limitations:**
  - Public backend is **not yet deployed** (awaiting Render/cloud host authorization using `render.yaml`).
  - Managed PostgreSQL and S3-compatible cloud storage are **not yet connected** in production (`VITE_API_BASE_URL` is not yet linked to a public backend).
  - `GOOGLE_CLIENT_ID` / `VITE_GOOGLE_CLIENT_ID` are **not yet configured**, so live Google OAuth login is inactive until a Google Cloud Web Client ID is added.
  - Because the public backend is not yet connected, full end-to-end workflows on the public Vercel URL are incomplete.

---

## 15. Project Structure

```text
catalogguard-ai/
├── .env.example                          # Root environment variable template
├── docker-compose.yml                    # Local/self-hosted multi-container stack
├── render.yaml                           # Render Blueprint (free FastAPI + Postgres)
├── README.md                             # Project documentation
├── backend/
│   ├── Dockerfile
│   ├── alembic.ini
│   ├── requirements.txt
│   ├── .env.example
│   ├── alembic/versions/                 # Migrations 0001 through 0006
│   ├── app/
│   │   ├── config.py                     # Pydantic settings & URL normalization
│   │   ├── database.py                   # SQLite/PostgreSQL engine & Alembic init
│   │   ├── main.py                       # FastAPI app, CORS, security headers, routers
│   │   ├── models.py                     # SQLAlchemy ORM models
│   │   ├── schemas.py                    # Pydantic request/response schemas
│   │   ├── routers/                      # auth, products, evidence, ai, audits, approvals, agents, monitoring, risk, dashboard, health
│   │   ├── scripts/
│   │   │   └── migrate_sqlite_to_postgres.py
│   │   └── services/                     # Orchestrator, M2-M5 agents, audit engine, auth, google_auth, gemini_service, storage, rate_limit
│   ├── sample_data/                      # Sample Marketplace A/B CSVs & care label PNG
│   └── tests/                            # 9 pytest test modules (29 tests)
└── frontend/
    ├── Dockerfile
    ├── nginx.conf
    ├── package.json
    ├── vercel.json                       # SPA rewrite config for Vercel
    └── src/
        ├── App.tsx                       # Protected routing
        ├── api/client.ts                 # Typed API client with JWT & token query support
        ├── context/AuthContext.tsx       # Auth state & Google/Email session methods
        ├── components/                   # Layout, Modal, StatusBadge
        ├── pages/                        # LoginPage, DashboardPage, ProductsPage, ProductDetailPage, AuditsPage, AuditDetailPage, AgentActivityPage, MonitoringPage, RiskCommandCenterPage
        └── types/index.ts                # TypeScript domain interfaces
```

---

## 16. Roadmap

- **Completed:**
  - Core Product Master, evidence upload, Gemini Vision extraction, Marketplace A/B CSV auditing, approval history, and sanitized CSV export.
  - M1–M5 agent workflows (`MasterOrchestrator`, Visual Intelligence, Listing Optimization, On-Demand Monitoring, Risk Command Center).
  - Multi-user JWT authentication, `owner_id` isolation, rate limiting, security headers, and Google Identity Services integration (mock-verified).
  - Vercel frontend deployment, `render.yaml`, PostgreSQL compatibility, and S3 storage abstraction.
- **In Progress (Awaiting External Configuration):**
  - Public backend deployment (Render free tier or equivalent), managed PostgreSQL connection, S3/R2 storage configuration, Google Cloud OAuth Client ID setup, and full public E2E verification.
- **Future Possibilities (Not Yet Implemented):**
  - Additional marketplace CSV templates beyond Marketplace A and B.
  - Scheduled/background catalog monitoring triggers.
  - Expanded evidence document parsers and richer catalog analytics.

---

## 17. Contribution and License

- **License:** This repository currently has **no `LICENSE` file** and no explicit open-source license has been declared. Reuse or redistribution permissions should not be assumed without contacting the repository owner.
- **Contributing:**
  1. Fork the repository and create a feature branch from `main`.
  2. Never commit `.env` files, API keys, database files, or uploaded evidence.
  3. Run `backend\.venv\Scripts\python.exe -m pytest -v` and `cd frontend && npm run build` before opening a pull request.
