import { useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { Search, Trash2, ArrowLeftRight, CalendarDays, Filter, Sparkles, Landmark, TrendingUp, TrendingDown, ArrowRightLeft } from 'lucide-react';
import { api, fmtDate, inr, monthEndISO, monthStartISO, todayISO, type ActivityItem, type Category } from '../lib/api';
import { useApp } from '../context/AppContext';
import { Card, ConfirmDialog, EmptyState, PageHeader, btnGhost, inputCls, labelCls, showToast } from '../components/ui';

/** Transactions is the VIEW-ONLY history list — one chronological feed of
 *  everything: income, expense, transfers, asset operations (bought a
 *  car, Apple stocks…) and liability operations (took a loan), all in
 *  the same rows, with the same filters and search. Nothing is entered
 *  here — the only way to add an entry is the "Tell ORION…" dialog box
 *  on the Dashboard. From here you can filter, search and delete. */
const KIND_META: Record<string, { label: string; dot: string; amountCls: string; sign: string }> = {
  income: { label: 'Income', dot: '#16A34A', amountCls: 'text-green-600', sign: '+' },
  expense: { label: 'Expense', dot: '#DC2626', amountCls: 'text-red-600', sign: '−' },
  transfer: { label: 'Transfer', dot: '#7C3AED', amountCls: 'text-violet-600', sign: '↔' },
  asset: { label: 'Asset', dot: '#7C3AED', amountCls: 'text-violet-600', sign: '+' },
  liability: { label: 'Liability', dot: '#6B6390', amountCls: 'text-[#6B6390]', sign: '−' },
};

/** How a quantity reads in a row: "3 ×" for a bare count, "5 kg" /
 *  "10 shares" when the unit was captured. */
function qtyLabel(r: ActivityItem): string {
  if (!r.quantity) return '';
  const q = parseFloat(r.quantity);
  if (Number.isNaN(q)) return '';
  const shown = Number.isInteger(q) ? String(q) : String(q);
  return r.quantity_unit ? `${shown} ${r.quantity_unit}` : `${shown} ×`;
}

export default function Transactions() {
  const { workspace } = useApp();
  const [rows, setRows] = useState<ActivityItem[]>([]);
  const [categories, setCategories] = useState<Category[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [search, setSearch] = useState('');
  const [typeFilter, setTypeFilter] = useState('');
  const [categoryFilter, setCategoryFilter] = useState('');
  const [start, setStart] = useState(monthStartISO());
  const [end, setEnd] = useState(monthEndISO());
  const [day, setDay] = useState('');
  const [deleting, setDeleting] = useState<ActivityItem | null>(null);

  // Assets and liabilities have no category — the category dropdown only
  // applies to transactions, so it is disabled for those kinds.
  const categoryDisabled = typeFilter === 'asset' || typeFilter === 'liability';

  const load = async () => {
    setLoading(true);
    try {
      const q = new URLSearchParams({ limit: '200' });
      if (start) q.set('start', start);
      if (end) q.set('end', end);
      if (typeFilter) q.set('kind', typeFilter);
      if (categoryFilter && !categoryDisabled) q.set('category_id', categoryFilter);
      if (search.trim()) q.set('search', search.trim());
      const [list, cats] = await Promise.all([
        api.get<ActivityItem[]>(`/activity?${q}`),
        api.get<Category[]>('/categories'),
      ]);
      setRows(list); setCategories(cats); setError(null);
    } catch (e: any) {
      setError(e?.message || 'Could not load transactions.');
    } finally { setLoading(false); }
  };

  useEffect(() => { load(); }, [workspace?.id, start, end, typeFilter, categoryFilter]);

  const shown = useMemo(() => {
    let list = rows;
    if (day) list = list.filter((r) => r.date === day);
    if (search.trim()) {
      const s = search.trim().toLowerCase();
      list = list.filter((r) => [r.name, r.detail || ''].join(' ').toLowerCase().includes(s));
    }
    return list;
  }, [rows, day, search]);

  // In / Out / Net count income and expense only — transfers move money
  // between your own places, assets are things you own and liabilities
  // are things you owe, so they are not "in" or "out".
  const totals = useMemo(() => {
    let inc = 0, exp = 0;
    shown.forEach((r) => {
      const a = parseFloat(r.amount) || 0;
      if (r.kind === 'income') inc += a;
      else if (r.kind === 'expense') exp += a;
    });
    return { inc, exp, net: inc - exp };
  }, [shown]);

  const doDelete = async () => {
    if (!deleting) return;
    try {
      await api.del(`/activity/${deleting.id}`);
      showToast(`${KIND_META[deleting.kind]?.label || 'Entry'} deleted.`);
      setRows((p) => p.filter((r) => r.id !== deleting.id));
    } catch (e: any) {
      showToast(e?.message || 'Could not delete.');
    }
  };

  const setThisMonth = () => { setStart(monthStartISO()); setEnd(monthEndISO()); setDay(''); };
  const setToday = () => { setDay(todayISO()); setStart(todayISO()); setEnd(todayISO()); };
  const clearAll = () => { setStart(''); setEnd(''); setDay(''); setSearch(''); setTypeFilter(''); setCategoryFilter(''); };

  return (
    <div>
      <PageHeader title="Transactions" subtitle="Every rupee in and out — plus what you bought and what you borrowed, all in one timeline. Filter by day or month, search, or delete a wrong entry. To add anything, type it in the “Tell ORION…” dialog box on the Dashboard."
        actions={
          <Link to="/" className="gradient-btn text-white font-semibold rounded-xl px-4 py-2.5 text-sm inline-flex items-center gap-2">
            <Sparkles size={16} /> Tell ORION…
          </Link>
        } />

      {error && <div className="mb-5 px-4 py-3 rounded-xl bg-red-600/10 border border-red-600/30 text-red-600 dark:text-red-300 text-sm">{error}</div>}

      <Card className="p-4 mb-5">
        <div className="grid gap-x-3 gap-y-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
          <div className="sm:col-span-2 min-w-0">
            <label className={labelCls}>Search</label>
            <div className="relative">
              <Search size={17} className="absolute left-3.5 top-1/2 -translate-y-1/2 text-[#6B6390] pointer-events-none" />
              <input className={`${inputCls} !pl-10`} value={search} onChange={(e) => setSearch(e.target.value)}
                placeholder="Search description, category, asset, loan…" />
            </div>
          </div>
          <div className="min-w-0">
            <label className={labelCls}>Type</label>
            <select className={inputCls} value={typeFilter}
              onChange={(e) => { setTypeFilter(e.target.value); if (e.target.value === 'asset' || e.target.value === 'liability') setCategoryFilter(''); }}>
              <option value="">All types</option>
              <option value="income">Income</option>
              <option value="expense">Expense</option>
              <option value="transfer">Transfer</option>
              <option value="asset">Asset</option>
              <option value="liability">Liability</option>
            </select>
          </div>
          <div className="min-w-0">
            <label className={labelCls}>Category {categoryDisabled && <span className="normal-case font-normal">(transactions only)</span>}</label>
            <select className={inputCls} value={categoryFilter} disabled={categoryDisabled}
              onChange={(e) => setCategoryFilter(e.target.value)} title={categoryDisabled ? 'Assets and liabilities have no category' : ''}>
              <option value="">All categories</option>
              {categories.map((c) => <option key={c.id} value={c.id}>{c.name} ({c.kind})</option>)}
            </select>
          </div>
          <div className="min-w-0">
            <label className={labelCls}>Single day</label>
            <div className="flex items-center gap-2 min-w-0">
              <CalendarDays size={16} className="text-[#6B6390] shrink-0" />
              <input type="date" className={`${inputCls} flex-1`} value={day} onChange={(e) => setDay(e.target.value)} title="Filter a single day" />
              {day && <button className="text-xs font-semibold text-violet-600 dark:text-violet-300 shrink-0 whitespace-nowrap" onClick={() => setDay('')}>Clear</button>}
            </div>
          </div>
          <div className="sm:col-span-2 min-w-0">
            <label className={labelCls}>Date range</label>
            <div className="flex items-center gap-2 min-w-0">
              <Filter size={16} className="text-[#6B6390] shrink-0" />
              <input type="date" className={`${inputCls} flex-1`} value={start} onChange={(e) => setStart(e.target.value)} title="From" />
              <span className="text-[#6B6390] shrink-0">→</span>
              <input type="date" className={`${inputCls} flex-1`} value={end} onChange={(e) => setEnd(e.target.value)} title="To" />
            </div>
          </div>
          <div className="min-w-0">
            <label className={labelCls}>Quick range</label>
            <div className="flex flex-wrap gap-2">
              <button onClick={setToday} className={btnGhost}>Today</button>
              <button onClick={setThisMonth} className={btnGhost}>This month</button>
              <button onClick={clearAll} className={btnGhost}>All time</button>
            </div>
          </div>
        </div>
        <div className="flex flex-wrap gap-x-6 gap-y-1 mt-4 pt-3 border-t border-[#E9E4F5] dark:border-[#3B2A5E] text-sm">
          <span>In: <b className="text-green-600">{inr(totals.inc)}</b></span>
          <span>Out: <b className="text-red-600">{inr(totals.exp)}</b></span>
          <span>Net: <b className={totals.net >= 0 ? 'text-green-600' : 'text-red-600'}>{inr(totals.net)}</b></span>
          <span className="text-[#6B6390]">{shown.length} {shown.length === 1 ? 'entry' : 'entries'} shown · In/Out count income and expense only</span>
        </div>
      </Card>

      {loading ? (
        <p className="text-sm text-[#6B6390]">Loading transactions…</p>
      ) : shown.length === 0 ? (
        <Card><EmptyState icon={<ArrowLeftRight size={26} />} title="No entries match"
          hint="Try widening the date range or clearing the search. Or add your first entry — type it in plain words in the “Tell ORION…” dialog box on the Dashboard."
          action={<Link to="/" className="gradient-btn text-white font-semibold rounded-xl px-5 py-2.5 text-sm inline-flex items-center gap-2"><Sparkles size={16} /> Tell ORION…</Link>} /></Card>
      ) : (
        <Card className="overflow-hidden">
          <ul className="divide-y divide-[#E9E4F5] dark:divide-[#3B2A5E]">
            {shown.map((r) => {
              const meta = KIND_META[r.kind] || KIND_META.expense;
              const KindIcon = r.kind === 'asset' ? Landmark : r.kind === 'liability' ? TrendingDown : r.kind === 'transfer' ? ArrowRightLeft : r.kind === 'income' ? TrendingUp : TrendingDown;
              return (
                <li key={r.id} className="flex items-center gap-3 px-4 sm:px-5 py-3.5 hover:bg-violet-600/5">
                  <span className="w-2.5 h-2.5 rounded-full shrink-0" style={{ background: meta.dot }} />
                  <div className="flex-1 min-w-0">
                    <div className="text-sm font-semibold text-[#24143D] dark:text-[#F5F3FF] truncate">{r.name}</div>
                    <div className="text-xs text-[#6B6390] truncate">
                      {fmtDate(r.date)}{r.detail ? ` · ${r.detail}` : ''}{r.quantity ? ` · ${qtyLabel(r)}` : ''}
                    </div>
                  </div>
                  <span className="hidden sm:inline-flex items-center gap-1 text-[11px] font-bold px-2 py-0.5 rounded-full shrink-0"
                    style={{ background: `${meta.dot}22`, color: meta.dot }}>
                    <KindIcon size={12} /> {meta.label}
                  </span>
                  <span className={`text-sm font-bold whitespace-nowrap ${meta.amountCls}`}>
                    {meta.sign}{inr(r.amount)}
                  </span>
                  <button onClick={() => setDeleting(r)} className="p-2 rounded-lg hover:bg-red-600/10 text-[#6B6390] hover:text-red-600" title={`Delete ${meta.label.toLowerCase()}`} aria-label={`Delete ${meta.label.toLowerCase()}`}><Trash2 size={16} /></button>
                </li>
              );
            })}
          </ul>
        </Card>
      )}

      <ConfirmDialog open={!!deleting} onClose={() => setDeleting(null)} onConfirm={doDelete}
        title={`Delete this ${deleting ? (KIND_META[deleting.kind]?.label.toLowerCase() || 'entry') : 'entry'}?`}
        message={`This will permanently delete “${deleting?.name || ''}” (${deleting ? inr(deleting.amount) : ''}) from your records. This cannot be undone.`} />
    </div>
  );
}
