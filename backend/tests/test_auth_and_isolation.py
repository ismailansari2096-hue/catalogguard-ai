import os
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

_TEST_DIR = Path(tempfile.mkdtemp(prefix="catalogguard_auth_"))
os.environ["DATABASE_URL"] = f"sqlite:///{(_TEST_DIR / 'auth_test.db').as_posix()}"
os.environ["UPLOAD_DIR"] = str(_TEST_DIR / "uploads")
os.environ["GEMINI_API_KEY"] = ""

from app.config import Settings  # noqa: E402
from app.main import app  # noqa: E402
from app.services import storage  # noqa: E402


@pytest.fixture()
def client():
    with TestClient(app) as c:
        yield c


def test_unauthenticated_requests_rejected(client: TestClient):
    assert client.get("/api/auth/me").status_code == 401
    assert client.get("/api/dashboard").status_code == 401
    assert client.get("/api/products").status_code == 401
    assert client.get("/api/audits").status_code == 401
    assert client.get("/api/agents/runs").status_code == 401
    assert client.get("/api/monitoring/summary").status_code == 401
    assert client.get("/api/risk/summary").status_code == 401
    # Health stays public
    assert client.get("/api/health").status_code == 200


def test_register_login_and_cross_user_isolation(client: TestClient):
    # User A registers
    r_a = client.post(
        "/api/auth/register",
        json={"email": "alice@example.com", "password": "AlicePassword123!", "full_name": "Alice"},
    )
    assert r_a.status_code == 201
    token_a = r_a.json()["access_token"]
    headers_a = {"Authorization": f"Bearer {token_a}"}

    # Duplicate email rejected
    dup = client.post(
        "/api/auth/register",
        json={"email": "alice@example.com", "password": "AlicePassword123!", "full_name": "Alice"},
    )
    assert dup.status_code == 409

    # Wrong password rejected
    bad = client.post(
        "/api/auth/login",
        json={"email": "alice@example.com", "password": "WrongPassword"},
    )
    assert bad.status_code == 401

    # User B registers
    r_b = client.post(
        "/api/auth/register",
        json={"email": "bob@example.com", "password": "BobPassword123!", "full_name": "Bob"},
    )
    assert r_b.status_code == 201
    token_b = r_b.json()["access_token"]
    headers_b = {"Authorization": f"Bearer {token_b}"}

    # User A creates a product with SKU "SHARED-SKU-01"
    p_a = client.post(
        "/api/products",
        headers=headers_a,
        json={"sku": "SHARED-SKU-01", "name": "Alice Shirt", "category": "Apparel"},
    )
    assert p_a.status_code == 201
    pid_a = p_a.json()["id"]

    # User B can also use the same SKU in their own isolated workspace
    p_b = client.post(
        "/api/products",
        headers=headers_b,
        json={"sku": "SHARED-SKU-01", "name": "Bob Shirt", "category": "Apparel"},
    )
    assert p_b.status_code == 201
    pid_b = p_b.json()["id"]
    assert pid_a != pid_b

    # User B cannot see or mutate User A's product
    assert client.get(f"/api/products/{pid_a}", headers=headers_b).status_code == 404
    assert client.put(f"/api/products/{pid_a}", headers=headers_b, json={"name": "Hacked"}).status_code == 404
    assert client.delete(f"/api/products/{pid_a}", headers=headers_b).status_code == 404
    assert client.get(f"/api/risk/products/{pid_a}", headers=headers_b).status_code == 404
    assert client.get(f"/api/risk/factors/{pid_a}", headers=headers_b).status_code == 404

    list_b = client.get("/api/products", headers=headers_b).json()
    assert [p["id"] for p in list_b] == [pid_b]

    # Risk & dashboard isolation
    risk_a = client.get("/api/risk/summary", headers=headers_a).json()
    risk_b = client.get("/api/risk/summary", headers=headers_b).json()
    assert risk_a["total_products"] == 1
    assert risk_b["total_products"] == 1


