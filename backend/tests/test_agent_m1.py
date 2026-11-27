import os
import sqlite3
import tempfile
from pathlib import Path
from unittest.mock import patch

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from PIL import Image

_TEST_DIR = Path(tempfile.mkdtemp(prefix="catalogguard_m1_"))
os.environ["DATABASE_URL"] = f"sqlite:///{(_TEST_DIR / 'm1_test.db').as_posix()}"
os.environ["UPLOAD_DIR"] = str(_TEST_DIR / "uploads")
os.environ["GEMINI_API_KEY"] = ""

from app.main import app  # noqa: E402
from app.schemas import AIExtractionResponse, AIExtractionResult, ExtractedAttribute  # noqa: E402


@pytest.fixture()
def client():
    with TestClient(app) as c:
        res = c.post(
            "/api/auth/register",
            json={"email": "m1@catalogguard.ai", "password": "Password123!", "full_name": "M1 Tester"},
        )
        if res.status_code == 409:
            res = c.post("/api/auth/login", json={"email": "m1@catalogguard.ai", "password": "Password123!"})
        c.headers["Authorization"] = f"Bearer {res.json()['access_token']}"
        yield c


def _make_png_bytes(tmp_path: Path) -> bytes:
    p = tmp_path / "m1_label.png"
    Image.new("RGB", (64, 64), "white").save(p)
    return p.read_bytes()


