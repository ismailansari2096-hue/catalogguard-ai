from datetime import datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator


# --- Product Schemas ---
class ProductBase(BaseModel):
    sku: str = Field(..., min_length=1, max_length=100)
    name: str = Field(..., min_length=1, max_length=255)
    category: str = Field(..., min_length=1, max_length=120)
    description: str = Field(default="")
    brand: Optional[str] = Field(default=None, max_length=120)
    color: Optional[str] = Field(default=None, max_length=80)
    material: Optional[str] = Field(default=None, max_length=120)
    dimensions: Optional[str] = Field(default=None, max_length=120)
    weight: Optional[str] = Field(default=None, max_length=80)
    extra_attributes: Dict[str, Any] = Field(default_factory=dict)

    @field_validator("sku", "name", "category")
    @classmethod
    def _reject_blank_required(cls, v: str) -> str:
        stripped = v.strip()
        if not stripped:
            raise ValueError("Field cannot be blank or whitespace-only.")
        return stripped


class ProductCreate(ProductBase):
    pass


class ProductUpdate(BaseModel):
    sku: Optional[str] = Field(default=None, min_length=1, max_length=100)
    name: Optional[str] = Field(default=None, min_length=1, max_length=255)
    category: Optional[str] = Field(default=None, min_length=1, max_length=120)
    description: Optional[str] = None
    brand: Optional[str] = Field(default=None, max_length=120)
    color: Optional[str] = Field(default=None, max_length=80)
    material: Optional[str] = Field(default=None, max_length=120)
    dimensions: Optional[str] = Field(default=None, max_length=120)
    weight: Optional[str] = Field(default=None, max_length=80)
    extra_attributes: Optional[Dict[str, Any]] = None


class ProductAttributeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    product_id: int
    attribute_name: str
    value: str
    source: str
    confidence: Optional[float] = None
    evidence_id: Optional[int] = None
    is_confirmed: bool
    confirmed_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime


class EvidenceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    product_id: int
    evidence_type: str
    original_filename: str
    stored_filename: str
    mime_type: str
    file_size_bytes: int
    notes: str
    ai_extraction_status: str
    ai_extracted_json: Optional[Dict[str, Any]] = None
    ai_error: Optional[str] = None
    created_at: datetime


class ProductOut(ProductBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    master_confirmed: bool
    master_confirmed_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime
    evidence_count: int = 0
    confirmed_attributes_count: int = 0


class ProductDetailOut(ProductOut):
    evidence_items: List[EvidenceOut] = Field(default_factory=list)
    attributes: List[ProductAttributeOut] = Field(default_factory=list)


class AttributeConfirmItem(BaseModel):
    attribute_name: str = Field(..., min_length=1, max_length=100)
    value: str = Field(..., min_length=1)
    evidence_id: Optional[int] = None
    source: str = Field(default="seller_confirmed")
    confidence: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    is_confirmed: bool = True


class ProductMasterConfirmRequest(BaseModel):
    attributes: List[AttributeConfirmItem] = Field(default_factory=list)
    confirm_master: bool = True


# --- AI Extraction Schemas (strictly validated) ---
class ExtractedAttribute(BaseModel):
    attribute_name: str
    value: str
    confidence: float = Field(default=0.7, ge=0.0, le=1.0)
    evidence_excerpt: str = Field(default="")


class AIExtractionResult(BaseModel):
    summary: str = ""
    extracted_attributes: List[ExtractedAttribute] = Field(default_factory=list)
    detected_claims: List[str] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)


class AIExtractionResponse(BaseModel):
    evidence_id: int
    status: str
    provider: str
    model: str
    result: Optional[AIExtractionResult] = None
    error: Optional[str] = None


# --- Audit & Approval Schemas ---
class AuditIssueOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    audit_id: int
    product_id: Optional[int] = None
    row_index: int
    sku: str
    marketplace_name: str
    attribute_name: str
    marketplace_value: Optional[str] = None
    master_value: Optional[str] = None
    supporting_evidence: Optional[str] = None
    issue_type: str
    severity: str
    recommended_correction: Optional[str] = None
    explanation: str
    confidence: Optional[float] = None
    review_status: str
    previous_value: Optional[str] = None
    reviewed_at: Optional[datetime] = None
    reviewer_note: Optional[str] = None
    created_at: datetime


class ListingAuditOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    marketplace_template: str
    original_filename: str
    total_rows: int
    matched_products: int
    issues_found: int
    missing_fields_count: int
    conflicts_count: int
    equivalent_terms_count: int
    unsupported_claims_count: int
    status: str
    created_at: datetime


class ListingAuditDetailOut(ListingAuditOut):
    issues: List[AuditIssueOut] = Field(default_factory=list)


class IssueReviewRequest(BaseModel):
    reviewer_note: Optional[str] = Field(default=None, max_length=500)
    custom_correction: Optional[str] = Field(default=None, max_length=1000)


class ApprovalHistoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    issue_id: Optional[int] = None
    audit_id: Optional[int] = None
    finding_id: Optional[int] = None
    action: str
    previous_value: Optional[str] = None
    new_value: Optional[str] = None
    reviewer_note: Optional[str] = None
    created_at: datetime


