// ORION API client — same-origin, HTTP-only session cookie, credentials: include.
// Every workspace-scoped call sends X-Workspace-Id from localStorage.

const API = '/api/v1';

export function workspaceId(): string | null {
  return localStorage.getItem('orion_workspace_id');
}
export function setWorkspaceId(id: string | null) {
  if (id) localStorage.setItem('orion_workspace_id', id);
  else localStorage.removeItem('orion_workspace_id');
}

export class ApiError extends Error {
  status: number;
  // The raw detail from the server, when it carries one — for example
  // the 422 "not enough cash" answer, which the dialog box reads to
  // offer borrowing the shortfall. The message is the plain-words
  // version shown to the user; detail is the structured numbers.
  detail?: any;
  constructor(status: number, message: string, detail?: any) {
    super(message);
    this.status = status;
    this.detail = detail;
  }
}

// Errors are shown to the user in plain words — never raw JSON. FastAPI
// validation errors arrive as detail: [{loc, msg, ...}], so turn them
// into a readable sentence instead of stringifying the whole object.
function friendlyDetail(data: any, status: number): string {
  const d = data && typeof data === 'object' ? data.detail : undefined;
  if (typeof d === 'string' && d) return d;
  if (Array.isArray(d)) {
    const parts = d.map((e: any) => {
      const loc = Array.isArray(e?.loc) ? e.loc.filter((x: any) => x !== 'body' && x !== 'query').join(' ') : '';
      const msg = typeof e?.msg === 'string' ? e.msg : '';
      return [loc, msg].filter(Boolean).join(': ');
    }).filter(Boolean);
    if (parts.length) return parts.join(' ');
  }
  if (d && typeof d === 'object' && typeof d.message === 'string') return d.message;
  if (d && typeof d === 'object' && typeof d.msg === 'string') return d.msg;
  return `Request failed (${status})`;
}

async function request<T>(path: string, opts: RequestInit = {}): Promise<T> {
  const headers: Record<string, string> = { ...(opts.headers as Record<string, string> || {}) };
  const ws = workspaceId();
  if (ws) headers['X-Workspace-Id'] = ws;
  if (opts.body && typeof opts.body === 'string' && !headers['Content-Type']) {
    headers['Content-Type'] = 'application/json';
  }
  const res = await fetch(API + path, { ...opts, headers, credentials: 'include' });
  if (res.status === 204) return undefined as T;
  const text = await res.text();
  let data: any = null;
  try { data = text ? JSON.parse(text) : null; } catch { data = text; }
  if (!res.ok) {
    throw new ApiError(res.status, friendlyDetail(data, res.status),
                       data && typeof data === 'object' ? data.detail : undefined);
  }
  return data as T;
}

export const api = {
  get: <T,>(p: string) => request<T>(p),
  post: <T,>(p: string, body?: unknown) =>
    request<T>(p, { method: 'POST', body: body === undefined ? undefined : JSON.stringify(body) }),
  put: <T,>(p: string, body?: unknown) =>
    request<T>(p, { method: 'PUT', body: body === undefined ? undefined : JSON.stringify(body) }),
  del: <T,>(p: string) => request<T>(p, { method: 'DELETE' }),
  postForm: async <T,>(p: string, form: FormData): Promise<T> => {
    const headers: Record<string, string> = {};
    const ws = workspaceId();
    if (ws) headers['X-Workspace-Id'] = ws;
    const res = await fetch(API + p, { method: 'POST', body: form, headers, credentials: 'include' });
    const data = await res.json().catch(() => null);
    if (!res.ok) throw new ApiError(res.status, friendlyDetail(data, res.status),
                                    data && typeof data === 'object' ? data.detail : undefined);
    return data as T;
  },
};