def test_postgres_url_normalization_and_s3_storage_roundtrip():
    s1 = Settings(database_url="postgres://user:pass@host:5432/db")
    assert s1.normalized_database_url == "postgresql+psycopg://user:pass@host:5432/db"

    s2 = Settings(database_url="postgresql://user:pass@host:5432/db")
    assert s2.normalized_database_url == "postgresql+psycopg://user:pass@host:5432/db"

    mock_s3 = MagicMock()
    mock_s3.get_object.return_value = {"Body": MagicMock(read=lambda: b"hello-s3")}

    with patch.object(storage.settings, "storage_backend", "s3"), patch.object(
        storage.settings, "s3_bucket", "test-bucket"
    ), patch.object(storage.settings, "s3_access_key_id", "ak"), patch.object(
        storage.settings, "s3_secret_access_key", "sk"
    ), patch.object(storage, "_s3_client", return_value=mock_s3):
        assert storage.read_evidence_bytes("sample.png") == b"hello-s3"
        storage.delete_evidence_file("sample.png")
        mock_s3.delete_object.assert_called_once()


def test_google_auth_verification_registration_linking_and_security(client: TestClient):
    from app.config import settings as app_settings

    # 1. Missing GOOGLE_CLIENT_ID -> 503
    with patch.object(app_settings, "google_client_id", ""):
        res = client.post("/api/auth/google", json={"credential": "dummy.google.token"})
        assert res.status_code == 503

    test_client_id = "test-google-client-id.apps.googleusercontent.com"

    with patch.object(app_settings, "google_client_id", test_client_id):
        # 2. Invalid / expired token rejected by google verifier -> 401
        with patch(
            "app.services.google_auth.google_id_token.verify_oauth2_token",
            side_effect=ValueError("Token expired"),
        ):
            bad = client.post("/api/auth/google", json={"credential": "expired.google.token"})
            assert bad.status_code == 401

        # 3. Wrong issuer -> 401
        with patch(
            "app.services.google_auth.google_id_token.verify_oauth2_token",
            return_value={
                "iss": "https://evil.example.com",
                "aud": test_client_id,
                "sub": "sub-evil",
                "email": "evil@example.com",
                "email_verified": True,
            },
        ):
            assert client.post("/api/auth/google", json={"credential": "bad.iss.token"}).status_code == 401

        # 4. Wrong audience -> 401
        with patch(
            "app.services.google_auth.google_id_token.verify_oauth2_token",
            return_value={
                "iss": "https://accounts.google.com",
                "aud": "other-client-id",
                "sub": "sub-aud",
                "email": "aud@example.com",
                "email_verified": True,
            },
        ):
            assert client.post("/api/auth/google", json={"credential": "bad.aud.token"}).status_code == 401

        # 5. Unverified email -> 401
        with patch(
            "app.services.google_auth.google_id_token.verify_oauth2_token",
            return_value={
                "iss": "https://accounts.google.com",
                "aud": test_client_id,
                "sub": "sub-unverified",
                "email": "unverified@example.com",
                "email_verified": False,
            },
        ):
            assert client.post("/api/auth/google", json={"credential": "unverified.token"}).status_code == 401

        # 6. New Google user registration (no fake products created)
        with patch(
            "app.services.google_auth.google_id_token.verify_oauth2_token",
            return_value={
                "iss": "https://accounts.google.com",
                "aud": test_client_id,
                "sub": "google-sub-new-001",
                "email": "newgoogle@example.com",
                "email_verified": True,
                "name": "New Google User",
                "picture": "https://example.com/avatar.png",
            },
        ):
            g_new = client.post("/api/auth/google", json={"credential": "valid.new.token"})
            assert g_new.status_code == 200
            body = g_new.json()
            assert body["user"]["email"] == "newgoogle@example.com"
            assert body["user"]["auth_provider"] == "google"
            assert body["user"]["avatar_url"] == "https://example.com/avatar.png"
            g_headers = {"Authorization": f"Bearer {body['access_token']}"}
            assert client.get("/api/products", headers=g_headers).json() == []

            # Returning Google login reuses exact same user ID
            g_ret = client.post("/api/auth/google", json={"credential": "valid.returning.token"})
            assert g_ret.status_code == 200
            assert g_ret.json()["user"]["id"] == body["user"]["id"]

            # Password login is not allowed for passwordless Google-only account
            pw_try = client.post(
                "/api/auth/login",
                json={"email": "newgoogle@example.com", "password": "AnyPassword123!"},
            )
            assert pw_try.status_code == 401

        # 7. Existing email/password user gets securely linked and keeps their products
        reg = client.post(
            "/api/auth/register",
            json={
                "email": "linked@example.com",
                "password": "LinkedPassword123!",
                "full_name": "Linked Seller",
            },
        )
        assert reg.status_code == 201
        orig_uid = reg.json()["user"]["id"]
        orig_headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}
        prod = client.post(
            "/api/products",
            headers=orig_headers,
            json={"sku": "LINK-SKU-01", "name": "Pre-Link Shirt", "category": "Apparel"},
        )
        assert prod.status_code == 201

        with patch(
            "app.services.google_auth.google_id_token.verify_oauth2_token",
            return_value={
                "iss": "https://accounts.google.com",
                "aud": test_client_id,
                "sub": "google-sub-linked-002",
                "email": "linked@example.com",
                "email_verified": True,
                "name": "Linked Seller",
            },
        ):
            g_link = client.post("/api/auth/google", json={"credential": "valid.link.token"})
            assert g_link.status_code == 200
            assert g_link.json()["user"]["id"] == orig_uid
            assert g_link.json()["user"]["auth_provider"] == "email+google"
            linked_headers = {"Authorization": f"Bearer {g_link.json()['access_token']}"}
            prods = client.get("/api/products", headers=linked_headers).json()
            assert len(prods) == 1 and prods[0]["sku"] == "LINK-SKU-01"

        # 8. Different google_sub for already-linked email is rejected with 409
        with patch(
            "app.services.google_auth.google_id_token.verify_oauth2_token",
            return_value={
                "iss": "https://accounts.google.com",
                "aud": test_client_id,
                "sub": "google-sub-hijack-999",
                "email": "linked@example.com",
                "email_verified": True,
            },
        ):
            conflict = client.post("/api/auth/google", json={"credential": "hijack.attempt.token"})
            assert conflict.status_code == 409


