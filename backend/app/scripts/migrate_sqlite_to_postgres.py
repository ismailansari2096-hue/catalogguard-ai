"""
Migrate existing CatalogGuard AI SQLite database records into PostgreSQL.
Usage:
  python -m app.scripts.migrate_sqlite_to_postgres --sqlite ./data/catalogguard.db --postgres postgresql+psycopg://...
"""

import argparse
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from app.models import (
    ActivityLog,
    AgentFinding,
    AgentRun,
    AgentStepLog,
    ApprovalHistory,
    AuditIssue,
    Evidence,
    ListingAudit,
    Product,
    ProductAttribute,
    User,
)

TABLES_IN_ORDER = [
    User,
    Product,
    Evidence,
    ProductAttribute,
    ListingAudit,
    AuditIssue,
    AgentRun,
    AgentStepLog,
    AgentFinding,
    ApprovalHistory,
    ActivityLog,
]


def migrate(sqlite_url: str, postgres_url: str) -> None:
    src_engine = create_engine(sqlite_url, future=True)
    dst_engine = create_engine(postgres_url, future=True)
    SrcSession = sessionmaker(bind=src_engine, future=True)
    DstSession = sessionmaker(bind=dst_engine, future=True)

    with SrcSession() as src, DstSession() as dst:
        for model in TABLES_IN_ORDER:
            rows = src.query(model).all()
            for r in rows:
                data = {c.name: getattr(r, c.name) for c in model.__table__.columns}
                dst.merge(model(**data))
            dst.commit()
            print(f"Migrated {len(rows)} row(s) for {model.__tablename__}")

        # Reset PostgreSQL sequences
        for model in TABLES_IN_ORDER:
            tbl = model.__tablename__
            dst.execute(
                text(
                    f"SELECT setval(pg_get_serial_sequence('{tbl}', 'id'), "
                    f"COALESCE((SELECT MAX(id) FROM {tbl}), 1), true)"
                )
            )
        dst.commit()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--sqlite", required=True, help="Source SQLite URL")
    parser.add_argument("--postgres", required=True, help="Target PostgreSQL URL")
    args = parser.parse_args()
    migrate(args.sqlite, args.postgres)
