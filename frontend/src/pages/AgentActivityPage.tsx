import React, { useCallback, useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { Bot, Check, Clock, Copy, Play, RefreshCw, X } from 'lucide-react';
import { api } from '../api/client';
import { AuthEvidencePreview } from '../components/AuthEvidencePreview';
import { StatusBadge } from '../components/StatusBadge';
import type { AgentFinding, AgentRun, AgentRunDetail, ListingAudit, Product } from '../types';

export const AgentActivityPage: React.FC = () => {
  const [searchParams, setSearchParams] = useSearchParams();
  const selectedRunId = Number(searchParams.get('run') || 0);

  const [runs, setRuns] = useState<AgentRun[]>([]);
  const [selectedRun, setSelectedRun] = useState<AgentRunDetail | null>(null);
  const [products, setProducts] = useState<Product[]>([]);
  const [audits, setAudits] = useState<ListingAudit[]>([]);

  const [workflowType, setWorkflowType] = useState<'product_intelligence' | 'catalog_audit' | 'visual_audit' | 'listing_optimization'>('catalog_audit');
  const [targetMarketplace, setTargetMarketplace] = useState<'marketplace_a' | 'marketplace_b'>('marketplace_a');
  const [targetId, setTargetId] = useState<string>('');
  const [copiedId, setCopiedId] = useState<number | null>(null);
  const [launching, setLaunching] = useState(false);
  const [busyFindingId, setBusyFindingId] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadRuns = useCallback(async () => {
    try {
      const [runList, prodList, auditList] = await Promise.all([
        api.listAgentRuns(),
        api.listProducts(),
        api.listAudits(),
      ]);
      setRuns(runList);
      setProducts(prodList);
      setAudits(auditList);
      if (!selectedRunId && runList.length > 0) {
        setSearchParams({ run: String(runList[0].id) }, { replace: true });
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load agent runs.');
    }
  }, [selectedRunId, setSearchParams]);

  const loadRunDetail = useCallback(async (runId: number) => {
    if (!runId) return;
    try {
      const detail = await api.getAgentRun(runId);
      setSelectedRun(detail);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load agent run detail.');
    }
  }, []);

  useEffect(() => {
    loadRuns();
  }, [loadRuns]);

  useEffect(() => {
    if (selectedRunId) {
      loadRunDetail(selectedRunId);
    }
  }, [selectedRunId, loadRunDetail]);

  // Poll while selected run is queued or running
  useEffect(() => {
    if (!selectedRun || (selectedRun.status !== 'queued' && selectedRun.status !== 'running')) {
      return;
    }
    const timer = setInterval(() => {
      loadRunDetail(selectedRun.id);
      loadRuns();
    }, 1500);
    return () => clearInterval(timer);
  }, [selectedRun, loadRunDetail, loadRuns]);

  const handleStartRun = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!targetId) return;
    setLaunching(true);
    setError(null);
    try {
      const run = await api.startAgentRun({
        workflow_type: workflowType,
        product_id: workflowType === 'catalog_audit' ? undefined : Number(targetId),
        audit_id: workflowType === 'catalog_audit' ? Number(targetId) : undefined,
        target_marketplace: workflowType === 'listing_optimization' ? targetMarketplace : undefined,
      });
      setSearchParams({ run: String(run.id) });
      await loadRuns();
      await loadRunDetail(run.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to start intelligent audit.');
    } finally {
      setLaunching(false);
    }
  };

  const handleReviewFinding = async (finding: AgentFinding, action: 'approve' | 'reject') => {
    setBusyFindingId(finding.id);
    setError(null);
    try {
      const updated =
        action === 'approve'
          ? await api.approveFinding(finding.id, {})
          : await api.rejectFinding(finding.id, {});
      setSelectedRun((prev) =>
        prev
          ? { ...prev, findings: prev.findings.map((f) => (f.id === updated.id ? updated : f)) }
          : prev
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : `Failed to ${action} finding.`);
    } finally {
      setBusyFindingId(null);
    }
  };

  const riskBadge = (score: number) => {
    if (score >= 75) return 'bg-rose-50 text-rose-700 border-rose-200';
    if (score >= 40) return 'bg-amber-50 text-amber-800 border-amber-200';
    return 'bg-emerald-50 text-emerald-700 border-emerald-200';
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold text-slate-900">Agent Activity</h1>
          <p className="text-sm text-slate-500 mt-0.5">
            Run orchestrated intelligence workflows, inspect step-by-step execution, and review evidence-backed findings.
          </p>
        </div>
        <button
          type="button"
          onClick={() => {
            loadRuns();
            if (selectedRunId) loadRunDetail(selectedRunId);
          }}
          className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-slate-200 bg-white text-xs font-medium text-slate-700 hover:bg-slate-50 self-start"
        >
          <RefreshCw className="w-3.5 h-3.5" />
          Refresh
        </button>
      </div>

      {error && (
        <div className="rounded-xl bg-rose-50 border border-rose-200 p-4 text-sm text-rose-800">
          {error}
        </div>
      )}

      {/* Launch Intelligent Audit */}
      <form
        onSubmit={handleStartRun}
        className="bg-white border border-slate-200 rounded-xl p-5 flex flex-col md:flex-row gap-3 items-stretch md:items-end"
      >
        <div className="w-full md:w-56">
          <label className="block text-xs font-medium text-slate-700 mb-1">Workflow</label>
          <select
            value={workflowType}
            onChange={(e) => {
              setWorkflowType(e.target.value as 'product_intelligence' | 'catalog_audit' | 'visual_audit' | 'listing_optimization');
              setTargetId('');
            }}
            className="w-full px-3 py-2 text-sm border border-slate-200 rounded-lg bg-white"
          >
            <option value="catalog_audit">Catalog Audit Run</option>
            <option value="product_intelligence">Product Intelligence Run</option>
            <option value="visual_audit">Visual Audit Run</option>
            <option value="listing_optimization">Listing Optimization Run</option>
          </select>
        </div>

        {workflowType === 'listing_optimization' && (
          <div className="w-full md:w-44">
            <label className="block text-xs font-medium text-slate-700 mb-1">Marketplace</label>
            <select
              value={targetMarketplace}
              onChange={(e) => setTargetMarketplace(e.target.value as 'marketplace_a' | 'marketplace_b')}
              className="w-full px-3 py-2 text-sm border border-slate-200 rounded-lg bg-white"
            >
              <option value="marketplace_a">Marketplace A</option>
              <option value="marketplace_b">Marketplace B</option>
            </select>
          </div>
        )}

        <div className="flex-1">
          <label className="block text-xs font-medium text-slate-700 mb-1">
            {workflowType === 'catalog_audit' ? 'Target Listing Audit' : 'Target Product'}
          </label>
          <select
            value={targetId}
            onChange={(e) => setTargetId(e.target.value)}
            className="w-full px-3 py-2 text-sm border border-slate-200 rounded-lg bg-white"
          >
            <option value="">
              {workflowType === 'catalog_audit' ? 'Select an audit...' : 'Select a product...'}
            </option>
            {workflowType === 'catalog_audit'
              ? audits.map((a) => (
                  <option key={a.id} value={a.id}>
                    #{a.id} · {a.original_filename} ({a.issues_found} issues)
                  </option>
                ))
              : products.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.sku} · {p.name}
                  </option>
                ))}
          </select>
        </div>

        <button
          type="submit"
          disabled={!targetId || launching}
          className="inline-flex items-center justify-center gap-1.5 px-4 py-2 rounded-lg bg-brand-600 text-sm font-medium text-white hover:bg-brand-700 disabled:opacity-40"
        >
          <Play className="w-4 h-4" />
          {launching ? 'Queueing...' : 'Run Intelligent Audit'}
        </button>
      </form>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Execution History List */}
        <div className="bg-white border border-slate-200 rounded-xl p-4 space-y-3 self-start">
          <h2 className="text-sm font-semibold text-slate-900">Execution History</h2>
          {runs.length === 0 ? (
            <div className="text-xs text-slate-500 py-6 text-center">
              No agent runs yet. Launch an Intelligent Audit above.
            </div>
          ) : (
            <div className="space-y-2">
              {runs.map((r) => (
                <button
                  key={r.id}
                  type="button"
                  onClick={() => setSearchParams({ run: String(r.id) })}
                  className={`w-full text-left p-3 rounded-lg border transition-colors ${
                    selectedRunId === r.id
                      ? 'bg-brand-50/70 border-brand-200'
                      : 'bg-white border-slate-200 hover:bg-slate-50'
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-semibold text-slate-900">
                      Run #{r.id} · {r.workflow_type.replace(/_/g, ' ')}
                    </span>
                    <StatusBadge status={r.status} />
                  </div>
                  <div className="flex items-center justify-between text-[11px] text-slate-500 mt-1.5">
                    <span>Risk: {Math.round(r.overall_risk_score)}/100</span>
                    <span>{new Date(r.created_at).toLocaleTimeString()}</span>
                  </div>
                </button>
              ))}
            </div>
          )}
        </div>

        {/* Selected Run Timeline & Findings */}
        <div className="lg:col-span-2 space-y-5">
          {!selectedRun ? (
            <div className="bg-white border border-slate-200 rounded-xl p-10 text-center space-y-2">
              <Bot className="w-8 h-8 text-slate-300 mx-auto" />
              <div className="text-sm font-medium text-slate-900">Select or start an agent run</div>
              <p className="text-xs text-slate-500">
                Agent execution timelines and evidence-backed findings will appear here.
              </p>
            </div>
          ) : (
            <>
              {/* Execution Timeline */}
              <div className="bg-white border border-slate-200 rounded-xl p-5 space-y-4">
                <div className="flex items-center justify-between gap-2 flex-wrap">
                  <div>
                    <h2 className="text-base font-semibold text-slate-900">
                      Run #{selectedRun.id} — {selectedRun.workflow_type.replace(/_/g, ' ')}
                    </h2>
                    <p className="text-xs text-slate-500 mt-0.5">{selectedRun.summary}</p>
                  </div>
                  <div className="flex items-center gap-2">
                    <span
                      className={`px-2.5 py-0.5 rounded-full text-xs font-medium border ${riskBadge(
                        selectedRun.overall_risk_score
                      )}`}
                    >
                      Risk {Math.round(selectedRun.overall_risk_score)}/100
                    </span>
                    <StatusBadge status={selectedRun.status} />
                  </div>
                </div>

                <div className="space-y-2">
                  {selectedRun.steps.map((step) => (
                    <div
                      key={step.id}
                      className="flex items-center justify-between gap-3 px-3 py-2 rounded-lg bg-slate-50 border border-slate-200 text-xs"
                    >
                      <div className="flex items-center gap-2 min-w-0">
                        <Clock className="w-3.5 h-3.5 text-slate-400 shrink-0" />
                        <span className="font-medium text-slate-800 capitalize">
                          {step.agent_name.replace(/_/g, ' ')}
                        </span>
                        {step.error_message && (
                          <span className="text-amber-700 truncate">— {step.error_message}</span>
                        )}
                      </div>
                      <div className="flex items-center gap-2 shrink-0">
                        <span className="text-slate-400">{step.duration_ms} ms</span>
                        <StatusBadge status={step.status} />
                      </div>
                    </div>
                  ))}
                </div>
              </div>

              {/* Finding Cards */}
              <div className="space-y-3">
                <h3 className="text-sm font-semibold text-slate-900">
                  Findings ({selectedRun.findings.length})
                </h3>
                {selectedRun.findings.length === 0 ? (
                  <div className="bg-white border border-slate-200 rounded-xl p-6 text-center text-xs text-slate-500">
                    No findings recorded for this run.
                  </div>
                ) : (
                  selectedRun.findings.map((f) => (
                    <div
                      key={f.id}
                      className="bg-white border border-slate-200 rounded-xl p-4 space-y-3"
                    >
                      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
                        <div className="flex items-center gap-2 flex-wrap">
                          <span className="text-xs font-semibold text-slate-900 capitalize">
                            {f.attribute_name}
                          </span>
                          <StatusBadge status={f.finding_type} />
                          <StatusBadge status={f.review_status} />
                          <span
                            className={`px-2 py-0.5 rounded-full text-[11px] font-medium border ${riskBadge(
                              f.risk_score
                            )}`}
                          >
                            Risk {Math.round(f.risk_score)}
                          </span>
                          {f.confidence !== null && (
                            <span className="text-[11px] text-slate-400">
                              Conf: {Math.round(f.confidence * 100)}%
                            </span>
                          )}
                        </div>

                        <div className="flex items-center gap-2">
                          {f.recommended_correction && (
                            <button
                              type="button"
                              onClick={() => {
                                navigator.clipboard?.writeText(f.recommended_correction || '');
                                setCopiedId(f.id);
                                setTimeout(() => setCopiedId(null), 1500);
                              }}
                              className="inline-flex items-center gap-1 px-2 py-1 rounded-lg border border-slate-200 text-xs text-slate-600 hover:bg-slate-50"
                            >
                              <Copy className="w-3 h-3" />
                              {copiedId === f.id ? 'Copied' : 'Copy'}
                            </button>
                          )}
                          <button
                            type="button"
                            onClick={() => handleReviewFinding(f, 'approve')}
                            disabled={busyFindingId === f.id || f.review_status === 'approved'}
                            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-brand-600 text-xs font-medium text-white hover:bg-brand-700 disabled:opacity-40"
                          >
                            <Check className="w-3.5 h-3.5" />
                            Approve
                          </button>
                          <button
                            type="button"
                            onClick={() => handleReviewFinding(f, 'reject')}
                            disabled={busyFindingId === f.id || f.review_status === 'rejected'}
                            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-slate-200 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-40"
                          >
                            <X className="w-3.5 h-3.5" />
                            Reject
                          </button>
                        </div>
                      </div>

                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5 text-xs">
                        <div className="bg-slate-50 border border-slate-200 rounded-lg p-2.5">
                          <div className="text-slate-500 font-medium mb-0.5">
                            {f.agent_name === 'visual_intelligence_agent' ? 'Expected Value' : 'Current Value'}
                          </div>
                          <div className="text-slate-900 break-words">
                            {f.current_value || <span className="italic text-slate-400">(blank)</span>}
                          </div>
                        </div>
                        <div className="bg-emerald-50/50 border border-emerald-200 rounded-lg p-2.5">
                          <div className="text-emerald-800 font-medium mb-0.5">
                            {f.agent_name === 'visual_intelligence_agent' ? 'Observed Visual Value' : 'Suggested Correction'}
                          </div>
                          <div className="text-slate-900 break-words">
                            {f.recommended_correction ?? <span className="italic text-slate-400">Manual review / Inconclusive</span>}
                          </div>
                        </div>
                      </div>

                      {f.metadata_json?.supporting_image_references &&
                        f.metadata_json.supporting_image_references.length > 0 && (
                          <div className="flex flex-wrap gap-2.5 pt-1">
                            {f.metadata_json.supporting_image_references.map((imgRef) => (
                              <button
                                key={imgRef.evidence_id}
                                type="button"
                                onClick={() =>
                                  api
                                    .openEvidenceFile(imgRef.evidence_id, imgRef.original_filename)
                                    .catch((err) => setError(err instanceof Error ? err.message : 'Failed to open evidence.'))
                                }
                                className="flex items-center gap-2 p-1.5 rounded-lg border border-slate-200 bg-slate-50 hover:bg-slate-100 text-left"
                              >
                                <AuthEvidencePreview
                                  evidenceId={imgRef.evidence_id}
                                  alt={imgRef.original_filename}
                                  mimeType="image/png"
                                  className="w-10 h-10 object-cover rounded border border-slate-200 bg-white"
                                />
                                <div className="text-[11px] pr-1">
                                  <div className="font-medium text-slate-800 truncate max-w-[140px]">
                                    {imgRef.original_filename}
                                  </div>
                                  <div className="text-slate-500">{imgRef.evidence_type.replace(/_/g, ' ')}</div>
                                </div>
                              </button>
                            ))}
                          </div>
                        )}

                      {f.metadata_json?.highlights && f.metadata_json.highlights.length > 0 && (
                        <ul className="list-disc pl-5 text-xs text-slate-700 space-y-0.5">
                          {f.metadata_json.highlights.map((h, i) => (
                            <li key={i}>{h}</li>
                          ))}
                        </ul>
                      )}

                      {f.metadata_json?.supporting_attribute_references &&
                        f.metadata_json.supporting_attribute_references.length > 0 && (
                          <div className="flex flex-wrap gap-1.5">
                            {f.metadata_json.supporting_attribute_references.map((ref, i) => (
                              <span
                                key={i}
                                className="px-2 py-0.5 rounded bg-slate-100 border border-slate-200 text-[11px] text-slate-700"
                              >
                                <span className="font-medium">{ref.attribute_name}:</span> {ref.value}
                              </span>
                            ))}
                          </div>
                        )}

                      {f.metadata_json?.warnings && f.metadata_json.warnings.length > 0 && (
                        <div className="rounded-lg bg-amber-50 border border-amber-200 p-2 text-[11px] text-amber-900 space-y-0.5">
                          {f.metadata_json.warnings.map((w, i) => (
                            <div key={i}>• {w}</div>
                          ))}
                        </div>
                      )}

                      <p className="text-xs text-slate-600">{f.explanation}</p>

                      <div className="flex flex-wrap items-center gap-3 text-[11px] text-slate-500">
                        <span>Agent: {f.agent_name.replace(/_/g, ' ')}</span>
                        {f.metadata_json?.observation_certainty && (
                          <span>Certainty: {f.metadata_json.observation_certainty.replace(/_/g, ' ')}</span>
                        )}
                        {f.metadata_json?.comparison_source && (
                          <span>Source: {f.metadata_json.comparison_source.replace(/_/g, ' ')}</span>
                        )}
                        {f.product_id && (
                          <Link to={`/products/${f.product_id}`} className="text-brand-700 hover:underline">
                            View Product #{f.product_id}
                          </Link>
                        )}
                        {f.evidence_id && (
                          <button
                            type="button"
                            onClick={() =>
                              api
                                .openEvidenceFile(f.evidence_id as number)
                                .catch((err) => setError(err instanceof Error ? err.message : 'Failed to open evidence.'))
                            }
                            className="text-brand-700 hover:underline"
                          >
                            Evidence #{f.evidence_id}
                          </button>
                        )}
                      </div>
                    </div>
                  ))
                )}
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
};
