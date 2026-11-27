import React, { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Play, RefreshCw, ShieldAlert } from 'lucide-react';
import { api } from '../api/client';
import { StatusBadge } from '../components/StatusBadge';
import type { CatalogRiskSummary, ProductRiskAssessment } from '../types';

export const RiskCommandCenterPage: React.FC = () => {
  const [summary, setSummary] = useState<CatalogRiskSummary | null>(null);
  const [products, setProducts] = useState<ProductRiskAssessment[]>([]);
  const [selected, setSelected] = useState<ProductRiskAssessment | null>(null);

  const [riskLevel, setRiskLevel] = useState('');
  const [marketplace, setMarketplace] = useState('');
  const [category, setCategory] = useState('');
  const [reviewStatus, setReviewStatus] = useState('');

  const [analyzing, setAnalyzing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadRisk = useCallback(async () => {
    setError(null);
    try {
      const [sum, list] = await Promise.all([
        api.getRiskSummary(),
        api.listRiskProducts({
          risk_level: riskLevel || undefined,
          marketplace: marketplace || undefined,
          issue_category: category || undefined,
          review_status: reviewStatus || undefined,
        }),
      ]);
      setSummary(sum);
      setProducts(list.items);
      if (list.items.length > 0 && (!selected || !list.items.some((i) => i.product_id === selected.product_id))) {
        setSelected(list.items[0]);
      } else if (list.items.length === 0) {
        setSelected(null);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load Risk Command Center.');
    }
  }, [riskLevel, marketplace, category, reviewStatus, selected]);

  useEffect(() => {
    loadRisk();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [riskLevel, marketplace, category, reviewStatus]);

  const handleAnalyze = async () => {
    setAnalyzing(true);
    setError(null);
    try {
      await api.analyzeCatalogRisk();
      setTimeout(() => {
        loadRisk();
        setAnalyzing(false);
      }, 700);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Risk analysis failed.');
      setAnalyzing(false);
    }
  };

  const levelBadge = (level: string) => {
    const l = level.toLowerCase();
    if (l === 'critical') return 'critical';
    if (l === 'high') return 'high';
    if (l === 'medium') return 'medium';
    return 'low';
  };

  const totalDist = summary
    ? Math.max(
        1,
        (summary.risk_distribution.Critical || 0) +
          (summary.risk_distribution.High || 0) +
          (summary.risk_distribution.Medium || 0) +
          (summary.risk_distribution.Low || 0)
      )
    : 1;

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold text-slate-900">Risk Command Center</h1>
          <p className="text-sm text-slate-500 mt-0.5">
            Explainable product risk scoring, catalog health, and prioritized remediation queue.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={loadRisk}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-slate-200 bg-white text-xs font-medium text-slate-700 hover:bg-slate-50"
          >
            <RefreshCw className="w-3.5 h-3.5" />
            Refresh
          </button>
          <button
            type="button"
            onClick={handleAnalyze}
            disabled={analyzing}
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-brand-600 text-sm font-medium text-white hover:bg-brand-700 disabled:opacity-50"
          >
            <Play className="w-4 h-4" />
            {analyzing ? 'Analyzing...' : 'Run Risk Analysis'}
          </button>
        </div>
      </div>

      {error && (
        <div className="rounded-xl bg-rose-50 border border-rose-200 p-4 text-sm text-rose-800">
          {error}
        </div>
      )}

      {summary && (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
          {/* A. Overall Catalog Health */}
          <div className="bg-white border border-slate-200 rounded-xl p-5 space-y-3">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-semibold text-slate-900">Overall Catalog Health</h2>
              <StatusBadge
                status={
                  summary.health_classification === 'Healthy'
                    ? 'completed'
                    : summary.health_classification === 'Critical'
                      ? 'critical'
                      : 'medium'
                }
                label={summary.health_classification}
              />
            </div>
            <div className="flex items-baseline gap-3">
              <span className="text-3xl font-semibold text-slate-900">{summary.health_score}</span>
              <span className="text-xs text-slate-500">/ 100</span>
              {summary.previous_health_score !== null && (
                <span className="text-xs text-slate-500">
                  (Prev: {summary.previous_health_score})
                </span>
              )}
            </div>
            <ul className="space-y-1 text-xs text-slate-600 pt-1">
              {summary.contributing_factors.map((cf, i) => (
                <li key={i}>• {cf}</li>
              ))}
            </ul>
          </div>

          {/* B. Risk Distribution */}
          <div className="bg-white border border-slate-200 rounded-xl p-5 space-y-3">
            <h2 className="text-sm font-semibold text-slate-900">Risk Distribution ({summary.total_products} products)</h2>
            <div className="space-y-2.5 text-xs">
              {[
                { label: 'Critical', key: 'Critical', bar: 'bg-rose-600' },
                { label: 'High', key: 'High', bar: 'bg-rose-400' },
                { label: 'Medium', key: 'Medium', bar: 'bg-amber-400' },
                { label: 'Low', key: 'Low', bar: 'bg-brand-500' },
              ].map((row) => {
                const count = summary.risk_distribution[row.key] || 0;
                const pct = Math.round((count / totalDist) * 100);
                return (
                  <div key={row.key} className="space-y-1">
                    <div className="flex justify-between text-slate-700">
                      <span>{row.label}</span>
                      <span className="font-medium">{count}</span>
                    </div>
                    <div className="h-2 bg-slate-100 rounded-full overflow-hidden">
                      <div className={`h-full ${row.bar}`} style={{ width: `${pct}%` }} />
                    </div>
                  </div>
                );
              })}
            </div>
          </div>

          {/* D. Intelligence Overview */}
          <div className="bg-white border border-slate-200 rounded-xl p-5 space-y-3">
            <h2 className="text-sm font-semibold text-slate-900">Intelligence Overview</h2>
            <div className="grid grid-cols-2 gap-2.5 text-xs">
              <div className="bg-slate-50 border border-slate-200 rounded-lg p-2.5">
                <div className="text-slate-500">Visual Mismatches</div>
                <div className="text-base font-semibold text-slate-900">
                  {summary.intelligence_overview.visual_inconsistencies}
                </div>
              </div>
              <div className="bg-slate-50 border border-slate-200 rounded-lg p-2.5">
                <div className="text-slate-500">Unsupported Claims</div>
                <div className="text-base font-semibold text-rose-700">
                  {summary.intelligence_overview.unsupported_claims}
                </div>
              </div>
              <div className="bg-slate-50 border border-slate-200 rounded-lg p-2.5">
                <div className="text-slate-500">Catalog Drift</div>
                <div className="text-base font-semibold text-amber-700">
                  {summary.intelligence_overview.catalog_drift}
                </div>
              </div>
              <div className="bg-slate-50 border border-slate-200 rounded-lg p-2.5">
                <div className="text-slate-500">Recurring Conflicts</div>
                <div className="text-base font-semibold text-rose-700">
                  {summary.intelligence_overview.recurring_conflicts}
                </div>
              </div>
              <div className="bg-slate-50 border border-slate-200 rounded-lg p-2.5">
                <div className="text-slate-500">Missing Evidence</div>
                <div className="text-base font-semibold text-slate-900">
                  {summary.intelligence_overview.missing_evidence}
                </div>
              </div>
              <div className="bg-slate-50 border border-slate-200 rounded-lg p-2.5">
                <div className="text-slate-500">Overdue Reviews</div>
                <div className="text-base font-semibold text-amber-700">
                  {summary.intelligence_overview.overdue_reviews}
                </div>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Filters */}
      <div className="flex flex-wrap gap-3 bg-white border border-slate-200 rounded-xl p-3.5">
        <select
          value={riskLevel}
          onChange={(e) => setRiskLevel(e.target.value)}
          className="px-3 py-1.5 text-sm border border-slate-200 rounded-lg bg-white"
        >
          <option value="">All Risk Levels</option>
          <option value="Critical">Critical</option>
          <option value="High">High</option>
          <option value="Medium">Medium</option>
          <option value="Low">Low</option>
        </select>
        <select
          value={marketplace}
          onChange={(e) => setMarketplace(e.target.value)}
          className="px-3 py-1.5 text-sm border border-slate-200 rounded-lg bg-white"
        >
          <option value="">All Marketplaces</option>
          <option value="marketplace_a">Marketplace A</option>
          <option value="marketplace_b">Marketplace B</option>
        </select>
        <select
          value={category}
          onChange={(e) => setCategory(e.target.value)}
          className="px-3 py-1.5 text-sm border border-slate-200 rounded-lg bg-white"
        >
          <option value="">All Issue Categories</option>
          <option value="unsupported_claim">Unsupported Claims</option>
          <option value="exact_conflict">Exact Conflicts</option>
          <option value="visual_mismatch">Visual Mismatches</option>
          <option value="recurring_conflict">Recurring Conflicts</option>
          <option value="missing_evidence">Missing Evidence</option>
          <option value="sla_overdue">Overdue SLA</option>
        </select>
        <select
          value={reviewStatus}
          onChange={(e) => setReviewStatus(e.target.value)}
          className="px-3 py-1.5 text-sm border border-slate-200 rounded-lg bg-white"
        >
          <option value="">All Review Statuses</option>
          <option value="pending">Has Pending Review</option>
          <option value="clean">No Unresolved Issues</option>
        </select>
      </div>

      {/* C. Priority Queue & E. Product Risk Details */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <div className="lg:col-span-2 bg-white border border-slate-200 rounded-xl overflow-hidden">
          <div className="px-5 py-3.5 border-b border-slate-200">
            <h2 className="text-sm font-semibold text-slate-900">
              Priority Queue ({products.length})
            </h2>
          </div>
          {products.length === 0 ? (
            <div className="p-10 text-center space-y-2">
              <ShieldAlert className="w-8 h-8 text-slate-300 mx-auto" />
              <div className="text-sm font-medium text-slate-900">No products match filters</div>
              <p className="text-xs text-slate-500">Add products or adjust filters above.</p>
            </div>
          ) : (
            <div className="divide-y divide-slate-100">
              {products.map((item) => (
                <div
                  key={item.product_id}
                  onClick={() => setSelected(item)}
                  className={`p-4 cursor-pointer transition-colors ${
                    selected?.product_id === item.product_id ? 'bg-brand-50/50' : 'hover:bg-slate-50'
                  }`}
                >
                  <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
                    <div className="flex items-center gap-2.5 flex-wrap">
                      <span className="font-mono text-xs px-2 py-0.5 rounded bg-slate-100 text-slate-800">
                        {item.sku}
                      </span>
                      <span className="text-sm font-semibold text-slate-900">{item.name}</span>
                      <StatusBadge status={levelBadge(item.risk_level)} label={`${item.risk_level} (${item.risk_score})`} />
                    </div>
                    <Link
                      to={`/products/${item.product_id}`}
                      onClick={(e) => e.stopPropagation()}
                      className="text-xs font-medium text-brand-700 hover:underline self-start sm:self-auto"
                    >
                      Open Product →
                    </Link>
                  </div>
                  <div className="text-xs text-slate-600 mt-1.5">
                    {item.main_reasons.length > 0 ? item.main_reasons.join(' · ') : 'No risk factors'}
                  </div>
                  <div className="text-[11px] text-slate-400 mt-1">
                    Unresolved issues: {item.unresolved_issues_count} ·{' '}
                    {item.last_monitoring_at
                      ? `Monitored: ${new Date(item.last_monitoring_at).toLocaleString()}`
                      : 'Not yet scanned'}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        {/* E. Product Risk Details */}
        <div className="bg-white border border-slate-200 rounded-xl p-5 space-y-4 self-start">
          <h2 className="text-sm font-semibold text-slate-900">Product Risk Breakdown</h2>
          {!selected ? (
            <p className="text-xs text-slate-500">Select a product from the priority queue.</p>
          ) : (
            <div className="space-y-4 text-xs">
              <div>
                <div className="text-sm font-semibold text-slate-900">{selected.name}</div>
                <div className="text-slate-500 font-mono">{selected.sku}</div>
                <div className="mt-2 flex items-center gap-2">
                  <StatusBadge
                    status={levelBadge(selected.risk_level)}
                    label={`Score ${selected.risk_score}/100 · ${selected.risk_level}`}
                  />
                  {selected.data_sufficiency === 'insufficient_data' && (
                    <StatusBadge status="low" label="Insufficient Data" />
                  )}
                </div>
              </div>

              <div className="space-y-2">
                <div className="font-semibold text-slate-700">Contributing Factors ({selected.factors.length})</div>
                {selected.factors.length === 0 ? (
                  <div className="text-slate-500">No risk factors detected.</div>
                ) : (
                  selected.factors.map((f) => (
                    <div key={f.factor_key} className="border border-slate-200 rounded-lg p-2.5 space-y-1">
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-medium text-slate-900">{f.title}</span>
                        <span className="font-mono text-rose-700 font-semibold">+{f.points}</span>
                      </div>
                      <p className="text-slate-600">{f.explanation}</p>
                      <div className="text-[11px] text-slate-400">
                        Source: {f.source_type} #{f.source_id}
                        {f.marketplace ? ` · ${f.marketplace}` : ''}
                      </div>
                    </div>
                  ))
                )}
              </div>

              <div className="space-y-1.5 pt-2 border-t border-slate-100">
                <div className="font-semibold text-slate-700">Suggested Next Actions</div>
                <ul className="list-disc pl-4 text-slate-600 space-y-0.5">
                  {selected.suggested_actions.map((act, i) => (
                    <li key={i}>{act}</li>
                  ))}
                </ul>
              </div>

              <div className="text-[11px] text-slate-400 bg-slate-50 border border-slate-200 rounded p-2">
                {selected.disclaimer}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
