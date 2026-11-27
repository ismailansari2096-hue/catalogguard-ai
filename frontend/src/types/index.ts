export interface User {
  id: number;
  email: string;
  full_name: string;
  auth_provider?: string;
  avatar_url?: string | null;
  is_active: boolean;
  created_at: string;
}

export interface AuthResponse {
  access_token: string;
  token_type: string;
  user: User;
}

export interface ActivityLog {
  id: number;
  entity_type: string;
  entity_id: number | null;
  action: string;
  summary: string;
  created_at: string;
}

export interface DashboardStats {
  total_products: number;
  confirmed_products: number;
  total_evidence: number;
  total_audited_listings: number;
  total_audits: number;
  issues_detected: number;
  pending_issues: number;
  approved_issues: number;
  rejected_issues: number;
  missing_attributes: number;
  exact_conflicts: number;
  equivalent_terms: number;
  unsupported_claims: number;
  gemini_configured: boolean;
  recent_activity: ActivityLog[];
}

export interface Product {
  id: number;
  sku: string;
  name: string;
  category: string;
  description: string;
  brand: string | null;
  color: string | null;
  material: string | null;
  dimensions: string | null;
  weight: string | null;
  extra_attributes: Record<string, unknown>;
  master_confirmed: boolean;
  master_confirmed_at: string | null;
  created_at: string;
  updated_at: string;
  evidence_count: number;
  confirmed_attributes_count: number;
}

export interface ProductAttribute {
  id: number;
  product_id: number;
  attribute_name: string;
  value: string;
  source: string;
  confidence: number | null;
  evidence_id: number | null;
  is_confirmed: boolean;
  confirmed_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface ExtractedAttribute {
  attribute_name: string;
  value: string;
  confidence: number;
  evidence_excerpt: string;
}

export interface AIExtractionResult {
  summary: string;
  extracted_attributes: ExtractedAttribute[];
  detected_claims: string[];
  warnings: string[];
}

export interface Evidence {
  id: number;
  product_id: number;
  evidence_type: string;
  original_filename: string;
  stored_filename: string;
  mime_type: string;
  file_size_bytes: number;
  notes: string;
  ai_extraction_status: string;
  ai_extracted_json: AIExtractionResult | null;
  ai_error: string | null;
  created_at: string;
}

export interface ProductDetail extends Product {
  evidence_items: Evidence[];
  attributes: ProductAttribute[];
}

export interface AIExtractionResponse {
  evidence_id: number;
  status: string;
  provider: string;
  model: string;
  result: AIExtractionResult | null;
  error: string | null;
}

export interface MarketplaceTemplate {
  key: string;
  display_name: string;
  description: string;
  sku_column: string;
  required_columns: string[];
}

export interface AuditIssue {
  id: number;
  audit_id: number;
  product_id: number | null;
  row_index: number;
  sku: string;
  marketplace_name: string;
  attribute_name: string;
  marketplace_value: string | null;
  master_value: string | null;
  supporting_evidence: string | null;
  issue_type: string;
  severity: string;
  recommended_correction: string | null;
  explanation: string;
  confidence: number | null;
  review_status: string;
  previous_value: string | null;
  reviewed_at: string | null;
  reviewer_note: string | null;
  created_at: string;
}

export interface ListingAudit {
  id: number;
  marketplace_template: string;
  original_filename: string;
  total_rows: number;
  matched_products: number;
  issues_found: number;
  missing_fields_count: number;
  conflicts_count: number;
  equivalent_terms_count: number;
  unsupported_claims_count: number;
  status: string;
  created_at: string;
}

export interface ListingAuditDetail extends ListingAudit {
  issues: AuditIssue[];
}

export interface ApprovalHistoryItem {
  id: number;
  issue_id: number;
  audit_id: number;
  action: string;
  previous_value: string | null;
  new_value: string | null;
  reviewer_note: string | null;
  created_at: string;
}

export interface AgentStepLog {
  id: number;
  run_id: number;
  agent_name: string;
  status: string;
  duration_ms: number;
  error_message: string | null;
  created_at: string;
}

export interface VisualImageRef {
  evidence_id: number;
  original_filename: string;
  evidence_type: string;
  product_id: number;
}

export interface ConfirmedAttrRef {
  attribute_name: string;
  value: string;
  evidence_id?: number | null;
}

export interface AgentFindingMetadata {
  supporting_image_references?: VisualImageRef[];
  comparison_source?: string;
  expected_value?: string | null;
  observed_visual_value?: string | null;
  observation_certainty?: string;
  content_type?: string;
  marketplace?: string;
  original_content?: string | null;
  suggested_content?: string | null;
  highlights?: string[];
  specifications?: Record<string, string>;
  supporting_attribute_references?: ConfirmedAttrRef[];
  warnings?: string[];
  alert_type?: string;
  severity?: string;
  sku?: string;
  observed_value?: string | null;
  first_detected_at?: string;
  last_detected_at?: string;
  occurrence_count?: number;
  source_references?: Array<{ type: string; id: number; audit_id?: number; run_id?: number }>;
}

export interface MonitoringSummary {
  total_active_alerts: number;
  critical_alerts: number;
  high_risk_pending: number;
  recurring_conflicts: number;
  overdue_reviews: number;
  sla_hours: number;
  recent_drift: AgentFinding[];
}

export interface AffectedProduct {
  product_id: number;
  sku: string;
  name: string;
  category: string;
  active_alerts: number;
}

export interface RiskFactor {
  factor_key: string;
  category: string;
  title: string;
  points: number;
  severity: string;
  explanation: string;
  source_type: string;
  source_id: number;
  attribute_name: string | null;
  marketplace: string | null;
  review_status: string;
}

export interface ProductRiskAssessment {
  product_id: number;
  sku: string;
  name: string;
  category: string;
  master_confirmed: boolean;
  evidence_count: number;
  risk_score: number;
  risk_level: string;
  data_sufficiency: string;
  unresolved_issues_count: number;
  last_monitoring_at: string | null;
  main_reasons: string[];
  factors: RiskFactor[];
  suggested_actions: string[];
  disclaimer: string;
}

export interface CatalogRiskSummary {
  total_products: number;
  health_score: number;
  health_classification: string;
  previous_health_score: number | null;
  contributing_factors: string[];
  risk_distribution: Record<string, number>;
  intelligence_overview: {
    visual_inconsistencies: number;
    unsupported_claims: number;
    catalog_drift: number;
    recurring_conflicts: number;
    missing_evidence: number;
    overdue_reviews: number;
  };
  weights: Record<string, number>;
}

export interface PaginatedRiskProducts {
  total: number;
  skip: number;
  limit: number;
  items: ProductRiskAssessment[];
}

export interface AgentFinding {
  id: number;
  run_id: number;
  product_id: number | null;
  audit_issue_id: number | null;
  evidence_id: number | null;
  agent_name: string;
  finding_type: string;
  attribute_name: string;
  current_value: string | null;
  recommended_correction: string | null;
  risk_score: number;
  confidence: number | null;
  explanation: string;
  metadata_json?: AgentFindingMetadata | null;
  review_status: string;
  reviewed_at: string | null;
  created_at: string;
}

export interface AgentRun {
  id: number;
  product_id: number | null;
  audit_id: number | null;
  workflow_type: string;
  status: string;
  idempotency_key: string | null;
  overall_risk_score: number;
  summary: string;
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
}

export interface AgentRunDetail extends AgentRun {
  steps: AgentStepLog[];
  findings: AgentFinding[];
}
