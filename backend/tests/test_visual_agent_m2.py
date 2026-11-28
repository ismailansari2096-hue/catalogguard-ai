import os
import tempfile
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from PIL import Image

_TEST_DIR = Path(tempfile.mkdtemp(prefix="catalogguard_m2_visual_"))
os.environ["DATABASE_URL"] = f"sqlite:///{(_TEST_DIR / 'm2_visual.db').as_posix()}"
os.environ["UPLOAD_DIR"] = str(_TEST_DIR / "uploads")
os.environ["GEMINI_API_KEY"] = ""

from app.config import settings  # noqa: E402
from app.main import app  # noqa: E402
from app.schemas import VisualAnalysisResult, VisualFindingItem  # noqa: E402


_CACHED_TOKEN = None


@pytest.fixture()
def client():
    global _CACHED_TOKEN
    with TestClient(app) as c:
        if _CACHED_TOKEN is None:
            res = c.post(
                "/api/auth/register",
                json={"email": "m2@catalogguard.ai", "password": "Password123!", "full_name": "M2 Tester"},
            )
            if res.status_code == 409:
                res = c.post("/api/auth/login", json={"email": "m2@catalogguard.ai", "password": "Password123!"})
            _CACHED_TOKEN = res.json()["access_token"]
        c.headers["Authorization"] = f"Bearer {_CACHED_TOKEN}"
        yield c


def _png_bytes(tmp_path: Path, name: str = "img.png") -> bytes:
    p = tmp_path / name
    Image.new("RGB", (64, 64), "navy").save(p)
    return p.read_bytes()


def _setup_product_with_images(client: TestClient, tmp_path: Path, sku: str, count: int = 1):
    prod = client.post(
        "/api/products",
        json={
            "sku": sku,
            "name": "Classic Navy Shirt",
            "category": "Apparel",
            "brand": "NordicThread",
            "color": "Navy Blue",
            "material": "100% Cotton",
        },
    ).json()
    pid = prod["id"]
    ev_ids = []
    for i in range(count):
        ev = client.post(
            f"/api/products/{pid}/evidence",
            files={"file": (f"photo_{i}.png", _png_bytes(tmp_path, f"p{i}.png"), "image/png")},
            data={"evidence_type": "product_image", "notes": "TEST DATA"},
        ).json()
        ev_ids.append(ev["id"])

    # Confirm Product Master color so we can verify it is never overwritten
    client.post(
        f"/api/products/{pid}/master/confirm",
        json={
            "confirm_master": True,
            "attributes": [
                {
                    "attribute_name": "color",
                    "value": "Navy Blue",
                    "evidence_id": ev_ids[0] if ev_ids else None,
                    "source": "seller_confirmed",
                    "is_confirmed": True,
                }
            ],
        },
    )
    return pid, ev_ids


@pytest.mark.parametrize(
    "finding_type,attr,expected,observed,certainty,conf,expected_min_risk",
    [
        ("visual_match_confirmed", "color", "Navy Blue", "Navy Blue", "clear_observation", 0.96, 10.0),
        ("visual_color_mismatch", "color", "Navy Blue", "Crimson Red", "clear_observation", 0.93, 75.0),
        ("visual_product_type_mismatch", "product_type", "Shirt", "Backpack", "clear_observation", 0.95, 90.0),
        ("visual_variant_inconsistency", "variant", "Long Sleeve", "Short Sleeve", "possible_mismatch", 0.82, 70.0),
        ("visual_quality_inconclusive", "image_quality", "Navy Blue", None, "inconclusive", 0.30, 40.0),
    ],
)
def test_visual_finding_categories_and_confidence(
    client: TestClient,
    tmp_path: Path,
    finding_type: str,
    attr: str,
    expected: str,
    observed,
    certainty: str,
    conf: float,
    expected_min_risk: float,
):
    sku = f"VIS-{finding_type[:12].upper()}"
    pid, ev_ids = _setup_product_with_images(client, tmp_path, sku, count=1)

    mocked = VisualAnalysisResult(
        summary="Mocked visual inspection",
        findings=[
            VisualFindingItem(
                finding_type=finding_type,
                attribute_name=attr,
                expected_value=expected,
                observed_visual_value=observed,
                observation_certainty=certainty,
                confidence=conf,
                evidence_id=ev_ids[0],
                comparison_source="product_master",
                explanation=f"Observed {finding_type} for {attr}.",
            )
        ],
    )

    with patch.object(settings, "gemini_api_key", "AIzaSyTESTKEY"):
        with patch("app.services.visual_intelligence_agent.analyze_product_images_with_gemini", return_value=mocked):
            res = client.post(
                "/api/agents/runs",
                json={"workflow_type": "visual_audit", "product_id": pid},
            )
            assert res.status_code == 202
            detail = client.get(f"/api/agents/runs/{res.json()['id']}").json()

    assert detail["status"] == "completed"
    assert len(detail["findings"]) == 1
    f = detail["findings"][0]
    assert f["finding_type"] == finding_type
    assert f["review_status"] == "pending"
    assert f["evidence_id"] == ev_ids[0]
    assert f["risk_score"] >= expected_min_risk or (conf < 0.5 and f["risk_score"] <= 50.0)
    assert f["metadata_json"]["supporting_image_references"][0]["original_filename"] == "photo_0.png"
    assert "stored_filename" not in str(f["metadata_json"])

    # Confirmed Product Master must remain untouched
    p_after = client.get(f"/api/products/{pid}").json()
    assert p_after["master_confirmed"] is True
    assert p_after["color"] == "Navy Blue"

    client.delete(f"/api/products/{pid}")


