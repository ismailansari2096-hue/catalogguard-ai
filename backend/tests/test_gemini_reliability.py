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
from app.services.gemini_service import (  # noqa: E402
    extract_evidence_attributes,
    get_ai_usage_summary,
    reset_gemini_runtime_state,
)


@pytest.fixture(autouse=True)
def _reset_gemini_state():
    reset_gemini_runtime_state()
    yield
    reset_gemini_runtime_state()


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


def test_503_retries_and_succeeds(sample_png: Path):
    valid_json = AIExtractionResult(
        summary="Label shows Cotton.",
        extracted_attributes=[],
        detected_claims=[],
        warnings=[],
    ).model_dump_json()

    mock_client = MagicMock()
    mock_client.models.generate_content.side_effect = [
        RuntimeError("503 UNAVAILABLE: high demand"),
        SimpleNamespace(text=valid_json),
    ]
    with patch.object(settings, "gemini_api_key", "AIzaSyTESTKEY"):
        with patch("app.services.gemini_service.genai.Client", return_value=mock_client):
            with patch("app.services.gemini_service.time.sleep") as mock_sleep:
                res = extract_evidence_attributes(10, sample_png, "image/png", "label_tag", "Test Shirt")

    assert res.status == "completed"
    assert mock_client.models.generate_content.call_count == 2
    assert mock_sleep.call_count == 1


def test_429_temporary_rate_limit_retries_and_respects_retry_after(sample_png: Path):
    valid_json = AIExtractionResult(
        summary="Label shows Cotton.",
        extracted_attributes=[],
        detected_claims=[],
        warnings=[],
    ).model_dump_json()

    rate_exc = RuntimeError("429 RESOURCE_EXHAUSTED: Retry-After: 3")
    mock_client = MagicMock()
    mock_client.models.generate_content.side_effect = [
        rate_exc,
        SimpleNamespace(text=valid_json),
    ]
    with patch.object(settings, "gemini_api_key", "AIzaSyTESTKEY"):
        with patch("app.services.gemini_service.genai.Client", return_value=mock_client):
            with patch("app.services.gemini_service.time.sleep") as mock_sleep:
                res = extract_evidence_attributes(11, sample_png, "image/png", "label_tag", "Test Shirt")

    assert res.status == "completed"
    assert mock_client.models.generate_content.call_count == 2
    assert mock_sleep.call_count == 1
    assert mock_sleep.call_args[0][0] >= 3.0


def test_429_exhausted_quota_fails_without_retries(sample_png: Path):
    mock_client = MagicMock()
    mock_client.models.generate_content.side_effect = RuntimeError(
        "429 RESOURCE_EXHAUSTED: You exceeded your current quota, please check your plan and billing details."
    )
    with patch.object(settings, "gemini_api_key", "AIzaSyTESTKEY"):
        with patch("app.services.gemini_service.genai.Client", return_value=mock_client):
            with patch("app.services.gemini_service.time.sleep") as mock_sleep:
                res = extract_evidence_attributes(12, sample_png, "image/png", "label_tag", "Test Shirt")

    assert res.status == "failed"
    assert res.result is None
    assert mock_client.models.generate_content.call_count == 1
    assert mock_sleep.call_count == 0
    assert "quota exhausted" in (res.error or "").lower()


def test_504_timeout_gets_at_most_one_retry(sample_png: Path):
    mock_client = MagicMock()
    mock_client.models.generate_content.side_effect = RuntimeError("504 DEADLINE_EXCEEDED")
    with patch.object(settings, "gemini_api_key", "AIzaSyTESTKEY"):
        with patch("app.services.gemini_service.genai.Client", return_value=mock_client):
            with patch("app.services.gemini_service.time.sleep") as mock_sleep:
                res = extract_evidence_attributes(13, sample_png, "image/png", "label_tag", "Test Shirt")

    assert res.status == "failed"
    assert res.result is None
    assert mock_client.models.generate_content.call_count == 2  # 1 initial + 1 retry max
    assert mock_sleep.call_count == 1
    assert "timed out" in (res.error or "").lower()


def test_401_403_400_and_invalid_key_fail_immediately(sample_png: Path):
    for err_msg in [
        "401 UNAUTHENTICATED",
        "403 PERMISSION_DENIED",
        "400 INVALID_ARGUMENT: bad schema",
        "400 API_KEY_INVALID",
    ]:
        mock_client = MagicMock()
        mock_client.models.generate_content.side_effect = RuntimeError(err_msg)
        with patch.object(settings, "gemini_api_key", "AIzaSyTESTKEY"):
            with patch("app.services.gemini_service.genai.Client", return_value=mock_client):
                with patch("app.services.gemini_service.time.sleep") as mock_sleep:
                    res = extract_evidence_attributes(14, sample_png, "image/png", "label_tag", "Test Shirt")

        assert res.status == "failed"
        assert res.result is None
        assert mock_client.models.generate_content.call_count == 1
        assert mock_sleep.call_count == 0


