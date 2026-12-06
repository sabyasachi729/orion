import { useEffect, useState } from 'react';
import { Target, Plus, Trash2, Loader2, Pause, Play, CheckCircle2, Clock } from 'lucide-react';
import { api, fmtDate, inr, type Goal } from '../lib/api';
import { useApp } from '../context/AppContext';
import { Card, ConfirmDialog, EmptyState, Modal, PageHeader, btnGhost, btnPrimary, inputCls, labelCls, showToast } from '../components/ui';

export default function Goals() {
  const { workspace } = useApp();
  const [goals, setGoals] = useState<Goal[]>([]);
  const [loading, setLoading] = useState(true);
  const [formOpen, setFormOpen] = useState(false);
  const [name, setName] = useState('');
  const [target, setTarget] = useState('');
  const [targetDate, setTargetDate] = useState('');
  const [priority, setPriority] = useState('medium');
  const [notes, setNotes] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [deleting, setDeleting] = useState<Goal | null>(null);
  const [contributing, setContributing] = useState<Goal | null>(null);
  const [contribAmount, setContribAmount] = useState('');
  const [contribNote, setContribNote] = useState('');
  const [eta, setEta] = useState<Record<string, any>>({});

  const load = async () => {
    setLoading(true);
    try { setGoals(await api.get<Goal[]>('/goals')); } catch { /* keep empty */ } finally { setLoading(false); }
  };
  useEffect(() => { load(); }, [workspace?.id]);

  const loadEta = async (g: Goal) => {
    try { const e = await api.get(`/goals/${g.id}/eta`); setEta((p) => ({ ...p, [g.id]: e })); } catch { /* ignore */ }
  };
  useEffect(() => { goals.forEach((g) => { if (g.status === 'active') loadEta(g); }); }, [goals]);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    const t = parseFloat(target);
    if (!name.trim()) { setError('Give your goal a name.'); return; }
    if (!t || t <= 0) { setError('Enter a target amount greater than zero.'); return; }
    setBusy(true); setError(null);
    try {
      await api.post('/goals', { name: name.trim(), target_amount: t, target_date: targetDate || undefined, priority, notes: notes.trim() || undefined });
      showToast('Goal created — good luck reaching it.');
      setFormOpen(false); setName(''); setTarget(''); setTargetDate(''); setNotes('');
      load();
    } catch (err: any) { setError(err?.message || 'Could not create the goal.'); } finally { setBusy(false); }
  };

  const contribute = async () => {
    if (!contributing) return;
    const amt = parseFloat(contribAmount);
    if (!amt || amt <= 0) { showToast('Enter an amount greater than zero.'); return; }
    try {
      await api.post(`/goals/${contributing.id}/contribute`, { amount: amt, date: new Date().toISOString().slice(0, 10), note: contribNote.trim() || undefined });
      showToast(`${inr(amt)} added to “${contributing.name}”.`);
      setContributing(null); setContribAmount(''); setContribNote('');
      load();
    } catch (e: any) { showToast(e?.message || 'Could not add the contribution.'); }
  };

  const setStatus = async (g: Goal, status: string) => {
    try {
      await api.put(`/goals/${g.id}/status?status=${status}`);
      showToast(`Goal ${status}.`);
      load();
    } catch (e: any) { showToast(e?.message || 'Could not update the goal.'); }
  };

  const doDelete = async () => {
    if (!deleting) return;
    try { await api.del(`/goals/${deleting.id}`); showToast('Goal deleted.'); load(); }
    catch (e: any) { showToast(e?.message || 'Could not delete.'); }
  };

  return (
    <div>
      <PageHeader title="Goals" subtitle="Save towards something that matters — a trip, a device, an emergency fund."
        actions={<button onClick={() => setFormOpen(true)} className={btnPrimary}><Plus size={16} /> New goal</button>} />

      {loading ? <p className="text-sm text-[#6B6390]">Loading goals…</p> : goals.length === 0 ? (
        <Card><EmptyState icon={<Target size={26} />} title="No goals yet"
          hint="Set a target amount and a date, then add money whenever you can. ORION estimates when you will get there based on your saving pace."
          action={<button onClick={() => setFormOpen(true)} className={btnPrimary}><Plus size={16} /> Create your first goal</button>} /></Card>
      ) : (
        <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-4">
          {goals.map((g) => {
            const pct = Math.min(100, Math.round(g.pct || 0));
            const e = eta[g.id];
            return (
              <Card key={g.id} className="p-5">
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <h3 className="font-bold text-[#24143D] dark:text-[#F5F3FF] truncate">{g.name}</h3>
                    <p className="text-xs text-[#6B6390]">
                      {g.target_date ? `Target ${fmtDate(g.target_date)} · ` : ''}{g.priority} priority · {g.status}
                    </p>
                  </div>
                  <button onClick={() => setDeleting(g)} className="p-2 rounded-lg hover:bg-red-600/10 text-[#6B6390] hover:text-red-600 shrink-0" aria-label="Delete goal"><Trash2 size={16} /></button>
                </div>
                <div className="flex items-end justify-between mt-4">
                  <span className="text-2xl font-black">{inr(g.saved)}</span>
                  <span className="text-sm text-[#6B6390]">of {inr(g.target_amount)}</span>
                </div>
                <div className="h-3 rounded-full orion-track overflow-hidden mt-2">
                  <div className="h-full rounded-full bg-gradient-to-r from-violet-600 via-violet-600 to-violet-400 transition-all" style={{ width: `${pct}%` }} />
                </div>
                <div className="flex justify-between text-xs mt-2">
                  <span className="font-semibold text-violet-600 dark:text-violet-300">{pct}% saved</span>
                  <span className="text-[#6B6390]">{inr(g.remaining)} to go</span>
                </div>
                {e && (
                  <div className="mt-3 text-xs text-[#6B6390] dark:text-[#C4B5FD] flex items-start gap-1.5">
                    <Clock size={13} className="shrink-0 mt-0.5" />
                    <span>
                      {e.ready
                        ? `At about ${inr(e.per_month_estimate || 0)}/month you could finish around ${e.estimated_completion ? fmtDate(e.estimated_completion) : '—'}.`
                        : (e.reason || e.note || 'Not enough saving history yet to estimate a finish date.')}
                    </span>
                  </div>
                )}
                <div className="flex flex-wrap gap-2 mt-4">
                  <button onClick={() => setContributing(g)} className={btnPrimary + ' !px-3.5 !py-2 !text-xs'}>Add money</button>
                  {g.status === 'active' && <button onClick={() => setStatus(g, 'paused')} className={btnGhost + ' !px-3.5 !py-2 !text-xs'}><Pause size={13} /> Pause</button>}
                  {g.status === 'paused' && <button onClick={() => setStatus(g, 'active')} className={btnGhost + ' !px-3.5 !py-2 !text-xs'}><Play size={13} /> Resume</button>}
                  {g.status !== 'completed' && <button onClick={() => setStatus(g, 'completed')} className={btnGhost + ' !px-3.5 !py-2 !text-xs'}><CheckCircle2 size={13} /> Complete</button>}
                </div>
              </Card>
            );
          })}
        </div>
      )}

      <Modal open={formOpen} onClose={() => setFormOpen(false)} title="New goal">
        <form onSubmit={submit} className="space-y-4">
          <div>
            <label className={labelCls}>Goal name</label>
            <input className={inputCls} value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. New laptop, Goa trip, Emergency fund" />
          </div>
          <div className="grid sm:grid-cols-2 gap-4">
            <div>
              <label className={labelCls}>Target amount (₹)</label>
              <input type="number" min="0" step="0.01" className={inputCls} value={target} onChange={(e) => setTarget(e.target.value)} placeholder="e.g. 60000" />
            </div>
            <div>
              <label className={labelCls}>Target date (optional)</label>
              <input type="date" className={inputCls} value={targetDate} onChange={(e) => setTargetDate(e.target.value)} />
            </div>
          </div>
          <div>
            <label className={labelCls}>Priority</label>
            <select className={inputCls} value={priority} onChange={(e) => setPriority(e.target.value)}>
              <option value="low">Low</option>
              <option value="medium">Medium</option>
              <option value="high">High</option>
            </select>
          </div>
          <div>
            <label className={labelCls}>Notes (optional)</label>
            <input className={inputCls} value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="Why does this goal matter?" />
          </div>
          {error && <div className="px-4 py-3 rounded-xl bg-red-600/10 border border-red-600/30 text-red-600 dark:text-red-300 text-sm">{error}</div>}
          <div className="flex justify-end gap-2">
            <button type="button" className={btnGhost} onClick={() => setFormOpen(false)}>Cancel</button>
            <button type="submit" disabled={busy} className={btnPrimary}>{busy && <Loader2 size={16} className="animate-spin" />} Create goal</button>
          </div>
        </form>
      </Modal>

      <Modal open={!!contributing} onClose={() => setContributing(null)} title={`Add money to “${contributing?.name || ''}”`}>
        <div className="space-y-4">
          <div>
            <label className={labelCls}>Amount (₹)</label>
            <input type="number" min="0" step="0.01" className={inputCls} value={contribAmount} onChange={(e) => setContribAmount(e.target.value)} placeholder="e.g. 5000" autoFocus />
          </div>
          <div>
            <label className={labelCls}>Note (optional)</label>
            <input className={inputCls} value={contribNote} onChange={(e) => setContribNote(e.target.value)} placeholder="e.g. Salary week saving" />
          </div>
          <div className="flex justify-end gap-2">
            <button className={btnGhost} onClick={() => setContributing(null)}>Cancel</button>
            <button className={btnPrimary} onClick={contribute}>Add to goal</button>
          </div>
        </div>
      </Modal>

      <ConfirmDialog open={!!deleting} onClose={() => setDeleting(null)} onConfirm={doDelete}
        title="Delete this goal?"
        message={`“${deleting?.name || ''}” and its progress (${deleting ? inr(deleting.saved) : ''} saved) will be removed. This cannot be undone.`} />
    </div>
  );
}
