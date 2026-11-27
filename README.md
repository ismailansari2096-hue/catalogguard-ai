# CatalogGuard AI 2.0

**Evidence-backed Agentic Product Intelligence & Listing Verification Platform**

Built for **Code to Cart: AI × E-commerce Hackathon** (KartAI × CodeXcelerate) by **Team BEYOND LIMMITS**.

---

## Overview

CatalogGuard AI 2.0 helps e-commerce sellers audit, verify, monitor, and optimize product listings across marketplaces using verifiable evidence, deterministic rules, and human-in-the-loop AI agents:

1. **Product Master & Evidence Management (v1.0)** — Single source of truth for SKUs, core attributes, and seller-confirmed facts linked to uploaded product images, care labels, supplier specs, invoices, and compliance certificates.
2. **Deterministic Listing Audit Engine (v1.0)** — Imports Marketplace A (Amazon-style) and Marketplace B (Flipkart/D2C) CSV feeds, validates headers, detects missing fields and exact conflicts, normalizes equivalent terminology (e.g., `Navy Blue` vs `Dark Blue` vs `Black`), and flags unsupported regulated claims (`Organic`, `Pure Silk`, `Waterproof`, `Certified`, `Hypoallergenic`).
3. **Agentic Orchestration (M1)** — `MasterOrchestrator` state machine with Alembic migrations, idempotency protection, stale-run recovery, step-by-step execution logs, and partial-failure resilience.
4. **Evidence Intelligence & Visual Intelligence Agents (M2)** — Extracts structured attributes from labels/documents and compares product evidence images against Product Master and marketplace listings (`clear_observation`, `possible_mismatch`, `inconclusive`).
5. **Listing Optimization Agent (M3)** — Generates marketplace-adapted titles, short/detailed descriptions, and highlights strictly grounded in **confirmed** Product Master attributes, stripping ungrounded claims.
6. **Catalog Monitoring Agent (M4)** — Deterministically detects catalog drift, recurring conflicts, high-risk pending items, and overdue SLA reviews.
7. **Catalog Risk Intelligence & Command Center (M5)** — Computes explainable `0–100` product risk scores, overall catalog health score, risk distribution, and a filterable priority queue.

---

## Architecture & Tech Stack

- **Frontend:** React, TypeScript, Vite, Tailwind CSS, Lucide Icons
- **Backend:** Python, FastAPI, Pydantic, SQLAlchemy, Alembic, Pandas
- **Database:** SQLite (persistent local file or Docker volume, managed via Alembic migrations)
- **AI:** Google Gemini API (`google-genai`, `gemini-3.8-flash`) with strict Pydantic schema validation and deterministic fallbacks

---

## Safety & Human Approval Model

- **Mandatory Seller Confirmation:** AI-extracted attributes (`is_confirmed=False`) and agent findings (`review_status="pending"`) never overwrite confirmed Product Master data automatically.
- **No Autonomous Publishing:** Corrected CSVs are exported only after explicit seller approval; rejected suggestions preserve original marketplace values in `ApprovalHistory`.
- **No Authenticity Certification:** Uploading a certificate or running risk scoring never certifies organic status, material authenticity, or regulatory compliance.

---

## Local Development & Environment Configuration

### 1. Environment Variables

Copy `.env.example` to `backend/.env` and configure:

```bash
cp .env.example backend/.env
```

Key variables:
- `GEMINI_API_KEY`: Google Gemini API key (never commit real keys; if unset, deterministic audits, monitoring, and risk scoring still work, while AI steps report `unavailable`).
- `GEMINI_MODEL`: Defaults to `gemini-3.8-flash`.
- `MONITORING_SLA_HOURS`: Review SLA threshold in hours (default `24`).
- `DATABASE_URL`: Defaults to `sqlite:///./data/catalogguard.db`.
- `UPLOAD_DIR`: Defaults to `./uploads`.
- `MAX_UPLOAD_SIZE_MB`: Defaults to `10`.
- `CORS_ORIGINS`: Comma-separated allowed origins.

### 2. Backend & Frontend Setup

```bash
# Backend
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000

# Frontend (new terminal)
cd frontend
npm install
npm run dev
```

---

## Docker Deployment

`docker-compose.yml` runs the FastAPI backend and Nginx-served React frontend with persistent Docker volumes (`catalogguard_data` for SQLite and `catalogguard_uploads` for evidence/CSVs):

```bash
docker compose up --build -d
```

- Web UI: `http://localhost`
- Health Check: `http://localhost/api/health`

---

## API Overview

