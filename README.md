# CatalogGuard AI

**Evidence-backed AI product listing intelligence platform**

Built for **Code to Cart: AI × E-commerce Hackathon** (KartAI × CodeXcelerate) by **Team BEYOND LIMMITS**.

---

## Overview

CatalogGuard AI helps e-commerce sellers maintain accurate, consistent, and evidence-backed product listings across marketplaces:

1. **Product Management & Authoritative Product Master** — Maintain a single source of truth for SKUs, core attributes, and seller-confirmed facts linked to supporting evidence.
2. **Evidence Management** — Upload product photos, care labels/tags, supplier spec sheets, invoices, and compliance certificates with secure storage and previewing.
3. **Gemini Vision AI Extraction** — Extract structured attributes and detected claims from uploaded evidence using Google Gemini (`google-genai`), validated with Pydantic. AI suggestions remain unconfirmed until reviewed by the seller.
4. **Deterministic Listing Audit Engine** — Import marketplace CSV feeds (supporting **Marketplace A** Amazon-style and **Marketplace B** Flipkart/D2C templates), validate headers, detect missing fields, identify exact conflicts, and normalize equivalent terminology (e.g., `Navy Blue` vs `Dark Blue` vs `Black`).
5. **Unsupported Claim Detection** — Flag high-risk claims (`Organic`, `Pure Silk`, `Waterproof`, `Certified`, `Hypoallergenic`) when supporting evidence is missing.
6. **Seller Approval Workflow & CSV Export** — Approve or reject suggested corrections with full approval history and export corrected marketplace CSVs preserving the original template format.

---

## Tech Stack

- **Frontend:** React, TypeScript, Vite, Tailwind CSS, Lucide Icons
- **Backend:** Python, FastAPI, Pydantic, SQLAlchemy, Pandas
- **Database:** SQLite (persistent local file or mounted volume)
- **AI:** Google Gemini API (`google-genai`)

---

## Local Development

### 1. Environment Variables

Copy `.env.example` to `backend/.env` and configure your Gemini API key:

```bash
cp .env.example backend/.env
```

Key variables:
- `GEMINI_API_KEY`: Your Google Gemini API key (never commit real keys; if unset, deterministic audits and manual Product Master still work, and AI extraction reports `unavailable`).
- `GEMINI_MODEL`: Defaults to `gemini-3.8-flash`.
- `DATABASE_URL`: Defaults to `sqlite:///./data/catalogguard.db`.
- `UPLOAD_DIR`: Defaults to `./uploads`.
- `MAX_UPLOAD_SIZE_MB`: Defaults to `10`.
- `CORS_ORIGINS`: Comma-separated allowed origins (default `http://localhost:5173,http://127.0.0.1:5173`).

### 2. Backend Setup

```bash
cd backend
python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

Health check: `GET http://localhost:8000/api/health`

### 3. Frontend Setup

```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173` in your browser. Vite proxies `/api/*` requests to `http://localhost:8000`.

---

## Testing

Run the end-to-end backend test suite:

```bash
cd backend
.\.venv\Scripts\python.exe -m pytest -v
```

Build the frontend production bundle:

```bash
cd frontend
npm run build
```

---

## Deployment (Docker Compose)

`docker-compose.yml` packages the FastAPI backend and Nginx-served React frontend with persistent volumes (`catalogguard_data` for SQLite and `catalogguard_uploads` for evidence/CSV files):

```bash
docker compose up --build -d
```
