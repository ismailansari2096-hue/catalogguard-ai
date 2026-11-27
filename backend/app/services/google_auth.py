from typing import Optional
from fastapi import HTTPException, status
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token as google_id_token
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from app.config import settings
from app.models import User


def verify_google_id_token(credential: str) -> dict:
    """
    Verifies a Google Identity Services ID token credential using Google's official library.
    Validates signature, issuer, audience, expiration, subject, and verified email status.
    """
    client_id = (settings.google_client_id or "").strip()
    if not client_id:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Google Sign-In is not configured on the server.",
        )

    try:
        idinfo = google_id_token.verify_oauth2_token(
            credential,
            google_requests.Request(),
            client_id,
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired Google credential.",
        ) from exc

    issuer = idinfo.get("iss")
    if issuer not in {"accounts.google.com", "https://accounts.google.com"}:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid Google token issuer.",
        )

    if idinfo.get("aud") != client_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Google token audience mismatch.",
        )

    sub = (idinfo.get("sub") or "").strip()
    email = (idinfo.get("email") or "").strip().lower()
    email_verified = idinfo.get("email_verified") is True

    if not sub or not email or not email_verified:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Google account must have a verified email address.",
        )

    return {
        "sub": sub,
        "email": email,
        "name": (idinfo.get("name") or email.split("@")[0]).strip()[:150],
        "picture": (idinfo.get("picture") or "").strip()[:500] or None,
    }


def authenticate_google_user(db: Session, credential: str) -> User:
    """
    Finds, links, or creates a CatalogGuard AI User from a verified Google ID token.
    Never creates duplicate identities and never links unverified emails.
    """
    claims = verify_google_id_token(credential)
    sub = claims["sub"]
    email = claims["email"]
    name = claims["name"]
    picture: Optional[str] = claims["picture"]

    # 1. Existing Google-linked user by unique subject identifier
    user = db.query(User).filter(User.google_sub == sub).first()
    if user:
        if not user.is_active:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="User account is inactive.",
            )
        updated = False
        if picture and not user.avatar_url:
            user.avatar_url = picture
            updated = True
        if updated:
            db.commit()
            db.refresh(user)
        return user

    # 2. Existing email/password user with verified matching email -> secure link
    existing_by_email = db.query(User).filter(User.email == email).first()
    if existing_by_email:
        if not existing_by_email.is_active:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="User account is inactive.",
            )
        if existing_by_email.google_sub and existing_by_email.google_sub != sub:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="This email is already linked to a different Google account.",
            )
        existing_by_email.google_sub = sub
        if picture and not existing_by_email.avatar_url:
            existing_by_email.avatar_url = picture
        existing_by_email.auth_provider = (
            "email+google" if existing_by_email.password_hash else "google"
        )
        try:
            db.commit()
            db.refresh(existing_by_email)
            return existing_by_email
        except IntegrityError:
            db.rollback()
            concurrent = db.query(User).filter(User.google_sub == sub).first()
            if concurrent:
                return concurrent
            raise

    # 3. Brand-new Google user
    new_user = User(
        email=email,
        full_name=name,
        password_hash=None,
        auth_provider="google",
        google_sub=sub,
        avatar_url=picture,
        is_active=True,
    )
    db.add(new_user)
    try:
        db.commit()
        db.refresh(new_user)
        return new_user
    except IntegrityError:
        db.rollback()
        concurrent = (
            db.query(User)
            .filter((User.google_sub == sub) | (User.email == email))
            .first()
        )
        if concurrent:
            return concurrent
        raise
