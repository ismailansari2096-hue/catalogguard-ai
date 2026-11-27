import os
import tempfile
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

_TEST_DIR = Path(tempfile.mkdtemp(prefix="catalogguard_m3_opt_"))
os.environ["DATABASE_URL"] = f"sqlite:///{(_TEST_DIR / 'm3_opt.db').as_posix()}"
os.environ["UPLOAD_DIR"] = str(_TEST_DIR / "uploads")
os.environ["GEMINI_API_KEY"] = ""

from app.config import settings  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import ProductAttribute  # noqa: E402
from app.schemas import ListingOptimizationResult  # noqa: E402


@pytest.fixture()
def client():
    with TestClient(app) as c:
        res = c.post(
            "/api/auth/register",
            json={"email": "m3@catalogguard.ai", "password": "Password123!", "full_name": "M3 Tester"},
        )
        if res.status_code == 409:
            res = c.post("/api/auth/login", json={"email": "m3@catalogguard.ai", "password": "Password123!"})
        c.headers["Authorization"] = f"Bearer {res.json()['access_token']}"
        yield c


def _create_confirmed_product(client: TestClient, sku: str = "OPT-SHIRT-01"):
    prod = client.post(
        "/api/products",
        json={
            "sku": sku,
            "name": "Classic Shirt",
            "category": "Apparel",
            "description": "Original basic description.",
            "brand": "NordicThread",
            "color": "Navy Blue",
            "material": "100% Cotton",
        },
    ).json()
    pid = prod["id"]

    # Confirm only brand, color, material (dimensions & weight intentionally missing)
    client.post(
        f"/api/products/{pid}/master/confirm",
        json={
            "confirm_master": True,
            "attributes": [
                {"attribute_name": "brand", "value": "NordicThread", "source": "seller_confirmed", "is_confirmed": True},
                {"attribute_name": "color", "value": "Navy Blue", "source": "seller_confirmed", "is_confirmed": True},
                {"attribute_name": "material", "value": "100% Cotton", "source": "seller_confirmed", "is_confirmed": True},
            ],
        },
    )

    # Inject an UNCONFIRMED AI attribute that must be strictly excluded from optimization
    db = SessionLocal()
    db.add(
        ProductAttribute(
            product_id=pid,
            attribute_name="certification",
            value="GOTS Organic Unverified",
            source="ai_extracted",
            confidence=0.6,
            is_confirmed=False,
        )
    )
    db.commit()
    db.close()
    return pid