def test_malformed_jwt_sub_and_blank_registration_rejected(client: TestClient):
    import jwt as pyjwt
    from app.config import settings as app_settings

    bad_token = pyjwt.encode(
        {"sub": "not-an-integer", "email": "x@example.com"},
        app_settings.effective_jwt_secret,
        algorithm=app_settings.jwt_algorithm,
    )
    res = client.get("/api/auth/me", headers={"Authorization": f"Bearer {bad_token}"})
    assert res.status_code == 401

    blank_name = client.post(
        "/api/auth/register",
        json={"email": "valid@example.com", "full_name": "   ", "password": "Password123!"},
    )
    assert blank_name.status_code == 422

    bad_email = client.post(
        "/api/auth/register",
        json={"email": "     ", "full_name": "Valid User", "password": "Password123!"},
    )
    assert bad_email.status_code == 422


def test_production_persistence_guard():
    import pytest
    from app.config import Settings

    # Production with SQLite must fail
    s_sqlite = Settings(app_env="production", database_url="sqlite:///./test.db", storage_backend="s3")
    with pytest.raises(RuntimeError, match="PostgreSQL"):
        s_sqlite.validate_production_persistence()

    # Production with local storage must fail
    s_local = Settings(
        app_env="production",
        database_url="postgresql://user:pass@ep-host.neon.tech/neondb?sslmode=require",
        storage_backend="local",
    )
    with pytest.raises(RuntimeError, match="persistent storage"):
        s_local.validate_production_persistence()

    # Production with Neon PostgreSQL + database BYTEA storage passes
    s_db = Settings(
        app_env="production",
        database_url="postgresql://user:pass@ep-host.neon.tech/neondb?sslmode=require",
        storage_backend="database",
    )
    s_db.validate_production_persistence()

    # Production with Neon PostgreSQL + S3 passes
    s_ok = Settings(
        app_env="production",
        database_url="postgresql://user:pass@ep-host.neon.tech/neondb?sslmode=require",
        storage_backend="s3",
        s3_bucket="catalogguard-evidence",
        s3_endpoint_url="https://s3.us-west-004.backblazeb2.com",
        s3_region="us-west-004",
        s3_access_key_id="keyid",
        s3_secret_access_key="appkey",
    )
    s_ok.validate_production_persistence()