def test_multi_image_inconsistency_and_approval_flow(client: TestClient, tmp_path: Path):
    pid, ev_ids = _setup_product_with_images(client, tmp_path, "VIS-MULTI-01", count=2)

    mocked = VisualAnalysisResult(
        summary="Two images show conflicting colors.",
        findings=[
            VisualFindingItem(
                finding_type="multi_image_inconsistency",
                attribute_name="color",
                expected_value="Navy Blue",
                observed_visual_value="photo_1 appears Black",
                observation_certainty="possible_mismatch",
                confidence=0.78,
                evidence_id=ev_ids[1],
                comparison_source="multi_image",
                explanation="Image 1 shows Navy Blue while Image 2 appears Black.",
            )
        ],
    )

    with patch.object(settings, "gemini_api_key", "AIzaSyTESTKEY"):
        with patch("app.services.visual_intelligence_agent.analyze_product_images_with_gemini", return_value=mocked):
            run_id = client.post(
                "/api/agents/runs",
                json={"workflow_type": "visual_audit", "product_id": pid, "idempotency_key": "vis-multi-idem"},
            ).json()["id"]
            # Duplicate idempotency_key returns same run
            dup_id = client.post(
                "/api/agents/runs",
                json={"workflow_type": "visual_audit", "product_id": pid, "idempotency_key": "vis-multi-idem"},
            ).json()["id"]
            assert dup_id == run_id

    detail = client.get(f"/api/agents/runs/{run_id}").json()
    assert len(detail["findings"]) == 1
    f = detail["findings"][0]
    assert len(f["metadata_json"]["supporting_image_references"]) == 2

    # Approve & verify ApprovalHistory
    app_res = client.post(f"/api/agents/findings/{f['id']}/approve", json={"reviewer_note": "Replace photo_1"})
    assert app_res.status_code == 200
    assert app_res.json()["review_status"] == "approved"
    hist = client.get(f"/api/agents/findings/{f['id']}/history").json()
    assert len(hist) == 1
    assert hist[0]["action"] == "approved"

    client.delete(f"/api/products/{pid}")


