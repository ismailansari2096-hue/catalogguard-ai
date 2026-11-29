import React, { useCallback, useEffect, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { ArrowLeft, Bot, Check, Download, History, X } from 'lucide-react';
import { api } from '../api/client';
import { StatusBadge } from '../components/StatusBadge';
import type { ApprovalHistoryItem, AuditIssue, ListingAuditDetail } from '../types';

export const AuditDetailPage: React.FC = () => {
  const { auditId } = useParams<{ auditId: string }>();
  const navigate = useNavigate();
  const id = Number(auditId);

  const [audit, setAudit] = useState<ListingAuditDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [typeFilter, setTypeFilter] = useState('all');
  const [statusFilter, setStatusFilter] = useState('all');

  const [busyIssueId, setBusyIssueId] = useState<number | null>(null);
  const [noteByIssue, setNoteByIssue] = useState<Record<number, string>>({});
  const [customByIssue, setCustomByIssue] = useState<Record<number, string>>({});
  const [historyMap, setHistoryMap] = useState<Record<number, ApprovalHistoryItem[]>>({});
  const [openHistoryId, setOpenHistoryId] = useState<number | null>(null);

  const loadAudit = useCallback(async () => {
    if (!id) return;
    setLoading(true);
    setError(null);
    try {
      const data = await api.getAudit(id);
      setAudit(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load audit report.');
    } finally {
      setLoading(false);
    }
  }, [id]);

  useEffect(() => {
    loadAudit();
  }, [loadAudit]);

  const handleApprove = async (issue: AuditIssue) => {
    setBusyIssueId(issue.id);
    try {
      const updated = await api.approveIssue(issue.id, {
        reviewer_note: noteByIssue[issue.id] || undefined,
        custom_correction: customByIssue[issue.id] || undefined,
      });
      setAudit((prev) =>
        prev
          ? {
              ...prev,
              issues: prev.issues.map((i) => (i.id === updated.id ? updated : i)),
            }
          : prev
      );
      if (openHistoryId === issue.id) {
        const hist = await api.getIssueHistory(issue.id);
        setHistoryMap((prev) => ({ ...prev, [issue.id]: hist }));
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to approve issue.');
    } finally {
      setBusyIssueId(null);
    }
  };

  const handleReject = async (issue: AuditIssue) => {
    setBusyIssueId(issue.id);
    try {
      const updated = await api.rejectIssue(issue.id, {
        reviewer_note: noteByIssue[issue.id] || undefined,
      });
      setAudit((prev) =>
        prev
          ? {
              ...prev,
              issues: prev.issues.map((i) => (i.id === updated.id ? updated : i)),
            }
          : prev
      );
      if (openHistoryId === issue.id) {
        const hist = await api.getIssueHistory(issue.id);
        setHistoryMap((prev) => ({ ...prev, [issue.id]: hist }));
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to reject issue.');
    } finally {
      setBusyIssueId(null);
    }
  };

  const toggleHistory = async (issueId: number) => {
    if (openHistoryId === issueId) {
      setOpenHistoryId(null);
      return;
    }
    setOpenHistoryId(issueId);
    try {
      const hist = await api.getIssueHistory(issueId);
      setHistoryMap((prev) => ({ ...prev, [issueId]: hist }));
    } catch {
      // ignore
    }
  };

  if (loading) {
    return <div className="p-8 text-sm text-slate-500">Loading audit report...</div>;
  }

  if (error || !audit) {
    return (
      <div className="space-y-4">
        <Link to="/audits" className="inline-flex items-center gap-1.5 text-sm text-slate-600">
          <ArrowLeft className="w-4 h-4" /> Back to Audits
        </Link>
        <div className="rounded-xl bg-rose-50 border border-rose-200 p-5 text-sm text-rose-800">
          {error || 'Audit not found.'}
        </div>
      </div>
    );
  }

  const filteredIssues = audit.issues.filter((i) => {
    if (typeFilter !== 'all' && i.issue_type !== typeFilter) return false;
    if (statusFilter !== 'all' && i.review_status !== statusFilter) return false;
    return true;
  });

  const approvedCount = audit.issues.filter((i) => i.review_status === 'approved').length;

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <Link
            to="/audits"
            className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-500 hover:text-slate-800 mb-2"
          >
            <ArrowLeft className="w-3.5 h-3.5" />
            All Audits
          </Link>
          <h1 className="text-2xl font-semibold text-slate-900">{audit.original_filename}</h1>
          <p className="text-sm text-slate-500 mt-0.5">
            Template: <span className="font-medium text-slate-700">{audit.marketplace_template}</span> ·{' '}
            {audit.total_rows} rows · {audit.matched_products} matched · {approvedCount} approved fix(es)
          </p>
        </div>

        <div className="flex items-center gap-2.5 self-start">
          <button
            type="button"
            onClick={async () => {
              try {
                const run = await api.startAgentRun({
                  workflow_type: 'catalog_audit',
                  audit_id: audit.id,
                });
                navigate(`/agents?run=${run.id}`);
              } catch (err) {
                setError(err instanceof Error ? err.message : 'Failed to start intelligent audit.');
              }
            }}
            className="inline-flex items-center gap-2 px-4 py-2.5 rounded-lg border border-brand-200 bg-brand-50 text-sm font-medium text-brand-700 hover:bg-brand-100"
          >
            <Bot className="w-4 h-4" />
            Run Intelligent Audit
          </button>
          <button
            type="button"
            onClick={() =>
              api
                .downloadAuditExport(audit.id, `${audit.original_filename.replace(/\.csv$/i, '')}_corrected.csv`)
                .catch((err) => setError(err instanceof Error ? err.message : 'Failed to export CSV.'))
            }
            className="inline-flex items-center gap-2 px-4 py-2.5 rounded-lg bg-brand-600 text-sm font-medium text-white hover:bg-brand-700"
          >
            <Download className="w-4 h-4" />
            Export Corrected CSV
          </button>
        </div>
      </div>

      {/* Summary Strip */}
      <div className="grid grid-cols-2 sm:grid-cols-5 gap-3">
        <div className="bg-white border border-slate-200 rounded-xl p-3.5">
          <div className="text-xs text-slate-500">Total Issues</div>
          <div className="text-xl font-semibold text-slate-900 mt-0.5">{audit.issues_found}</div>
        </div>
        <div className="bg-white border border-slate-200 rounded-xl p-3.5">
          <div className="text-xs text-slate-500">Exact Conflicts</div>
          <div className="text-xl font-semibold text-rose-700 mt-0.5">{audit.conflicts_count}</div>
        </div>
        <div className="bg-white border border-slate-200 rounded-xl p-3.5">
          <div className="text-xs text-slate-500">Missing Fields</div>
          <div className="text-xl font-semibold text-amber-700 mt-0.5">{audit.missing_fields_count}</div>
        </div>
        <div className="bg-white border border-slate-200 rounded-xl p-3.5">
          <div className="text-xs text-slate-500">Equivalent Terms</div>
          <div className="text-xl font-semibold text-sky-700 mt-0.5">{audit.equivalent_terms_count}</div>
        </div>
        <div className="bg-white border border-slate-200 rounded-xl p-3.5">
          <div className="text-xs text-slate-500">Unsupported Claims</div>
          <div className="text-xl font-semibold text-rose-700 mt-0.5">{audit.unsupported_claims_count}</div>
        </div>
      </div>

      {/* Filters */}
      <div className="flex flex-wrap gap-3 bg-white border border-slate-200 rounded-xl p-3.5">
        <select
          value={typeFilter}
          onChange={(e) => setTypeFilter(e.target.value)}
          className="px-3 py-1.5 text-sm border border-slate-200 rounded-lg bg-white"
        >
          <option value="all">All Issue Types</option>
          <option value="exact_conflict">Exact Conflicts</option>
          <option value="missing_field">Missing Fields</option>
          <option value="equivalent_term">Equivalent Terms</option>
          <option value="unsupported_claim">Unsupported Claims</option>
          <option value="unmatched_sku">Unmatched SKUs</option>
        </select>

        <select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="px-3 py-1.5 text-sm border border-slate-200 rounded-lg bg-white"
        >
          <option value="all">All Review Statuses</option>
          <option value="pending">Pending Review</option>
          <option value="approved">Approved</option>
          <option value="rejected">Rejected</option>
        </select>
      </div>

      {/* Issue Cards */}
      {filteredIssues.length === 0 ? (
        <div className="bg-white border border-slate-200 rounded-xl p-10 text-center text-sm text-slate-500">
          No issues match the selected filters.
        </div>
      ) : (
        <div className="space-y-4">
          {filteredIssues.map((issue) => (
            <div key={issue.id} className="bg-white border border-slate-200 rounded-xl p-5 space-y-4">
              <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
                <div className="flex items-center gap-2.5 flex-wrap">
                  <span className="font-mono text-xs font-semibold px-2 py-0.5 rounded bg-slate-100 text-slate-800">
                    {issue.sku}
                  </span>
                  <span className="text-sm font-semibold text-slate-900 capitalize">
                    {issue.attribute_name}
                  </span>
                  <StatusBadge status={issue.issue_type} />
                  <StatusBadge status={issue.review_status} />
                  {issue.confidence !== null && (
                    <span className="text-xs text-slate-400">
                      Confidence: {Math.round(issue.confidence * 100)}%
                    </span>
                  )}
                </div>

                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => handleApprove(issue)}
                    disabled={busyIssueId === issue.id || issue.review_status === 'approved'}
                    className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-brand-600 text-xs font-medium text-white hover:bg-brand-700 disabled:opacity-40"
                  >
                    <Check className="w-3.5 h-3.5" />
                    Approve
                  </button>
                  <button
                    type="button"
                    onClick={() => handleReject(issue)}
                    disabled={busyIssueId === issue.id || issue.review_status === 'rejected'}
                    className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg border border-slate-200 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-40"
                  >
                    <X className="w-3.5 h-3.5" />
                    Reject
                  </button>
                  <button
                    type="button"
                    onClick={() => toggleHistory(issue.id)}
                    className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg text-xs text-slate-500 hover:bg-slate-100"
                  >
                    <History className="w-3.5 h-3.5" />
                    History
                  </button>
                </div>
              </div>

              {/* Comparison Grid */}
              <div className="grid grid-cols-1 md:grid-cols-3 gap-3 text-xs">
                <div className="bg-slate-50 border border-slate-200 rounded-lg p-3">
                  <div className="text-slate-500 font-medium mb-1">Marketplace Value (Row {issue.row_index + 1})</div>
                  <div className="text-slate-900 font-medium break-words">
                    {issue.marketplace_value ? issue.marketplace_value : <span className="italic text-slate-400">(blank)</span>}
                  </div>
                </div>
                <div className="bg-emerald-50/50 border border-emerald-200 rounded-lg p-3">
                  <div className="text-emerald-800 font-medium mb-1">Confirmed Product Master</div>
                  <div className="text-slate-900 font-medium break-words">
                    {issue.master_value || '—'}
                  </div>
                </div>
                <div className="bg-slate-50 border border-slate-200 rounded-lg p-3">
                  <div className="text-slate-500 font-medium mb-1">Supporting Evidence</div>
                  <div className="text-slate-700 break-words">{issue.supporting_evidence || '—'}</div>
                </div>
              </div>

              {/* Explanation & Recommended Correction */}
              <div className="text-sm text-slate-700 space-y-2">
                <p>{issue.explanation}</p>
                <div className="flex flex-col sm:flex-row gap-2 pt-1">
                  <input
                    type="text"
                    value={customByIssue[issue.id] ?? issue.recommended_correction ?? ''}
                    onChange={(e) =>
                      setCustomByIssue((prev) => ({ ...prev, [issue.id]: e.target.value }))
                    }
                    placeholder="Correction value for CSV export..."
                    className="flex-1 px-2.5 py-1.5 text-xs font-mono border border-slate-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-brand-500/30"
                  />
                  <input
                    type="text"
                    value={noteByIssue[issue.id] ?? ''}
                    onChange={(e) =>
                      setNoteByIssue((prev) => ({ ...prev, [issue.id]: e.target.value }))
                    }
                    placeholder="Optional reviewer note..."
                    className="flex-1 px-2.5 py-1.5 text-xs border border-slate-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-brand-500/30"
                  />
                </div>
              </div>

              {/* Approval History */}
              {openHistoryId === issue.id && (
                <div className="border-t border-slate-100 pt-3 text-xs space-y-1.5">
                  <div className="font-semibold text-slate-700">Approval History</div>
                  {(historyMap[issue.id] || []).length === 0 ? (
                    <div className="text-slate-400">No review actions recorded yet.</div>
                  ) : (
                    (historyMap[issue.id] || []).map((h) => (
                      <div key={h.id} className="text-slate-600">
                        <span className="font-medium capitalize">{h.action}</span> ·{' '}
                        {h.previous_value || '(blank)'} → {h.new_value || '(blank)'} ·{' '}
                        <span className="text-slate-400">{new Date(h.created_at).toLocaleString()}</span>
                      </div>
                    ))
                  )}
                </div>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
};
