import importlib
import os
import tempfile
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

_TEST_DIR = Path(tempfile.mkdtemp(prefix="catalogguard_svl_test_"))
os.environ["DATABASE_URL"] = f"sqlite:///{(_TEST_DIR / 'svl_test.db').as_posix()}"
os.environ["UPLOAD_DIR"] = str(_TEST_DIR / "uploads")
os.environ["GEMINI_API_KEY"] = ""

from app.config import settings  # noqa: E402


def test_vercel_asgi_entrypoint_and_serverless_sync_dispatch():
    import sys

    repo_root = str(Path(__file__).resolve().parents[2])
    if repo_root not in sys.path:
        sys.path.insert(0, repo_root)

    api_index = importlib.import_module("api.index")
    assert api_index.app is not None

    with TestClient(api_index.app) as client:
        health = client.get("/api/health")
        assert health.status_code == 200
        assert health.json()["status"] == "ok"

        reg = client.post(
            "/api/auth/register",
            json={
                "email": "serverless@example.com",
                "full_name": "Serverless Tester",
                "password": "Password123!",
            },
        )
        if reg.status_code == 409:
            reg = client.post(
                "/api/auth/login",
                json={"email": "serverless@example.com", "password": "Password123!"},
            )
        token = reg.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}

        # With serverless_mode=True, monitoring run completes synchronously without BackgroundTasks
        with patch.object(settings, "serverless_mode", True):
            run_res = client.post("/api/monitoring/runs", headers=headers, json={})
            assert run_res.status_code == 202
            assert run_res.json()["status"] == "completed"
