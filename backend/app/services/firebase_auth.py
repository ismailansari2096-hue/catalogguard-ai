import json
import logging
from threading import Lock
from typing import Optional
import firebase_admin
from firebase_admin import auth as firebase_admin_auth, credentials
from fastapi import HTTPException, status
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token as google_id_token
from sqlalchemy.orm import Session
from app.config import settings
from app.models import User

logger = logging.getLogger("catalogguard.firebase_auth")
_INIT_LOCK = Lock()
_FIREBASE_APP: Optional[firebase_admin.App] = None


def _has_service_account_creds() -> bool:
    return bool(
        (settings.firebase_service_account_json or "").strip()
        or (settings.firebase_service_account_path or "").strip()
    )


def _get_firebase_app() -> firebase_admin.App:
    global _FIREBASE_APP
    if _FIREBASE_APP is not None:
        return _FIREBASE_APP

    with _INIT_LOCK:
        if _FIREBASE_APP is not None:
            return _FIREBASE_APP

        if firebase_admin._apps:
            _FIREBASE_APP = firebase_admin.get_app()
            return _FIREBASE_APP

        sa_json = (settings.firebase_service_account_json or "").strip()
        sa_path = (settings.firebase_service_account_path or "").strip()
        project_id = (settings.firebase_project_id or "").strip()

        if sa_json:
            try:
                info = json.loads(sa_json)
            except json.JSONDecodeError as exc:
                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail="Invalid FIREBASE_SERVICE_ACCOUNT_JSON configuration.",
                ) from exc
            cred = credentials.Certificate(info)
            options = {"projectId": project_id or info.get("project_id")} if (project_id or info.get("project_id")) else None
            _FIREBASE_APP = firebase_admin.initialize_app(cred, options=options)
            return _FIREBASE_APP

        if sa_path:
            cred = credentials.Certificate(sa_path)
            options = {"projectId": project_id} if project_id else None
            _FIREBASE_APP = firebase_admin.initialize_app(cred, options=options)
            return _FIREBASE_APP

        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Firebase service account credentials are not configured.",
            headers={"WWW-Authenticate": "Bearer"},
        )


def verify_firebase_id_token(id_token: str) -> dict:
    if not settings.firebase_configured:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Firebase authentication is not configured on the server.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if _has_service_account_creds():
        app = _get_firebase_app()
        try:
            decoded = firebase_admin_auth.verify_id_token(id_token, app=app)
        except firebase_admin_auth.ExpiredIdTokenError as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Firebase session expired. Please sign in again.",
                headers={"WWW-Authenticate": "Bearer"},
            ) from exc
        except (
            firebase_admin_auth.RevokedIdTokenError,
            firebase_admin_auth.InvalidIdTokenError,
            firebase_admin_auth.CertificateFetchError,
            ValueError,
        ) as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid Firebase authentication token.",
                headers={"WWW-Authenticate": "Bearer"},
            ) from exc
    else:
        project_id = (settings.firebase_project_id or "").strip()
        try:
            decoded = google_id_token.verify_firebase_token(
                id_token,
                google_requests.Request(),
                audience=project_id,
            )
        except ValueError as exc:
            detail = (
                "Firebase session expired. Please sign in again."
                if "expired" in str(exc).lower()
                else "Invalid Firebase authentication token."
            )
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=detail,
                headers={"WWW-Authenticate": "Bearer"},
            ) from exc
        if "uid" not in decoded and decoded.get("user_id"):
            decoded["uid"] = decoded["user_id"]
        elif "uid" not in decoded and decoded.get("sub"):
            decoded["uid"] = decoded["sub"]

    if not decoded.get("uid"):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid Firebase token payload.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return decoded


def resolve_or_create_firebase_user(db: Session, decoded: dict) -> User:
    uid = str(decoded["uid"]).strip()
    email = (decoded.get("email") or "").strip().lower()
    email_verified = bool(decoded.get("email_verified", False))
    name = (decoded.get("name") or "").strip()
    picture = decoded.get("picture")
    sign_in_provider = ((decoded.get("firebase") or {}).get("sign_in_provider") or "firebase").lower()

    user = db.query(User).filter(User.firebase_uid == uid).first()
    if user is None and email and email_verified:
        # Safe compatibility migration: link existing verified-email account only if not already linked to another UID
        existing = db.query(User).filter(User.email == email).first()
        if existing is not None:
            if existing.firebase_uid and existing.firebase_uid != uid:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="This email is already linked to a different Firebase account.",
                )
            existing.firebase_uid = uid
            if picture and not existing.avatar_url:
                existing.avatar_url = picture
            db.commit()
            db.refresh(existing)
            user = existing

    if user is None:
        if not email:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Firebase account must include an email address.",
                headers={"WWW-Authenticate": "Bearer"},
            )
        provider_label = "google" if "google" in sign_in_provider else "firebase"
        user = User(
            email=email,
            full_name=name or email.split("@", 1)[0],
            firebase_uid=uid,
            auth_provider=provider_label,
            avatar_url=picture,
            is_active=True,
        )
        db.add(user)
        db.commit()
        db.refresh(user)

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is inactive.",
        )
    return user
