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
