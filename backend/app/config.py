import os
import secrets
from pathlib import Path
from typing import List
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


BASE_DIR = Path(__file__).resolve().parent.parent
_EPHEMERAL_DEV_JWT_SECRET = secrets.token_urlsafe(32)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(str(BASE_DIR / ".env"), str(BASE_DIR.parent / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "CatalogGuard AI"
    app_env: str = "development"
    database_url: str = f"sqlite:///{(BASE_DIR / 'data' / 'catalogguard.db').as_posix()}"
    upload_dir: str = str(BASE_DIR / "uploads")
    max_upload_size_mb: int = 10
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost"

    # Durable Object Storage ("local" or "s3")
    storage_backend: str = "local"
    s3_bucket: str = ""
    s3_endpoint_url: str = ""
    s3_region: str = "us-east-1"
    s3_access_key_id: str = ""
    s3_secret_access_key: str = ""

    # Authentication & Security
    jwt_secret_key: str = ""
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 720  # 12 hours
    google_client_id: str = ""
    firebase_project_id: str = ""
    firebase_service_account_json: str = ""
    firebase_service_account_path: str = ""

    # AI & Monitoring
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_vision_model: str = "gemini-3.5-flash-lite"
    gemini_timeout_seconds: int = 45
    gemini_vision_timeout_seconds: int = 22
    gemini_max_retries: int = 2
    monitoring_sla_hours: int = 24
    serverless_mode: bool = False

    @field_validator("gemini_timeout_seconds")
    @classmethod
    def _validate_gemini_timeout_seconds(cls, value: int) -> int:
        if value < 1 or value > 300:
            raise ValueError("GEMINI_TIMEOUT_SECONDS must be between 1 and 300.")
        return value

    @field_validator("gemini_vision_timeout_seconds")
    @classmethod
    def _validate_gemini_vision_timeout_seconds(cls, value: int) -> int:
        if value < 1 or value > 120:
            raise ValueError("GEMINI_VISION_TIMEOUT_SECONDS must be between 1 and 120.")
        return value

    @field_validator("gemini_max_retries")
    @classmethod
    def _validate_gemini_max_retries(cls, value: int) -> int:
        if value < 1 or value > 5:
            raise ValueError("GEMINI_MAX_RETRIES must be between 1 and 5.")
        return value

    @property
    def normalized_database_url(self) -> str:
        url = (self.database_url or "").strip()
        if url.startswith("postgres://"):
            return url.replace("postgres://", "postgresql+psycopg://", 1)
        if url.startswith("postgresql://") and "+psycopg" not in url:
            return url.replace("postgresql://", "postgresql+psycopg://", 1)
        return url

    @property
    def effective_jwt_secret(self) -> str:
        val = (self.jwt_secret_key or "").strip()
        if val and val != "change_me_to_a_long_random_secret":
            return val
        return _EPHEMERAL_DEV_JWT_SECRET

    @property
    def cors_origin_list(self) -> List[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_size_mb * 1024 * 1024

    @property
    def upload_path(self) -> Path:
        path = Path(self.upload_dir)
        if not path.is_absolute():
            path = BASE_DIR / path
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def s3_configured(self) -> bool:
        return (
            self.storage_backend.lower() == "s3"
            and bool(self.s3_bucket.strip())
            and bool(self.s3_access_key_id.strip())
            and bool(self.s3_secret_access_key.strip())
        )

    @property
    def gemini_configured(self) -> bool:
        key = (self.gemini_api_key or "").strip()
        return bool(key) and key != "your_gemini_api_key_here"

    @property
    def is_serverless(self) -> bool:
        return bool(
            self.serverless_mode
            or os.getenv("VERCEL")
            or os.getenv("AWS_LAMBDA_FUNCTION_NAME")
        )

    @property
    def firebase_configured(self) -> bool:
        return bool(
            (self.firebase_project_id or "").strip()
            or (self.firebase_service_account_json or "").strip()
            or (self.firebase_service_account_path or "").strip()
        )

    def validate_production_persistence(self) -> None:
        if (self.app_env or "").strip().lower() != "production":
            return
        if self.normalized_database_url.startswith("sqlite"):
            raise RuntimeError(
                "Production mode requires an external PostgreSQL DATABASE_URL; "
                "SQLite on ephemeral container storage is prohibited."
            )
        backend = (self.storage_backend or "").strip().lower()
        if backend == "database":
            return
        if not self.s3_configured:
            raise RuntimeError(
                "Production mode requires persistent storage "
                "(STORAGE_BACKEND=database or STORAGE_BACKEND=s3 with S3 credentials)."
            )


settings = Settings()
