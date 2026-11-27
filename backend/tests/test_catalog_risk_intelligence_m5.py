import os
import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

_TEST_DIR = Path(tempfile.mkdtemp(prefix="catalogguard_m5_risk_"))
os.environ["DATABASE_URL"] = f"sqlite:///{(_TEST_DIR / 'm5_risk.db').as_posix()}"
os.environ["UPLOAD_DIR"] = str(_TEST_DIR / "uploads")
os.environ["GEMINI_API_KEY"] = ""

from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import AgentFinding, AgentRun, ProductAttribute  # noqa: E402
from app.services.catalog_risk_intelligence import classify_risk_level  # noqa: E402


@pytest.fixture()
def client():
    with TestClient(app) as c:
        res = c.post(
            "/api/auth/register",
            json={"email": "m5@catalogguard.ai", "password": "Password123!", "full_name": "M5 Tester"},
        )
        if res.status_code == 409:
            res = c.post("/api/auth/login", json={"email": "m5@catalogguard.ai", "password": "Password123!"})
        c.headers["Authorization"] = f"Bearer {res.json()['access_token']}"
        yield c


def test_risk_classification_boundaries_and_empty_catalog(client: TestClient):
    assert classify_risk_level(0.0) == "Low"
    assert classify_risk_level(24.9) == "Low"
    assert classify_risk_level(25.0) == "Medium"
    assert classify_risk_level(49.9) == "Medium"
    assert classify_risk_level(50.0) == "High"
    assert classify_risk_level(74.9) == "High"
    assert classify_risk_level(75.0) == "Critical"
    assert classify_risk_level(100.0) == "Critical"

    # Empty catalog handling
    summary = client.get("/api/risk/summary").json()
    assert summary["total_products"] == 0
    assert summary["health_score"] == 0.0
    assert summary["health_classification"] == "No Products"
    assert summary["previous_health_score"] is None

    # 404 on unknown product
    assert client.get("/api/risk/products/999999").status_code == 404
    assert client.get("/api/risk/factors/999999").status_code == 404


