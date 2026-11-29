import os
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

import jwt as pyjwt
from fastapi.testclient import TestClient
from firebase_admin import auth as fb_admin_auth

_TEST_DIR = Path(tempfile.mkdtemp(prefix="catalogguard_fb_test_"))
os.environ["DATABASE_URL"] = f"sqlite:///{(_TEST_DIR / 'fb_test.db').as_posix()}"
os.environ["UPLOAD_DIR"] = str(_TEST_DIR / "uploads")
os.environ["GEMINI_API_KEY"] = ""

from app.config import settings  # noqa: E402
from app.main import app  # noqa: E402


def _fake_rs256_token(sub: str = "fb-uid-1") -> str:
    # Header has alg=RS256 & kid so get_current_user routes to Firebase verification
    return pyjwt.encode(
        {"sub": sub},
        "dummy-secret",
        algorithm="HS256",
        headers={"alg": "RS256", "kid": "test-kid-1"},
    )


def _mock_rs256_jwt(uid: str) -> str:
    # Construct an unsigned JWT with RS256 + kid header for routing tests
    import base64
    import json

    def b64(obj: dict) -> str:
        raw = json.dumps(obj, separators=(",", ":")).encode("utf-8")
        return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")

    return f"{b64({'alg': 'RS256', 'typ': 'JWT', 'kid': 'kid-1'})}.{b64({'sub': uid})}.fakesig"


def test_firebase_id_token_auto_provisions_and_isolates_users():
    tok_a = _mock_rs256_jwt("fb-uid-alice")
    tok_b = _mock_rs256_jwt("fb-uid-bob")

    decoded_map = {
        tok_a: {
            "uid": "fb-uid-alice",
            "email": "alice.fb@example.com",
            "email_verified": True,
            "name": "Alice Firebase",
            "firebase": {"sign_in_provider": "password"},
        },
        tok_b: {
            "uid": "fb-uid-bob",
            "email": "bob.fb@example.com",
            "email_verified": True,
            "name": "Bob Firebase",
            "firebase": {"sign_in_provider": "google.com"},
        },
    }

    with TestClient(app) as client:
        with patch.object(settings, "firebase_project_id", "catalogguard-test"):
            with patch("app.services.firebase_auth._has_service_account_creds", return_value=True):
                with patch("app.services.firebase_auth._get_firebase_app", return_value=MagicMock()):
                    with patch.object(
                        fb_admin_auth,
                        "verify_id_token",
                        side_effect=lambda t, app=None: decoded_map[t],
                    ):
                        me_a = client.get("/api/auth/me", headers={"Authorization": f"Bearer {tok_a}"})
                        assert me_a.status_code == 200
                        assert me_a.json()["email"] == "alice.fb@example.com"
                        assert me_a.json()["auth_provider"] == "firebase"

                        prod = client.post(
                            "/api/products",
                            headers={"Authorization": f"Bearer {tok_a}"},
                            json={"sku": "FB-ISO-01", "name": "FB Shirt", "category": "Apparel"},
                        )
                        assert prod.status_code == 201
                        pid = prod.json()["id"]

                        me_b = client.get("/api/auth/me", headers={"Authorization": f"Bearer {tok_b}"})
                        assert me_b.status_code == 200
                        assert me_b.json()["auth_provider"] == "google"

                        # Bob cannot see or access Alice's product
                        assert client.get(f"/api/products/{pid}", headers={"Authorization": f"Bearer {tok_b}"}).status_code == 404
                        assert client.get("/api/products", headers={"Authorization": f"Bearer {tok_b}"}).json() == []

                        client.delete(f"/api/products/{pid}", headers={"Authorization": f"Bearer {tok_a}"})