def test_optimization_grounding_claims_marketplace_and_approval(client: TestClient):
    pid = _create_confirmed_product(client, "OPT-GROUND-01")

    # Invalid marketplace rejected by schema
    bad_tpl = client.post(
        "/api/agents/runs",
        json={"workflow_type": "listing_optimization", "product_id": pid, "target_marketplace": "invalid_mp"},
    )
    assert bad_tpl.status_code == 422

    # Mocked Gemini output intentionally includes ungrounded "Organic" and "Waterproof" claims
    mocked = ListingOptimizationResult(
        summary="Optimized Marketplace B listing",
        marketplace_title="NordicThread Organic Classic Shirt in Navy Blue (100% Cotton)",
        short_description="Waterproof everyday 100% Cotton Navy Blue shirt by NordicThread.",
        detailed_description="Crafted from 100% Cotton in Navy Blue by NordicThread. " + ("Detail. " * 25),
        highlights=["100% Cotton fabric", "Navy Blue finish", "Organic certified"],
    )

    with patch.object(settings, "gemini_api_key", "AIzaSyTESTKEY"):
        with patch("app.services.listing_optimization_agent.generate_listing_copy_with_gemini", return_value=mocked):
            r1 = client.post(
                "/api/agents/runs",
                json={
                    "workflow_type": "listing_optimization",
                    "product_id": pid,
                    "target_marketplace": "marketplace_b",
                    "idempotency_key": "opt-idem-01",
                },
            )
            assert r1.status_code == 202
            run_id = r1.json()["id"]

            # Duplicate idempotency_key returns same run
            r_dup = client.post(
                "/api/agents/runs",
                json={
                    "workflow_type": "listing_optimization",
                    "product_id": pid,
                    "target_marketplace": "marketplace_b",
                    "idempotency_key": "opt-idem-01",
                },
            )
            assert r_dup.json()["id"] == run_id

    detail = client.get(f"/api/agents/runs/{run_id}").json()
    assert detail["status"] == "completed"
    findings = detail["findings"]

    title_f = next(f for f in findings if f["finding_type"] == "optimization_title")
    short_f = next(f for f in findings if f["finding_type"] == "optimization_short_description")
    det_f = next(f for f in findings if f["finding_type"] == "optimization_detailed_description")
    missing_f = next(f for f in findings if f["finding_type"] == "optimization_missing_info")

    # Ungrounded claims stripped & warned
    assert "organic" not in title_f["recommended_correction"].lower()
    assert "waterproof" not in short_f["recommended_correction"].lower()
    assert any("ungrounded claim" in w.lower() for w in title_f["metadata_json"]["warnings"])
    assert any("ungrounded claim" in w.lower() for w in short_f["metadata_json"]["warnings"])

    # Unconfirmed 'certification' attribute strictly excluded from supporting_attribute_references
    ref_names = {r["attribute_name"] for r in title_f["metadata_json"]["supporting_attribute_references"]}
    assert "certification" not in ref_names
    assert {"brand", "color", "material"}.issubset(ref_names)
    assert title_f["metadata_json"]["marketplace"] == "marketplace_b"

    # Missing dimensions/weight flagged
    assert "dimensions" in missing_f["recommended_correction"]

    # Approve title, reject short description, verify ApprovalHistory
    assert client.post(f"/api/agents/findings/{title_f['id']}/approve", json={"reviewer_note": "Good title"}).status_code == 200
    assert client.post(f"/api/agents/findings/{short_f['id']}/reject", json={"reviewer_note": "Keep original"}).status_code == 200
    assert len(client.get(f"/api/agents/findings/{title_f['id']}/history").json()) == 1
    assert len(client.get(f"/api/agents/findings/{short_f['id']}/history").json()) == 1
    assert det_f["review_status"] == "pending"

    # Product Master remains immutable
    p_after = client.get(f"/api/products/{pid}").json()
    assert p_after["name"] == "Classic Shirt"
    assert p_after["description"] == "Original basic description."
    assert p_after["master_confirmed"] is True

    client.delete(f"/api/products/{pid}")


def test_optimization_insufficient_data_timeout_and_malformed(client: TestClient):
    # 1. Product with zero confirmed attributes -> optimization_insufficient_data without calling Gemini
    unconf = client.post(
        "/api/products",
        json={"sku": "OPT-UNCONF-01", "name": "Unconfirmed Item", "category": "Apparel"},
    ).json()
    uid = unconf["id"]
    r0 = client.post("/api/agents/runs", json={"workflow_type": "listing_optimization", "product_id": uid}).json()
    d0 = client.get(f"/api/agents/runs/{r0['id']}").json()
    assert any(f["finding_type"] == "optimization_insufficient_data" for f in d0["findings"])
    client.delete(f"/api/products/{uid}")

    # 2. Gemini timeout -> partial_failed, deterministic claim_verification still completes
    pid = _create_confirmed_product(client, "OPT-FAIL-01")
    with patch.object(settings, "gemini_api_key", "AIzaSyTESTKEY"):
        with patch(
            "app.services.listing_optimization_agent.generate_listing_copy_with_gemini",
            side_effect=RuntimeError("504 DEADLINE_EXCEEDED"),
        ):
            r1 = client.post("/api/agents/runs", json={"workflow_type": "listing_optimization", "product_id": pid}).json()
            d1 = client.get(f"/api/agents/runs/{r1['id']}").json()
            assert d1["status"] == "completed"  # missing_info finding emitted + claim step completed
            opt_step = next(s for s in d1["steps"] if s["agent_name"] == "listing_optimization_agent")
            assert "timed out" in (opt_step["error_message"] or "").lower()

    # 3. Malformed AI output -> no fabricated copy
    with patch.object(settings, "gemini_api_key", "AIzaSyTESTKEY"):
        with patch(
            "app.services.listing_optimization_agent.generate_listing_copy_with_gemini",
            side_effect=ValueError("Invalid JSON"),
        ):
            r2 = client.post("/api/agents/runs", json={"workflow_type": "listing_optimization", "product_id": pid}).json()
            d2 = client.get(f"/api/agents/runs/{r2['id']}").json()
            assert not any(f["finding_type"] == "optimization_title" for f in d2["findings"])

    client.delete(f"/api/products/{pid}")
