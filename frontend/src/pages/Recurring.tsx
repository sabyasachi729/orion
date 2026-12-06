import { useEffect, useState } from 'react';
import { RefreshCw, Plus, Trash2, Loader2, Pause, Play, Wand2 } from 'lucide-react';
import { api, fmtDate, inr, todayISO, type Category, type RecurringItem } from '../lib/api';
import { useApp } from '../context/AppContext';
import { Card, ConfirmDialog, EmptyState, Modal, PageHeader, btnGhost, btnPrimary, inputCls, labelCls, showToast } from '../components/ui';

export default function Recurring() {
  const { workspace } = useApp();
  const [items, setItems] = useState<RecurringItem[]>([]);
  const [categories, setCategories] = useState<Category[]>([]);
  const [loading, setLoading] = useState(true);
  const [formOpen, setFormOpen] = useState(false);
  const [type, setType] = useState<'income' | 'expense'>('expense');
  const [amount, setAmount] = useState('');
  const [description, setDescription] = useState('');
  const [frequency, setFrequency] = useState('monthly');
  const [interval, setInterval] = useState('1');
  const [nextDue, setNextDue] = useState(todayISO());
  const [endDate, setEndDate] = useState('');
  const [categoryId, setCategoryId] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [running, setRunning] = useState(false);
  const [deleting, setDeleting] = useState<RecurringItem | null>(null);

  const load = async () => {
    setLoading(true);
    try {
      const [list, cats] = await Promise.all([
        api.get<RecurringItem[]>('/recurring'),
        api.get<Category[]>('/categories'),
      ]);
      setItems(list); setCategories(cats);
    } catch { /* keep empty */ } finally { setLoading(false); }
  };
  useEffect(() => { load(); }, [workspace?.id]);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    const amt = parseFloat(amount);
    if (!amt || amt <= 0) { setError('Enter an amount greater than zero.'); return; }
    if (!description.trim()) { setError('Describe this recurring payment.'); return; }
    setBusy(true); setError(null);
    try {
      await api.post('/recurring', {
        type, amount: amt, description: description.trim(), frequency,
        interval: parseInt(interval) || 1, next_due_date: nextDue,
        end_date: endDate || undefined,
        category_id: categoryId || undefined,
      });
      showToast('Recurring payment created.');
      setFormOpen(false); setAmount(''); setDescription(''); setEndDate(''); setCategoryId('');
      load();
    } catch (err: any) { setError(err?.message || 'Could not create it.'); } finally { setBusy(false); }
  };

  const runDue = async () => {
    setRunning(true);
    try {
      const r = await api.post<{ ok: boolean; created: number; transactions: unknown[] }>('/recurring/run-due');
      showToast(r.created > 0 ? `Generated ${r.created} due payment${r.created === 1 ? '' : 's'}.` : 'Nothing was due yet.');
      load();
    } catch (e: any) { showToast(e?.message || 'Could not generate due payments.'); } finally { setRunning(false); }
  };

  const toggle = async (item: RecurringItem) => {
    try {
      await api.put(item.is_active ? `/recurring/${item.id}/pause` : `/recurring/${item.id}/resume`);
      showToast(item.is_active ? 'Recurring payment paused.' : 'Recurring payment resumed.');
      load();
    } catch (e: any) { showToast(e?.message || 'Could not update it.'); }
  };

  const doDelete = async () => {
    if (!deleting) return;
    try { await api.del(`/recurring/${deleting.id}`); showToast('Recurring payment deleted.'); load(); }
    catch (e: any) { showToast(e?.message || 'Could not delete.'); }
  };

  return (
    <div>
      <PageHeader title="Recurring" subtitle="Rent, subscriptions, salary — set them once and ORION generates them when they fall due."
        actions={
          <>
            <button onClick={runDue} disabled={running} className={btnGhost}>
              {running ? <Loader2 size={16} className="animate-spin" /> : <Wand2 size={16} />} Generate due payments
            </button>
            <button onClick={() => setFormOpen(true)} className={btnPrimary}><Plus size={16} /> New recurring</button>
          </>
        } />

      {loading ? <p className="text-sm text-[#6B6390]">Loading recurring payments…</p> : items.length === 0 ? (
        <Card><EmptyState icon={<RefreshCw size={26} />} title="No recurring payments yet"
          hint="Add your rent, SIP, subscriptions or salary here. When a payment falls due, press “Generate due payments” and ORION creates the real transactions for you."
          action={<button onClick={() => setFormOpen(true)} className={btnPrimary}><Plus size={16} /> Add your first recurring payment</button>} /></Card>
      ) : (
        <Card className="overflow-hidden">
          <ul className="divide-y divide-[#E9E4F5] dark:divide-[#3B2A5E]">
            {items.map((it) => (
              <li key={it.id} className="flex items-center gap-3 px-4 sm:px-5 py-4">
                <span className={`w-10 h-10 rounded-xl flex items-center justify-center text-white shrink-0 ${it.type === 'income' ? 'bg-green-600' : 'bg-red-600'}`}>
                  <RefreshCw size={18} />
                </span>
                <div className="flex-1 min-w-0">
                  <div className="text-sm font-semibold truncate">{it.description}</div>
                  <div className="text-xs text-[#6B6390]">
                    Every {it.interval > 1 ? `${it.interval} ` : ''}{it.frequency} · Next due {fmtDate(it.next_due_date)}
                    {it.end_date ? ` · Ends ${fmtDate(it.end_date)}` : ''} · {it.is_active ? 'Active' : 'Paused'}
                  </div>
                </div>
                <span className={`text-sm font-bold whitespace-nowrap ${it.type === 'income' ? 'text-green-600' : 'text-red-600'}`}>
                  {it.type === 'income' ? '+' : '−'}{inr(it.amount)}
                </span>
                <button onClick={() => toggle(it)} className="p-2 rounded-lg hover:bg-violet-600/10 text-[#6B6390]" title={it.is_active ? 'Pause' : 'Resume'} aria-label="Pause or resume">
                  {it.is_active ? <Pause size={16} /> : <Play size={16} />}
                </button>
                <button onClick={() => setDeleting(it)} className="p-2 rounded-lg hover:bg-red-600/10 text-[#6B6390] hover:text-red-600" aria-label="Delete" title="Delete">
                  <Trash2 size={16} />
                </button>
              </li>
            ))}
          </ul>
        </Card>
      )}

      <Modal open={formOpen} onClose={() => setFormOpen(false)} title="New recurring payment">
        <form onSubmit={submit} className="space-y-4">
          <div className="grid grid-cols-2 gap-1 p-1 rounded-xl orion-seg">
            {(['expense', 'income'] as const).map((t) => (
              <button type="button" key={t} onClick={() => setType(t)}
                className={`py-2 rounded-lg text-sm font-semibold capitalize ${type === t ? (t === 'income' ? 'bg-green-600 text-white' : 'bg-red-600 text-white') : 'text-[#6B6390] dark:text-[#C4B5FD]'}`}>
                {t}
              </button>
            ))}
          </div>
          <div>
            <label className={labelCls}>Description</label>
            <input className={inputCls} value={description} onChange={(e) => setDescription(e.target.value)} placeholder="e.g. House rent, Netflix, Salary" />
          </div>
          <div className="grid sm:grid-cols-2 gap-4">
            <div>
              <label className={labelCls}>Amount (₹)</label>
              <input type="number" min="0" step="0.01" className={inputCls} value={amount} onChange={(e) => setAmount(e.target.value)} placeholder="0.00" />
            </div>
            <div>
              <label className={labelCls}>Frequency</label>
              <select className={inputCls} value={frequency} onChange={(e) => setFrequency(e.target.value)}>
                <option value="daily">Daily</option>
                <option value="weekly">Weekly</option>
                <option value="monthly">Monthly</option>
                <option value="quarterly">Quarterly</option>
                <option value="annual">Annual</option>
              </select>
            </div>
          </div>
          <div className="grid sm:grid-cols-2 gap-4">
            <div>
              <label className={labelCls}>Every (interval)</label>
              <input type="number" min="1" className={inputCls} value={interval} onChange={(e) => setInterval(e.target.value)} />
            </div>
            <div>
              <label className={labelCls}>Next due date</label>
              <input type="date" className={inputCls} value={nextDue} onChange={(e) => setNextDue(e.target.value)} />
            </div>
          </div>
          <div>
            <label className={labelCls}>Category (optional)</label>
            <select className={inputCls} value={categoryId} onChange={(e) => setCategoryId(e.target.value)}>
              <option value="">— Any —</option>
              {categories.filter((c) => c.kind === type).map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
            </select>
          </div>
          <div>
            <label className={labelCls}>End date (optional)</label>
            <input type="date" className={inputCls} value={endDate} onChange={(e) => setEndDate(e.target.value)} />
          </div>
          {error && <div className="px-4 py-3 rounded-xl bg-red-600/10 border border-red-600/30 text-red-600 dark:text-red-300 text-sm">{error}</div>}
          <div className="flex justify-end gap-2">
            <button type="button" className={btnGhost} onClick={() => setFormOpen(false)}>Cancel</button>
            <button type="submit" disabled={busy} className={btnPrimary}>{busy && <Loader2 size={16} className="animate-spin" />} Create recurring</button>
          </div>
        </form>
      </Modal>
      <ConfirmDialog open={!!deleting} onClose={() => setDeleting(null)} onConfirm={doDelete}
        title="Delete this recurring payment?"
        message={`“${deleting?.description || ''}” (${deleting ? inr(deleting.amount) : ''} ${deleting?.frequency || ''}) will stop being generated. Transactions already created are kept.`} />
    </div>
  );
}
