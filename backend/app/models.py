from datetime import datetime, timezone
from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    JSON,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship
from app.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String(255), unique=True, index=True, nullable=False)
    full_name = Column(String(150), nullable=False)
    password_hash = Column(String(255), nullable=True)
    auth_provider = Column(String(30), default="email", nullable=False)
    google_sub = Column(String(255), unique=True, index=True, nullable=True)
    firebase_uid = Column(String(128), unique=True, index=True, nullable=True)
    avatar_url = Column(String(500), nullable=True)
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class Product(Base):
    __tablename__ = "products"
    __table_args__ = (
        UniqueConstraint("owner_id", "sku", name="uq_products_owner_sku"),
    )

    id = Column(Integer, primary_key=True, index=True)
    owner_id = Column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True
    )
    sku = Column(String(100), index=True, nullable=False)
    name = Column(String(255), nullable=False)
    category = Column(String(120), nullable=False, index=True)
    description = Column(Text, default="", nullable=False)
    brand = Column(String(120), nullable=True)
    color = Column(String(80), nullable=True)
    material = Column(String(120), nullable=True)
    dimensions = Column(String(120), nullable=True)
    weight = Column(String(80), nullable=True)
    extra_attributes = Column(JSON, default=dict, nullable=False)
    master_confirmed = Column(Boolean, default=False, nullable=False)
    master_confirmed_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    evidence_items = relationship(
        "Evidence", back_populates="product", cascade="all, delete-orphan"
    )
    attributes = relationship(
        "ProductAttribute", back_populates="product", cascade="all, delete-orphan"
    )
    audit_issues = relationship("AuditIssue", back_populates="product")


class Evidence(Base):
    __tablename__ = "evidence"

    id = Column(Integer, primary_key=True, index=True)
    product_id = Column(
        Integer, ForeignKey("products.id", ondelete="CASCADE"), nullable=False, index=True
    )
    evidence_type = Column(String(50), nullable=False)
    original_filename = Column(String(255), nullable=False)
    stored_filename = Column(String(255), nullable=False, unique=True)
    mime_type = Column(String(100), nullable=False)
    file_size_bytes = Column(Integer, nullable=False)
    notes = Column(Text, default="", nullable=False)
    ai_extraction_status = Column(String(40), default="pending", nullable=False)
    ai_extracted_json = Column(JSON, nullable=True)
    ai_error = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    product = relationship("Product", back_populates="evidence_items")
    supported_attributes = relationship("ProductAttribute", back_populates="evidence")
    stored_file = relationship(
        "StoredFile", back_populates="evidence", uselist=False, cascade="all, delete-orphan"
    )


