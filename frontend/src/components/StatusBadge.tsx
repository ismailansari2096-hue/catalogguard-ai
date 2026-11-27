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
  unavailable: 'bg-amber-50 text-amber-700 border-amber-200',
};

const LABELS: Record<string, string> = {
  equivalent_term: 'Equivalent Term',
  missing_field: 'Missing Field',
  exact_conflict: 'Exact Conflict',
  unsupported_claim: 'Unsupported Claim',
  unmatched_sku: 'Unmatched SKU',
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
