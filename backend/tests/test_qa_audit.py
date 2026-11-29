import io
import os
import tempfile
from pathlib import Path
from unittest.mock import patch

import pandas as pd
import pytest
from fastapi.testclient import TestClient

_TEST_DIR = Path(tempfile.mkdtemp(prefix="catalogguard_qa_"))
os.environ["DATABASE_URL"] = f"sqlite:///{(_TEST_DIR / 'qa_test.db').as_posix()}"
os.environ["UPLOAD_DIR"] = str(_TEST_DIR / "uploads")
os.environ["GEMINI_API_KEY"] = ""

from app.config import settings  # noqa: E402
from app.main import app  # noqa: E402
from app.services.storage import _safe_resolve  # noqa: E402


@pytest.fixture()
def client():
    with TestClient(app) as c:
        res = c.post(
            "/api/auth/register",
            json={"email": "qa@catalogguard.ai", "password": "Password123!", "full_name": "QA Tester"},
        )
        if res.status_code == 409:
            res = c.post("/api/auth/login", json={"email": "qa@catalogguard.ai", "password": "Password123!"})
        c.headers["Authorization"] = f"Bearer {res.json()['access_token']}"
        yield c


def test_input_validation_and_not_found_errors(client: TestClient):
    # Whitespace-only SKU/name/category rejected
    res = client.post(
        "/api/products",
        json={"sku": "   ", "name": "Valid", "category": "Apparel"},
    )
    assert res.status_code == 422

    # 404 on unknown IDs
    assert client.get("/api/products/999999").status_code == 404
    assert client.put("/api/products/999999", json={"name": "X"}).status_code == 404
    assert client.delete("/api/products/999999").status_code == 404
    assert client.get("/api/audits/999999").status_code == 404
    assert client.post("/api/issues/999999/approve", json={}).status_code == 404
    assert client.post("/api/issues/999999/reject", json={}).status_code == 404


def test_upload_size_limit_and_path_traversal_guard(client: TestClient, tmp_path: Path):
    # _safe_resolve strips directory traversal and stays inside base_dir
    resolved = _safe_resolve(tmp_path, "../../etc/passwd")
    assert resolved.parent == tmp_path.resolve()
    assert resolved.name == "passwd"

    prod = client.post(
        "/api/products",
        json={"sku": "QA-SEC-01", "name": "QA Security Product", "category": "Apparel"},
    ).json()
    pid = prod["id"]

    # Oversized upload rejected with 413
    with patch.object(settings, "max_upload_size_mb", 0):
        oversized = client.post(
            f"/api/products/{pid}/evidence",
            files={"file": ("notes.txt", b"TEST DATA oversized", "text/plain")},
            data={"evidence_type": "supplier_spec", "notes": "TEST DATA"},
        )
        assert oversized.status_code == 413

    client.delete(f"/api/products/{pid}")


def test_sample_csvs_unicode_duplicates_unmatched_and_formula_sanitization(client: TestClient):
    # Sample CSV downloads work and parse cleanly
    for tpl in ("marketplace_a", "marketplace_b"):
        s_res = client.get(f"/api/audits/templates/{tpl}/sample")
        assert s_res.status_code == 200
        df = pd.read_csv(io.BytesIO(s_res.content), dtype=str, keep_default_na=False)
        assert len(df) >= 1

    # Create isolated QA product
    prod = client.post(
        "/api/products",
        json={
            "sku": "QA-SHIRT-001",
            "name": "QA Classic Cotton Shirt",
            "category": "Clothing",
            "brand": "QA Test Brand",
            "color": "Navy Blue",
            "material": "100% Cotton",
            "dimensions": "30 x 22 x 2 cm",
            "description": "TEST DATA product",
        },
    ).json()
    pid = prod["id"]

    # CSV with: Unicode, commas/quotes, extra column, duplicate SKU row, and unmatched SKU row
    csv_bytes = (
        "seller_sku,item_name,brand_name,category,color_name,material_type,item_dimensions,product_description,claims,extra_col\n"
        'QA-SHIRT-001,QA Classic Cotton Shirt,QA Test Brand,Clothing,Dark Blue,100% Cotton,30 x 22 x 2 cm,"Soft, breathable — 100% café-ready",,ignored1\n'
        'QA-SHIRT-001,QA Wrong Title,QA Test Brand,Clothing,Black,100% Cotton,30 x 22 x 2 cm,"Duplicate row, quoted",Waterproof,ignored2\n'
        'UNKNOWN-999,Mystery Item,Other,Clothing,Red,Silk,10 x 10 cm,Unknown SKU,,ignored3\n'
    ).encode("utf-8")

    audit = client.post(
        "/api/audits/run",
        files={"file": ("qa_multi.csv", csv_bytes, "text/csv")},
        data={"marketplace_template": "marketplace_a"},
    )
    assert audit.status_code == 201
    a_data = audit.json()
    assert a_data["total_rows"] == 3
    assert a_data["matched_products"] == 2

    issues = a_data["issues"]
    assert any(i["issue_type"] == "unmatched_sku" and i["sku"] == "UNKNOWN-999" for i in issues)
    assert any(i["issue_type"] == "equivalent_term" and i["row_index"] == 0 for i in issues)
    assert any(i["issue_type"] == "exact_conflict" and i["row_index"] == 1 and i["attribute_name"] == "name" for i in issues)
    assert any(i["issue_type"] == "unsupported_claim" and i["row_index"] == 1 for i in issues)

    # Repeated approval with custom_correction containing formula prefix (=CMD)
    name_issue = next(i for i in issues if i["row_index"] == 1 and i["attribute_name"] == "name")
    r1 = client.post(f"/api/issues/{name_issue['id']}/approve", json={"reviewer_note": ""})
    assert r1.status_code == 200
    r2 = client.post(
        f"/api/issues/{name_issue['id']}/approve",
        json={"custom_correction": "=CMD|'/C calc'!A0", "reviewer_note": "Testing formula neutralization"},
    )
    assert r2.status_code == 200

    hist = client.get(f"/api/issues/{name_issue['id']}/history").json()
    assert len(hist) == 2

    # Exported CSV must neutralize leading '=', '+', '-', '@', '\t', '\r' and remain parseable
    exp = client.get(f"/api/audits/{a_data['id']}/export")
    assert exp.status_code == 200
    exp_df = pd.read_csv(io.BytesIO(exp.content), dtype=str, keep_default_na=False)
    assert exp_df.loc[1, "item_name"].startswith("'")
    assert exp_df.loc[0, "color_name"] == "Dark Blue"

    # Also verify '+' and '-' formula prefixes are neutralized
    r3 = client.post(
        f"/api/issues/{name_issue['id']}/approve",
        json={"custom_correction": "+SUM(1,2)", "reviewer_note": "Testing + prefix"},
    )
    assert r3.status_code == 200
    exp2 = client.get(f"/api/audits/{a_data['id']}/export")
    exp2_df = pd.read_csv(io.BytesIO(exp2.content), dtype=str, keep_default_na=False)
    assert exp2_df.loc[1, "item_name"] == "'+SUM(1,2)"

    client.delete(f"/api/products/{pid}")
