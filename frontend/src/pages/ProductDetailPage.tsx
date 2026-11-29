import React, { useCallback, useEffect, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import {
  ArrowLeft,
  Bot,
  CheckCircle2,
  Eye,
  FileText,
  Plus,
  Sparkles,
  Trash2,
  Upload,
} from 'lucide-react';
import { api } from '../api/client';
import { AuthEvidencePreview } from '../components/AuthEvidencePreview';
import { Modal } from '../components/Modal';
import { StatusBadge } from '../components/StatusBadge';
import type { Evidence, ProductDetail } from '../types';

interface EditableAttr {
  attribute_name: string;
  value: string;
  source: string;
  confidence: number | null;
  evidence_id: number | null;
  is_confirmed: boolean;
}

export const ProductDetailPage: React.FC = () => {
  const { productId } = useParams<{ productId: string }>();
  const navigate = useNavigate();
  const id = Number(productId);

  const [product, setProduct] = useState<ProductDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [banner, setBanner] = useState<{ type: 'success' | 'error'; text: string } | null>(null);

  // Evidence upload state
  const [file, setFile] = useState<File | null>(null);
  const [evidenceType, setEvidenceType] = useState('label_tag');
  const [notes, setNotes] = useState('');
  const [uploading, setUploading] = useState(false);

  // AI extraction state
  const [extractingId, setExtractingId] = useState<number | null>(null);

  // Preview modal
  const [previewEvidence, setPreviewEvidence] = useState<Evidence | null>(null);

  // Master attribute editor
  const [editableAttrs, setEditableAttrs] = useState<EditableAttr[]>([]);
  const [newAttrName, setNewAttrName] = useState('');
  const [newAttrValue, setNewAttrValue] = useState('');
  const [confirming, setConfirming] = useState(false);
  const [optMarketplace, setOptMarketplace] = useState<'marketplace_a' | 'marketplace_b'>('marketplace_a');

  const loadProduct = useCallback(async () => {
    if (!id) return;
    setLoading(true);
    setError(null);
    try {
      const data = await api.getProduct(id);
      setProduct(data);

      // Build editable attribute list from existing ProductAttribute rows + core fields
      const attrMap = new Map<string, EditableAttr>();
      const corePairs: Array<[string, string | null]> = [
        ['name', data.name],
        ['brand', data.brand],
        ['category', data.category],
        ['color', data.color],
        ['material', data.material],
        ['dimensions', data.dimensions],
        ['weight', data.weight],
      ];
      for (const [k, v] of corePairs) {
        if (v) {
          attrMap.set(k, {
            attribute_name: k,
            value: v,
            source: 'manual',
            confidence: null,
            evidence_id: null,
            is_confirmed: data.master_confirmed,
          });
        }
      }
      for (const a of data.attributes) {
        attrMap.set(a.attribute_name, {
          attribute_name: a.attribute_name,
          value: a.value,
          source: a.source,
          confidence: a.confidence,
          evidence_id: a.evidence_id,
          is_confirmed: a.is_confirmed,
        });
      }
      setEditableAttrs(Array.from(attrMap.values()));
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load product.');
    } finally {
      setLoading(false);
    }
  }, [id]);

  useEffect(() => {
    loadProduct();
  }, [loadProduct]);

  const handleUploadEvidence = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!file || !product) return;
    setUploading(true);
    setBanner(null);
    try {
      await api.uploadEvidence(product.id, file, evidenceType, notes);
      setFile(null);
      setNotes('');
      setBanner({ type: 'success', text: 'Evidence uploaded securely.' });
      await loadProduct();
    } catch (err) {
      setBanner({
        type: 'error',
        text: err instanceof Error ? err.message : 'Evidence upload failed.',
      });
    } finally {
      setUploading(false);
    }
  };

  const handleExtract = async (ev: Evidence) => {
    setExtractingId(ev.id);
    setBanner(null);
    try {
      const res = await api.extractEvidence(ev.id);
      if (res.status === 'completed') {
        setBanner({
          type: 'success',
          text: `Gemini extracted ${res.result?.extracted_attributes.length || 0} attribute(s) from '${ev.original_filename}'. Review and confirm them below.`,
        });
      } else {
        setBanner({
          type: 'error',
          text: res.error || `AI extraction ended with status: ${res.status}`,
        });
      }
      await loadProduct();
    } catch (err) {
      setBanner({
        type: 'error',
        text: err instanceof Error ? err.message : 'AI extraction request failed.',
      });
    } finally {
      setExtractingId(null);
    }
  };

  const handleDeleteEvidence = async (ev: Evidence) => {
    if (!window.confirm(`Delete evidence '${ev.original_filename}'?`)) return;
    try {
      await api.deleteEvidence(ev.id);
      await loadProduct();
    } catch (err) {
      setBanner({
        type: 'error',
        text: err instanceof Error ? err.message : 'Failed to delete evidence.',
      });
    }
  };

  const handleAddAttribute = () => {
    const k = newAttrName.trim().toLowerCase();
    const v = newAttrValue.trim();
    if (!k || !v) return;
    setEditableAttrs((prev) => {
      const filtered = prev.filter((a) => a.attribute_name !== k);
      return [
        ...filtered,
        {
          attribute_name: k,
          value: v,
          source: 'seller_confirmed',
          confidence: null,
          evidence_id: null,
          is_confirmed: true,
        },
      ];
    });
    setNewAttrName('');
    setNewAttrValue('');
  };

  const handleConfirmMaster = async () => {
    if (!product) return;
    setConfirming(true);
    setBanner(null);
    try {
      await api.confirmProductMaster(product.id, {
        confirm_master: true,
        attributes: editableAttrs
          .filter((a) => a.value.trim())
          .map((a) => ({
            attribute_name: a.attribute_name,
            value: a.value.trim(),
            evidence_id: a.evidence_id,
            source: a.source === 'ai_extracted' ? 'seller_confirmed' : a.source,
            confidence: a.confidence,
            is_confirmed: true,
          })),
      });
      setBanner({
        type: 'success',
        text: 'Product Master confirmed and locked as the authoritative source of truth.',
      });
      await loadProduct();
    } catch (err) {
      setBanner({
        type: 'error',
        text: err instanceof Error ? err.message : 'Failed to confirm Product Master.',
      });
    } finally {
      setConfirming(false);
    }
  };

  if (loading) {
    return <div className="p-8 text-sm text-slate-500">Loading product workspace...</div>;
  }

  if (error || !product) {
    return (
      <div className="space-y-4">
        <Link to="/products" className="inline-flex items-center gap-1.5 text-sm text-slate-600 hover:text-slate-900">
          <ArrowLeft className="w-4 h-4" /> Back to Products
        </Link>
        <div className="rounded-xl bg-rose-50 border border-rose-200 p-5 text-sm text-rose-800">
          {error || 'Product not found.'}
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      {/* Top Breadcrumb & Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <Link
            to="/products"
            className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-500 hover:text-slate-800 mb-2"
          >
            <ArrowLeft className="w-3.5 h-3.5" />
            All Products
          </Link>
          <div className="flex items-center gap-3 flex-wrap">
            <h1 className="text-2xl font-semibold text-slate-900">{product.name}</h1>
            <StatusBadge
              status={product.master_confirmed ? 'confirmed' : 'unconfirmed'}
              label={product.master_confirmed ? 'Master Confirmed' : 'Master Unconfirmed'}
            />
          </div>
          <p className="text-sm text-slate-500 mt-0.5">
            SKU: <span className="font-mono text-slate-700">{product.sku}</span> · {product.category}
            {product.brand ? ` · ${product.brand}` : ''}
          </p>
        </div>

        <div className="flex items-center gap-2.5 self-start flex-wrap">
          <div className="flex items-center gap-2">
            <select
              value={optMarketplace}
              onChange={(e) => setOptMarketplace(e.target.value as 'marketplace_a' | 'marketplace_b')}
              aria-label="Target marketplace for listing suggestions"
              className="px-2.5 py-2 text-xs border border-slate-200 rounded-lg bg-white text-slate-700"
            >
              <option value="marketplace_a">Marketplace A</option>
              <option value="marketplace_b">Marketplace B</option>
            </select>
            <button
              type="button"
              onClick={async () => {
                try {
                  const run = await api.startAgentRun({
                    workflow_type: 'listing_optimization',
                    product_id: product.id,
                    target_marketplace: optMarketplace,
                  });
                  navigate(`/agents?run=${run.id}`);
                } catch (err) {
                  setBanner({
                    type: 'error',
                    text: err instanceof Error ? err.message : 'Failed to generate listing suggestions.',
                  });
                }
              }}
              className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-slate-200 bg-white text-xs font-medium text-slate-700 hover:bg-slate-50"
            >
              <Sparkles className="w-3.5 h-3.5 text-brand-600" />
              Generate Listing Suggestions
            </button>
          </div>
          <button
            type="button"
            onClick={async () => {
              try {
                const run = await api.startAgentRun({
                  workflow_type: 'visual_audit',
                  product_id: product.id,
                });
                navigate(`/agents?run=${run.id}`);
              } catch (err) {
                setBanner({
                  type: 'error',
                  text: err instanceof Error ? err.message : 'Failed to start Visual Audit.',
                });
              }
            }}
            className="inline-flex items-center gap-2 px-3.5 py-2.5 rounded-lg border border-brand-200 bg-brand-50 text-sm font-medium text-brand-700 hover:bg-brand-100"
          >
            <Bot className="w-4 h-4" />
            Run Visual Audit
          </button>
          <button
            type="button"
            onClick={handleConfirmMaster}
            disabled={confirming}
            className="inline-flex items-center gap-2 px-4 py-2.5 rounded-lg bg-brand-600 text-sm font-medium text-white hover:bg-brand-700 disabled:opacity-50"
          >
            <CheckCircle2 className="w-4 h-4" />
            {confirming ? 'Confirming...' : 'Confirm Product Master'}
          </button>
        </div>
      </div>

      {banner && (
        <div
          className={`rounded-xl border px-4 py-3 text-sm ${
            banner.type === 'success'
              ? 'bg-emerald-50 border-emerald-200 text-emerald-900'
              : 'bg-rose-50 border-rose-200 text-rose-900'
          }`}
        >
          {banner.text}
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Left: Evidence Management & AI Extraction */}
        <div className="space-y-5">
          <div className="bg-white border border-slate-200 rounded-xl p-5 space-y-4">
            <div>
              <h2 className="text-base font-semibold text-slate-900">Upload Supporting Evidence</h2>
              <p className="text-xs text-slate-500 mt-0.5">
                Supported: product images (JPG, PNG, WEBP), labels/tags, supplier specs, certificates (PDF, TXT).
              </p>
            </div>

            <form onSubmit={handleUploadEvidence} className="space-y-3">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-medium text-slate-700 mb-1">Evidence Type</label>
                  <select
                    value={evidenceType}
                    onChange={(e) => setEvidenceType(e.target.value)}
                    className="w-full px-3 py-2 text-sm border border-slate-200 rounded-lg bg-white focus:outline-none focus:ring-2 focus:ring-brand-500/30"
                  >
                    <option value="product_image">Product Image</option>
                    <option value="label_tag">Label / Care Tag</option>
                    <option value="supplier_spec">Supplier Spec Sheet</option>
                    <option value="invoice">Supplier Invoice</option>
                    <option value="certificate">Compliance Certificate</option>
                  </select>
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-700 mb-1">File</label>
                  <input
                    type="file"
                    accept=".jpg,.jpeg,.png,.webp,.pdf,.txt"
                    onChange={(e) => setFile(e.target.files?.[0] || null)}
                    className="w-full text-xs text-slate-600 file:mr-3 file:py-1.5 file:px-3 file:rounded-lg file:border-0 file:text-xs file:font-medium file:bg-slate-100 file:text-slate-700 hover:file:bg-slate-200"
                  />
                </div>
              </div>

              <div>
                <label className="block text-xs font-medium text-slate-700 mb-1">Notes (optional)</label>
                <input
                  type="text"
                  value={notes}
                  onChange={(e) => setNotes(e.target.value)}
                  placeholder="e.g. GOTS Organic certificate #12345 or care label photo"
                  className="w-full px-3 py-2 text-sm border border-slate-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-brand-500/30"
                />
              </div>

              <button
                type="submit"
                disabled={!file || uploading}
                className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-slate-900 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-40"
              >
                <Upload className="w-3.5 h-3.5" />
                {uploading ? 'Uploading...' : 'Upload Evidence'}
              </button>
            </form>
          </div>

          {/* Evidence List */}
          <div className="bg-white border border-slate-200 rounded-xl p-5 space-y-4">
            <h2 className="text-base font-semibold text-slate-900">
              Evidence Files ({product.evidence_items.length})
            </h2>

            {product.evidence_items.length === 0 ? (
              <p className="text-sm text-slate-500 py-4 text-center">
                No evidence uploaded yet. Upload a label, image, or spec sheet above.
              </p>
            ) : (
              <div className="space-y-3">
                {product.evidence_items.map((ev) => (
                  <div key={ev.id} className="border border-slate-200 rounded-lg p-3.5 space-y-2.5">
                    <div className="flex items-start justify-between gap-2">
                      <div className="flex items-start gap-2.5 min-w-0">
                        <FileText className="w-4 h-4 text-slate-500 shrink-0 mt-0.5" />
                        <div className="min-w-0">
                          <div className="text-sm font-medium text-slate-900 truncate">
                            {ev.original_filename}
                          </div>
                          <div className="text-xs text-slate-500">
                            {ev.evidence_type.replace(/_/g, ' ')} · {(ev.file_size_bytes / 1024).toFixed(1)} KB
                          </div>
                          {ev.notes && <div className="text-xs text-slate-600 mt-1">{ev.notes}</div>}
                        </div>
                      </div>
                      <StatusBadge status={ev.ai_extraction_status} />
                    </div>

                    {ev.ai_error && (
                      <div className="text-xs bg-amber-50 border border-amber-200 text-amber-800 rounded p-2">
                        {ev.ai_error}
                      </div>
                    )}

                    {ev.ai_extracted_json && (
                      <div className="text-xs bg-slate-50 border border-slate-200 rounded p-2.5 space-y-1.5">
                        <div className="font-medium text-slate-800">
                          {ev.ai_extracted_json.summary}
                        </div>
                        {ev.ai_extracted_json.extracted_attributes.length > 0 && (
                          <div className="flex flex-wrap gap-1.5 pt-1">
                            {ev.ai_extracted_json.extracted_attributes.map((attr, i) => (
                              <span
                                key={i}
                                className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-white border border-slate-200 text-slate-700"
                              >
                                <span className="font-medium">{attr.attribute_name}:</span> {attr.value}
                                <span className="text-slate-400">
                                  ({Math.round(attr.confidence * 100)}%)
                                </span>
                              </span>
                            ))}
                          </div>
                        )}
                      </div>
                    )}

                    <div className="flex items-center justify-between pt-1">
                      <div className="flex items-center gap-2">
                        <button
                          type="button"
                          onClick={() => setPreviewEvidence(ev)}
                          className="inline-flex items-center gap-1 px-2.5 py-1 rounded border border-slate-200 text-xs font-medium text-slate-700 hover:bg-slate-50"
                        >
                          <Eye className="w-3.5 h-3.5" />
                          Preview
                        </button>
                        <button
                          type="button"
                          onClick={() => handleExtract(ev)}
                          disabled={extractingId === ev.id}
                          className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-brand-50 border border-brand-200 text-xs font-medium text-brand-700 hover:bg-brand-100 disabled:opacity-50"
                        >
                          <Sparkles className="w-3.5 h-3.5" />
                          {extractingId === ev.id ? 'Extracting...' : 'Extract with Gemini AI'}
                        </button>
                      </div>
                      <button
                        type="button"
                        onClick={() => handleDeleteEvidence(ev)}
                        className="p-1 text-slate-400 hover:text-rose-600"
                        aria-label={`Delete ${ev.original_filename}`}
                      >
                        <Trash2 className="w-4 h-4" />
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>

        {/* Right: Authoritative Product Master */}
        <div className="bg-white border border-slate-200 rounded-xl p-5 space-y-4 self-start">
          <div>
            <h2 className="text-base font-semibold text-slate-900">Product Master Attributes</h2>
            <p className="text-xs text-slate-500 mt-0.5">
              Review AI-extracted suggestions and manual values. AI suggestions remain unconfirmed until you click{' '}
              <strong>Confirm Product Master</strong>.
            </p>
            {product.description && (
              <p className="text-xs text-slate-600 bg-slate-50 border border-slate-200 rounded-lg p-2.5 mt-2">
                <span className="font-medium text-slate-700">Description:</span> {product.description}
              </p>
            )}
          </div>

          <div className="space-y-3">
            {editableAttrs.map((attr, idx) => (
              <div key={attr.attribute_name} className="border border-slate-200 rounded-lg p-3 space-y-2">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-semibold uppercase tracking-wider text-slate-600">
                    {attr.attribute_name}
                  </span>
                  <div className="flex items-center gap-1.5">
                    {attr.confidence !== null && (
                      <span className="text-[11px] text-slate-500">
                        AI conf: {Math.round(attr.confidence * 100)}%
                      </span>
                    )}
                    <StatusBadge
                      status={attr.is_confirmed ? 'confirmed' : 'pending'}
                      label={attr.is_confirmed ? 'Confirmed' : attr.source === 'ai_extracted' ? 'AI Suggestion' : 'Pending'}
                    />
                  </div>
                </div>
                <input
                  type="text"
                  value={attr.value}
                  onChange={(e) => {
                    const val = e.target.value;
                    setEditableAttrs((prev) =>
                      prev.map((item, i) =>
                        i === idx ? { ...item, value: val, source: 'seller_confirmed' } : item
                      )
                    );
                  }}
                  className="w-full px-3 py-1.5 text-sm border border-slate-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-brand-500/30"
                />
                {product.evidence_items.length > 0 && (
                  <div className="flex items-center gap-2 pt-0.5">
                    <label className="text-[11px] text-slate-500 shrink-0">Supporting Evidence:</label>
                    <select
                      value={attr.evidence_id ?? ''}
                      onChange={(e) => {
                        const evId = e.target.value ? Number(e.target.value) : null;
                        setEditableAttrs((prev) =>
                          prev.map((item, i) => (i === idx ? { ...item, evidence_id: evId } : item))
                        );
                      }}
                      className="flex-1 px-2 py-1 text-xs border border-slate-200 rounded bg-white text-slate-700"
                    >
                      <option value="">None linked</option>
                      {product.evidence_items.map((ev) => (
                        <option key={ev.id} value={ev.id}>
                          {ev.original_filename} ({ev.evidence_type.replace(/_/g, ' ')})
                        </option>
                      ))}
                    </select>
                  </div>
                )}
              </div>
            ))}
          </div>

          {/* Add custom attribute */}
          <div className="pt-3 border-t border-slate-100 space-y-2">
            <div className="text-xs font-medium text-slate-700">Add Attribute</div>
            <div className="flex gap-2">
              <input
                type="text"
                value={newAttrName}
                onChange={(e) => setNewAttrName(e.target.value)}
                placeholder="Attribute (e.g. certification)"
                className="w-1/3 px-2.5 py-1.5 text-xs border border-slate-200 rounded-lg"
              />
              <input
                type="text"
                value={newAttrValue}
                onChange={(e) => setNewAttrValue(e.target.value)}
                placeholder="Value (e.g. GOTS Organic)"
                className="flex-1 px-2.5 py-1.5 text-xs border border-slate-200 rounded-lg"
              />
              <button
                type="button"
                onClick={handleAddAttribute}
                className="px-3 py-1.5 rounded-lg bg-slate-100 text-xs font-medium text-slate-700 hover:bg-slate-200 inline-flex items-center gap-1"
              >
                <Plus className="w-3.5 h-3.5" /> Add
              </button>
            </div>
          </div>
        </div>
      </div>

      {/* Preview Modal */}
      <Modal
        open={Boolean(previewEvidence)}
        onClose={() => setPreviewEvidence(null)}
        title={previewEvidence?.original_filename || 'Evidence Preview'}
        maxWidth="max-w-2xl"
      >
        {previewEvidence && (
          <div className="space-y-3">
            {previewEvidence.mime_type.startsWith('image/') ? (
              <AuthEvidencePreview
                evidenceId={previewEvidence.id}
                alt={previewEvidence.original_filename}
                mimeType={previewEvidence.mime_type}
                className="max-h-[60vh] mx-auto rounded-lg border border-slate-200"
              />
            ) : (
              <AuthEvidencePreview
                evidenceId={previewEvidence.id}
                alt={previewEvidence.original_filename}
                mimeType={previewEvidence.mime_type}
                className="w-full h-[55vh] rounded-lg border border-slate-200"
              />
            )}
            <div className="flex justify-end">
              <button
                type="button"
                onClick={() =>
                  api
                    .openEvidenceFile(previewEvidence.id, previewEvidence.original_filename)
                    .catch((err) => setError(err instanceof Error ? err.message : 'Failed to open evidence.'))
                }
                className="text-xs font-medium text-brand-700 hover:underline"
              >
                Open in new tab
              </button>
            </div>
          </div>
        )}
      </Modal>
    </div>
  );
};
