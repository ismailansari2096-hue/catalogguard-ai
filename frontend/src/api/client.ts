import type {
  AIExtractionResponse,
  ApprovalHistoryItem,
  AuditIssue,
  DashboardStats,
  Evidence,
  ListingAudit,
  ListingAuditDetail,
  MarketplaceTemplate,
  Product,
  ProductDetail,
} from '../types';

const API_BASE = import.meta.env.VITE_API_BASE_URL || '/api';

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, options);
  if (!res.ok) {
    let message = `Request failed (${res.status})`;
    try {
      const err = await res.json();
      if (err?.detail) {
        message = typeof err.detail === 'string' ? err.detail : JSON.stringify(err.detail);
      }
    } catch {
      // ignore non-JSON error body
    }
    throw new Error(message);
  }
  return res.json() as Promise<T>;
}

export const api = {
  getHealth: () =>
    request<{ status: string; app: string; database: string; gemini_configured: boolean }>('/health'),

  getDashboard: () => request<DashboardStats>('/dashboard'),

  listProducts: (params?: { search?: string; category?: string; confirmed_only?: boolean }) => {
    const qs = new URLSearchParams();
    if (params?.search) qs.set('search', params.search);
    if (params?.category) qs.set('category', params.category);
    if (params?.confirmed_only) qs.set('confirmed_only', 'true');
    const query = qs.toString();
    return request<Product[]>(`/products${query ? `?${query}` : ''}`);
  },

  createProduct: (payload: {
    sku: string;
    name: string;
    category: string;
    description: string;
    brand?: string;
    color?: string;
    material?: string;
    dimensions?: string;
    weight?: string;
  }) =>
    request<Product>('/products', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  getProduct: (id: number) => request<ProductDetail>(`/products/${id}`),

  updateProduct: (id: number, payload: Partial<Product>) =>
    request<Product>(`/products/${id}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  deleteProduct: (id: number) =>
    request<{ deleted: boolean; id: number }>(`/products/${id}`, { method: 'DELETE' }),

  confirmProductMaster: (
    id: number,
    payload: {
      confirm_master: boolean;
      attributes: Array<{
        attribute_name: string;
        value: string;
        evidence_id?: number | null;
        source: string;
        confidence?: number | null;
        is_confirmed: boolean;
      }>;
    }
  ) =>
    request<ProductDetail>(`/products/${id}/master/confirm`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  uploadEvidence: (productId: number, file: File, evidenceType: string, notes: string) => {
    const form = new FormData();
    form.append('file', file);
    form.append('evidence_type', evidenceType);
    form.append('notes', notes);
    return request<Evidence>(`/products/${productId}/evidence`, {
      method: 'POST',
      body: form,
    });
  },

  evidenceFileUrl: (evidenceId: number) => `${API_BASE}/evidence/${evidenceId}/file`,

  deleteEvidence: (evidenceId: number) =>
    request<{ deleted: boolean; id: number }>(`/evidence/${evidenceId}`, { method: 'DELETE' }),

  extractEvidence: (evidenceId: number) =>
    request<AIExtractionResponse>(`/evidence/${evidenceId}/extract`, { method: 'POST' }),

  listTemplates: () => request<MarketplaceTemplate[]>('/audits/templates'),

  sampleTemplateUrl: (templateKey: string) => `${API_BASE}/audits/templates/${templateKey}/sample`,

  listAudits: () => request<ListingAudit[]>('/audits'),

  runAudit: (file: File, marketplaceTemplate: string) => {
    const form = new FormData();
    form.append('file', file);
    form.append('marketplace_template', marketplaceTemplate);
    return request<ListingAuditDetail>('/audits/run', {
      method: 'POST',
      body: form,
    });
  },

  getAudit: (auditId: number) => request<ListingAuditDetail>(`/audits/${auditId}`),

  exportAuditUrl: (auditId: number) => `${API_BASE}/audits/${auditId}/export`,

  approveIssue: (issueId: number, payload: { reviewer_note?: string; custom_correction?: string }) =>
    request<AuditIssue>(`/issues/${issueId}/approve`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  rejectIssue: (issueId: number, payload: { reviewer_note?: string }) =>
    request<AuditIssue>(`/issues/${issueId}/reject`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  getIssueHistory: (issueId: number) => request<ApprovalHistoryItem[]>(`/issues/${issueId}/history`),
};
