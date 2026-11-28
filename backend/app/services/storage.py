import uuid
from pathlib import Path
from typing import Optional, Tuple
import boto3
from botocore.config import Config as BotoConfig
from botocore.exceptions import ClientError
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


def _s3_client():
    kwargs = {
        "aws_access_key_id": settings.s3_access_key_id.strip(),
        "aws_secret_access_key": settings.s3_secret_access_key.strip(),
        "region_name": settings.s3_region.strip() or "us-east-1",
        "config": BotoConfig(signature_version="s3v4"),
    }
    if settings.s3_endpoint_url.strip():
        kwargs["endpoint_url"] = settings.s3_endpoint_url.strip()
    return boto3.client("s3", **kwargs)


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
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"File exceeds maximum size of {settings.max_upload_size_mb} MB.",
        )

    stored_filename = f"{uuid.uuid4().hex}{ext}"

    if settings.s3_configured:
        try:
            s3 = _s3_client()
            s3.put_object(
                Bucket=settings.s3_bucket.strip(),
                Key=f"evidence/{stored_filename}",
                Body=data,
                ContentType=content_type,
            )
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Failed to store evidence in object storage.",
            ) from exc
    else:
        evidence_dir = settings.upload_path / "evidence"
        evidence_dir.mkdir(parents=True, exist_ok=True)
        target_path = _safe_resolve(evidence_dir, stored_filename)
        target_path.write_bytes(data)

    return stored_filename, content_type, len(data)


def read_evidence_bytes(stored_filename: str) -> bytes:
    safe_name = Path(stored_filename).name
    if settings.s3_configured:
        s3 = _s3_client()
        try:
            obj = s3.get_object(Bucket=settings.s3_bucket.strip(), Key=f"evidence/{safe_name}")
            return obj["Body"].read()
        except ClientError as exc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Evidence object not found in storage.",
            ) from exc

    evidence_dir = settings.upload_path / "evidence"
    path = _safe_resolve(evidence_dir, safe_name)
    if not path.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Evidence file not found on disk.",
        )
    return path.read_bytes()


def delete_evidence_file(stored_filename: str) -> None:
    safe_name = Path(stored_filename).name
    if settings.s3_configured:
        try:
            _s3_client().delete_object(
                Bucket=settings.s3_bucket.strip(),
                Key=f"evidence/{safe_name}",
            )
        except Exception:
            pass
        return

    evidence_dir = settings.upload_path / "evidence"
    try:
        path = _safe_resolve(evidence_dir, safe_name)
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
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"CSV exceeds maximum size of {settings.max_upload_size_mb} MB.",
        )

    stored_filename = f"{uuid.uuid4().hex}.csv"
    if settings.s3_configured:
        _s3_client().put_object(
            Bucket=settings.s3_bucket.strip(),
            Key=f"audits/{stored_filename}",
            Body=data,
            ContentType="text/csv",
        )
    else:
        csv_dir = settings.upload_path / "audits"
        csv_dir.mkdir(parents=True, exist_ok=True)
        target_path = _safe_resolve(csv_dir, stored_filename)
        target_path.write_bytes(data)

    return stored_filename, data


def read_audit_csv_bytes(stored_filename: str) -> bytes:
    safe_name = Path(stored_filename).name
    if settings.s3_configured:
        try:
            obj = _s3_client().get_object(
                Bucket=settings.s3_bucket.strip(),
                Key=f"audits/{safe_name}",
            )
            return obj["Body"].read()
        except ClientError as exc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Audit CSV not found in storage.",
            ) from exc

    csv_dir = settings.upload_path / "audits"
    path = _safe_resolve(csv_dir, safe_name)
    if not path.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Audit CSV file not found on disk.",
        )
    return path.read_bytes()


def delete_audit_csv_file(stored_filename: Optional[str]) -> None:
    if not stored_filename:
        return
    safe_name = Path(stored_filename).name
    if settings.s3_configured:
        try:
            _s3_client().delete_object(
                Bucket=settings.s3_bucket.strip(),
                Key=f"audits/{safe_name}",
            )
        except Exception:
            pass
        return
    csv_dir = settings.upload_path / "audits"
    try:
        path = _safe_resolve(csv_dir, safe_name)
        if path.exists():
            path.unlink()
    except HTTPException:
        pass
