import { useEffect, useState } from 'react';
import { Landmark, Plus, Trash2, Loader2, TrendingUp, Home, Car, Coins, Briefcase, Handshake } from 'lucide-react';
import { api, inr } from '../lib/api';
import { useApp } from '../context/AppContext';
import { Card, ConfirmDialog, EmptyState, Modal, PageHeader, btnGhost, btnPrimary, inputCls, labelCls, showToast } from '../components/ui';

interface Asset { id: string; name: string; kind: string; current_value: string | number; acquired_date?: string | null; notes?: string | null }
interface Liability { id: string; name: string; kind: string; outstanding_amount: string | number; interest_rate?: string | number | null; due_date?: string | null; notes?: string | null }
interface Investment { id: string; name: string; asset_type: string; units?: string | number | null; purchase_price?: string | number | null; current_price: string | number; invested: string | number; current_value: string | number; gain: string | number; purchase_date?: string | null }
interface NetWorth { accounts: string | number; assets: string | number; investments: string | number; total_assets: string | number; liabilities: string | number; net_worth: string | number }

// One row of the Investments panel: either an investment-kind Asset (created
// by the dialog box, e.g. "bought Apple stocks") or a record from the
// separate investments table (created by the panel's own "Add investment").
type InvestmentRow =
  | { id: string; rowKind: 'asset'; asset: Asset }
  | { id: string; rowKind: 'investment'; inv: Investment };

const KIND_ICONS: Record<string, any> = { property: Home, vehicle: Car, investment: TrendingUp, deposit: Coins, loan: Handshake, other: Briefcase };