def test_max_retry_count_and_timeout_config_enforced(tmp_path: Path):
    txt_file = tmp_path / "spec.txt"
    txt_file.write_text("Material: 100% Cotton", encoding="utf-8")
    mock_client = MagicMock()
    mock_client.models.generate_content.side_effect = RuntimeError("503 UNAVAILABLE")
    with patch.object(settings, "gemini_api_key", "AIzaSyTESTKEY"):
        with patch.object(settings, "gemini_timeout_seconds", 30):
            with patch.object(settings, "gemini_max_retries", 2):
                with patch("app.services.gemini_service.genai.Client", return_value=mock_client) as client_cls:
                    with patch("app.services.gemini_service.time.sleep") as mock_sleep:
                        res = extract_evidence_attributes(15, txt_file, "text/plain", "supplier_spec", "Test Shirt")

    assert res.status == "failed"
    assert res.result is None
    assert mock_client.models.generate_content.call_count == 3  # 1 initial + 2 retries
    assert mock_sleep.call_count == 2
    http_opts = client_cls.call_args.kwargs["http_options"]
    assert http_opts.timeout == 30000


def test_m2_and_m3_use_shared_helper_and_operation_messages(tmp_path: Path):
    from app.database import Base, SessionLocal, engine
    from app.models import Evidence, Product, ProductAttribute, User
    from app.services.auth import hash_password
    from app.services.listing_optimization_agent import run_listing_optimization_agent
    from app.services.visual_intelligence_agent import run_visual_intelligence_agent

    Base.metadata.create_all(bind=engine)
    img_bytes = (tmp_path / "m2.png")
    from PIL import Image
    Image.new("RGB", (32, 32), "blue").save(img_bytes)

    db = SessionLocal()
    try:
        user = User(email="shared_helper@catalogguard.ai", password_hash=hash_password("Pass123!"), full_name="Helper Tester")
        db.add(user)
        db.commit()
        db.refresh(user)

        prod = Product(owner_id=user.id, sku="HELPER-01", name="Helper Shirt", category="Apparel", color="Blue", master_confirmed=True)
        db.add(prod)
        db.commit()
        db.refresh(prod)

        db.add(ProductAttribute(product_id=prod.id, attribute_name="color", value="Blue", source="manual", confidence=1.0, is_confirmed=True))
        stored = "helper_m2.png"
        (settings.upload_path / stored).write_bytes(img_bytes.read_bytes())
        db.add(Evidence(product_id=prod.id, evidence_type="product_image", original_filename="m2.png", stored_filename=stored, mime_type="image/png", file_size_bytes=img_bytes.stat().st_size))
        db.commit()

        mock_client = MagicMock()
        mock_client.models.generate_content.side_effect = RuntimeError("503 UNAVAILABLE")
        with patch.object(settings, "gemini_api_key", "AIzaSyTESTKEY"):
            with patch("app.services.visual_intelligence_agent.read_evidence_bytes", return_value=img_bytes.read_bytes()):
                with patch("app.services.gemini_service.genai.Client", return_value=mock_client):
                    with patch("app.services.gemini_service.time.sleep"):
                        m2 = run_visual_intelligence_agent(db, product_id=prod.id, audit_id=None)
                        m3 = run_listing_optimization_agent(db, product_id=prod.id, audit_id=None)

        assert m2.status == "failed"
        assert m2.findings == []
        assert "visual intelligence" in (m2.error_message or "").lower()
        assert "gemini extraction error" not in (m2.error_message or "").lower()

        assert m3.error_message is not None
        assert "listing optimization" in m3.error_message.lower()
        assert "gemini extraction error" not in m3.error_message.lower()
        assert mock_client.models.generate_content.call_count == 6  # 3 attempts for M2 + 3 attempts for M3
    finally:
        db.close()


def test_config_validates_positive_gemini_limits():
    from pydantic import ValidationError
    from app.config import Settings

    with pytest.raises(ValidationError):
        Settings(gemini_timeout_seconds=0)
    with pytest.raises(ValidationError):
        Settings(gemini_max_retries=0)


def test_503_with_4000_digits_not_misclassified_as_400():
    from app.services.gemini_service import _classify_gemini_error

    category, retryable = _classify_gemini_error(
        RuntimeError("503 UNAVAILABLE upstream port 4000"),
        "AIzaSyTESTKEY",
    )
    assert category == "provider_unavailable"
    assert retryable is True