// ---------- formatting ----------
export const inr = (n: number | string | null | undefined): string => {
  const v = typeof n === 'string' ? parseFloat(n) : (n ?? 0);
  if (Number.isNaN(v)) return '₹0';
  return '₹' + v.toLocaleString('en-IN', { maximumFractionDigits: 2, minimumFractionDigits: 0 });
};
export const inr2 = (n: number | string | null | undefined): string => {
  const v = typeof n === 'string' ? parseFloat(n) : (n ?? 0);
  if (Number.isNaN(v)) return '₹0.00';
  return '₹' + v.toLocaleString('en-IN', { maximumFractionDigits: 2, minimumFractionDigits: 2 });
};
export const todayISO = () => new Date().toISOString().slice(0, 10);
export const monthStartISO = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-01`; };
export const monthEndISO = () => { const d = new Date(); return new Date(d.getFullYear(), d.getMonth() + 1, 0).toISOString().slice(0, 10); };
export const fmtDate = (iso: string) => {
  if (!iso) return '';
  const d = new Date(iso + (iso.length === 10 ? 'T00:00:00' : ''));
  return d.toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' });
};

// ---------- types ----------
export interface User { id: string; name: string; email: string }
export interface WorkspaceMember {
  id: string; name: string | null; relation: string | null; role: string;
  equity_share: string | number | null; user_id?: string | null;
}
export interface Workspace {
  id: string; name: string; type: string; description?: string | null;
  business_kind?: string | null; created_at?: string;
  members?: WorkspaceMember[]; account?: Account | null;
}
export interface Account { id: string; name: string; type: string; currency: string; opening_balance: string | number; balance: string | number; is_archived: boolean }
export interface Category { id: string; name: string; kind: 'income' | 'expense'; color: string; icon?: string | null; keywords?: string[] }
export interface TransactionOut {
  id: string; type: 'income' | 'expense'; amount: string; currency: string; date: string;
  account_id?: string | null; account_name?: string | null;
  category_id?: string | null; category_name?: string | null; category_color?: string | null;
  member_id?: string | null; member_name?: string | null;
  quantity?: string | null; quantity_unit?: string | null;
  description?: string | null; merchant?: string | null; notes?: string | null;
  tags?: string[]; source?: string; raw_text?: string | null; created_at?: string;
}
/** One row of the unified activity feed (v6): a transaction, an asset
 *  operation or a liability operation, in one chronological list. */
export interface ActivityItem {
  id: string; kind: 'income' | 'expense' | 'transfer' | 'asset' | 'liability';
  entity: 'transaction' | 'asset' | 'liability'; entity_id: string;
  name: string; detail?: string | null; amount: string; currency: string;
  date: string; created_at: string;
  quantity?: string | null; quantity_unit?: string | null;
}
export interface ParseResult {
  type: 'income' | 'expense' | 'transfer' | null; amount: string | null; currency: string;
  category_name: string | null; category_kind: string | null;
  payee: string | null; member_id?: string | null; member_name?: string | null;
  description: string; date: string;
  confidence: 'high' | 'medium' | 'low'; needs_confirmation: boolean;
  reasons: string[]; raw_text: string;
  record_kind: 'transaction' | 'asset' | 'liability' | 'transfer';
  asset_kind?: string | null; asset_name?: string | null;
  liability_kind?: string | null; liability_name?: string | null;
  /** How many of the thing ("3 shirts", "5kg apples", "10 shares") —
   *  a count, never the amount. */
  quantity?: string | null; quantity_unit?: string | null;
  /** One draft per entry when the message held several ("spent 500 on
   *  groceries and 1000 on fuel"). The first entry is repeated at the
   *  top level, so a single entry behaves exactly as before. */
  items?: ParseResult[];
}
export interface BudgetStatus {
  id: string; category_id?: string | null; category_name?: string | null; period: string;
  limit: string | number; spent: string | number; remaining: string | number;
  pct_used: number; warning: boolean; threshold_pct: number; start_date: string; end_date: string;
}
export interface Goal {
  id: string; name: string; target_amount: string | number; saved: string | number;
  remaining: string | number; pct: number; target_date?: string | null;
  priority: string; status: string;
}
export interface RecurringItem {
  id: string; type: 'income' | 'expense'; amount: string | number; description: string;
  frequency: string; interval: number; next_due_date: string; end_date?: string | null; is_active: boolean;
}
export interface MemberBreakdown {
  member_id: string | null; member_name: string; relation: string | null;
  equity_share: string | number | null;
  income: string | number; expense: string | number; net: string | number;
}
export interface EquityRow {
  member_id: string; member_name: string; relation: string | null;
  equity_share: string | number | null; profit_share: string | number | null;
}
export interface DashboardData {
  month: { year: number; month: number; income: string | number; expense: string | number; net: string | number; savings_rate_pct: number; assets: string | number; money_out: string | number; cash_left: string | number };
  /** Overall cash in hand, all-time — the money the user actually has
   *  to spend right now. It can never go below zero. */
  cash_in_hand: string | number;
  budgets: BudgetStatus[]; budget_warnings: BudgetStatus[];
  top_expense_categories: { category: string; color: string; amount: string | number; share_pct: number }[];
  top_income_categories: { category: string; color: string; amount: string | number; share_pct: number }[];
  /** Everything that left the pocket — expense categories plus asset
   *  purchases, biggest first. `kind` says which is which. */
  money_out_categories?: { category: string; kind: 'expense' | 'asset'; asset_kind?: string; color: string; amount: string | number; share_pct: number }[];
  daily: { date: string; income: string | number; expense: string | number; assets: string | number }[];
  workspace_type?: string; business_kind?: string | null;
  member_breakdown?: MemberBreakdown[];
  equity_overview?: EquityRow[];
  profit?: string | number;
}
export interface Settings { currency_display: string; date_format: string; theme: 'light' | 'dark' | 'system'; number_format: string; dashboard_layout: string }
export interface NotificationItem { id: string; kind: string; title: string; message: string; is_read: boolean; created_at: string }
