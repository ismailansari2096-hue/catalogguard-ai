import os
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

_TEST_DIR = Path(tempfile.mkdtemp(prefix="catalogguard_m4_mon_"))
os.environ["DATABASE_URL"] = f"sqlite:///{(_TEST_DIR / 'm4_mon.db').as_posix()}"
os.environ["UPLOAD_DIR"] = str(_TEST_DIR / "uploads")
os.environ["GEMINI_API_KEY"] = ""

from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import AuditIssue  # noqa: E402


@pytest.fixture()
def client():
    with TestClient(app) as c:
        res = c.post(
            "/api/auth/register",
            json={"email": "m4@catalogguard.ai", "password": "Password123!", "full_name": "M4 Tester"},
        )
        if res.status_code == 409:
            res = c.post("/api/auth/login", json={"email": "m4@catalogguard.ai", "password": "Password123!"})
        c.headers["Authorization"] = f"Bearer {res.json()['access_token']}"
        yield c


def test_empty_catalog_monitoring(client: TestClient):
    res = client.post("/api/monitoring/runs", json={"idempotency_key": "mon-empty-1"})
    assert res.status_code == 202
    run_id = res.json()["id"]

    # Idempotency check
    dup = client.post("/api/monitoring/runs", json={"idempotency_key": "mon-empty-1"})
    assert dup.status_code == 202 and dup.json()["id"] == run_id

    detail = client.get(f"/api/agents/runs/{run_id}").json()
    assert detail["status"] == "completed"
    assert detail["findings"] == []


def test_drift_recurring_sla_high_risk_and_dedup(client: TestClient):
    # 1. Create confirmed product + unconfirmed product
    p_conf = client.post(
        "/api/products",
        json={
            "sku": "MON-CONF-01",
            "name": "Monitored Cotton Shirt",
            "category": "Apparel",
            "brand": "NordicThread",
            "color": "Navy Blue",
            "material": "100% Cotton",
            "dimensions": "30x20cm",
        },
    ).json()
    pid_conf = p_conf["id"]
    client.post(f"/api/products/{pid_conf}/master/confirm", json={"confirm_master": True, "attributes": []})

    p_unconf = client.post(
        "/api/products",
        json={
            "sku": "MON-UNCONF-01",
            "name": "Unconfirmed Tee",
            "category": "Apparel",
            "brand": "BrandX",
            "color": "Red",
            "material": "Cotton",
            "dimensions": "25x20cm",
        },
    ).json()
    pid_unconf = p_unconf["id"]

    # 2. Matching CSV -> zero drift
    matching_csv = (
        "seller_sku,item_name,brand_name,category,color_name,material_type,item_dimensions,product_description,claims\n"
        "MON-CONF-01,Monitored Cotton Shirt,NordicThread,Apparel,Navy Blue,100% Cotton,30x20cm,Clean listing,\n"
    ).encode("utf-8")
    a_clean = client.post(
        "/api/audits/run",
        files={"file": ("clean.csv", matching_csv, "text/csv")},
        data={"marketplace_template": "marketplace_a"},
    ).json()
    assert a_clean["issues_found"] == 0

    # 3. Run two conflicting audits on MON-CONF-01 (Black vs Navy Blue) + 1 on MON-UNCONF-01 (unconfirmed)
    conflict_csv = (
        "seller_sku,item_name,brand_name,category,color_name,material_type,item_dimensions,product_description,claims\n"
        "MON-CONF-01,Monitored Cotton Shirt,NordicThread,Apparel,Black,100% Cotton,30x20cm,Listing,Organic\n"
        "MON-UNCONF-01,Unconfirmed Tee,BrandX,Apparel,Blue,Cotton,25x20cm,Listing,\n"
    ).encode("utf-8")
    client.post(
        "/api/audits/run",
        files={"file": ("c1.csv", conflict_csv, "text/csv")},
        data={"marketplace_template": "marketplace_a"},
    )
    a2 = client.post(
        "/api/audits/run",
        files={"file": ("c2.csv", conflict_csv, "text/csv")},
        data={"marketplace_template": "marketplace_a"},
    ).json()

    # Backdate one issue by 30h to trigger SLA overdue (>24h)
    db = SessionLocal()
    old_issue = (
        db.query(AuditIssue)
        .filter(AuditIssue.audit_id == a2["id"], AuditIssue.sku == "MON-CONF-01")
        .first()
    )
    old_issue.created_at = datetime.now(timezone.utc) - timedelta(hours=30)
    db.commit()
    db.close()

    # 4. Run Monitoring Scan
    r1 = client.post("/api/monitoring/runs", json={})
    assert r1.status_code == 202

    alerts = client.get("/api/monitoring/alerts").json()
    types = {a["finding_type"] for a in alerts}
    assert "catalog_drift" in types
    assert "recurring_conflict" in types
    assert "high_risk_pending" in types
    assert "sla_overdue" in types

    # Unconfirmed product must NOT generate catalog_drift
    assert not any(
        a["finding_type"] == "catalog_drift" and a["product_id"] == pid_unconf
        for a in alerts
    )

    # Recurring conflict occurrence_count == 2
    rec = next(a for a in alerts if a["finding_type"] == "recurring_conflict" and a["product_id"] == pid_conf)
    assert rec["metadata_json"]["occurrence_count"] == 2

    # 5. Duplicate alert prevention on second monitoring run
    count_before = len(alerts)
    client.post("/api/monitoring/runs", json={})
    alerts_after = client.get("/api/monitoring/alerts").json()
    assert len(alerts_after) == count_before

    # 6. Summary, filtering, detail, affected-products
    summary = client.get("/api/monitoring/summary").json()
    assert summary["total_active_alerts"] == count_before
    assert summary["recurring_conflicts"] >= 1
    assert summary["overdue_reviews"] >= 1

    crit = client.get("/api/monitoring/alerts?severity=critical").json()
    assert all(a["metadata_json"]["severity"] == "critical" for a in crit)

    detail = client.get(f"/api/monitoring/alerts/{rec['id']}").json()
    assert detail["id"] == rec["id"]

    affected = client.get("/api/monitoring/affected-products").json()
    assert any(p["sku"] == "MON-CONF-01" for p in affected)

    # 7. Product Master immutability
    p_after = client.get(f"/api/products/{pid_conf}").json()
    assert p_after["color"] == "Navy Blue"
    assert p_after["master_confirmed"] is True

    client.delete(f"/api/products/{pid_conf}")
    client.delete(f"/api/products/{pid_unconf}")
