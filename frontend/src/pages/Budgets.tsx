import { useEffect, useState } from 'react';
import { Wallet, Plus, Trash2, AlertTriangle, Loader2 } from 'lucide-react';
import { api, inr, monthEndISO, monthStartISO, type BudgetStatus, type Category } from '../lib/api';
import { useApp } from '../context/AppContext';
import { Card, ConfirmDialog, EmptyState, Modal, PageHeader, btnDanger, btnGhost, btnPrimary, inputCls, labelCls, showToast } from '../components/ui';

export default function Budgets() {
  const { workspace } = useApp();
  const [status, setStatus] = useState<BudgetStatus[]>([]);
  const [categories, setCategories] = useState<Category[]>([]);
  const [loading, setLoading] = useState(true);
  const [formOpen, setFormOpen] = useState(false);
  const [categoryId, setCategoryId] = useState('');
  const [limit, setLimit] = useState('');
  const [period, setPeriod] = useState('monthly');
  const [start, setStart] = useState(monthStartISO());
  const [end, setEnd] = useState(monthEndISO());
  const [rollover, setRollover] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [deleting, setDeleting] = useState<BudgetStatus | null>(null);

  const load = async () => {
    setLoading(true);
    try {
      const [s, cats] = await Promise.all([
        api.get<BudgetStatus[]>('/budgets/status'),
        api.get<Category[]>('/categories?kind=expense'),
      ]);
      setStatus(s); setCategories(cats);
    } catch { /* keep empty */ } finally { setLoading(false); }
  };
  useEffect(() => { load(); }, [workspace?.id]);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    const lim = parseFloat(limit);
    if (!lim || lim <= 0) { setError('Enter a limit greater than zero.'); return; }
    setBusy(true); setError(null);
    try {
      await api.post('/budgets', {
        category_id: categoryId || null, period, limit_amount: lim,
        start_date: start, end_date: end || undefined, rollover,
      });
      showToast('Budget created.');
      setFormOpen(false); setLimit(''); setCategoryId('');
      load();
    } catch (err: any) { setError(err?.message || 'Could not create the budget.'); } finally { setBusy(false); }
  };

  const doDelete = async () => {
    if (!deleting) return;
    try { await api.del(`/budgets/${deleting.id}`); showToast('Budget deleted.'); load(); }
    catch (e: any) { showToast(e?.message || 'Could not delete.'); }
  };

  const warnings = status.filter((b) => b.warning);

  return (
    <div>
      <PageHeader title="Budgets" subtitle="Monthly spending limits per category. ORION warns you at 75% — before you overshoot."
        actions={<button onClick={() => setFormOpen(true)} className={btnPrimary}><Plus size={16} /> New budget</button>} />

      {warnings.length > 0 && (
        <div className="mb-5 rounded-2xl border border-amber-500/40 bg-amber-500/10 p-4 flex gap-3">
          <AlertTriangle size={20} className="text-amber-500 shrink-0 mt-0.5" />
          <div className="text-sm">
            <span className="font-bold text-amber-700 dark:text-amber-300">{warnings.length} budget{warnings.length > 1 ? 's' : ''} at or past 75%: </span>
            <span className="text-[#24143D] dark:text-[#F5F3FF]">
              {warnings.map((b) => `${b.category_name || 'Overall'} (${Math.round(b.pct_used)}%)`).join(' · ')}
            </span>
          </div>
        </div>
      )}

      {loading ? <p className="text-sm text-[#6B6390]">Loading budgets…</p> : status.length === 0 ? (
        <Card><EmptyState icon={<Wallet size={26} />} title="No budgets yet"
          hint="Set a monthly limit for a category — groceries, dining out, transport — and ORION will track your spending against it and warn you at 75%."
          action={<button onClick={() => setFormOpen(true)} className={btnPrimary}><Plus size={16} /> Create your first budget</button>} /></Card>
      ) : (
        <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-4">
          {status.map((b) => {
            const pct = Math.min(100, Math.round(b.pct_used));
            const over = Number(b.spent) > Number(b.limit);
            return (
              <Card key={b.id} className="p-5">
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <h3 className="font-bold text-[#24143D] dark:text-[#F5F3FF]">{b.category_name || 'Overall budget'}</h3>
                    <p className="text-xs text-[#6B6390] capitalize">{b.period} · {b.start_date} → {b.end_date}</p>
                  </div>
                  <button onClick={() => setDeleting(b)} className="p-2 rounded-lg hover:bg-red-600/10 text-[#6B6390] hover:text-red-600" aria-label="Delete budget"><Trash2 size={16} /></button>
                </div>
                <div className="flex items-end justify-between mt-4">
                  <span className="text-2xl font-black">{inr(b.spent)}</span>
                  <span className="text-sm text-[#6B6390]">of {inr(b.limit)}</span>
                </div>
                <div className="h-3 rounded-full orion-track overflow-hidden mt-2">
                  <div className={`h-full rounded-full transition-all ${over ? 'bg-red-600' : b.warning ? 'bg-amber-500' : 'bg-gradient-to-r from-violet-600 to-violet-400'}`}
                    style={{ width: `${pct}%` }} />
                </div>
                <div className="flex justify-between text-xs mt-2">
                  <span className={b.warning ? 'font-bold text-amber-600 dark:text-amber-300' : 'text-[#6B6390]'}>{pct}% used</span>
                  <span className={over ? 'font-bold text-red-600' : 'text-[#6B6390]'}>
                    {over ? `${inr(Number(b.spent) - Number(b.limit))} over` : `${inr(b.remaining)} left`}
                  </span>
                </div>
                {b.warning && (
                  <div className="mt-3 text-xs font-semibold text-amber-700 dark:text-amber-300 flex items-center gap-1.5">
                    <AlertTriangle size={13} /> Past the 75% warning line
                  </div>
                )}
              </Card>
            );
          })}
        </div>
      )}

      <Modal open={formOpen} onClose={() => setFormOpen(false)} title="New budget">
        <form onSubmit={submit} className="space-y-4">
          <div>
            <label className={labelCls}>Category (leave empty for an overall budget)</label>
            <select className={inputCls} value={categoryId} onChange={(e) => setCategoryId(e.target.value)}>
              <option value="">Overall — all spending</option>
              {categories.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
            </select>
          </div>
          <div className="grid sm:grid-cols-2 gap-4">
            <div>
              <label className={labelCls}>Limit (₹)</label>
              <input type="number" min="0" step="0.01" className={inputCls} value={limit} onChange={(e) => setLimit(e.target.value)} placeholder="e.g. 10000" required />
            </div>
            <div>
              <label className={labelCls}>Period</label>
              <select className={inputCls} value={period} onChange={(e) => setPeriod(e.target.value)}>
                <option value="weekly">Weekly</option>
                <option value="monthly">Monthly</option>
                <option value="annual">Annual</option>
                <option value="custom">Custom</option>
              </select>
            </div>
          </div>
          <div className="grid sm:grid-cols-2 gap-4">
            <div>
              <label className={labelCls}>Start date</label>
              <input type="date" className={inputCls} value={start} onChange={(e) => setStart(e.target.value)} required />
            </div>
            <div>
              <label className={labelCls}>End date</label>
              <input type="date" className={inputCls} value={end} onChange={(e) => setEnd(e.target.value)} />
            </div>
          </div>
          <label className="flex items-center gap-2 text-sm text-[#24143D] dark:text-[#C4B5FD]">
            <input type="checkbox" checked={rollover} onChange={(e) => setRollover(e.target.checked)} className="accent-violet-600 w-4 h-4" />
            Roll over unspent amount to the next period
          </label>
          {error && <div className="px-4 py-3 rounded-xl bg-red-600/10 border border-red-600/30 text-red-600 dark:text-red-300 text-sm">{error}</div>}
          <div className="flex justify-end gap-2">
            <button type="button" className={btnGhost} onClick={() => setFormOpen(false)}>Cancel</button>
            <button type="submit" disabled={busy} className={btnPrimary}>{busy && <Loader2 size={16} className="animate-spin" />} Create budget</button>
          </div>
        </form>
      </Modal>
      <ConfirmDialog open={!!deleting} onClose={() => setDeleting(null)} onConfirm={doDelete}
        title="Delete this budget?"
        message={`The budget for ${deleting?.category_name || 'overall spending'} (${deleting ? inr(deleting.limit) : ''}) will be removed. Past spending is not affected.`} />
      <div className="hidden">{btnDanger}</div>
    </div>
  );
}
