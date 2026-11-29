from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session
from app.config import settings
from app.database import get_db

router = APIRouter(prefix="/api", tags=["health"])


@router.get("/health")
def health_check(db: Session = Depends(get_db)):
    db.execute(text("SELECT 1"))
    db_kind = "postgresql" if "postgresql" in settings.normalized_database_url else "sqlite"
    return {
        "status": "ok",
        "app": settings.app_name,
        "environment": settings.app_env,
        "database": "connected",
        "database_backend": db_kind,
        "storage_backend": settings.storage_backend,
        "database_storage_active": settings.storage_backend.lower() == "database",
        "s3_configured": settings.s3_configured,
        "gemini_configured": settings.gemini_configured,
        "google_auth_configured": bool(settings.google_client_id.strip()),
        "firebase_configured": settings.firebase_configured,
    }
