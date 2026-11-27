import uuid
from pathlib import Path
from typing import Tuple
from fastapi import HTTPException, UploadFile, status
from app.config import settings

ALLOWED_EVIDENCE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".pdf", ".txt"}
ALLOWED_EVIDENCE_MIME_TYPES = {
    "image/jpeg",
    "image/png",
    "image/webp",
    "application/pdf",
    "text/plain",
}

ALLOWED_CSV_EXTENSIONS = {".csv"}


def _safe_resolve(base_dir: Path, filename: str) -> Path:
    safe_name = Path(filename).name
    if not safe_name or safe_name in {".", ".."}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid filename.",
        )
    target = (base_dir / safe_name).resolve()
    base_resolved = base_dir.resolve()
    try:
        target.relative_to(base_resolved)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid file path detected.",
        ) from exc
    return target


async def save_evidence_file(file: UploadFile) -> Tuple[str, str, int]:
    original_name = Path(file.filename or "evidence").name
    ext = Path(original_name).suffix.lower()
    if ext not in ALLOWED_EVIDENCE_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported file extension '{ext}'. Allowed: {', '.join(sorted(ALLOWED_EVIDENCE_EXTENSIONS))}",
        )

    content_type = (file.content_type or "application/octet-stream").lower()
    if content_type not in ALLOWED_EVIDENCE_MIME_TYPES and content_type != "application/octet-stream":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported MIME type '{content_type}'.",
        )

    data = await file.read()
    if not data:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is empty.",
        )
    if len(data) > settings.max_upload_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"File exceeds maximum size of {settings.max_upload_size_mb} MB.",
        )

    evidence_dir = settings.upload_path / "evidence"
    evidence_dir.mkdir(parents=True, exist_ok=True)
    stored_filename = f"{uuid.uuid4().hex}{ext}"
    target_path = _safe_resolve(evidence_dir, stored_filename)
    target_path.write_bytes(data)

    return stored_filename, content_type, len(data)


def get_evidence_file_path(stored_filename: str) -> Path:
    evidence_dir = settings.upload_path / "evidence"
    path = _safe_resolve(evidence_dir, stored_filename)
    if not path.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Evidence file not found on disk.",
        )
    return path


def delete_evidence_file(stored_filename: str) -> None:
    evidence_dir = settings.upload_path / "evidence"
    try:
        path = _safe_resolve(evidence_dir, stored_filename)
        if path.exists():
            path.unlink()
    except HTTPException:
        pass


async def save_audit_csv(file: UploadFile) -> Tuple[str, bytes]:
    original_name = Path(file.filename or "listings.csv").name
    ext = Path(original_name).suffix.lower()
    if ext not in ALLOWED_CSV_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only .csv files are supported for listing audits.",
        )

    data = await file.read()
    if not data:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded CSV file is empty.",
        )
    if len(data) > settings.max_upload_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"CSV exceeds maximum size of {settings.max_upload_size_mb} MB.",
        )

    csv_dir = settings.upload_path / "audits"
    csv_dir.mkdir(parents=True, exist_ok=True)
    stored_filename = f"{uuid.uuid4().hex}.csv"
    target_path = _safe_resolve(csv_dir, stored_filename)
    target_path.write_bytes(data)

    return stored_filename, data


def get_audit_csv_path(stored_filename: str) -> Path:
    csv_dir = settings.upload_path / "audits"
    path = _safe_resolve(csv_dir, stored_filename)
    if not path.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Audit CSV file not found on disk.",
        )
    return path