export default function Assets() {
  const { workspace } = useApp();
  const [netWorth, setNetWorth] = useState<NetWorth | null>(null);
  const [assets, setAssets] = useState<Asset[]>([]);
  const [liabilities, setLiabilities] = useState<Liability[]>([]);
  const [investments, setInvestments] = useState<Investment[]>([]);
  const [loading, setLoading] = useState(true);
  const [form, setForm] = useState<'asset' | 'liability' | 'investment' | null>(null);
  const [deleting, setDeleting] = useState<{ kind: string; id: string; name: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // A spend that costs more than the cash in hand is never saved as-is
  // and never borrows on its own: this prompt asks the user, in plain
  // words, whether to borrow exactly the shortfall and save it.
  const [borrowPrompt, setBorrowPrompt] = useState<any | null>(null);

  // form fields
  const [name, setName] = useState('');
  const [kind, setKind] = useState('other');
  const [value, setValue] = useState('');
  const [extra, setExtra] = useState('');
  const [date, setDate] = useState('');
  const [notes, setNotes] = useState('');

  const load = async () => {
    setLoading(true);
    try {
      const [nw, a, l, inv] = await Promise.all([
        api.get<NetWorth>('/net-worth'),
        api.get<Asset[]>('/assets'),
        api.get<Liability[]>('/liabilities'),
        api.get<Investment[]>('/investments'),
      ]);
      setNetWorth(nw); setAssets(a); setLiabilities(l); setInvestments(inv);
    } catch { /* keep empty */ } finally { setLoading(false); }
  };
  useEffect(() => { load(); }, [workspace?.id]);

  const resetForm = () => { setName(''); setKind('other'); setValue(''); setExtra(''); setDate(''); setNotes(''); setError(null); setBorrowPrompt(null); };

  // `borrowShortfall` is only ever true after the user explicitly
  // agreed to borrow the shortfall in the prompt below.
  const submit = async (e?: React.FormEvent, borrowShortfall = false) => {
    if (e) e.preventDefault();
    const v = parseFloat(value);
    if (!name.trim()) { setError('Give it a name.'); return; }
    if (!v || v <= 0) { setError('Enter a value greater than zero.'); return; }
    setBusy(true); setError(null); setBorrowPrompt(null);
    try {
      if (form === 'asset') {
        await api.post('/assets', { name: name.trim(), kind, current_value: v, acquired_date: date || undefined, notes: notes.trim() || undefined, borrow_shortfall: borrowShortfall || undefined });
      } else if (form === 'liability') {
        await api.post('/liabilities', { name: name.trim(), kind, outstanding_amount: v, interest_rate: extra ? parseFloat(extra) : undefined, due_date: date || undefined, notes: notes.trim() || undefined });
      } else {
        await api.post('/investments', { name: name.trim(), asset_type: kind, current_price: v, units: extra ? parseFloat(extra) : undefined, purchase_price: undefined, purchase_date: date || undefined, notes: notes.trim() || undefined, borrow_shortfall: borrowShortfall || undefined });
      }
      showToast(borrowShortfall ? `Saved — borrowed ${inr(parseFloat(borrowPrompt?.shortfall) || 0)} to cover the shortfall.` : 'Saved.');
      setForm(null); resetForm(); load();
    } catch (err: any) {
      // Not enough cash in hand: offer to borrow the shortfall instead
      // of saving something the user cannot pay for.
      if (err?.detail?.code === 'not_enough_cash') {
        setBorrowPrompt(err.detail);
      } else {
        setError(err?.message || 'Could not save.');
      }
    } finally { setBusy(false); }
  };

  const doDelete = async () => {
    if (!deleting) return;
    try {
      await api.del(`/${deleting.kind}/${deleting.id}`);
      showToast('Deleted.');
      load();
    } catch (e: any) { showToast(e?.message || 'Could not delete.'); }
  };

  const nw = netWorth;

  // Investment-kind assets belong under Investments, not Assets. The
  // dialog box saves investments as Asset records (kind "investment"),
  // while the Investments panel reads the separate investments table, so
  // without this split they only ever showed under Assets and the panel
  // stayed empty. Split by kind for display only: the backend totals are
  // untouched, so the overall total and net worth cannot change.
  const plainAssets = assets.filter((a) => (a.kind || '').toLowerCase() !== 'investment');
  const assetInvestments = assets.filter((a) => (a.kind || '').toLowerCase() === 'investment');
  const assetInvestmentsTotal = assetInvestments.reduce((s, a) => s + Number(a.current_value), 0);
  const displayAssetsTotal = nw ? Number(nw.assets) - assetInvestmentsTotal : 0;
  const displayInvestmentsTotal = nw ? Number(nw.investments) + assetInvestmentsTotal : 0;
  const investmentRows: InvestmentRow[] = [
    ...assetInvestments.map((a): InvestmentRow => ({ id: `asset-${a.id}`, rowKind: 'asset', asset: a })),
    ...investments.map((inv): InvestmentRow => ({ id: `inv-${inv.id}`, rowKind: 'investment', inv })),
  ];

  return (
    <div>
      <PageHeader title="Assets & Net Worth" subtitle="Everything you own, everything you owe — and the difference." />

      {loading ? <p className="text-sm text-[#6B6390]">Loading your balance sheet…</p> : (
        <>
          <div className="grid grid-cols-2 lg:grid-cols-3 gap-4 mb-6">
            <Card className="p-5 col-span-2 lg:col-span-1 !bg-gradient-to-br !from-violet-600 !to-violet-600 !border-0 text-white">
              <div className="text-xs uppercase tracking-wide font-semibold opacity-80">Net worth</div>
              <div className="text-3xl font-black mt-1">{nw ? inr(nw.net_worth) : '—'}</div>
              <div className="text-xs opacity-80 mt-1">Total assets minus liabilities</div>
            </Card>
            <Card className="p-5">
              <div className="text-xs uppercase tracking-wide text-[#6B6390] font-semibold">Assets + Investments</div>
              <div className="text-2xl font-black mt-1">{nw ? inr(displayAssetsTotal + displayInvestmentsTotal) : '—'}</div>
              <div className="text-xs text-[#6B6390] mt-1">{plainAssets.length} asset{plainAssets.length === 1 ? '' : 's'} · {investmentRows.length} investment{investmentRows.length === 1 ? '' : 's'}</div>
            </Card>
            <Card className="p-5">
              <div className="text-xs uppercase tracking-wide text-[#6B6390] font-semibold">Liabilities</div>
              <div className="text-2xl font-black mt-1 text-red-600">{nw ? inr(nw.liabilities) : '—'}</div>
              <div className="text-xs text-[#6B6390] mt-1">{liabilities.length} liabilit{liabilities.length === 1 ? 'y' : 'ies'}</div>
            </Card>
          </div>

          <div className="grid lg:grid-cols-3 gap-6">
            <ListCard title="Assets" items={plainAssets} emptyHint="Property, vehicles, deposits — anything of value you own."
              onAdd={() => { setForm('asset'); setKind('deposit'); resetForm(); }} addLabel="Add asset"
              render={(a: Asset) => (
                <>
                  <span className="w-9 h-9 rounded-xl bg-green-600/15 text-green-600 flex items-center justify-center shrink-0">
                    {(() => { const I = KIND_ICONS[a.kind] || Briefcase; return <I size={16} />; })()}
                  </span>
                  <div className="flex-1 min-w-0">
                    <div className="text-sm font-semibold truncate">{a.name}</div>
                    <div className="text-xs text-[#6B6390] capitalize">{a.kind}</div>
                  </div>
                  <span className="text-sm font-bold">{inr(a.current_value)}</span>
                  <button onClick={() => setDeleting({ kind: 'assets', id: a.id, name: a.name })} className="p-2 rounded-lg hover:bg-red-600/10 text-[#6B6390] hover:text-red-600" aria-label="Delete asset"><Trash2 size={15} /></button>
                </>
              )} />
            <ListCard title="Liabilities" items={liabilities} emptyHint="Loans, credit cards, mortgages — what you owe."
              onAdd={() => { setForm('liability'); setKind('loan'); resetForm(); }} addLabel="Add liability"
              render={(l: Liability) => (
                <>
                  <span className="w-9 h-9 rounded-xl bg-red-600/15 text-red-600 flex items-center justify-center shrink-0"><Landmark size={16} /></span>
                  <div className="flex-1 min-w-0">
                    <div className="text-sm font-semibold truncate">{l.name}</div>
                    <div className="text-xs text-[#6B6390] capitalize">{l.kind}{l.interest_rate ? ` · ${l.interest_rate}% p.a.` : ''}</div>
                  </div>
                  <span className="text-sm font-bold text-red-600">{inr(l.outstanding_amount)}</span>
                  <button onClick={() => setDeleting({ kind: 'liabilities', id: l.id, name: l.name })} className="p-2 rounded-lg hover:bg-red-600/10 text-[#6B6390] hover:text-red-600" aria-label="Delete liability"><Trash2 size={15} /></button>
                </>
              )} />
            <ListCard title="Investments" items={investmentRows} emptyHint="Stocks, mutual funds, FDs, gold — track what they are worth now."
              onAdd={() => { setForm('investment'); setKind('stock'); resetForm(); }} addLabel="Add investment"
              render={(row: InvestmentRow) => {
                if (row.rowKind === 'asset') {
                  const a = row.asset;
                  return (
                    <>
                      <span className="w-9 h-9 rounded-xl bg-violet-600/15 text-violet-600 flex items-center justify-center shrink-0"><TrendingUp size={16} /></span>
                      <div className="flex-1 min-w-0">
                        <div className="text-sm font-semibold truncate">{a.name}</div>
                        <div className="text-xs text-[#6B6390] capitalize">{a.kind}</div>
                      </div>
                      <div className="text-right">
                        <div className="text-sm font-bold">{inr(a.current_value)}</div>
                      </div>
                      <button onClick={() => setDeleting({ kind: 'assets', id: a.id, name: a.name })} className="p-2 rounded-lg hover:bg-red-600/10 text-[#6B6390] hover:text-red-600" aria-label="Delete investment"><Trash2 size={15} /></button>
                    </>
                  );
                }
                const inv = row.inv;
                const gain = Number(inv.gain) || 0;
                return (
                  <>
                    <span className="w-9 h-9 rounded-xl bg-violet-600/15 text-violet-600 flex items-center justify-center shrink-0"><TrendingUp size={16} /></span>
                    <div className="flex-1 min-w-0">
                      <div className="text-sm font-semibold truncate">{inv.name}</div>
                      <div className="text-xs text-[#6B6390] capitalize">{inv.asset_type.replace('_', ' ')} · invested {inr(inv.invested)}</div>
                    </div>
                    <div className="text-right">
                      <div className="text-sm font-bold">{inr(inv.current_value)}</div>
                      <div className={`text-xs font-semibold ${gain >= 0 ? 'text-green-600' : 'text-red-600'}`}>{gain >= 0 ? '+' : ''}{inr(gain)}</div>
                    </div>
                    <button onClick={() => setDeleting({ kind: 'investments', id: inv.id, name: inv.name })} className="p-2 rounded-lg hover:bg-red-600/10 text-[#6B6390] hover:text-red-600" aria-label="Delete investment"><Trash2 size={15} /></button>
                  </>
                );
              }} />
          </div>
        </>
      )}

      <Modal open={form !== null} onClose={() => setForm(null)}
        title={form === 'asset' ? 'Add asset' : form === 'liability' ? 'Add liability' : 'Add investment'}>
        <form onSubmit={submit} className="space-y-4">
          <div>
            <label className={labelCls}>Name</label>
            <input className={inputCls} value={name} onChange={(e) => setName(e.target.value)} placeholder={form === 'asset' ? 'e.g. Flat in Bengaluru' : form === 'liability' ? 'e.g. Home loan' : 'e.g. Nifty 50 index fund'} />
          </div>
          <div className="grid sm:grid-cols-2 gap-4">
            <div>
              <label className={labelCls}>{form === 'asset' ? 'Kind' : form === 'liability' ? 'Kind' : 'Type'}</label>
              <select className={inputCls} value={kind} onChange={(e) => setKind(e.target.value)}>
                {form === 'asset' && ['deposit', 'property', 'vehicle', 'investment', 'loan', 'other'].map((k) => <option key={k} value={k}>{k}</option>)}
                {form === 'liability' && ['loan', 'credit_card', 'mortgage', 'other'].map((k) => <option key={k} value={k}>{k.replace('_', ' ')}</option>)}
                {form === 'investment' && ['stock', 'mutual_fund', 'fd', 'gold', 'other'].map((k) => <option key={k} value={k}>{k.replace('_', ' ')}</option>)}
              </select>
            </div>
            <div>
              <label className={labelCls}>{form === 'liability' ? 'Outstanding amount (₹)' : form === 'investment' ? 'Current price / value (₹)' : 'Current value (₹)'}</label>
              <input type="number" min="0" step="0.01" className={inputCls} value={value} onChange={(e) => setValue(e.target.value)} placeholder="0.00" />
            </div>
          </div>
          <div className="grid sm:grid-cols-2 gap-4">
            <div>
              <label className={labelCls}>{form === 'liability' ? 'Interest rate % (optional)' : form === 'investment' ? 'Units (optional)' : 'Acquired date (optional)'}</label>
              {form === 'asset'
                ? <input type="date" className={inputCls} value={date} onChange={(e) => setDate(e.target.value)} />
                : <input type="number" min="0" step="0.01" className={inputCls} value={extra} onChange={(e) => setExtra(e.target.value)} placeholder="Optional" />}
            </div>
            <div>
              <label className={labelCls}>{form === 'asset' ? 'Notes (optional)' : 'Date (optional)'}</label>
              {form === 'asset'
                ? <input className={inputCls} value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="Optional" />
                : <input type="date" className={inputCls} value={date} onChange={(e) => setDate(e.target.value)} />}
            </div>
          </div>
          {error && <div className="px-4 py-3 rounded-xl bg-red-600/10 border border-red-600/30 text-red-600 dark:text-red-300 text-sm">{error}</div>}
          {borrowPrompt && (
            <div className="px-4 py-4 rounded-2xl bg-amber-500/10 border border-amber-500/40 text-sm">
              <p className="font-bold text-amber-800 dark:text-amber-200">Not enough cash in hand</p>
              <p className="text-[#24143D] dark:text-[#F5F3FF] mt-1">
                {borrowPrompt.message || `You have ${inr(parseFloat(borrowPrompt.cash_in_hand) || 0)} cash in hand but this costs ${inr(parseFloat(borrowPrompt.amount) || 0)}.`}
                {' '}Borrow {inr(parseFloat(borrowPrompt.shortfall) || 0)} to cover the shortfall and save it anyway?
              </p>
              <p className="text-xs text-[#6B6390] dark:text-[#C4B5FD] mt-1">
                Borrowing creates a liability of {inr(parseFloat(borrowPrompt.shortfall) || 0)} — nothing is borrowed unless you press “Borrow &amp; save”.
              </p>
              <div className="flex flex-wrap gap-2 mt-3">
                <button type="button" onClick={() => submit(undefined, true)} disabled={busy} className={btnPrimary}>
                  {busy && <Loader2 size={16} className="animate-spin" />} Borrow {inr(parseFloat(borrowPrompt.shortfall) || 0)} &amp; save
                </button>
                <button type="button" onClick={() => setBorrowPrompt(null)} disabled={busy} className={btnGhost}>No, don't save it</button>
              </div>
            </div>
          )}
          <div className="flex justify-end gap-2">
            <button type="button" className={btnGhost} onClick={() => setForm(null)}>Cancel</button>
            <button type="submit" disabled={busy} className={btnPrimary}>{busy && <Loader2 size={16} className="animate-spin" />} Save</button>
          </div>
        </form>
      </Modal>
      <ConfirmDialog open={!!deleting} onClose={() => setDeleting(null)} onConfirm={doDelete}
        title="Delete this entry?"
        message={`“${deleting?.name || ''}” will be removed from your balance sheet. This cannot be undone.`} />
    </div>
  );
}

function AddBtn({ label, onClick }: { label: string; onClick: () => void }) {
  return <button onClick={onClick} className={btnPrimary + ' !px-3.5 !py-2 !text-xs'}><Plus size={14} /> {label}</button>;
}
function ListCard<T extends { id: string }>({ title, items, emptyHint, onAdd, addLabel, render }: {
  title: string; items: T[]; emptyHint: string; onAdd: () => void; addLabel: string; render: (item: T) => React.ReactNode;
}) {
  return (
    <Card className="p-5">
      <div className="flex items-center justify-between mb-3">
        <h2 className="font-bold">{title}</h2>
        <AddBtn label={addLabel} onClick={onAdd} />
      </div>
      {items.length === 0 ? (
        <EmptyState icon={<Landmark size={22} />} title={`No ${title.toLowerCase()} yet`} hint={emptyHint} />
      ) : (
        <ul className="divide-y divide-[#E9E4F5] dark:divide-[#3B2A5E]">
          {items.map((it) => (
            <li key={it.id} className="flex items-center gap-3 py-3">{render(it)}</li>
          ))}
        </ul>
      )}
    </Card>
  );
}