def test_firebase_expired_and_invalid_tokens_rejected():
    tok = _mock_rs256_jwt("fb-uid-expired")

    with TestClient(app) as client:
        # Unconfigured server rejects RS256 token
        with patch.object(settings, "firebase_project_id", ""):
            with patch.object(settings, "firebase_service_account_json", ""):
                with patch.object(settings, "firebase_service_account_path", ""):
                    r_unconf = client.get("/api/auth/me", headers={"Authorization": f"Bearer {tok}"})
                    assert r_unconf.status_code == 401

        with patch.object(settings, "firebase_project_id", "catalogguard-test"):
            with patch("app.services.firebase_auth._has_service_account_creds", return_value=True):
                with patch("app.services.firebase_auth._get_firebase_app", return_value=MagicMock()):
                    with patch.object(
                        fb_admin_auth,
                        "verify_id_token",
                        side_effect=fb_admin_auth.ExpiredIdTokenError("expired", Exception("exp")),
                    ):
                        r_exp = client.get("/api/auth/me", headers={"Authorization": f"Bearer {tok}"})
                        assert r_exp.status_code == 401
                        assert "expired" in r_exp.json()["detail"].lower()

                    with patch.object(
                        fb_admin_auth,
                        "verify_id_token",
                        side_effect=fb_admin_auth.InvalidIdTokenError("bad"),
                    ):
                        r_bad = client.get("/api/auth/me", headers={"Authorization": f"Bearer {tok}"})
                        assert r_bad.status_code == 401


def test_firebase_links_existing_verified_email_account_without_losing_data():
    tok_link = _mock_rs256_jwt("fb-uid-linked")
    with TestClient(app) as client:
        reg = client.post(
            "/api/auth/register",
            json={
                "email": "legacy.seller@example.com",
                "full_name": "Legacy Seller",
                "password": "Password123!",
            },
        )
        if reg.status_code == 409:
            reg = client.post(
                "/api/auth/login",
                json={"email": "legacy.seller@example.com", "password": "Password123!"},
            )
        legacy_token = reg.json()["access_token"]
        legacy_id = reg.json()["user"]["id"]

        prod = client.post(
            "/api/products",
            headers={"Authorization": f"Bearer {legacy_token}"},
            json={"sku": "LEGACY-FB-01", "name": "Legacy Item", "category": "Apparel"},
        )
        assert prod.status_code == 201
        pid = prod.json()["id"]

        with patch.object(settings, "firebase_project_id", "catalogguard-test"):
            with patch("app.services.firebase_auth._has_service_account_creds", return_value=True):
                with patch("app.services.firebase_auth._get_firebase_app", return_value=MagicMock()):
                    with patch.object(
                        fb_admin_auth,
                        "verify_id_token",
                        return_value={
                            "uid": "fb-uid-linked",
                            "email": "legacy.seller@example.com",
                            "email_verified": True,
                            "name": "Legacy Seller",
                            "firebase": {"sign_in_provider": "password"},
                        },
                    ):
                        me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {tok_link}"})
                        assert me.status_code == 200
                        assert me.json()["id"] == legacy_id

                        # Linked user retains ownership of pre-existing products
                        detail = client.get(f"/api/products/{pid}", headers={"Authorization": f"Bearer {tok_link}"})
                        assert detail.status_code == 200
                        assert detail.json()["sku"] == "LEGACY-FB-01"

            # Different Firebase UID with same email cannot overwrite existing firebase_uid
            tok_hijack = _mock_rs256_jwt("fb-uid-other")
            with patch("app.services.firebase_auth.google_id_token.verify_firebase_token", return_value={
                "user_id": "fb-uid-other",
                "email": "legacy.seller@example.com",
                "email_verified": True,
            }):
                conflict = client.get("/api/auth/me", headers={"Authorization": f"Bearer {tok_hijack}"})
                assert conflict.status_code == 409

        client.delete(f"/api/products/{pid}", headers={"Authorization": f"Bearer {legacy_token}"})


def test_firebase_project_id_only_verification_path():
    tok = _mock_rs256_jwt("fb-uid-projonly")
    with TestClient(app) as client:
        with patch.object(settings, "firebase_project_id", "catalogguard-proj-only"):
            with patch.object(settings, "firebase_service_account_json", ""):
                with patch.object(settings, "firebase_service_account_path", ""):
                    with patch(
                        "app.services.firebase_auth.google_id_token.verify_firebase_token",
                        return_value={
                            "user_id": "fb-uid-projonly",
                            "email": "projonly@example.com",
                            "email_verified": True,
                            "name": "Project Only User",
                        },
                    ) as mock_verify:
                        res = client.get("/api/auth/me", headers={"Authorization": f"Bearer {tok}"})
                        assert res.status_code == 200
                        assert res.json()["email"] == "projonly@example.com"
                        mock_verify.assert_called_once()