class StoredFile(Base):
    __tablename__ = "stored_files"

    id = Column(Integer, primary_key=True, index=True)
    owner_id = Column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True
    )
    evidence_id = Column(
        Integer, ForeignKey("evidence.id", ondelete="CASCADE"), nullable=True, index=True
    )
    category = Column(String(30), default="evidence", nullable=False, index=True)
    storage_key = Column(String(255), unique=True, index=True, nullable=False)
    original_filename = Column(String(255), nullable=False)
    content_type = Column(String(120), nullable=False)
    file_size_bytes = Column(Integer, nullable=False)
    content = Column(LargeBinary, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    evidence = relationship("Evidence", back_populates="stored_file")


class ProductAttribute(Base):
    __tablename__ = "product_attributes"

    id = Column(Integer, primary_key=True, index=True)
    product_id = Column(
        Integer, ForeignKey("products.id", ondelete="CASCADE"), nullable=False, index=True
    )
    attribute_name = Column(String(100), nullable=False, index=True)
    value = Column(Text, nullable=False)
    source = Column(String(40), default="manual", nullable=False)
    confidence = Column(Float, nullable=True)
    evidence_id = Column(
        Integer, ForeignKey("evidence.id", ondelete="SET NULL"), nullable=True
    )
    is_confirmed = Column(Boolean, default=False, nullable=False)
    confirmed_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    product = relationship("Product", back_populates="attributes")
    evidence = relationship("Evidence", back_populates="supported_attributes")


class ListingAudit(Base):
    __tablename__ = "listing_audits"

    id = Column(Integer, primary_key=True, index=True)
    owner_id = Column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True
    )
    marketplace_template = Column(String(60), nullable=False)
    original_filename = Column(String(255), nullable=False)
    stored_csv_path = Column(String(255), nullable=False)
    total_rows = Column(Integer, default=0, nullable=False)
    matched_products = Column(Integer, default=0, nullable=False)
    issues_found = Column(Integer, default=0, nullable=False)
    missing_fields_count = Column(Integer, default=0, nullable=False)
    conflicts_count = Column(Integer, default=0, nullable=False)
    equivalent_terms_count = Column(Integer, default=0, nullable=False)
    unsupported_claims_count = Column(Integer, default=0, nullable=False)
    status = Column(String(40), default="completed", nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    issues = relationship(
        "AuditIssue", back_populates="audit", cascade="all, delete-orphan"
    )


class AuditIssue(Base):
    __tablename__ = "audit_issues"

    id = Column(Integer, primary_key=True, index=True)
    audit_id = Column(
        Integer, ForeignKey("listing_audits.id", ondelete="CASCADE"), nullable=False, index=True
    )
    product_id = Column(
        Integer, ForeignKey("products.id", ondelete="SET NULL"), nullable=True, index=True
    )
    row_index = Column(Integer, nullable=False)
    sku = Column(String(100), nullable=False, index=True)
    marketplace_name = Column(String(100), nullable=False)
    attribute_name = Column(String(100), nullable=False)
    marketplace_value = Column(Text, nullable=True)
    master_value = Column(Text, nullable=True)
    supporting_evidence = Column(Text, nullable=True)
    issue_type = Column(String(50), nullable=False, index=True)
    severity = Column(String(20), default="medium", nullable=False)
    recommended_correction = Column(Text, nullable=True)
    explanation = Column(Text, nullable=False)
    confidence = Column(Float, nullable=True)
    review_status = Column(String(30), default="pending", nullable=False, index=True)
    previous_value = Column(Text, nullable=True)
    reviewed_at = Column(DateTime(timezone=True), nullable=True)
    reviewer_note = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    audit = relationship("ListingAudit", back_populates="issues")
    product = relationship("Product", back_populates="audit_issues")
    history = relationship(
        "ApprovalHistory", back_populates="issue", cascade="all, delete-orphan"
    )


class ApprovalHistory(Base):
    __tablename__ = "approval_history"

    id = Column(Integer, primary_key=True, index=True)
    issue_id = Column(
        Integer, ForeignKey("audit_issues.id", ondelete="CASCADE"), nullable=True, index=True
    )
    audit_id = Column(
        Integer, ForeignKey("listing_audits.id", ondelete="CASCADE"), nullable=True, index=True
    )
    finding_id = Column(
        Integer, ForeignKey("agent_findings.id", ondelete="CASCADE"), nullable=True, index=True
    )
    action = Column(String(20), nullable=False)
    previous_value = Column(Text, nullable=True)
    new_value = Column(Text, nullable=True)
    reviewer_note = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    issue = relationship("AuditIssue", back_populates="history")


class ActivityLog(Base):
    __tablename__ = "activity_logs"

    id = Column(Integer, primary_key=True, index=True)
    owner_id = Column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True
    )
    entity_type = Column(String(50), nullable=False)
    entity_id = Column(Integer, nullable=True)
    action = Column(String(80), nullable=False)
    summary = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class AgentRun(Base):
    __tablename__ = "agent_runs"

    id = Column(Integer, primary_key=True, index=True)
    owner_id = Column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True
    )
    product_id = Column(
        Integer, ForeignKey("products.id", ondelete="SET NULL"), nullable=True, index=True
    )
    audit_id = Column(
        Integer, ForeignKey("listing_audits.id", ondelete="SET NULL"), nullable=True, index=True
    )
    workflow_type = Column(String(60), nullable=False, index=True)
    status = Column(String(30), default="queued", nullable=False, index=True)
    idempotency_key = Column(String(120), unique=True, nullable=True, index=True)
    overall_risk_score = Column(Float, default=0.0, nullable=False)
    summary = Column(Text, default="", nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    started_at = Column(DateTime(timezone=True), nullable=True)
    completed_at = Column(DateTime(timezone=True), nullable=True)

    steps = relationship(
        "AgentStepLog", back_populates="run", cascade="all, delete-orphan"
    )
    findings = relationship(
        "AgentFinding", back_populates="run", cascade="all, delete-orphan"
    )


class AgentStepLog(Base):
    __tablename__ = "agent_step_logs"

    id = Column(Integer, primary_key=True, index=True)
    run_id = Column(
        Integer, ForeignKey("agent_runs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    agent_name = Column(String(80), nullable=False)
    status = Column(String(30), nullable=False)
    duration_ms = Column(Integer, default=0, nullable=False)
    error_message = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    run = relationship("AgentRun", back_populates="steps")


class AgentFinding(Base):
    __tablename__ = "agent_findings"

    id = Column(Integer, primary_key=True, index=True)
    run_id = Column(
        Integer, ForeignKey("agent_runs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    product_id = Column(
        Integer, ForeignKey("products.id", ondelete="SET NULL"), nullable=True, index=True
    )
    audit_issue_id = Column(
        Integer, ForeignKey("audit_issues.id", ondelete="SET NULL"), nullable=True, index=True
    )
    evidence_id = Column(
        Integer, ForeignKey("evidence.id", ondelete="SET NULL"), nullable=True, index=True
    )
    agent_name = Column(String(80), nullable=False)
    finding_type = Column(String(60), nullable=False, index=True)
    attribute_name = Column(String(100), nullable=False)
    current_value = Column(Text, nullable=True)
    recommended_correction = Column(Text, nullable=True)
    risk_score = Column(Float, default=0.0, nullable=False)
    confidence = Column(Float, nullable=True)
    explanation = Column(Text, nullable=False)
    metadata_json = Column(JSON, nullable=True)
    review_status = Column(String(30), default="pending", nullable=False, index=True)
    reviewed_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    run = relationship("AgentRun", back_populates="findings")