def test_database_storage_upload_download_delete_and_isolation(client: TestClient):
    from app.config import settings as app_settings
    from app.database import SessionLocal
    from app.models import StoredFile

    with patch.object(app_settings, "storage_backend", "database"):
        # Register User A & User B
        r_a = client.post(
            "/api/auth/register",
            json={"email": "dbstore_a@example.com", "password": "Password123!", "full_name": "DB Store A"},
        )
        assert r_a.status_code == 201
        h_a = {"Authorization": f"Bearer {r_a.json()['access_token']}"}

        r_b = client.post(
            "/api/auth/register",
            json={"email": "dbstore_b@example.com", "password": "Password123!", "full_name": "DB Store B"},
        )
        assert r_b.status_code == 201
        h_b = {"Authorization": f"Bearer {r_b.json()['access_token']}"}

        prod = client.post(
            "/api/products",
            headers=h_a,
            json={"sku": "DBSTORE-01", "name": "DB Stored Product", "category": "Apparel"},
        )
        assert prod.status_code == 201
        pid = prod.json()["id"]

        # Reject invalid extension
        bad_ext = client.post(
            f"/api/products/{pid}/evidence",
            headers=h_a,
            files={"file": ("malware.exe", b"MZ", "application/octet-stream")},
            data={"evidence_type": "product_image"},
        )
        assert bad_ext.status_code == 400

        # Upload valid PNG to database storage
        png_bytes = b"\x89PNG\r\n\x1a\nTEST_DB_BYTES"
        up = client.post(
            f"/api/products/{pid}/evidence",
            headers=h_a,
            files={"file": ("label.png", png_bytes, "image/png")},
            data={"evidence_type": "label_tag", "notes": "DB stored"},
        )
        assert up.status_code == 201
        ev_id = up.json()["id"]
        stored_key = up.json()["stored_filename"]

        # Verify StoredFile row linked to evidence_id & owner_id
        db = SessionLocal()
        sf = db.query(StoredFile).filter(StoredFile.storage_key == stored_key).first()
        assert sf is not None
        assert sf.evidence_id == ev_id
        assert sf.file_size_bytes == len(png_bytes)
        assert bytes(sf.content) == png_bytes
        db.close()

        # User A downloads exact bytes
        dl_a = client.get(f"/api/evidence/{ev_id}/file", headers=h_a)
        assert dl_a.status_code == 200
        assert dl_a.content == png_bytes
        assert dl_a.headers["content-type"].startswith("image/png")

        # User B cannot read or delete User A's evidence
        assert client.get(f"/api/evidence/{ev_id}/file", headers=h_b).status_code == 404
        assert client.delete(f"/api/evidence/{ev_id}", headers=h_b).status_code == 404

        # User A deletes evidence -> StoredFile removed
        del_a = client.delete(f"/api/evidence/{ev_id}", headers=h_a)
        assert del_a.status_code == 200
        assert client.get(f"/api/evidence/{ev_id}/file", headers=h_a).status_code == 404

        db2 = SessionLocal()
        assert db2.query(StoredFile).filter(StoredFile.storage_key == stored_key).first() is None
        db2.close()


def test_query_string_token_rejected():
    from app.services.rate_limit import _BUCKETS

    _BUCKETS.clear()
    with TestClient(app) as client:
        reg = client.post(
            "/api/auth/register",
            json={"email": "qtoken@example.com", "full_name": "Query Token", "password": "Password123!"},
        )
        if reg.status_code == 409:
            reg = client.post(
                "/api/auth/login",
                json={"email": "qtoken@example.com", "password": "Password123!"},
            )
        token = reg.json()["access_token"]
        assert client.get(f"/api/auth/me?token={token}").status_code == 401
        assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 200
    _BUCKETS.clear()
