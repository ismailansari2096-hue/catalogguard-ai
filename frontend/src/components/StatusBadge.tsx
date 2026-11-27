import React from 'react';

interface StatusBadgeProps {
  status: string;
  label?: string;
}

const STYLES: Record<string, string> = {
  confirmed: 'bg-emerald-50 text-emerald-700 border-emerald-200',
  approved: 'bg-emerald-50 text-emerald-700 border-emerald-200',
  completed: 'bg-emerald-50 text-emerald-700 border-emerald-200',
  pending: 'bg-amber-50 text-amber-700 border-amber-200',
  unconfirmed: 'bg-slate-100 text-slate-600 border-slate-200',
  equivalent_term: 'bg-sky-50 text-sky-700 border-sky-200',
  missing_field: 'bg-amber-50 text-amber-800 border-amber-200',
  exact_conflict: 'bg-rose-50 text-rose-700 border-rose-200',
  unsupported_claim: 'bg-rose-50 text-rose-700 border-rose-200',
  unmatched_sku: 'bg-slate-100 text-slate-700 border-slate-300',
  rejected: 'bg-slate-100 text-slate-600 border-slate-200',
  failed: 'bg-rose-50 text-rose-700 border-rose-200',
  partial_failed: 'bg-amber-50 text-amber-800 border-amber-200',
  queued: 'bg-slate-100 text-slate-600 border-slate-200',
  running: 'bg-sky-50 text-sky-700 border-sky-200',
  skipped: 'bg-slate-100 text-slate-500 border-slate-200',
  extracted_attribute: 'bg-brand-50 text-brand-700 border-brand-200',
  visual_color_mismatch: 'bg-rose-50 text-rose-700 border-rose-200',
  visual_design_mismatch: 'bg-amber-50 text-amber-800 border-amber-200',
  visual_product_type_mismatch: 'bg-rose-50 text-rose-700 border-rose-200',
  visual_variant_inconsistency: 'bg-amber-50 text-amber-800 border-amber-200',
  multi_image_inconsistency: 'bg-amber-50 text-amber-800 border-amber-200',
  visual_quality_inconclusive: 'bg-slate-100 text-slate-600 border-slate-200',
  visual_match_confirmed: 'bg-emerald-50 text-emerald-700 border-emerald-200',
  optimization_title: 'bg-brand-50 text-brand-700 border-brand-200',
  optimization_short_description: 'bg-brand-50 text-brand-700 border-brand-200',
  optimization_detailed_description: 'bg-brand-50 text-brand-700 border-brand-200',
  optimization_missing_info: 'bg-amber-50 text-amber-800 border-amber-200',
  optimization_insufficient_data: 'bg-slate-100 text-slate-700 border-slate-200',
  catalog_drift: 'bg-amber-50 text-amber-800 border-amber-200',
  recurring_conflict: 'bg-rose-50 text-rose-700 border-rose-200',
  high_risk_pending: 'bg-rose-50 text-rose-700 border-rose-200',
  sla_overdue: 'bg-rose-50 text-rose-700 border-rose-200',
  critical: 'bg-rose-100 text-rose-800 border-rose-300',
  high: 'bg-rose-50 text-rose-700 border-rose-200',
  medium: 'bg-amber-50 text-amber-800 border-amber-200',
  low: 'bg-slate-100 text-slate-600 border-slate-200',
  unavailable: 'bg-amber-50 text-amber-700 border-amber-200',
};

const LABELS: Record<string, string> = {
  equivalent_term: 'Equivalent Term',
  missing_field: 'Missing Field',
  exact_conflict: 'Exact Conflict',
  unsupported_claim: 'Unsupported Claim',
  unmatched_sku: 'Unmatched SKU',
  partial_failed: 'Partial Failed',
  extracted_attribute: 'AI Extracted',
  visual_color_mismatch: 'Color Mismatch',
  visual_design_mismatch: 'Design Mismatch',
  visual_product_type_mismatch: 'Type Mismatch',
  visual_variant_inconsistency: 'Variant Mismatch',
  multi_image_inconsistency: 'Multi-Image Mismatch',
  visual_quality_inconclusive: 'Inconclusive',
  visual_match_confirmed: 'Visual Match',
  optimization_title: 'Title Suggestion',
  optimization_short_description: 'Short Description',
  optimization_detailed_description: 'Detailed Description',
  optimization_missing_info: 'Missing Info',
  optimization_insufficient_data: 'Insufficient Data',
  catalog_drift: 'Catalog Drift',
  recurring_conflict: 'Recurring Conflict',
  high_risk_pending: 'High-Risk Pending',
  sla_overdue: 'SLA Overdue',
};

export const StatusBadge: React.FC<StatusBadgeProps> = ({ status, label }) => {
  const cls = STYLES[status] || 'bg-slate-100 text-slate-700 border-slate-200';
  const text = label || LABELS[status] || status.replace(/_/g, ' ');
  return (
    <span
      className={`inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium border capitalize ${cls}`}
    >
      {text}
    </span>
  );
};
