import React, { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Activity, Check, Play, RefreshCw, X } from 'lucide-react';
import { api } from '../api/client';
import { StatusBadge } from '../components/StatusBadge';
import type { AffectedProduct, AgentFinding, MonitoringSummary } from '../types';

export const MonitoringPage: React.FC = () => {
  const [summary, setSummary] = useState<MonitoringSummary | null>(null);
  const [alerts, setAlerts] = useState<AgentFinding[]>([]);
  const [affected, setAffected] = useState<AffectedProduct[]>([]);

  const [severityFilter, setSeverityFilter] = useState('');
  const [typeFilter, setTypeFilter] = useState('');
  const [statusFilter, setStatusFilter] = useState('pending');
  const [skuSearch, setSkuSearch] = useState('');

  const [scanning, setScanning] = useState(false);
  const [busyId, setBusyId] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadMonitoring = useCallback(async () => {
    setError(null);
    try {
      const [sum, list, aff] = await Promise.all([
        api.getMonitoringSummary(),
        api.listMonitoringAlerts({
          severity: severityFilter || undefined,
          alert_type: typeFilter || undefined,
          review_status: statusFilter || undefined,
          sku: skuSearch.trim() || undefined,
        }),
        api.listAffectedProducts(),
      ]);
      setSummary(sum);
      setAlerts(list);
      setAffected(aff);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load monitoring data.');
    }
  }, [severityFilter, typeFilter, statusFilter, skuSearch]);

  useEffect(() => {
    loadMonitoring();
  }, [loadMonitoring]);

  const handleRunScan = async () => {
    setScanning(true);
    setError(null);
    try {
      await api.startMonitoringRun();
      setTimeout(() => {
        loadMonitoring();
        setScanning(false);
      }, 800);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to start monitoring scan.');
      setScanning(false);
    }
  };

  const handleReview = async (alert: AgentFinding, action: 'approve' | 'reject') => {
    setBusyId(alert.id);
    try {
      if (action === 'approve') {
        await api.approveFinding(alert.id, {});
      } else {
        await api.rejectFinding(alert.id, {});
      }
      await loadMonitoring();
    } catch (err) {
      setError(err instanceof Error ? err.message : `Failed to ${action} alert.`);
    } finally {
      setBusyId(null);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold text-slate-900">Catalog Monitoring</h1>
          <p className="text-sm text-slate-500 mt-0.5">
            Deterministic drift detection, recurring conflict alerts, high-risk pending items, and SLA monitoring.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={loadMonitoring}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-slate-200 bg-white text-xs font-medium text-slate-700 hover:bg-slate-50"
          >
            <RefreshCw className="w-3.5 h-3.5" />
            Refresh
          </button>
          <button
            type="button"
            onClick={handleRunScan}
            disabled={scanning}
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-brand-600 text-sm font-medium text-white hover:bg-brand-700 disabled:opacity-50"
          >
            <Play className="w-4 h-4" />
            {scanning ? 'Scanning...' : 'Run Monitoring Scan'}
          </button>
        </div>
      </div>

      {error && (
        <div className="rounded-xl bg-rose-50 border border-rose-200 p-4 text-sm text-rose-800">
          {error}
        </div>
      )}

      {summary && (
        <div className="grid grid-cols-2 sm:grid-cols-5 gap-3">
          <div className="bg-white border border-slate-200 rounded-xl p-3.5">
            <div className="text-xs text-slate-500">Active Alerts</div>
            <div className="text-xl font-semibold text-slate-900 mt-0.5">{summary.total_active_alerts}</div>
          </div>
          <div className="bg-white border border-slate-200 rounded-xl p-3.5">
            <div className="text-xs text-slate-500">Critical Alerts</div>
            <div className="text-xl font-semibold text-rose-700 mt-0.5">{summary.critical_alerts}</div>
          </div>
          <div className="bg-white border border-slate-200 rounded-xl p-3.5">
            <div className="text-xs text-slate-500">High-Risk Pending</div>
            <div className="text-xl font-semibold text-rose-700 mt-0.5">{summary.high_risk_pending}</div>
          </div>
          <div className="bg-white border border-slate-200 rounded-xl p-3.5">
            <div className="text-xs text-slate-500">Recurring Conflicts</div>
            <div className="text-xl font-semibold text-amber-700 mt-0.5">{summary.recurring_conflicts}</div>
          </div>
          <div className="bg-white border border-slate-200 rounded-xl p-3.5">
            <div className="text-xs text-slate-500">Overdue (&gt;{summary.sla_hours}h)</div>
            <div className="text-xl font-semibold text-amber-700 mt-0.5">{summary.overdue_reviews}</div>
          </div>
        </div>
      )}

      {/* Filters */}
      <div className="flex flex-wrap gap-3 bg-white border border-slate-200 rounded-xl p-3.5">
        <input
          type="text"
          value={skuSearch}
          onChange={(e) => setSkuSearch(e.target.value)}
          placeholder="Filter by SKU..."
          className="px-3 py-1.5 text-sm border border-slate-200 rounded-lg"
        />
        <select
          value={severityFilter}
          onChange={(e) => setSeverityFilter(e.target.value)}
          className="px-3 py-1.5 text-sm border border-slate-200 rounded-lg bg-white"
        >
          <option value="">All Severities</option>
          <option value="critical">Critical</option>
          <option value="high">High</option>
          <option value="medium">Medium</option>
          <option value="low">Low</option>
        </select>
        <select
          value={typeFilter}
          onChange={(e) => setTypeFilter(e.target.value)}
          className="px-3 py-1.5 text-sm border border-slate-200 rounded-lg bg-white"
        >
          <option value="">All Alert Types</option>
          <option value="catalog_drift">Catalog Drift</option>
          <option value="recurring_conflict">Recurring Conflict</option>
          <option value="high_risk_pending">High-Risk Pending</option>
          <option value="sla_overdue">SLA Overdue</option>
        </select>
        <select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="px-3 py-1.5 text-sm border border-slate-200 rounded-lg bg-white"
        >
          <option value="">All Statuses</option>
          <option value="pending">Pending</option>
          <option value="approved">Approved</option>
          <option value="rejected">Rejected</option>
        </select>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <div className="lg:col-span-2 space-y-3">
          {alerts.length === 0 ? (
            <div className="bg-white border border-slate-200 rounded-xl p-10 text-center space-y-2">
              <Activity className="w-8 h-8 text-slate-300 mx-auto" />
              <div className="text-sm font-medium text-slate-900">No monitoring alerts match filters</div>
              <p className="text-xs text-slate-500">Click Run Monitoring Scan to check for drift, conflicts, and overdue reviews.</p>
            </div>
          ) : (
            alerts.map((a) => {
              const meta = a.metadata_json || {};
              const severity = meta.severity || 'medium';
              const occ = meta.occurrence_count || 1;
              return (
                <div key={a.id} className="bg-white border border-slate-200 rounded-xl p-4 space-y-2.5">
                  <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
                    <div className="flex items-center gap-2 flex-wrap">
                      <StatusBadge status={severity} />
                      <StatusBadge status={a.finding_type} />
                      <StatusBadge status={a.review_status} />
                      {meta.sku && (
                        <span className="font-mono text-xs px-2 py-0.5 rounded bg-slate-100 text-slate-800">
                          {meta.sku}
                        </span>
                      )}
                      {occ > 1 && (
                        <span className="text-xs text-slate-500">Occurrences: {occ}</span>
                      )}
                    </div>
                    <div className="flex items-center gap-1.5">
                      <button
                        type="button"
                        onClick={() => handleReview(a, 'approve')}
                        disabled={busyId === a.id || a.review_status === 'approved'}
                        className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-brand-600 text-xs font-medium text-white hover:bg-brand-700 disabled:opacity-40"
                      >
                        <Check className="w-3.5 h-3.5" />
                        Acknowledge
                      </button>
                      <button
                        type="button"
                        onClick={() => handleReview(a, 'reject')}
                        disabled={busyId === a.id || a.review_status === 'rejected'}
                        className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-slate-200 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-40"
                      >
                        <X className="w-3.5 h-3.5" />
                        Dismiss
                      </button>
                    </div>
                  </div>
                  <p className="text-xs text-slate-700">{a.explanation}</p>
                  <div className="flex flex-wrap items-center gap-3 text-[11px] text-slate-500">
                    <span>Detected: {new Date(meta.last_detected_at || a.created_at).toLocaleString()}</span>
                    {a.product_id && (
                      <Link to={`/products/${a.product_id}`} className="text-brand-700 hover:underline">
                        Product #{a.product_id}
                      </Link>
                    )}
                    <Link to={`/agents?run=${a.run_id}`} className="text-brand-700 hover:underline">
                      Run #{a.run_id}
                    </Link>
                  </div>
                </div>
              );
            })
          )}
        </div>

        <div className="bg-white border border-slate-200 rounded-xl p-4 space-y-3 self-start">
          <h2 className="text-sm font-semibold text-slate-900">Affected Products ({affected.length})</h2>
          {affected.length === 0 ? (
            <p className="text-xs text-slate-500">No products with active alerts.</p>
          ) : (
            <ul className="divide-y divide-slate-100 text-xs">
              {affected.map((p) => (
                <li key={p.product_id} className="py-2.5 flex items-center justify-between gap-2">
                  <div className="min-w-0">
                    <Link to={`/products/${p.product_id}`} className="font-medium text-slate-900 hover:text-brand-700 truncate block">
                      {p.name}
                    </Link>
                    <span className="font-mono text-slate-500">{p.sku}</span>
                  </div>
                  <span className="px-2 py-0.5 rounded-full bg-rose-50 text-rose-700 border border-rose-200 font-medium shrink-0">
                    {p.active_alerts} alert(s)
                  </span>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
    </div>
  );
};
