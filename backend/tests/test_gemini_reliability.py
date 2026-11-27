import os
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

_TEST_DIR = Path(tempfile.mkdtemp(prefix="catalogguard_gemini_test_"))
os.environ["DATABASE_URL"] = f"sqlite:///{(_TEST_DIR / 'gemini_test.db').as_posix()}"
os.environ["UPLOAD_DIR"] = str(_TEST_DIR / "uploads")
os.environ["GEMINI_API_KEY"] = ""

from app.config import settings  # noqa: E402
from app.main import app  # noqa: E402
from app.schemas import AIExtractionResult  # noqa: E402
from app.services.gemini_service import extract_evidence_attributes  # noqa: E402


@pytest.fixture()
def sample_png(tmp_path: Path) -> Path:
    from PIL import Image

    p = tmp_path / "label.png"
    Image.new("RGB", (64, 64), "white").save(p)
    return p


def test_unconfigured_key_returns_unavailable(sample_png: Path):
    with patch.object(settings, "gemini_api_key", ""):
        res = extract_evidence_attributes(1, sample_png, "image/png", "label_tag", "Test Shirt")
    assert res.status == "unavailable"
    assert res.result is None
    assert "GEMINI_API_KEY" in (res.error or "")


def test_invalid_key_and_secret_redaction(sample_png: Path):
    fake_secret = "AIzaSyFAKE_SECRET_DO_NOT_LEAK_12345"
    mock_client = MagicMock()
    mock_client.models.generate_content.side_effect = RuntimeError(
        f"400 API_KEY_INVALID for key {fake_secret}"
    )
    with patch.object(settings, "gemini_api_key", fake_secret):
        with patch("app.services.gemini_service.genai.Client", return_value=mock_client):
            res = extract_evidence_attributes(2, sample_png, "image/png", "label_tag", "Test Shirt")

    assert res.status == "failed"
    assert res.result is None
    assert fake_secret not in (res.error or "")
    assert "authentication failed" in (res.error or "").lower()


def test_rate_limit_handled_gracefully(sample_png: Path):
    mock_client = MagicMock()
    mock_client.models.generate_content.side_effect = RuntimeError("429 RESOURCE_EXHAUSTED")
    with patch.object(settings, "gemini_api_key", "AIzaSyTESTKEY"):
        with patch("app.services.gemini_service.genai.Client", return_value=mock_client):
            res = extract_evidence_attributes(3, sample_png, "image/png", "label_tag", "Test Shirt")

    assert res.status == "failed"
    assert res.result is None
    assert "rate limit" in (res.error or "").lower()


def test_malformed_and_invalid_schema_responses_rejected(sample_png: Path):
    for bad_text in ["", "not valid json {", '{"extracted_attributes": "wrong-type"}']:
        mock_client = MagicMock()
        mock_client.models.generate_content.return_value = SimpleNamespace(text=bad_text)
        with patch.object(settings, "gemini_api_key", "AIzaSyTESTKEY"):
            with patch("app.services.gemini_service.genai.Client", return_value=mock_client):
                res = extract_evidence_attributes(4, sample_png, "image/png", "label_tag", "Test Shirt")
        assert res.status == "failed"
        assert res.result is None


def test_extracted_attributes_remain_unconfirmed_until_seller_confirms(sample_png: Path):
    valid_json = AIExtractionResult(
        summary="Label shows Navy Blue and 100% Cotton.",
        extracted_attributes=[
            {
                "attribute_name": "color",
                "value": "Midnight Navy",
                "confidence": 0.92,
                "evidence_excerpt": "Color: Midnight Navy",
            }
        ],
        detected_claims=["Organic"],
        warnings=[],
    ).model_dump_json()

    mock_client = MagicMock()
    mock_client.models.generate_content.return_value = SimpleNamespace(text=valid_json)

    with TestClient(app) as client:
        reg = client.post(
            "/api/auth/register",
            json={"email": "gemini@catalogguard.ai", "password": "Password123!", "full_name": "Gemini Tester"},
        )
        if reg.status_code == 409:
            reg = client.post("/api/auth/login", json={"email": "gemini@catalogguard.ai", "password": "Password123!"})
        client.headers["Authorization"] = f"Bearer {reg.json()['access_token']}"

        prod = client.post(
            "/api/products",
            json={"sku": "GEM-TEST-01", "name": "Test Shirt", "category": "Apparel"},
        ).json()
        pid = prod["id"]

        ev = client.post(
            f"/api/products/{pid}/evidence",
            files={"file": ("label.png", sample_png.read_bytes(), "image/png")},
            data={"evidence_type": "label_tag", "notes": "Test"},
        ).json()
        ev_id = ev["id"]

        with patch.object(settings, "gemini_api_key", "AIzaSyTESTKEY"):
            with patch("app.services.gemini_service.genai.Client", return_value=mock_client):
                ext = client.post(f"/api/evidence/{ev_id}/extract")

        assert ext.status_code == 200
        assert ext.json()["status"] == "completed"

        detail = client.get(f"/api/products/{pid}").json()
        assert detail["master_confirmed"] is False
        ai_attrs = [a for a in detail["attributes"] if a["source"] == "ai_extracted"]
        assert len(ai_attrs) == 1
        assert ai_attrs[0]["value"] == "Midnight Navy"
        assert ai_attrs[0]["is_confirmed"] is False

        client.delete(f"/api/products/{pid}")