def test_deterministic_scoring_dedup_filtering_and_immutability(client: TestClient, tmp_path: Path):
    # Product 1: Unconfirmed, no evidence, unconfirmed AI attr -> insufficient_data, Medium (15+15=30)
    p1 = client.post(
        "/api/products",
        json={"sku": "RISK-LOW-01", "name": "Unconfirmed No-Evidence Tee", "category": "Apparel"},
    ).json()
    pid1 = p1["id"]

    db = SessionLocal()
    db.add(
        ProductAttribute(
            product_id=pid1,
            attribute_name="material",
            value="100% Cotton",
            source="ai_extracted",
            is_confirmed=False,
        )
    )
    db.commit()
    db.close()

    r1 = client.get(f"/api/risk/products/{pid1}").json()
    assert r1["data_sufficiency"] == "insufficient_data"
    assert r1["risk_score"] == 30.0
    assert r1["risk_level"] == "Medium"

    # Product 2: Confirmed Master + Image Evidence, but has:
    # - unsupported_claim (+25) + exact_conflict (+20) from Marketplace A CSV
    # - duplicate catalog_audit_agent AgentFinding pointing to same audit_issue_id (must NOT double count!)
    # - visual_color_mismatch (+18)
    # - recurring_conflict (+15)
    # Total expected = 25 + 20 + 18 + 15 = 78.0 (Critical)
    p2 = client.post(
        "/api/products",
        json={
            "sku": "RISK-CRIT-01",
            "name": "Critical Risk Shirt",
            "category": "Apparel",
            "brand": "NordicThread",
            "color": "Navy Blue",
            "material": "100% Cotton",
            "dimensions": "30x20cm",
        },
    ).json()
    pid2 = p2["id"]
    img_path = tmp_path / "p2.png"
    Image.new("RGB", (32, 32), "navy").save(img_path)
    client.post(
        f"/api/products/{pid2}/evidence",
        files={"file": ("p2.png", img_path.read_bytes(), "image/png")},
        data={"evidence_type": "product_image", "notes": "TEST DATA"},
    )
    client.post(f"/api/products/{pid2}/master/confirm", json={"confirm_master": True, "attributes": []})

    csv_a = (
        "seller_sku,item_name,brand_name,category,color_name,material_type,item_dimensions,product_description,claims\n"
        "RISK-CRIT-01,Critical Risk Shirt,NordicThread,Apparel,Black,100% Cotton,30x20cm,Test,Organic\n"
    ).encode("utf-8")
    audit = client.post(
        "/api/audits/run",
        files={"file": ("risk_a.csv", csv_a, "text/csv")},
        data={"marketplace_template": "marketplace_a"},
    ).json()
    conflict_issue = next(i for i in audit["issues"] if i["issue_type"] == "exact_conflict")

    # Add linked AgentFinding (duplicate of conflict_issue), visual mismatch, and recurring_conflict
    db = SessionLocal()
    run = AgentRun(product_id=pid2, workflow_type="product_intelligence", status="completed", summary="test")
    db.add(run)
    db.flush()
    db.add(
        AgentFinding(
            run_id=run.id,
            product_id=pid2,
            audit_issue_id=conflict_issue["id"],
            agent_name="catalog_audit_agent",
            finding_type="exact_conflict",
            attribute_name="color",
            current_value="Black",
            recommended_correction="Navy Blue",
            risk_score=90.0,
            explanation="Duplicate of AuditIssue",
            review_status="pending",
        )
    )
    db.add(
        AgentFinding(
            run_id=run.id,
            product_id=pid2,
            agent_name="visual_intelligence_agent",
            finding_type="visual_color_mismatch",
            attribute_name="color",
            current_value="Navy Blue",
            recommended_correction="Black",
            risk_score=75.0,
            explanation="Image appears Black",
            review_status="pending",
        )
    )
    db.add(
        AgentFinding(
            run_id=run.id,
            product_id=pid2,
            agent_name="catalog_monitoring_agent",
            finding_type="recurring_conflict",
            attribute_name="color",
            current_value="Navy Blue",
            recommended_correction="Black",
            risk_score=92.0,
            explanation="Recurring color conflict",
            review_status="pending",
        )
    )
    db.commit()
    db.close()

    r2 = client.get(f"/api/risk/products/{pid2}").json()
    assert r2["risk_score"] == 78.0
    assert r2["risk_level"] == "Critical"
    factors = client.get(f"/api/risk/factors/{pid2}").json()
    assert len(factors) == 4  # exact_conflict counted once, not twice!

    # Filtering and pagination
    crit_list = client.get("/api/risk/products?risk_level=Critical&marketplace=marketplace_a").json()
    assert crit_list["total"] == 1
    assert crit_list["items"][0]["sku"] == "RISK-CRIT-01"

    page1 = client.get("/api/risk/products?skip=0&limit=1").json()
    assert page1["total"] == 2
    assert len(page1["items"]) == 1
    assert page1["items"][0]["sku"] == "RISK-CRIT-01"  # Highest risk first

    # Trigger orchestrated risk analysis & verify historical snapshot recorded
    an = client.post("/api/risk/analyze", json={})
    assert an.status_code == 202
    sum_after = client.get("/api/risk/summary").json()
    assert sum_after["total_products"] == 2
    assert sum_after["risk_distribution"]["Critical"] == 1
    assert sum_after["risk_distribution"]["Medium"] == 1
    assert sum_after["previous_health_score"] is not None

    # Product Master immutability
    p2_after = client.get(f"/api/products/{pid2}").json()
    assert p2_after["color"] == "Navy Blue"
    assert p2_after["master_confirmed"] is True

    client.delete(f"/api/products/{pid1}")
    client.delete(f"/api/products/{pid2}")
