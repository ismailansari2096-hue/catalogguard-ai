import type {
  AIExtractionResponse,
  AffectedProduct,
  AgentFinding,
  AgentRun,
  AgentRunDetail,
  ApprovalHistoryItem,
  AuditIssue,
  AuthResponse,
  CatalogRiskSummary,
  DashboardStats,
  Evidence,
  ListingAudit,
  ListingAuditDetail,
  MarketplaceTemplate,
  MonitoringSummary,
  PaginatedRiskProducts,
  Product,
  ProductDetail,
  ProductRiskAssessment,
  RiskFactor,
  User,
} from '../types';

const API_BASE = import.meta.env.VITE_API_BASE_URL || '/api';
const TOKEN_KEY = 'cg_access_token';
let dynamicTokenProvider: (() => Promise<string | null>) | null = null;

export function setTokenProvider(provider: (() => Promise<string | null>) | null): void {
  dynamicTokenProvider = provider;
}

async function resolveBearerToken(): Promise<string | null> {
  if (dynamicTokenProvider) {
    try {
      const token = await dynamicTokenProvider();
      if (token) return token;
    } catch {
      // fall through to stored token if any
    }
  }
  return getAuthToken();
}

export function getAuthToken(): string | null {
  try {
    return localStorage.getItem(TOKEN_KEY);
  } catch {
    return null;
  }
}

export function setAuthToken(token: string | null): void {
  try {
    if (token) {
      localStorage.setItem(TOKEN_KEY, token);
    } else {
      localStorage.removeItem(TOKEN_KEY);
    }
  } catch {
    // ignore storage errors
  }
}

async function fetchAuthenticatedBlob(path: string): Promise<{ blob: Blob; filename: string | null }> {
  const token = await resolveBearerToken();
  const headers = new Headers();
  if (token) {
    headers.set('Authorization', `Bearer ${token}`);
  }
  const res = await fetch(`${API_BASE}${path}`, { headers });
  if (!res.ok) {
    if (res.status === 401) {
      setAuthToken(null);
      window.dispatchEvent(new Event('cg:unauthorized'));
    }
    let message = `Download failed (${res.status})`;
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
  const disp = res.headers.get('Content-Disposition') || '';
  const match = disp.match(/filename="?([^";\n]+)"?/i);
  return { blob: await res.blob(), filename: match ? match[1] : null };
}