- **Health & Dashboard:** `GET /api/health`, `GET /api/dashboard`
- **Products & Evidence:** `/api/products`, `/api/products/{id}/master/confirm`, `/api/products/{id}/evidence`, `/api/evidence/{id}/extract`
- **Audits & Export:** `/api/audits/templates`, `/api/audits/run`, `/api/audits/{id}/export`, `/api/issues/{id}/{approve,reject,history}`
- **Agents:** `POST /api/agents/runs`, `GET /api/agents/runs`, `GET /api/agents/runs/{id}`, `POST /api/agents/findings/{id}/{approve,reject,history}`
- **Monitoring:** `POST /api/monitoring/runs`, `GET /api/monitoring/{summary,alerts,affected-products}`
- **Risk Intelligence:** `POST /api/risk/analyze`, `GET /api/risk/{summary,products,products/{id},factors/{id}}`

---

## Testing

```bash
# Backend pytest suite (uses isolated temp SQLite & mocked Gemini)
cd backend
.\.venv\Scripts\python.exe -m pytest -v

# Frontend TypeScript & production build
cd frontend
npm run build
```

---

## Hackathon Demo Sequence (5–7 Minutes)

1. **Create & Confirm Product Master:** Add a product (e.g., `Classic Cotton Shirt`, `Navy Blue`, `100% Cotton`), upload `backend/sample_data/sample_care_label.png`, trigger Gemini Vision extraction, and confirm Product Master.
2. **Run Marketplace Audit:** Upload `backend/sample_data/marketplace_a_template.csv` in **Listing Audits** to inspect exact conflicts, `Dark Blue` vs `Navy Blue` terminology normalization, missing fields, and unsupported `Organic` claim flags.
3. **Approve / Reject & Export:** Approve a fix, reject an equivalent term, inspect **Approval History**, and export the corrected CSV.
4. **Agent Activity & Optimization:** Click **Run Visual Audit** or **Generate Listing Suggestions** from Product Detail to view the live orchestrator timeline, grounded copy, warnings, and **Copy** action.
5. **Monitoring & Risk Command Center:** Open **Monitoring** to run a deterministic scan (drift, recurring conflicts, SLA alerts), then open **Risk Command Center** (`/risk`) to inspect the Catalog Health Score, Risk Distribution, and Priority Queue.

---

## Known Limitations

- Single-workspace setup (no user authentication/RBAC yet).
- No live marketplace API publishing (exports validated CSVs for seller upload).
- Live Gemini Vision/Copy quality and latency depend on upstream Google Gemini API availability.


## Production Deployment (Vercel + Managed PostgreSQL + S3)

CatalogGuard AI 2.0 supports multi-user JWT authentication, per-user workspace isolation, managed PostgreSQL, and S3-compatible object storage (Cloudflare R2, AWS S3, Supabase Storage).

### 1. Backend (Render / Railway / Cloud Run)
- Deploy `backend/Dockerfile` (or use `render.yaml` Blueprint at repo root).
- Set required environment variables:
  - `APP_ENV=production`
  - `DATABASE_URL=postgresql://...` (auto-normalized to `postgresql+psycopg://...`)
  - `JWT_SECRET_KEY=<strong-random-secret>`
  - `GEMINI_API_KEY=<your-gemini-key>`
  - `CORS_ORIGINS=https://your-app.vercel.app`
  - `STORAGE_BACKEND=s3`, `S3_BUCKET`, `S3_ENDPOINT_URL`, `S3_REGION`, `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY`
- Alembic automatically upgrades to `head` (`0005_add_users_and_ownership`) on startup.

### 2. Migrating Existing SQLite Data to PostgreSQL
```bash
cd backend
python -m app.scripts.migrate_sqlite_to_postgres \
  --sqlite-url sqlite:///./data/catalogguard.db \
  --postgres-url postgresql://USER:PASS@HOST:5432/DBNAME
```

### 3. Frontend (Vercel)
- Connect the GitHub repository to Vercel with Root Directory set to `frontend` (`frontend/vercel.json` handles SPA rewrites).
- Set `VITE_API_BASE_URL=https://<your-backend-domain>/api` in Vercel Environment Variables and deploy.

### 4. Google Sign-In (Google Identity Services) Setup
1. Open Google Cloud Console and create/select a project.
2. Go to **APIs & Services -> OAuth consent screen**:
   - Application name: `CatalogGuard AI`
   - Add authorized domain (e.g. `vercel.app` or your custom domain).
   - Publish the consent screen (or add judge/tester emails if in Testing mode).
3. Go to **APIs & Services -> Credentials -> Create Credentials -> OAuth client ID**:
   - Application type: **Web application**
   - Authorized JavaScript origins:
     - `https://your-production-domain.vercel.app`
     - `http://localhost` and `http://localhost:5173` (development only)
4. Set the **same** Web Client ID in both environments:
   - Backend (`GOOGLE_CLIENT_ID`)
   - Frontend (`VITE_GOOGLE_CLIENT_ID`)
