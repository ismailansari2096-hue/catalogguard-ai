import io
import os
import tempfile
from pathlib import Path
from unittest.mock import patch

import pandas as pd
import pytest
from fastapi.testclient import TestClient

# Configure isolated test DB and upload dir before importing app
_TEST_DIR = Path(tempfile.mkdtemp(prefix="catalogguard_test_"))
os.environ["DATABASE_URL"] = f"sqlite:///{(_TEST_DIR / 'test.db').as_posix()}"
os.environ["UPLOAD_DIR"] = str(_TEST_DIR / "uploads")
os.environ["GEMINI_API_KEY"] = ""

from app.main import app  # noqa: E402
from app.schemas import AIExtractionResponse, AIExtractionResult, ExtractedAttribute  # noqa: E402


@pytest.fixture()
def client():
    with TestClient(app) as c:
        res = c.post(
            "/api/auth/register",
            json={"email": "e2e@catalogguard.ai", "password": "Password123!", "full_name": "E2E Tester"},
        )
        if res.status_code == 409:
            res = c.post("/api/auth/login", json={"email": "e2e@catalogguard.ai", "password": "Password123!"})
        c.headers["Authorization"] = f"Bearer {res.json()['access_token']}"
        yield c


def test_health_and_dashboard(client: TestClient):
    res = client.get("/api/health")
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "ok"
    assert data["database"] == "connected"

    dash = client.get("/api/dashboard")
    assert dash.status_code == 200
    assert "total_products" in dash.json()
    assert "recent_activity" in dash.json()