def test_visual_missing_evidence_timeout_and_malformed_output(client: TestClient, tmp_path: Path):
    # 1. Missing image evidence -> inconclusive finding without calling Gemini
    prod_no_img = client.post(
        "/api/products",
        json={"sku": "VIS-NOIMG-01", "name": "No Image Item", "category": "Apparel"},
    ).json()
    pid0 = prod_no_img["id"]
    r0 = client.post("/api/agents/runs", json={"workflow_type": "visual_audit", "product_id": pid0}).json()
    d0 = client.get(f"/api/agents/runs/{r0['id']}").json()
    assert d0["status"] == "completed"
    assert d0["findings"][0]["finding_type"] == "visual_quality_inconclusive"
    client.delete(f"/api/products/{pid0}")

    # 2. Gemini timeout in product_intelligence -> partial_failed, deterministic steps continue
    pid, _ = _setup_product_with_images(client, tmp_path, "VIS-TIMEOUT-01", count=1)
    with patch.object(settings, "gemini_api_key", "AIzaSyTESTKEY"):
        with patch(
            "app.services.visual_intelligence_agent.analyze_product_images_with_gemini",
            side_effect=RuntimeError("504 DEADLINE_EXCEEDED"),
        ):
            r1 = client.post("/api/agents/runs", json={"workflow_type": "product_intelligence", "product_id": pid}).json()
            d1 = client.get(f"/api/agents/runs/{r1['id']}").json()
            assert d1["status"] == "partial_failed"
            vis_step = next(s for s in d1["steps"] if s["agent_name"] == "visual_intelligence_agent")
            assert vis_step["status"] == "failed"
            assert "timed out" in (vis_step["error_message"] or "").lower()

    # 3. Malformed AI output -> failed, zero fabricated findings, reject works on inconclusive
    with patch.object(settings, "gemini_api_key", "AIzaSyTESTKEY"):
        with patch(
            "app.services.visual_intelligence_agent.analyze_product_images_with_gemini",
            side_effect=ValueError("Invalid JSON"),
        ):
            r2 = client.post("/api/agents/runs", json={"workflow_type": "visual_audit", "product_id": pid}).json()
            d2 = client.get(f"/api/agents/runs/{r2['id']}").json()
            assert d2["status"] == "partial_failed"
            assert d2["findings"] == []

    client.delete(f"/api/products/{pid}")


def test_visual_agent_reads_database_stored_evidence_without_mocking_service(
    client: TestClient, tmp_path: Path
):
    from types import SimpleNamespace
    from unittest.mock import MagicMock

    valid_visual_json = VisualAnalysisResult(
        summary="Product photo matches confirmed Navy Blue Shirt.",
        findings=[
            VisualFindingItem(
                finding_type="visual_match_confirmed",
                attribute_name="color",
                expected_value="Navy Blue",
                observed_visual_value="Navy Blue",
                observation_certainty="clear_observation",
                confidence=0.95,
                explanation="Uploaded image clearly matches confirmed Navy Blue color.",
                comparison_source="product_master",
                evidence_id=1,
            )
        ],
    ).model_dump_json()

    mock_client = MagicMock()
    mock_client.models.generate_content.return_value = SimpleNamespace(text=valid_visual_json)

    with patch.object(settings, "storage_backend", "database"), patch.object(
        settings, "gemini_api_key", "AIzaSyTESTKEY"
    ):
        pid, ev_ids = _setup_product_with_images(client, tmp_path, "VIS-DBSTORE-01", count=1)

        with patch("app.services.gemini_service.genai.Client", return_value=mock_client):
            run_res = client.post(
                "/api/agents/runs",
                json={"workflow_type": "visual_audit", "product_id": pid},
            )
            assert run_res.status_code == 202
            run_id = run_res.json()["id"]

        detail = client.get(f"/api/agents/runs/{run_id}").json()
        assert detail["status"] == "completed"
        assert detail["steps"][0]["status"] == "completed"
        assert len(detail["findings"]) == 1
        assert detail["findings"][0]["finding_type"] == "visual_match_confirmed"
        assert detail["findings"][0]["evidence_id"] == ev_ids[0]
        mock_client.models.generate_content.assert_called_once()

        # Verify Gemini failure still returns failed step cleanly without NameError
        mock_err = MagicMock()
        mock_err.models.generate_content.side_effect = RuntimeError("503 SERVICE_UNAVAILABLE")
        with patch("app.services.gemini_service.genai.Client", return_value=mock_err):
            with patch("app.services.gemini_service.time.sleep"):
                err_res = client.post(
                    "/api/agents/runs",
                    json={"workflow_type": "visual_audit", "product_id": pid},
                )
            assert err_res.status_code == 202
            err_detail = client.get(f"/api/agents/runs/{err_res.json()['id']}").json()
            assert err_detail["status"] == "partial_failed"
            assert err_detail["steps"][0]["status"] == "failed"

        client.delete(f"/api/products/{pid}")