function triggerBlobDownload(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const token = await resolveBearerToken();
  const headers = new Headers(options?.headers || {});
  if (token && !headers.has('Authorization')) {
    headers.set('Authorization', `Bearer ${token}`);
  }
  const res = await fetch(`${API_BASE}${path}`, { ...options, headers });
  if (!res.ok) {
    if (res.status === 401 && !path.startsWith('/auth/')) {
      setAuthToken(null);
      window.dispatchEvent(new Event('cg:unauthorized'));
    }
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
  register: (payload: { email: string; password: string; full_name: string }) =>
    request<AuthResponse>('/auth/register', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  login: (payload: { email: string; password: string }) =>
    request<AuthResponse>('/auth/login', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  googleLogin: (credential: string) =>
    request<AuthResponse>('/auth/google', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ credential }),
    }),

  me: () => request<User>('/auth/me'),

  getHealth: () =>
    request<{
      status: string;
      app: string;
      database: string;
      storage_backend?: string;
      gemini_configured: boolean;
    }>('/health'),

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

  fetchEvidenceBlobUrl: async (evidenceId: number): Promise<string> => {
    const { blob } = await fetchAuthenticatedBlob(`/evidence/${evidenceId}/file`);
    return URL.createObjectURL(blob);
  },

  openEvidenceFile: async (evidenceId: number, fallbackFilename = 'evidence'): Promise<void> => {
    const { blob, filename } = await fetchAuthenticatedBlob(`/evidence/${evidenceId}/file`);
    const url = URL.createObjectURL(blob);
    const win = window.open(url, '_blank', 'noopener,noreferrer');
    if (!win) {
      triggerBlobDownload(blob, filename || fallbackFilename);
    } else {
      setTimeout(() => URL.revokeObjectURL(url), 60_000);
    }
  },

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

  downloadAuditExport: async (auditId: number, fallbackFilename = `audit_${auditId}_corrected.csv`): Promise<void> => {
    const { blob, filename } = await fetchAuthenticatedBlob(`/audits/${auditId}/export`);
    triggerBlobDownload(blob, filename || fallbackFilename);
  },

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

  startAgentRun: (payload: {
    workflow_type:
      | 'product_intelligence'
      | 'catalog_audit'
      | 'visual_audit'
      | 'listing_optimization'
      | 'catalog_monitoring'
      | 'catalog_risk_intelligence';
    product_id?: number;
    audit_id?: number;
    target_marketplace?: 'marketplace_a' | 'marketplace_b';
    idempotency_key?: string;
  }) =>
    request<AgentRun>('/agents/runs', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  listAgentRuns: (params?: { product_id?: number; audit_id?: number }) => {
    const qs = new URLSearchParams();
    if (params?.product_id) qs.set('product_id', String(params.product_id));
    if (params?.audit_id) qs.set('audit_id', String(params.audit_id));
    const q = qs.toString();
    return request<AgentRun[]>(`/agents/runs${q ? `?${q}` : ''}`);
  },

  getAgentRun: (runId: number) => request<AgentRunDetail>(`/agents/runs/${runId}`),

  approveFinding: (findingId: number, payload: { reviewer_note?: string; custom_correction?: string }) =>
    request<AgentFinding>(`/agents/findings/${findingId}/approve`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  rejectFinding: (findingId: number, payload: { reviewer_note?: string }) =>
    request<AgentFinding>(`/agents/findings/${findingId}/reject`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  startMonitoringRun: (payload?: { product_id?: number; idempotency_key?: string }) =>
    request<AgentRun>('/monitoring/runs', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload || {}),
    }),

  getMonitoringSummary: () => request<MonitoringSummary>('/monitoring/summary'),

  listMonitoringAlerts: (params?: {
    severity?: string;
    alert_type?: string;
    review_status?: string;
    sku?: string;
  }) => {
    const qs = new URLSearchParams();
    if (params?.severity) qs.set('severity', params.severity);
    if (params?.alert_type) qs.set('alert_type', params.alert_type);
    if (params?.review_status) qs.set('review_status', params.review_status);
    if (params?.sku) qs.set('sku', params.sku);
    const q = qs.toString();
    return request<AgentFinding[]>(`/monitoring/alerts${q ? `?${q}` : ''}`);
  },

  listAffectedProducts: () => request<AffectedProduct[]>('/monitoring/affected-products'),

  analyzeCatalogRisk: (payload?: { product_id?: number; idempotency_key?: string }) =>
    request<AgentRun>('/risk/analyze', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload || {}),
    }),

  getRiskSummary: () => request<CatalogRiskSummary>('/risk/summary'),

  listRiskProducts: (params?: {
    risk_level?: string;
    marketplace?: string;
    issue_category?: string;
    review_status?: string;
    skip?: number;
    limit?: number;
  }) => {
    const qs = new URLSearchParams();
    if (params?.risk_level) qs.set('risk_level', params.risk_level);
    if (params?.marketplace) qs.set('marketplace', params.marketplace);
    if (params?.issue_category) qs.set('issue_category', params.issue_category);
    if (params?.review_status) qs.set('review_status', params.review_status);
    if (params?.skip !== undefined) qs.set('skip', String(params.skip));
    if (params?.limit !== undefined) qs.set('limit', String(params.limit));
    const q = qs.toString();
    return request<PaginatedRiskProducts>(`/risk/products${q ? `?${q}` : ''}`);
  },

  getProductRiskDetail: (productId: number) =>
    request<ProductRiskAssessment>(`/risk/products/${productId}`),

  getProductRiskFactors: (productId: number) =>
    request<RiskFactor[]>(`/risk/factors/${productId}`),
};