# --- Dashboard Schemas ---
class ActivityLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    entity_type: str
    entity_id: Optional[int] = None
    action: str
    summary: str
    created_at: datetime


class DashboardStatsOut(BaseModel):
    total_products: int
    confirmed_products: int
    total_evidence: int
    total_audited_listings: int
    total_audits: int
    issues_detected: int
    pending_issues: int
    approved_issues: int
    rejected_issues: int
    missing_attributes: int
    exact_conflicts: int
    equivalent_terms: int
    unsupported_claims: int
    gemini_configured: bool
    recent_activity: List[ActivityLogOut] = Field(default_factory=list)


# --- Agentic Workflow Schemas (Milestone M1 + M2 + M3 + M4 + M5) ---
class AgentRunCreateRequest(BaseModel):
    workflow_type: str = Field(
        ...,
        pattern="^(product_intelligence|catalog_audit|visual_audit|listing_optimization|catalog_monitoring|catalog_risk_intelligence)$",
    )
    product_id: Optional[int] = Field(default=None, gt=0)
    audit_id: Optional[int] = Field(default=None, gt=0)
    target_marketplace: Optional[str] = Field(default="marketplace_a", pattern="^(marketplace_a|marketplace_b)$")
    idempotency_key: Optional[str] = Field(default=None, max_length=120)


class AgentStepLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    run_id: int
    agent_name: str
    status: str
    duration_ms: int
    error_message: Optional[str] = None
    created_at: datetime


class AgentFindingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    run_id: int
    product_id: Optional[int] = None
    audit_issue_id: Optional[int] = None
    evidence_id: Optional[int] = None
    agent_name: str
    finding_type: str
    attribute_name: str
    current_value: Optional[str] = None
    recommended_correction: Optional[str] = None
    risk_score: float
    confidence: Optional[float] = None
    explanation: str
    metadata_json: Optional[Dict[str, Any]] = None
    review_status: str
    reviewed_at: Optional[datetime] = None
    created_at: datetime


class VisualFindingItem(BaseModel):
    finding_type: str
    attribute_name: str
    expected_value: Optional[str] = None
    observed_visual_value: Optional[str] = None
    observation_certainty: str = Field(default="possible_mismatch")
    confidence: float = Field(default=0.7, ge=0.0, le=1.0)
    evidence_id: Optional[int] = None
    comparison_source: str = Field(default="product_master")
    explanation: str


class VisualAnalysisResult(BaseModel):
    summary: str = ""
    findings: List[VisualFindingItem] = Field(default_factory=list)


class OptimizationSuggestionItem(BaseModel):
    content_type: str  # "title" | "short_description" | "detailed_description" | "highlights" | "specifications"
    marketplace: str
    original_content: Optional[str] = None
    suggested_content: str
    supporting_attribute_names: List[str] = Field(default_factory=list)
    confidence: float = Field(default=0.8, ge=0.0, le=1.0)
    warnings: List[str] = Field(default_factory=list)
    explanation: str


class ListingOptimizationResult(BaseModel):
    summary: str = ""
    marketplace_title: str = ""
    short_description: str = ""
    detailed_description: str = ""
    highlights: List[str] = Field(default_factory=list)
    missing_info_recommendations: List[str] = Field(default_factory=list)
    suggestions: List[OptimizationSuggestionItem] = Field(default_factory=list)


class AgentRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    product_id: Optional[int] = None
    audit_id: Optional[int] = None
    workflow_type: str
    status: str
    idempotency_key: Optional[str] = None
    overall_risk_score: float
    summary: str
    created_at: datetime
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None


class AgentRunDetailOut(AgentRunOut):
    steps: List[AgentStepLogOut] = Field(default_factory=list)
    findings: List[AgentFindingOut] = Field(default_factory=list)


class AgentFindingReviewRequest(BaseModel):
    reviewer_note: Optional[str] = Field(default=None, max_length=500)
    custom_correction: Optional[str] = Field(default=None, max_length=1000)


# --- Auth Schemas ---
class UserRegisterRequest(BaseModel):
    email: str = Field(..., min_length=5, max_length=255)
    full_name: str = Field(..., min_length=1, max_length=150)
    password: str = Field(..., min_length=8, max_length=128)

    @field_validator("email")
    @classmethod
    def _validate_email(cls, v: str) -> str:
        cleaned = v.strip().lower()
        if "@" not in cleaned or "." not in cleaned.split("@", 1)[-1]:
            raise ValueError("Please provide a valid email address.")
        return cleaned

    @field_validator("full_name")
    @classmethod
    def _validate_full_name(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Full name cannot be blank.")
        return cleaned


class UserLoginRequest(BaseModel):
    email: str = Field(..., min_length=5, max_length=255)
    password: str = Field(..., min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def _strip_email(cls, v: str) -> str:
        cleaned = v.strip().lower()
        if not cleaned or "@" not in cleaned:
            raise ValueError("Please provide a valid email address.")
        return cleaned


class GoogleAuthRequest(BaseModel):
    credential: str = Field(..., min_length=10)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    full_name: str
    auth_provider: str = "email"
    avatar_url: Optional[str] = None
    is_active: bool
    created_at: datetime


class AuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut
