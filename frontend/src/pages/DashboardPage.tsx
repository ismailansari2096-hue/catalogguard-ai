import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  AlertTriangle,
  CheckCircle2,
  FileCheck2,
  Package,
  Plus,
  ShieldAlert,
  Sparkles,
  Upload,
} from 'lucide-react';
import { api } from '../api/client';
import { StatusBadge } from '../components/StatusBadge';
import type { DashboardStats, MonitoringSummary } from '../types';

export const DashboardPage: React.FC = () => {
  const [stats, setStats] = useState<DashboardStats | null>(null);
  const [monitoring, setMonitoring] = useState<MonitoringSummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    Promise.all([api.getDashboard(), api.getMonitoringSummary()])
      .then(([data, mon]) => {
        if (active) {
          setStats(data);
          setMonitoring(mon);
        }
      })
      .catch((err) => {
        if (active) setError(err instanceof Error ? err.message : 'Failed to load dashboard.');
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  if (loading) {
    return (
      <div className="space-y-4">
        <div className="h-8 w-48 bg-slate-200 rounded animate-pulse" />
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          {[1, 2, 3, 4].map((n) => (
            <div key={n} className="h-28 bg-white border border-slate-200 rounded-xl animate-pulse" />
          ))}
        </div>
      </div>
    );
  }

  if (error || !stats) {
    return (
      <div className="rounded-xl bg-rose-50 border border-rose-200 p-5 text-sm text-rose-800">
        <div className="font-semibold mb-1">Unable to load dashboard</div>
        <div>{error || 'Unknown error'}</div>
      </div>
    );
  }

  const statCards = [
    {
      label: 'Total Products',
      value: stats.total_products,
      sub: `${stats.confirmed_products} confirmed master`,
      icon: Package,
      accent: 'text-brand-600 bg-brand-50',
    },
    {
      label: 'Audited Listings',
      value: stats.total_audited_listings,
      sub: `Across ${stats.total_audits} audit run(s)`,
      icon: FileCheck2,
      accent: 'text-emerald-700 bg-emerald-50',
    },
    {
      label: 'Issues Detected',
      value: stats.issues_detected,
      sub: `${stats.pending_issues} pending · ${stats.approved_issues} approved`,
      icon: AlertTriangle,
      accent: 'text-amber-700 bg-amber-50',
    },
    {
      label: 'Missing & Claims',
      value: stats.missing_attributes + stats.unsupported_claims,
      sub: `${stats.missing_attributes} missing · ${stats.unsupported_claims} unsupported claims`,
      icon: ShieldAlert,
      accent: 'text-rose-700 bg-rose-50',
    },
  ];

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold text-slate-900">Dashboard</h1>
          <p className="text-sm text-slate-500 mt-0.5">
            Evidence-backed product catalog overview and listing audit health.
          </p>
        </div>
        <div className="flex items-center gap-2.5">
          <Link
            to="/products"
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg border border-slate-300 bg-white text-sm font-medium text-slate-700 hover:bg-slate-50"
          >
            <Plus className="w-4 h-4" />
            Manage Products
          </Link>
          <Link
            to="/audits"
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-brand-600 text-sm font-medium text-white hover:bg-brand-700"
          >
            <Upload className="w-4 h-4" />
            Run Listing Audit
          </Link>
        </div>
      </div>

      {/* Gemini Status Notice */}
      <div
        className={`flex items-center justify-between gap-3 px-4 py-3 rounded-xl border text-sm ${
          stats.gemini_configured
            ? 'bg-emerald-50/70 border-emerald-200 text-emerald-900'
            : 'bg-amber-50/80 border-amber-200 text-amber-900'
        }`}
      >
        <div className="flex items-center gap-2.5">
          <Sparkles className="w-4 h-4 shrink-0" />
          <span>
            {stats.gemini_configured ? (
              <>
                <strong>Gemini Vision AI is active.</strong> Upload product labels, tags, or specs to extract structured attributes.
              </>
            ) : (
              <>
                <strong>Gemini API key not configured.</strong> Set <code className="px-1 py-0.5 rounded bg-amber-100 text-xs">GEMINI_API_KEY</code> in <code className="px-1 py-0.5 rounded bg-amber-100 text-xs">backend/.env</code> to enable AI Vision extraction. Deterministic audits and manual Product Master work normally.
              </>
            )}
          </span>
        </div>
      </div>

      {/* KPI Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        {statCards.map((card) => {
          const Icon = card.icon;
          return (
            <div
              key={card.label}
              className="bg-white border border-slate-200 rounded-xl p-5 flex flex-col justify-between"
            >
              <div className="flex items-center justify-between">
                <span className="text-xs font-medium uppercase tracking-wider text-slate-500">
                  {card.label}
                </span>
                <div className={`w-8 h-8 rounded-lg flex items-center justify-center ${card.accent}`}>
                  <Icon className="w-4 h-4" />
                </div>
              </div>
              <div className="mt-3">
                <div className="text-2xl font-semibold text-slate-900">{card.value}</div>
                <div className="text-xs text-slate-500 mt-1">{card.sub}</div>
              </div>
            </div>
          );
        })}
      </div>

      {/* Issue Breakdown & Recent Activity */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <div className="bg-white border border-slate-200 rounded-xl p-5 space-y-4">
          <h2 className="text-sm font-semibold text-slate-900">Issue Breakdown</h2>
          <div className="space-y-3 text-sm">
            <div className="flex items-center justify-between">
              <span className="text-slate-600">Exact Conflicts</span>
              <span className="font-semibold text-rose-700">{stats.exact_conflicts}</span>
            </div>
            <div className="flex items-center justify-between">
              <span className="text-slate-600">Missing Attributes</span>
              <span className="font-semibold text-amber-700">{stats.missing_attributes}</span>
            </div>
            <div className="flex items-center justify-between">
              <span className="text-slate-600">Equivalent Terms</span>
              <span className="font-semibold text-sky-700">{stats.equivalent_terms}</span>
            </div>
            <div className="flex items-center justify-between">
              <span className="text-slate-600">Unsupported Claims</span>
              <span className="font-semibold text-rose-700">{stats.unsupported_claims}</span>
            </div>
            <div className="pt-3 border-t border-slate-100 flex items-center justify-between">
              <span className="text-slate-600">Evidence Files Stored</span>
              <span className="font-semibold text-slate-900">{stats.total_evidence}</span>
            </div>
          </div>
        </div>

        <div className="lg:col-span-2 bg-white border border-slate-200 rounded-xl p-5">
          <h2 className="text-sm font-semibold text-slate-900 mb-4">Recent Activity</h2>
          {stats.recent_activity.length === 0 ? (
            <div className="text-sm text-slate-500 py-8 text-center">
              No activity recorded yet. Start by creating a product and uploading its supporting evidence.
            </div>
          ) : (
            <ul className="divide-y divide-slate-100">
              {stats.recent_activity.map((item) => (
                <li key={item.id} className="py-3 flex items-start gap-3 text-sm">
                  <CheckCircle2 className="w-4 h-4 text-brand-600 shrink-0 mt-0.5" />
                  <div className="flex-1 min-w-0">
                    <p className="text-slate-800">{item.summary}</p>
                    <p className="text-xs text-slate-400 mt-0.5">
                      {new Date(item.created_at).toLocaleString()}
                    </p>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>

      {/* Catalog Monitoring Summary */}
      {monitoring && (
        <div className="bg-white border border-slate-200 rounded-xl p-5 space-y-4 overflow-hidden">
          <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
            <div>
              <h2 className="text-sm font-semibold text-slate-900">Catalog Monitoring</h2>
              <p className="text-xs text-slate-500">
                Active drift, recurring conflict, and SLA ({monitoring.sla_hours}h) alerts.
              </p>
            </div>
            <Link
              to="/monitoring"
              className="text-xs font-medium text-brand-700 hover:underline self-start sm:self-auto"
            >
              Open Monitoring Console →
            </Link>
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-5 gap-3 text-xs">
            <div className="bg-slate-50 border border-slate-200 rounded-lg p-3">
              <div className="text-slate-500">Active Alerts</div>
              <div className="text-lg font-semibold text-slate-900">{monitoring.total_active_alerts}</div>
            </div>
            <div className="bg-slate-50 border border-slate-200 rounded-lg p-3">
              <div className="text-slate-500">Critical</div>
              <div className="text-lg font-semibold text-rose-700">{monitoring.critical_alerts}</div>
            </div>
            <div className="bg-slate-50 border border-slate-200 rounded-lg p-3">
              <div className="text-slate-500">High-Risk Pending</div>
              <div className="text-lg font-semibold text-rose-700">{monitoring.high_risk_pending}</div>
            </div>
            <div className="bg-slate-50 border border-slate-200 rounded-lg p-3">
              <div className="text-slate-500">Recurring Conflicts</div>
              <div className="text-lg font-semibold text-amber-700">{monitoring.recurring_conflicts}</div>
            </div>
            <div className="bg-slate-50 border border-slate-200 rounded-lg p-3">
              <div className="text-slate-500">Overdue Reviews</div>
              <div className="text-lg font-semibold text-amber-700">{monitoring.overdue_reviews}</div>
            </div>
          </div>

          {monitoring.recent_drift.length > 0 && (
            <div className="space-y-2 pt-1">
              <div className="text-xs font-medium text-slate-700">Recently Detected Catalog Drift</div>
              {monitoring.recent_drift.map((d) => (
                <div
                  key={d.id}
                  className="flex items-center justify-between gap-2 text-xs border border-slate-100 rounded-lg px-3 py-2"
                >
                  <div className="flex items-center gap-2 min-w-0 flex-1">
                    <StatusBadge status={(d.metadata_json?.severity as string) || 'medium'} />
                    <span className="truncate text-slate-700 min-w-0">{d.explanation}</span>
                  </div>
                  <Link to="/monitoring" className="text-brand-700 hover:underline shrink-0">
                    Review
                  </Link>
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
};
