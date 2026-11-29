import React, { useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { ArrowRight, Download, FileCheck2, Upload } from 'lucide-react';
import { api } from '../api/client';
import type { ListingAudit, MarketplaceTemplate } from '../types';

export const AuditsPage: React.FC = () => {
  const navigate = useNavigate();
  const [templates, setTemplates] = useState<MarketplaceTemplate[]>([]);
  const [audits, setAudits] = useState<ListingAudit[]>([]);
  const [selectedTemplate, setSelectedTemplate] = useState('marketplace_a');
  const [file, setFile] = useState<File | null>(null);

  const [loading, setLoading] = useState(true);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadData = async () => {
    setLoading(true);
    setError(null);
    try {
      const [tpls, list] = await Promise.all([api.listTemplates(), api.listAudits()]);
      setTemplates(tpls);
      setAudits(list);
      if (tpls.length > 0 && !tpls.some((t) => t.key === selectedTemplate)) {
        setSelectedTemplate(tpls[0].key);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load audits.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadData();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const currentTpl = templates.find((t) => t.key === selectedTemplate);

  const handleRunAudit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!file) return;
    setRunning(true);
    setError(null);
    try {
      const result = await api.runAudit(file, selectedTemplate);
      navigate(`/audits/${result.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Audit failed.');
    } finally {
      setRunning(false);
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold text-slate-900">Listing Audits</h1>
        <p className="text-sm text-slate-500 mt-0.5">
          Upload marketplace CSV feeds to detect missing attributes, conflicts, equivalent terms, and unsupported claims.
        </p>
      </div>

      {error && (
        <div className="rounded-xl bg-rose-50 border border-rose-200 p-4 text-sm text-rose-800">
          {error}
        </div>
      )}

      {/* Upload & Run Audit Card */}
      <div className="bg-white border border-slate-200 rounded-xl p-5 space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
          <h2 className="text-base font-semibold text-slate-900">Run New Marketplace Audit</h2>
          {currentTpl && (
            <a
              href={api.sampleTemplateUrl(currentTpl.key)}
              className="inline-flex items-center gap-1.5 text-xs font-medium text-brand-700 hover:underline"
            >
              <Download className="w-3.5 h-3.5" />
              Download {currentTpl.key} sample CSV
            </a>
          )}
        </div>

        <form onSubmit={handleRunAudit} className="space-y-4">
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">
                Marketplace CSV Template
              </label>
              <select
                value={selectedTemplate}
                onChange={(e) => setSelectedTemplate(e.target.value)}
                className="w-full px-3 py-2 text-sm border border-slate-200 rounded-lg bg-white focus:outline-none focus:ring-2 focus:ring-brand-500/30"
              >
                {templates.map((t) => (
                  <option key={t.key} value={t.key}>
                    {t.display_name}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">
                Marketplace Listing CSV File
              </label>
              <input
                type="file"
                accept=".csv"
                onChange={(e) => setFile(e.target.files?.[0] || null)}
                className="w-full text-xs text-slate-600 file:mr-3 file:py-2 file:px-3.5 file:rounded-lg file:border-0 file:text-xs file:font-medium file:bg-slate-100 file:text-slate-700 hover:file:bg-slate-200"
              />
            </div>
          </div>

          {currentTpl && (
            <div className="bg-slate-50 border border-slate-200 rounded-lg p-3 text-xs text-slate-600 space-y-1">
              <div className="font-medium text-slate-800">{currentTpl.description}</div>
              <div>
                <span className="font-medium text-slate-700">Required columns: </span>
                <span className="font-mono">{currentTpl.required_columns.join(', ')}</span>
              </div>
            </div>
          )}

          <button
            type="submit"
            disabled={!file || running}
            className="inline-flex items-center gap-2 px-4 py-2.5 rounded-lg bg-brand-600 text-sm font-medium text-white hover:bg-brand-700 disabled:opacity-40"
          >
            <Upload className="w-4 h-4" />
            {running ? 'Running Audit...' : 'Upload & Run Audit'}
          </button>
        </form>
      </div>

      {/* Audit History */}
      <div className="bg-white border border-slate-200 rounded-xl overflow-hidden">
        <div className="px-5 py-4 border-b border-slate-200">
          <h2 className="text-base font-semibold text-slate-900">Audit History</h2>
        </div>

        {loading ? (
          <div className="p-8 text-center text-sm text-slate-500">Loading audits...</div>
        ) : audits.length === 0 ? (
          <div className="p-10 text-center space-y-2">
            <FileCheck2 className="w-8 h-8 text-slate-300 mx-auto" />
            <div className="text-sm font-medium text-slate-900">No listing audits yet</div>
            <p className="text-xs text-slate-500">
              Upload a marketplace CSV above to compare listings against your Product Master.
            </p>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse text-sm">
              <thead>
                <tr className="border-b border-slate-200 bg-slate-50 text-xs font-medium text-slate-500 uppercase tracking-wider">
                  <th className="py-3 px-4">File</th>
                  <th className="py-3 px-4">Template</th>
                  <th className="py-3 px-4">Rows / Matched</th>
                  <th className="py-3 px-4">Issues</th>
                  <th className="py-3 px-4">Date</th>
                  <th className="py-3 px-4 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {audits.map((a) => (
                  <tr key={a.id} className="hover:bg-slate-50/70">
                    <td className="py-3.5 px-4 font-medium text-slate-900">{a.original_filename}</td>
                    <td className="py-3.5 px-4 text-xs text-slate-600">{a.marketplace_template}</td>
                    <td className="py-3.5 px-4 text-xs text-slate-700">
                      {a.total_rows} rows ({a.matched_products} matched)
                    </td>
                    <td className="py-3.5 px-4">
                      <span className="font-semibold text-slate-900">{a.issues_found}</span>
                      <span className="text-xs text-slate-500 ml-1.5">
                        ({a.conflicts_count} conflicts, {a.missing_fields_count} missing, {a.unsupported_claims_count} claims)
                      </span>
                    </td>
                    <td className="py-3.5 px-4 text-xs text-slate-500">
                      {new Date(a.created_at).toLocaleString()}
                    </td>
                    <td className="py-3.5 px-4 text-right">
                      <div className="inline-flex items-center gap-2">
                        <button
                          type="button"
                          onClick={() =>
                            api
                              .downloadAuditExport(a.id, `${a.original_filename.replace(/\.csv$/i, '')}_corrected.csv`)
                              .catch((err) => setError(err instanceof Error ? err.message : 'Failed to export CSV.'))
                          }
                          className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-slate-200 text-xs font-medium text-slate-700 hover:bg-slate-50"
                        >
                          <Download className="w-3.5 h-3.5" />
                          Export CSV
                        </button>
                        <Link
                          to={`/audits/${a.id}`}
                          className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-brand-50 text-xs font-medium text-brand-700 hover:bg-brand-100"
                        >
                          Review
                          <ArrowRight className="w-3.5 h-3.5" />
                        </Link>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
};
