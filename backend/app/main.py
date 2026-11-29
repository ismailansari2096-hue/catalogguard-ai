import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.config import settings
from app.database import init_db
from app.routers import agents, ai, approvals, audits, auth, dashboard, evidence, health, monitoring, products, risk
from app.services.agent_orchestrator import recover_stale_agent_runs

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings.validate_production_persistence()
    if (settings.app_env or "").strip().lower() != "production":
        init_db()
    recover_stale_agent_runs()
    if settings.storage_backend.lower() not in ("s3", "database") and not settings.is_serverless:
        settings.upload_path.mkdir(parents=True, exist_ok=True)
    yield


app = FastAPI(
    title=settings.app_name,
    description="Evidence-backed AI product listing intelligence platform",
    version="1.0.0",
    lifespan=lifespan,
    docs_url=None if settings.app_env == "production" else "/docs",
    redoc_url=None,
    openapi_url=None if settings.app_env == "production" else "/openapi.json",
)


@app.middleware("http")
async def add_security_headers(request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    return response

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health.router)
app.include_router(auth.router)
app.include_router(dashboard.router)
app.include_router(products.router)
app.include_router(evidence.router)
app.include_router(ai.router)
app.include_router(audits.router)
app.include_router(approvals.router)
app.include_router(agents.router)
app.include_router(monitoring.router)
app.include_router(risk.router)