def test_full_end_to_end_workflow_and_persistence(client: TestClient):
    # 1. Create Product & verify duplicate SKU rejection
    prod_res = client.post(
        "/api/products",
        json={
            "sku": "CG-SHIRT-001",
            "name": "Classic Cotton Shirt",
            "category": "Apparel",
            "description": "Everyday tailored button-down shirt.",
            "brand": "NordicThread",
            "color": "Navy Blue",
            "material": "100% Cotton",
            "dimensions": "30 x 22 x 2 cm",
        },
    )
    assert prod_res.status_code == 201
    product = prod_res.json()
    pid = product["id"]
    assert product["sku"] == "CG-SHIRT-001"
    assert product["master_confirmed"] is False

    dup_res = client.post(
        "/api/products",
        json={"sku": "CG-SHIRT-001", "name": "Dup", "category": "Apparel"},
    )
    assert dup_res.status_code == 409

    # Update product
    upd_res = client.put(f"/api/products/{pid}", json={"weight": "250g"})
    assert upd_res.status_code == 200
    assert upd_res.json()["weight"] == "250g"

    # 2. Upload Evidence (valid image + reject invalid extension)
    bad_res = client.post(
        f"/api/products/{pid}/evidence",
        files={"file": ("script.exe", b"mz...", "application/octet-stream")},
        data={"evidence_type": "label_tag", "notes": "bad"},
    )
    assert bad_res.status_code == 400

    png_bytes = (
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
        b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc`\x00\x00"
        b"\x00\x02\x00\x01\xe2!\xbc3\x00\x00\x00\x00IEND\xaeB`\x82"
    )
    ev_res = client.post(
        f"/api/products/{pid}/evidence",
        files={"file": ("care_label.png", png_bytes, "image/png")},
        data={"evidence_type": "label_tag", "notes": "Care label showing 100% Cotton, Navy Blue"},
    )
    assert ev_res.status_code == 201
    ev_id = ev_res.json()["id"]

    # Verify evidence file retrieval
    file_res = client.get(f"/api/evidence/{ev_id}/file")
    assert file_res.status_code == 200
    assert file_res.content == png_bytes

    # 3. AI Extraction: unavailable when no key
    ai_unavail = client.post(f"/api/evidence/{ev_id}/extract")
    assert ai_unavail.status_code == 200
    assert ai_unavail.json()["status"] == "unavailable"

    # AI Extraction: mocked Gemini Vision response creates unconfirmed suggestions
    mocked_resp = AIExtractionResponse(
        evidence_id=ev_id,
        status="completed",
        provider="google-gemini",
        model="gemini-2.5-flash",
        result=AIExtractionResult(
            summary="Care label confirms 100% Cotton and Navy Blue.",
            extracted_attributes=[
                ExtractedAttribute(
                    attribute_name="color",
                    value="Navy Blue",
                    confidence=0.96,
                    evidence_excerpt="Color: Navy Blue",
                ),
                ExtractedAttribute(
                    attribute_name="material",
                    value="100% Cotton",
                    confidence=0.98,
                    evidence_excerpt="100% Cotton",
                ),
            ],
            detected_claims=[],
            warnings=[],
        ),
    )
    with patch("app.routers.ai.extract_evidence_attributes", return_value=mocked_resp):
        ai_ok = client.post(f"/api/evidence/{ev_id}/extract")
        assert ai_ok.status_code == 200
        assert ai_ok.json()["status"] == "completed"

    # 4. Confirm Product Master
    confirm_res = client.post(
        f"/api/products/{pid}/master/confirm",
        json={
            "confirm_master": True,
            "attributes": [
                {
                    "attribute_name": "color",
                    "value": "Navy Blue",
                    "evidence_id": ev_id,
                    "source": "seller_confirmed",
                    "confidence": 0.96,
                    "is_confirmed": True,
                },
                {
                    "attribute_name": "material",
                    "value": "100% Cotton",
                    "evidence_id": ev_id,
                    "source": "seller_confirmed",
                    "confidence": 0.98,
                    "is_confirmed": True,
                },
            ],
        },
    )
    assert confirm_res.status_code == 200
    assert confirm_res.json()["master_confirmed"] is True

    # 5. Reject invalid CSV columns & empty CSV
    bad_csv = b"wrong_col,another\n1,2\n"
    bad_audit = client.post(
        "/api/audits/run",
        files={"file": ("bad.csv", bad_csv, "text/csv")},
        data={"marketplace_template": "marketplace_a"},
    )
    assert bad_audit.status_code == 400

    empty_csv = (
        b"seller_sku,item_name,brand_name,category,color_name,material_type,item_dimensions,product_description,claims\n"
    )
    empty_audit = client.post(
        "/api/audits/run",
        files={"file": ("empty.csv", empty_csv, "text/csv")},
        data={"marketplace_template": "marketplace_a"},
    )
    assert empty_audit.status_code == 400

    # 6. Run Listing Audit on Marketplace A (equivalent term: Dark Blue, missing material, unsupported claim: Organic)
    csv_a = (
        "seller_sku,item_name,brand_name,category,color_name,material_type,item_dimensions,product_description,claims\n"
        "CG-SHIRT-001,Organic Cotton Classic Shirt,NordicThread,Apparel,Dark Blue,,30 x 22 x 2 cm,Tailored shirt.,Organic\n"
    ).encode("utf-8")
    audit_res = client.post(
        "/api/audits/run",
        files={"file": ("marketplace_a.csv", csv_a, "text/csv")},
        data={"marketplace_template": "marketplace_a"},
    )
    assert audit_res.status_code == 201
    audit_data = audit_res.json()
    audit_id = audit_data["id"]

    issue_types = {i["issue_type"] for i in audit_data["issues"]}
    assert "equivalent_term" in issue_types
    assert "missing_field" in issue_types
    assert "unsupported_claim" in issue_types

    # Test Marketplace B with exact conflict (Black vs Navy Blue)
    csv_b = (
        "sku_id,product_title,brand,vertical,primary_color,fabric_or_material,dimensions_cm,listing_description,certifications_and_claims\n"
        "CG-SHIRT-001,Classic Cotton Shirt,NordicThread,Apparel,Black,100% Cotton,30 x 22 x 2 cm,Tailored shirt.,\n"
    ).encode("utf-8")
    audit_b = client.post(
        "/api/audits/run",
        files={"file": ("marketplace_b.csv", csv_b, "text/csv")},
        data={"marketplace_template": "marketplace_b"},
    )
    assert audit_b.status_code == 201
    b_types = {i["issue_type"] for i in audit_b.json()["issues"]}
    assert "exact_conflict" in b_types

    # 7. Approve missing_field and unsupported_claim, reject equivalent_term on Audit A
    missing_issue = next(i for i in audit_data["issues"] if i["issue_type"] == "missing_field")
    claim_issue = next(i for i in audit_data["issues"] if i["issue_type"] == "unsupported_claim")
    equiv_issue = next(i for i in audit_data["issues"] if i["issue_type"] == "equivalent_term")

    app_res = client.post(
        f"/api/issues/{missing_issue['id']}/approve",
        json={"reviewer_note": "Confirmed from care label"},
    )
    assert app_res.status_code == 200
    assert app_res.json()["review_status"] == "approved"
    assert app_res.json()["previous_value"] == ""

    claim_app = client.post(
        f"/api/issues/{claim_issue['id']}/approve",
        json={"reviewer_note": "Remove unsupported Organic claim"},
    )
    assert claim_app.status_code == 200
    assert claim_app.json()["recommended_correction"] == ""

    rej_res = client.post(
        f"/api/issues/{equiv_issue['id']}/reject",
        json={"reviewer_note": "Keep Dark Blue on Marketplace A"},
    )
    assert rej_res.status_code == 200
    assert rej_res.json()["review_status"] == "rejected"
    assert rej_res.json()["previous_value"] == "Dark Blue"

    # Check approval history
    hist_res = client.get(f"/api/issues/{missing_issue['id']}/history")
    assert hist_res.status_code == 200
    assert len(hist_res.json()) == 1
    assert hist_res.json()[0]["action"] == "approved"

    # 8. Export corrected CSV and verify approved changes applied, rejected change preserved
    exp_res = client.get(f"/api/audits/{audit_id}/export")
    assert exp_res.status_code == 200
    exported_df = pd.read_csv(io.BytesIO(exp_res.content), dtype=str, keep_default_na=False)
    assert exported_df.loc[0, "material_type"] == "100% Cotton"
    assert exported_df.loc[0, "claims"] == ""
    assert exported_df.loc[0, "color_name"] == "Dark Blue"

    # 9. Verify supported claim with certificate on file is downgraded to medium manual review (never auto-certified)
    cert_res = client.post(
        f"/api/products/{pid}/evidence",
        files={"file": ("gots_cert.txt", b"TEST DATA: GOTS Organic Certificate #9981", "text/plain")},
        data={"evidence_type": "certificate", "notes": "GOTS Organic certified"},
    )
    assert cert_res.status_code == 201
    audit_supported = client.post(
        "/api/audits/run",
        files={"file": ("marketplace_a_supported.csv", csv_a, "text/csv")},
        data={"marketplace_template": "marketplace_a"},
    )
    assert audit_supported.status_code == 201
    claim_issues = [
        i for i in audit_supported.json()["issues"] if i["issue_type"] == "unsupported_claim"
    ]
    assert len(claim_issues) == 1
    assert claim_issues[0]["severity"] == "medium"
    assert "does not certify" in claim_issues[0]["explanation"].lower()

    # 10. Simulate backend restart: new TestClient against same SQLite DB verifies persistence
    with TestClient(app) as client2:
        persisted_prod = client2.get(f"/api/products/{pid}", headers=client.headers)
        assert persisted_prod.status_code == 200
        assert persisted_prod.json()["master_confirmed"] is True
        assert len(persisted_prod.json()["evidence_items"]) == 2

        persisted_audit = client2.get(f"/api/audits/{audit_id}", headers=client.headers)
        assert persisted_audit.status_code == 200
        assert persisted_audit.json()["issues_found"] == 4

        # Cleanup
        del_res = client2.delete(f"/api/products/{pid}", headers=client.headers)
        assert del_res.status_code == 200
        assert del_res.json()["deleted"] is True