def test_vision_timeout_thinking_budget_serverless_cap_and_image_optimization(sample_png: Path):
    import io
    from PIL import Image
    from app.services.gemini_service import optimize_image_for_gemini

    # 1. Small image preserved unchanged
    small_bytes = sample_png.read_bytes()
    opt_small, mime_small = optimize_image_for_gemini(small_bytes, "image/png")
    assert opt_small == small_bytes
    assert mime_small == "image/png"

    # 2. Oversized image downscaled to <=1280px JPEG
    big_buf = io.BytesIO()
    Image.new("RGB", (2400, 1600), "navy").save(big_buf, format="PNG")
    opt_big, mime_big = optimize_image_for_gemini(big_buf.getvalue(), "image/png")
    assert mime_big == "image/jpeg"
    with Image.open(io.BytesIO(opt_big)) as resized:
        assert max(resized.size) <= 1280

    # 3. Vision extraction uses gemini_vision_model, gemini_vision_timeout_seconds, and serverless retry cap (1)
    mock_client = MagicMock()
    mock_client.models.generate_content.side_effect = RuntimeError("503 UNAVAILABLE")
    with patch.object(settings, "gemini_api_key", "AIzaSyTESTKEY"):
        with patch.object(settings, "gemini_vision_model", "gemini-3.5-flash-lite"):
            with patch.object(settings, "gemini_vision_timeout_seconds", 22):
                with patch.object(settings, "serverless_mode", True):
                    with patch("app.services.gemini_service.genai.Client", return_value=mock_client) as client_cls:
                        with patch("app.services.gemini_service.time.sleep"):
                            res = extract_evidence_attributes(20, sample_png, "image/png", "label_tag", "Test Shirt")

    assert res.status == "failed"
    assert res.model == "gemini-3.5-flash-lite"
    assert mock_client.models.generate_content.call_count == 2  # 1 initial + 1 serverless retry max
    assert mock_client.models.generate_content.call_args.kwargs["model"] == "gemini-3.5-flash-lite"
    assert client_cls.call_args.kwargs["http_options"].timeout == 22000
    gen_cfg = mock_client.models.generate_content.call_args.kwargs["config"]
    assert gen_cfg.thinking_config is None

    # 4. Non-lite Flash model keeps thinking_budget=0, and 404 unsupported model fails without retries
    mock_404 = MagicMock()
    mock_404.models.generate_content.side_effect = RuntimeError("404 NOT_FOUND: model not supported")
    with patch.object(settings, "gemini_api_key", "AIzaSyTESTKEY"):
        with patch.object(settings, "gemini_vision_model", "gemini-3.5-flash"):
            with patch("app.services.gemini_service.genai.Client", return_value=mock_404):
                with patch("app.services.gemini_service.time.sleep") as mock_sleep:
                    res404 = extract_evidence_attributes(21, sample_png, "image/png", "label_tag", "Test Shirt")
    assert res404.status == "failed"
    assert mock_404.models.generate_content.call_count == 1
    assert mock_sleep.call_count == 0
    assert mock_404.models.generate_content.call_args.kwargs["config"].thinking_config.thinking_budget == 0


def test_quota_cooldown_skips_repeat_calls_and_cache_reuses_extraction(sample_png: Path):
    # 1. Exhausted quota activates cooldown so second call makes 0 provider requests
    mock_quota = MagicMock()
    mock_quota.models.generate_content.side_effect = RuntimeError(
        "429 RESOURCE_EXHAUSTED: You exceeded your current quota"
    )
    with patch.object(settings, "gemini_api_key", "AIzaSyTESTKEY"):
        with patch.object(settings, "gemini_vision_model", "gemini-3.5-flash-lite"):
            with patch("app.services.gemini_service.genai.Client", return_value=mock_quota):
                r1 = extract_evidence_attributes(30, sample_png, "image/png", "label_tag", "Cooldown Shirt")
                r2 = extract_evidence_attributes(30, sample_png, "image/png", "label_tag", "Cooldown Shirt")
    assert r1.status == "failed"
    assert r2.status == "failed"
    assert mock_quota.models.generate_content.call_count == 1
    usage = get_ai_usage_summary()
    assert usage["quota_skips"] == 1

    # 2. Successful extraction caches result for identical input (0 extra provider calls)
    reset_gemini_runtime_state()
    valid_json = AIExtractionResult(summary="Cached Navy Shirt.", extracted_attributes=[], detected_claims=[], warnings=[]).model_dump_json()
    mock_ok = MagicMock()
    mock_ok.models.generate_content.return_value = SimpleNamespace(
        text=valid_json,
        usage_metadata=SimpleNamespace(prompt_token_count=40, candidates_token_count=20, total_token_count=60),
    )
    with patch.object(settings, "gemini_api_key", "AIzaSyTESTKEY"):
        with patch.object(settings, "gemini_vision_model", "gemini-3.5-flash-lite"):
            with patch("app.services.gemini_service.genai.Client", return_value=mock_ok):
                c1 = extract_evidence_attributes(31, sample_png, "image/png", "label_tag", "Cached Shirt")
                c2 = extract_evidence_attributes(31, sample_png, "image/png", "label_tag", "Cached Shirt")
    assert c1.status == "completed" and c2.status == "completed"
    assert mock_ok.models.generate_content.call_count == 1
    usage2 = get_ai_usage_summary()
    assert usage2["cache_hits"] == 1
    assert usage2["total_tokens"] == 60