def test_alembic_migration_preserves_existing_v1_data_and_supports_rollback(tmp_path: Path):
    db_file = tmp_path / "legacy_v1.db"
    conn = sqlite3.connect(db_file)
    conn.executescript(
        """
        CREATE TABLE products (
            id INTEGER PRIMARY KEY,
            sku VARCHAR(100) NOT NULL UNIQUE,
            name VARCHAR(255) NOT NULL,
            category VARCHAR(120) NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            brand VARCHAR(120),
            color VARCHAR(80),
            material VARCHAR(120),
            dimensions VARCHAR(120),
            weight VARCHAR(80),
            extra_attributes JSON NOT NULL DEFAULT '{}',
            master_confirmed BOOLEAN NOT NULL DEFAULT 0,
            master_confirmed_at DATETIME,
            created_at DATETIME NOT NULL,
            updated_at DATETIME NOT NULL
        );
        INSERT INTO products (id, sku, name, category, description, extra_attributes, master_confirmed, created_at, updated_at)
        VALUES (1, 'LEGACY-01', 'Legacy Cotton Tee', 'Apparel', 'Existing record', '{}', 1, '2026-01-01', '2026-01-01');
        """
    )
    conn.commit()
    conn.close()

    backend_dir = Path(__file__).resolve().parent.parent
    cfg = Config(str(backend_dir / "alembic.ini"))
    cfg.set_main_option("script_location", str(backend_dir / "alembic"))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_file.as_posix()}")
    cfg.attributes["skip_logging_config"] = True

    command.upgrade(cfg, "head")

    conn2 = sqlite3.connect(db_file)
    tables = {r[0] for r in conn2.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    assert {"products", "agent_runs", "agent_step_logs", "agent_findings"}.issubset(tables)
    row = conn2.execute("SELECT sku, master_confirmed FROM products WHERE id=1").fetchone()
    assert row == ("LEGACY-01", 1)
    conn2.close()

    # Verify rollback of 0002 keeps v1 data intact
    command.downgrade(cfg, "0001_initial_v1_baseline")
    conn3 = sqlite3.connect(db_file)
    tables_after = {r[0] for r in conn3.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    assert "agent_runs" not in tables_after
    assert conn3.execute("SELECT sku FROM products WHERE id=1").fetchone() == ("LEGACY-01",)
    conn3.close()


def test_orchestrator_partial_failure_and_idempotency(client: TestClient, tmp_path: Path):
    # Create product + upload evidence + confirm color attribute
    prod = client.post(
        "/api/products",
        json={
            "sku": "M1-SHIRT-01",
            "name": "M1 Cotton Shirt",
            "category": "Apparel",
            "color": "Navy Blue",
            "material": "100% Cotton",
        },
    ).json()
    pid = prod["id"]

    ev = client.post(
        f"/api/products/{pid}/evidence",
        files={"file": ("label.png", _make_png_bytes(tmp_path), "image/png")},
        data={"evidence_type": "label_tag", "notes": "TEST DATA"},
    ).json()
    ev_id = ev["id"]

    # Confirm color so we can verify AI never overwrites confirmed attributes
    client.post(
        f"/api/products/{pid}/master/confirm",
        json={
            "confirm_master": False,
            "attributes": [
                {
                    "attribute_name": "color",
                    "value": "Navy Blue",
                    "evidence_id": ev_id,
                    "source": "seller_confirmed",
                    "is_confirmed": True,
                }
            ],
        },
    )

    csv_bytes = (
        "seller_sku,item_name,brand_name,category,color_name,material_type,item_dimensions,product_description,claims\n"
        "M1-SHIRT-01,M1 Cotton Shirt,Brand,Apparel,Black,100% Cotton,30x20cm,Test,Organic\n"
    ).encode("utf-8")
    audit = client.post(
        "/api/audits/run",
        files={"file": ("m1_feed.csv", csv_bytes, "text/csv")},
        data={"marketplace_template": "marketplace_a"},
    ).json()
    aid = audit["id"]

    # Validation errors
    assert client.post("/api/agents/runs", json={"workflow_type": "catalog_audit"}).status_code == 422
    assert (
        client.post("/api/agents/runs", json={"workflow_type": "catalog_audit", "audit_id": 999999}).status_code
        == 404
    )

    # 1. Run with Gemini unavailable -> optional AI step fails, deterministic steps succeed -> partial_failed
    r1 = client.post(
        "/api/agents/runs",
        json={"workflow_type": "catalog_audit", "audit_id": aid, "idempotency_key": f"audit-{aid}-v1"},
    )
    assert r1.status_code == 202
    run_id = r1.json()["id"]

    # Duplicate idempotency_key returns same run
    r_dup = client.post(
        "/api/agents/runs",
        json={"workflow_type": "catalog_audit", "audit_id": aid, "idempotency_key": f"audit-{aid}-v1"},
    )
    assert r_dup.status_code == 202
    assert r_dup.json()["id"] == run_id

    detail = client.get(f"/api/agents/runs/{run_id}").json()
    assert detail["status"] == "partial_failed"
    assert [s["agent_name"] for s in detail["steps"]] == [
        "evidence_intelligence_agent",
        "catalog_audit_agent",
        "claim_verification_agent",
    ]
    assert detail["steps"][0]["status"] == "failed"
    assert detail["steps"][1]["status"] == "completed"
    assert detail["steps"][2]["status"] == "completed"
    assert len(detail["findings"]) >= 2

    # 2. Invalid blank custom_correction rejected (400)
    conflict_finding = next(f for f in detail["findings"] if f["finding_type"] == "exact_conflict")
    bad_app = client.post(
        f"/api/agents/findings/{conflict_finding['id']}/approve",
        json={"custom_correction": "   "},
    )
    assert bad_app.status_code == 400

    # Approve finding + idempotent second approval (does not duplicate history)
    app1 = client.post(
        f"/api/agents/findings/{conflict_finding['id']}/approve",
        json={"reviewer_note": "Fix color"},
    )
    assert app1.status_code == 200
    assert app1.json()["review_status"] == "approved"
    app2 = client.post(
        f"/api/agents/findings/{conflict_finding['id']}/approve",
        json={"reviewer_note": "Duplicate"},
    )
    assert app2.status_code == 200
    hist = client.get(f"/api/issues/{conflict_finding['audit_issue_id']}/history").json()
    assert len(hist) == 1

    # Reject claim finding + idempotent second rejection
    claim_finding = next(f for f in detail["findings"] if f["finding_type"] == "unsupported_claim")
    rej1 = client.post(f"/api/agents/findings/{claim_finding['id']}/reject", json={})
    assert rej1.status_code == 200
    assert rej1.json()["review_status"] == "rejected"
    rej2 = client.post(f"/api/agents/findings/{claim_finding['id']}/reject", json={})
    assert rej2.status_code == 200

    # 3. Mocked Gemini success -> completed run, confirmed color NOT overwritten, master_confirmed stays False
    mocked = AIExtractionResponse(
        evidence_id=ev_id,
        status="completed",
        provider="google-gemini",
        model="gemini-3.8-flash",
        result=AIExtractionResult(
            summary="Label extracted",
            extracted_attributes=[
                ExtractedAttribute(
                    attribute_name="color",
                    value="Midnight Blue",
                    confidence=0.91,
                    evidence_excerpt="Color: Midnight Blue",
                ),
                ExtractedAttribute(
                    attribute_name="brand",
                    value="M1 Brand",
                    confidence=0.95,
                    evidence_excerpt="M1 Brand",
                ),
            ],
            detected_claims=[],
            warnings=[],
        ),
    )
    from app.services.agent_workflows import AgentStepResult

    with patch("app.services.agent_workflows.extract_evidence_attributes", return_value=mocked):
        with patch(
            "app.services.agent_orchestrator.run_visual_intelligence_agent",
            return_value=AgentStepResult(agent_name="visual_intelligence_agent", status="skipped", findings=[]),
        ):
            r2 = client.post(
                "/api/agents/runs",
                json={"workflow_type": "product_intelligence", "product_id": pid},
            )
        assert r2.status_code == 202
        d2 = client.get(f"/api/agents/runs/{r2.json()['id']}").json()
        assert d2["status"] == "completed"
        assert any(f["evidence_id"] == ev_id for f in d2["findings"])

    prod_after = client.get(f"/api/products/{pid}").json()
    assert prod_after["master_confirmed"] is False
    confirmed_color = next(a for a in prod_after["attributes"] if a["attribute_name"] == "color" and a["is_confirmed"])
    assert confirmed_color["value"] == "Navy Blue"  # Confirmed value protected!

    # Standalone finding (without audit_issue_id) still records ApprovalHistory
    standalone = next(f for f in d2["findings"] if f["audit_issue_id"] is None)
    s_app = client.post(f"/api/agents/findings/{standalone['id']}/approve", json={"reviewer_note": "Verified standalone"})
    assert s_app.status_code == 200
    s_hist = client.get(f"/api/agents/findings/{standalone['id']}/history").json()
    assert len(s_hist) == 1
    assert s_hist[0]["action"] == "approved"
    assert s_hist[0]["finding_id"] == standalone["id"]

    # Stale-run recovery marks interrupted queued/running runs as failed
    from app.database import SessionLocal
    from app.models import AgentRun, Product
    from app.services.agent_orchestrator import recover_stale_agent_runs

    db = SessionLocal()
    prod_row = db.query(Product).filter(Product.id == pid).first()
    stale = AgentRun(
        owner_id=prod_row.owner_id if prod_row else None,
        product_id=pid,
        workflow_type="product_intelligence",
        status="running",
        summary="in-flight",
    )
    db.add(stale)
    db.commit()
    stale_id = stale.id
    db.close()

    recovered = recover_stale_agent_runs()
    assert recovered >= 1
    stale_after = client.get(f"/api/agents/runs/{stale_id}").json()
    assert stale_after["status"] == "failed"
    assert "interrupted" in stale_after["summary"].lower()

    client.delete(f"/api/products/{pid}")
