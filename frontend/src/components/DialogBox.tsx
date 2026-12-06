import { useEffect, useState } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import { Sparkles, Loader2, Check, AlertTriangle, Wand2, Send, X } from 'lucide-react';
import { api, inr, todayISO, type Category, type ParseResult } from '../lib/api';
import { useApp } from '../context/AppContext';
import { Modal, btnPrimary, btnGhost, inputCls, labelCls, showToast } from './ui';

interface Props {
  open: boolean;
  onClose: () => void;
  onSaved?: () => void;
  /** When embedded inline on the Dashboard (not as a modal) */
  inline?: boolean;
}

/** One entry to confirm — one draft per item the parser found. A single
 *  sentence gives one draft; a multi-item message gives one per entry
 *  ("spent 500 on groceries and 1000 on fuel" → two drafts). Each draft
 *  is editable on its own and saved on its own, so one bad entry never
 *  blocks or loses the good ones. */
interface ItemDraft {
  key: number;
  type: 'income' | 'expense' | 'transfer' | '';
  amount: string;
  date: string;
  categoryName: string;
  categoryKind: string | null;
  categoryId: string;
  payee: string;
  recordKind: 'transaction' | 'asset' | 'liability' | 'transfer';
  assetName: string;
  assetKind: string;
  liabilityName: string;
  liabilityKind: string;
  memberId: string;
  quantity: string;
  quantityUnit: string;
  confidence: 'high' | 'medium' | 'low';
  needsConfirmation: boolean;
  reasons: string[];
  error: string | null;
}

/** Short label for a draft, used in list headers and save summaries. */
function draftLabel(d: ItemDraft): string {
  if (d.recordKind === 'asset') return d.assetName || 'Asset';
  if (d.recordKind === 'liability') return d.liabilityName || 'Loan';
  if (d.recordKind === 'transfer') return 'Transfer';
  return d.categoryName || d.payee || (d.type ? d.type : 'Entry');
}

/** "3 ×" / "5 kg" / "" — how a quantity reads next to its item. */
function qtyPrefix(d: ItemDraft): string {
  if (!d.quantity) return '';
  const q = parseFloat(d.quantity);
  if (Number.isNaN(q)) return '';
  const shown = Number.isInteger(q) ? String(q) : String(q);
  return d.quantityUnit ? `${shown} ${d.quantityUnit} ` : `${shown} × `;
}

const KIND_BADGE: Record<ItemDraft['recordKind'], (d: ItemDraft) => string> = {
  asset: (d) => `Asset · ${d.assetKind}`,
  liability: (d) => `Liability · ${d.liabilityKind}`,
  transfer: () => 'Transfer',
  transaction: (d) => (d.type ? d.type : 'Choose type'),
};

export default function DialogBox({ open, onClose, onSaved, inline }: Props) {
  const { workspace } = useApp();
  const members = workspace?.members || [];
  const [text, setText] = useState('');
  const [parsing, setParsing] = useState(false);
  const [drafts, setDrafts] = useState<ItemDraft[]>([]);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [categories, setCategories] = useState<Category[]>([]);
  // A spend that costs more than the cash in hand is never saved as-is
  // and never borrows on its own: this prompt asks the user, in plain
  // words, whether to borrow exactly the shortfall and save it.
  const [borrowPrompt, setBorrowPrompt] = useState<{
    draft: ItemDraft; detail: any; multi: boolean;
  } | null>(null);

  useEffect(() => {
    if (open || inline) {
      api.get<Category[]>('/categories').then(setCategories).catch(() => {});
    }
  }, [open, inline]);

  const reset = () => {
    setText(''); setDrafts([]); setError(null); setBorrowPrompt(null);
  };

  const handleClose = () => { reset(); onClose(); };

  const draftFromParse = (r: ParseResult, key: number): ItemDraft => {
    const categoryName = r.category_name || '';
    const match = categories.find((c) => c.name.toLowerCase() === categoryName.toLowerCase());
    return {
      key,
      // No silent default: if the parser could not tell the direction,
      // the type stays unchosen and the user must pick before saving.
      type: r.type || '',
      amount: r.amount || '',
      date: r.date || todayISO(),
      categoryName,
      categoryKind: r.category_kind || null,
      categoryId: match ? match.id : '',
      payee: r.payee || '',
      recordKind: r.record_kind || 'transaction',
      assetName: r.asset_name || '',
      assetKind: r.asset_kind || 'other',
      liabilityName: r.liability_name || '',
      liabilityKind: r.liability_kind || 'loan',
      memberId: r.member_id || '',
      quantity: r.quantity || '',
      quantityUnit: r.quantity_unit || '',
      confidence: r.confidence || 'low',
      needsConfirmation: r.needs_confirmation,
      reasons: r.reasons || [],
      error: null,
    };
  };

  const patchDraft = (key: number, patch: Partial<ItemDraft>) => {
    setDrafts((prev) => prev.map((d) => {
      if (d.key !== key) return d;
      const next = { ...d, ...patch, error: patch.error !== undefined ? patch.error : d.error };
      // The parser sometimes guesses a category before knowing the
      // direction ("swiggy 200" -> Food & Dining, direction unknown). If
      // the user now picks the other kind, that guessed category no longer
      // fits — clear it instead of saving it under the wrong kind.
      if (patch.type && d.categoryKind && d.categoryKind !== patch.type) {
        next.categoryName = '';
        next.categoryId = '';
      }
      return next;
    }));
  };

  const parse = async () => {
    const t = text.trim();
    if (!t) { setError('Type something first — for example "I spent ₹500 on groceries".'); return; }
    setParsing(true); setError(null); setDrafts([]);
    try {
      const r = await api.post<ParseResult>('/transactions/parse', { text: t });
      const items = r.items && r.items.length > 0 ? r.items : [r];
      setDrafts(items.map((it, i) => draftFromParse(it, i)));
    } catch (e: any) {
      setError(e?.message || 'Could not understand that. Try again with an amount and what it was for.');
    } finally {
      setParsing(false);
    }
  };

  /** Save one draft to its endpoint. Throws a plain-words Error when the
   *  draft is not ready or the save fails — the caller reports exactly
   *  which entry that was. `borrowShortfall` is only ever true after the
   *  user explicitly agreed to borrow the shortfall in the prompt. */
  const saveDraft = async (d: ItemDraft, multi: boolean, borrowShortfall = false) => {
    const amt = parseFloat(d.amount);
    if (!amt || amt <= 0) throw new Error('enter an amount greater than zero');
    const qty = d.quantity ? parseFloat(d.quantity) : undefined;
    const qtyUnit = d.quantity && d.quantityUnit ? d.quantityUnit.trim() : undefined;
    if (d.recordKind === 'asset') {
      await api.post('/assets', {
        name: d.assetName.trim() || 'Asset', kind: d.assetKind,
        current_value: amt, acquired_date: d.date,
        quantity: qty, quantity_unit: qtyUnit,
        borrow_shortfall: borrowShortfall || undefined,
        notes: text.trim() ? `From dialog box: ${text.trim()}` : undefined,
      });
    } else if (d.recordKind === 'liability') {
      await api.post('/liabilities', {
        name: d.liabilityName.trim() || 'Loan', kind: d.liabilityKind,
        outstanding_amount: amt,
        notes: text.trim() ? `Taken on ${d.date}. From dialog box: ${text.trim()}` : `Taken on ${d.date}.`,
      });
    } else if (d.recordKind === 'transfer') {
      await api.post('/transactions', {
        type: 'transfer', amount: amt, date: d.date,
        member_id: d.memberId || undefined,
        description: text.trim() || 'Transfer',
        raw_text: text.trim(), source: 'dialog',
      });
    } else {
      // Plain transaction: the user must have chosen income or expense.
      if (!d.type || d.type === 'transfer') {
        throw new Error('choose whether it is income or expense before saving');
      }
      await api.post('/transactions', {
        type: d.type, amount: amt, date: d.date,
        category_id: d.categoryId || undefined,
        category_name: !d.categoryId && d.categoryName ? d.categoryName : undefined,
        member_id: d.memberId || undefined,
        // One message, several entries: each row gets its own name, not
        // the whole sentence (a single entry keeps the sentence, as today).
        description: multi ? (d.categoryName || d.payee || d.type) : (text.trim() || d.payee || d.categoryName),
        merchant: d.payee || undefined,
        quantity: qty, quantity_unit: qtyUnit,
        borrow_shortfall: d.type === 'expense' && borrowShortfall ? true : undefined,
        raw_text: text.trim(),
        source: 'dialog',
      });
    }
  };

  /** Borrow the shortfall and save the entry the prompt is about. The
   *  borrow is created by the server for exactly the shortfall — never
   *  more — and only because the user pressed this button. */
  const borrowAndSave = async () => {
    if (!borrowPrompt) return;
    const { draft, multi } = borrowPrompt;
    setSaving(true);
    try {
      await saveDraft(draft, multi, true);
    } catch (e: any) {
      setBorrowPrompt(null);
      setError(e?.message || 'Could not save. Please try again.');
      setSaving(false);
      return;
    }
    const amt = parseFloat(draft.amount);
    const short = borrowPrompt.detail?.shortfall;
    showToast(`Borrowed ${short !== undefined ? inr(parseFloat(short) || 0) : 'the shortfall'} to cover it — ${draftLabel(draft)} ${inr(amt)} saved to your universe.`);
    setBorrowPrompt(null);
    setSaving(false);
    if (multi) {
      setDrafts((prev) => prev.filter((d) => d.key !== draft.key));
      onSaved?.();
      return;
    }
    reset();
    onSaved?.();
    if (!inline) onClose();
  };

  const confirm = async () => {
    if (drafts.length === 0) return;
    setSaving(true); setError(null);
    try {
      if (drafts.length === 1) {
        // Single entry — exactly as before: one save, one toast.
        const d = drafts[0];
        try {
          await saveDraft(d, false);
        } catch (e: any) {
          // Not enough cash in hand: ask to borrow the shortfall
          // instead of saving an expense the user cannot pay for.
          if (e?.detail?.code === 'not_enough_cash') {
            setBorrowPrompt({ draft: d, detail: e.detail, multi: false });
            return;
          }
          setError(e?.message
            ? (e.message === 'choose whether it is income or expense before saving'
              ? 'Please choose whether this is income or expense before saving.'
              : e.message === 'enter an amount greater than zero'
                ? 'Enter a valid amount greater than zero.'
                : e.message)
            : 'Could not save. Please try again.');
          return;
        }
        const amt = parseFloat(d.amount);
        if (d.recordKind === 'asset') showToast(`Asset ${d.assetName || ''} worth ${inr(amt)} added to your universe.`);
        else if (d.recordKind === 'liability') showToast(`Liability ${d.liabilityName || ''} of ${inr(amt)} added to your universe.`);
        else if (d.recordKind === 'transfer') showToast(`Transfer of ${inr(amt)} saved to your universe.`);
        else showToast(`${d.type === 'income' ? 'Income' : 'Expense'} of ${inr(amt)} saved to your universe.`);
        reset();
        onSaved?.();
        if (!inline) onClose();
        return;
      }
      // Several entries: save them one by one. A failed entry never
      // loses the successful ones — they stay saved, the failed one
      // stays on screen with its reason, named plainly.
      const failed: { draft: ItemDraft; reason: string }[] = [];
      let saved = 0;
      let borrowCandidate: { draft: ItemDraft; detail: any } | null = null;
      for (const d of drafts) {
        try {
          await saveDraft(d, true);
          saved += 1;
        } catch (e: any) {
          if (e?.detail?.code === 'not_enough_cash' && !borrowCandidate) {
            borrowCandidate = { draft: d, detail: e.detail };
          }
          failed.push({ draft: d, reason: e?.message || 'Could not save. Please try again.' });
        }
      }
      if (failed.length === 0) {
        showToast(`Saved ${saved} entries to your universe.`);
        reset();
        onSaved?.();
        if (!inline) onClose();
        return;
      }
      setDrafts((prev) => prev
        .filter((d) => failed.some((f) => f.draft.key === d.key))
        .map((d) => ({ ...d, error: failed.find((f) => f.draft.key === d.key)?.reason || 'Could not save.' })));
      onSaved?.();
      if (borrowCandidate) {
        setBorrowPrompt({ draft: borrowCandidate.draft, detail: borrowCandidate.detail, multi: true });
      }
      setError(
        `Saved ${saved} of ${drafts.length} entries. ` +
        failed.map((f) => `“${draftLabel(f.draft)} ${f.draft.amount ? inr(parseFloat(f.draft.amount) || 0) : ''}” could not be saved (${f.reason})`).join(' ') +
        ' The saved ones are in your history — fix the failed one and confirm again.');
    } finally {
      setSaving(false);
    }
  };

  const onKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) { e.preventDefault(); parse(); }
  };

  const removeDraft = (key: number) => {
    setDrafts((prev) => prev.filter((d) => d.key !== key));
  };

  const body = (
    <div>
      <div className="relative">
        <textarea
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={onKeyDown}
          rows={3}
          placeholder="Tell ORION… e.g. “I received ₹50,000 as salary” or “Paid ₹1,200 for electricity bill yesterday”"
          className={`${inputCls} pr-12 resize-none text-base`}
        />
        <Sparkles size={20} className="absolute right-3.5 top-3.5 text-violet-400" />
      </div>
      <div className="flex flex-wrap items-center gap-2 mt-3">
        <button onClick={parse} disabled={parsing || !text.trim()} className={btnPrimary}>
          {parsing ? <Loader2 size={16} className="animate-spin" /> : <Wand2 size={16} />}
          {parsing ? 'Understanding…' : 'Understand it'}
        </button>
        <span className="text-xs text-[#6B6390]">Tip: press Ctrl+Enter to parse. Nothing is saved until you confirm.</span>
      </div>
      <div className="flex flex-wrap gap-1.5 mt-3">
        {['I received ₹50,000 as salary', 'Spent ₹850 on groceries at the supermarket', 'Paid ₹1,500 electricity bill', 'Bought a car worth 1 lakh'].map((ex) => (
          <button key={ex} onClick={() => setText(ex)}
            className="text-xs px-2.5 py-1.5 rounded-full border border-violet-400/60 dark:border-violet-600/30 bg-violet-200/80 dark:bg-transparent text-violet-800 dark:text-violet-300 hover:bg-violet-300/80 dark:hover:bg-violet-600/10 text-left font-medium">
            {ex}
          </button>
        ))}
      </div>

      {error && (
        <div className="mt-4 px-4 py-3 rounded-xl bg-red-600/10 border border-red-600/30 text-red-600 dark:text-red-300 text-sm flex gap-2">
          <AlertTriangle size={17} className="shrink-0 mt-0.5" /> <span>{error}</span>
        </div>
      )}

      {borrowPrompt && (
        <div className="mt-4 px-4 py-4 rounded-2xl bg-amber-500/10 border border-amber-500/40 text-sm">
          <div className="flex gap-2 items-start">
            <AlertTriangle size={17} className="shrink-0 mt-0.5 text-amber-600 dark:text-amber-300" />
            <div className="flex-1">
              <p className="font-bold text-amber-800 dark:text-amber-200">Not enough cash in hand</p>
              <p className="text-[#24143D] dark:text-[#F5F3FF] mt-1">
                {borrowPrompt.detail?.message
                  || `You have ${inr(parseFloat(borrowPrompt.detail?.cash_in_hand) || 0)} cash in hand but “${draftLabel(borrowPrompt.draft)}” costs ${inr(parseFloat(borrowPrompt.draft.amount) || 0)}.`}
                {' '}Borrow {inr(parseFloat(borrowPrompt.detail?.shortfall) || 0)} to cover the shortfall and save it anyway?
              </p>
              <p className="text-xs text-[#6B6390] dark:text-[#C4B5FD] mt-1">
                Borrowing creates a liability of {inr(parseFloat(borrowPrompt.detail?.shortfall) || 0)} — nothing is borrowed unless you press “Borrow &amp; save”.
              </p>
              <div className="flex flex-wrap gap-2 mt-3">
                <button onClick={borrowAndSave} disabled={saving} className={btnPrimary}>
                  {saving ? <Loader2 size={16} className="animate-spin" /> : <Check size={16} />}
                  Borrow {inr(parseFloat(borrowPrompt.detail?.shortfall) || 0)} &amp; save
                </button>
                <button onClick={() => setBorrowPrompt(null)} disabled={saving} className={btnGhost}>
                  No, don't save it
                </button>
              </div>
            </div>
          </div>
        </div>
      )}

      <AnimatePresence>
        {drafts.length > 0 && (
          <motion.div initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }}
            className="mt-5 rounded-2xl border border-[#E9E4F5] dark:border-[#3B2A5E] bg-gradient-to-br from-violet-600/10 via-violet-600/5 to-violet-600/10 p-4 sm:p-5">
            {drafts.length === 1 ? (
              <SingleResult
                d={drafts[0]}
                categories={categories}
                members={members}
                saving={saving}
                onPatch={(p) => patchDraft(drafts[0].key, p)}
                onDiscard={() => setDrafts([])}
                onConfirm={confirm}
              />
            ) : (
              <MultiResult
                drafts={drafts}
                categories={categories}
                members={members}
                saving={saving}
                onPatch={patchDraft}
                onRemove={removeDraft}
                onDiscard={() => setDrafts([])}
                onConfirm={confirm}
              />
            )}
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );

  if (inline) {
    return (
      <div className="rounded-3xl orion-panel glow-border backdrop-blur p-5 sm:p-6 glow-card relative overflow-hidden">
        <div className="absolute -top-20 -right-20 w-56 h-56 rounded-full bg-gradient-to-br from-violet-600/30 to-violet-400/20 blur-3xl pointer-events-none" />
        <div className="relative">
          <div className="flex items-center gap-2 mb-1">
            <Sparkles size={20} className="text-violet-600" />
            <h2 className="text-lg font-bold text-[#24143D] dark:text-[#F5F3FF]">Tell ORION…</h2>
          </div>
          <p className="text-sm text-[#6B6390] dark:text-[#C4B5FD] mb-4">Just say it in plain words — ORION figures out the type, amount, category and date. You confirm before anything is saved.</p>
          {body}
        </div>
      </div>
    );
  }

  return (
    <Modal open={open} onClose={handleClose} title="Tell ORION…" wide>
      <p className="text-sm text-[#6B6390] dark:text-[#C4B5FD] -mt-2 mb-4">Just say it in plain words — ORION figures out the type, amount, category and date. You confirm before anything is saved.</p>
      {body}
      <div className="hidden"><Send size={1} /></div>
    </Modal>
  );
}

function ConfidenceBadge({ confidence }: { confidence: ItemDraft['confidence'] }) {
  return (
    <span className={`text-xs font-bold px-2.5 py-1 rounded-full ${
      confidence === 'high' ? 'bg-green-600/15 text-green-700 dark:text-green-300'
      : confidence === 'medium' ? 'bg-amber-500/15 text-amber-600 dark:text-amber-300'
      : 'bg-red-600/15 text-red-600 dark:text-red-300'}`}>
      {confidence.toUpperCase()} confidence
    </span>
  );
}

function ReasonsList({ reasons }: { reasons: string[] }) {
  if (!reasons?.length) return null;
  return (
    <ul className="mt-3 space-y-1">
      {reasons.map((r, i) => (
        <li key={i} className="text-sm text-[#24143D] dark:text-[#C4B5FD] flex gap-2">
          <span className="text-violet-600">✦</span> {r}
        </li>
      ))}
    </ul>
  );
}

function NotSureBanner() {
  return (
    <div className="mt-3 px-3.5 py-2.5 rounded-xl bg-amber-500/10 border border-amber-500/30 text-amber-700 dark:text-amber-300 text-sm flex gap-2">
      <AlertTriangle size={16} className="shrink-0 mt-0.5" />
      <span>ORION is not fully sure about this one — please check the fields below and correct anything before confirming.</span>
    </div>
  );
}

function KindBanner({ d }: { d: ItemDraft }) {
  if (d.recordKind === 'transaction') return null;
  return (
    <div className="mt-4 px-4 py-3 rounded-xl bg-violet-600/10 border border-violet-600/30 text-violet-800 dark:text-violet-300 text-sm font-semibold">
      {d.recordKind === 'asset' && `This will be saved as an Asset — ${d.assetName || 'Asset'} worth ${d.amount ? inr(parseFloat(d.amount) || 0) : ''} (not an expense).`}
      {d.recordKind === 'liability' && `This will be saved as a Liability — ${d.liabilityName || 'Loan'} of ${d.amount ? inr(parseFloat(d.amount) || 0) : ''} (not an expense).`}
      {d.recordKind === 'transfer' && `This will be saved as a Transfer — ${d.amount ? inr(parseFloat(d.amount) || 0) : ''} moved between your own places.`}
    </div>
  );
}

/** The editable fields for one draft, by record kind. Shared by the
 *  single-entry panel and every card of the multi-entry list. The
 *  quantity fields appear only when the draft has a quantity, so a
 *  plain entry looks exactly as it did before. */
function DraftFields({ d, categories, members, onPatch }: {
  d: ItemDraft;
  categories: Category[];
  members: { id: string; name: string | null; relation: string | null }[];
  onPatch: (p: Partial<ItemDraft>) => void;
}) {
  const quantityFields = d.quantity ? (
    <>
      <div>
        <label className={labelCls}>Quantity</label>
        <input type="number" min="0" step="any" value={d.quantity}
          onChange={(e) => onPatch({ quantity: e.target.value })} className={inputCls} placeholder="e.g. 3" />
      </div>
      <div>
        <label className={labelCls}>Unit</label>
        <input value={d.quantityUnit} onChange={(e) => onPatch({ quantityUnit: e.target.value })}
          className={inputCls} placeholder="kg, shares, tickets…" />
      </div>
    </>
  ) : null;

  if (d.recordKind === 'asset') {
    return (
      <div className="grid sm:grid-cols-2 gap-3 mt-4">
        <div>
          <label className={labelCls}>Asset name</label>
          <input value={d.assetName} onChange={(e) => onPatch({ assetName: e.target.value })} className={inputCls} placeholder="e.g. Car" />
        </div>
        <div>
          <label className={labelCls}>Value (₹)</label>
          <input type="number" min="0" step="0.01" value={d.amount} onChange={(e) => onPatch({ amount: e.target.value })} className={inputCls} placeholder="0.00" />
        </div>
        <div>
          <label className={labelCls}>Bought on</label>
          <input type="date" value={d.date} onChange={(e) => onPatch({ date: e.target.value })} className={inputCls} />
        </div>
        <div>
          <label className={labelCls}>Kind</label>
          <select value={d.assetKind} onChange={(e) => onPatch({ assetKind: e.target.value })} className={inputCls}>
            <option value="vehicle">Vehicle</option>
            <option value="property">Property</option>
            <option value="investment">Investment</option>
            <option value="loan">Money lent</option>
            <option value="other">Other</option>
          </select>
        </div>
        {quantityFields}
      </div>
    );
  }
  if (d.recordKind === 'liability') {
    return (
      <div className="grid sm:grid-cols-2 gap-3 mt-4">
        <div>
          <label className={labelCls}>Liability name</label>
          <input value={d.liabilityName} onChange={(e) => onPatch({ liabilityName: e.target.value })} className={inputCls} placeholder="e.g. Home loan" />
        </div>
        <div>
          <label className={labelCls}>Amount owed (₹)</label>
          <input type="number" min="0" step="0.01" value={d.amount} onChange={(e) => onPatch({ amount: e.target.value })} className={inputCls} placeholder="0.00" />
        </div>
        <div>
          <label className={labelCls}>Taken on</label>
          <input type="date" value={d.date} onChange={(e) => onPatch({ date: e.target.value })} className={inputCls} />
        </div>
        <div>
          <label className={labelCls}>Kind</label>
          <select value={d.liabilityKind} onChange={(e) => onPatch({ liabilityKind: e.target.value })} className={inputCls}>
            <option value="loan">Loan</option>
            <option value="mortgage">Mortgage / home loan</option>
            <option value="credit_card">Credit card</option>
            <option value="other">Other</option>
          </select>
        </div>
      </div>
    );
  }
  if (d.recordKind === 'transfer') {
    return (
      <div className="grid sm:grid-cols-2 gap-3 mt-4">
        <div>
          <label className={labelCls}>Type</label>
          <input value="Transfer" disabled className={inputCls} />
        </div>
        <div>
          <label className={labelCls}>Amount (₹)</label>
          <input type="number" min="0" step="0.01" value={d.amount} onChange={(e) => onPatch({ amount: e.target.value })} className={inputCls} placeholder="0.00" />
        </div>
        <div>
          <label className={labelCls}>Date</label>
          <input type="date" value={d.date} onChange={(e) => onPatch({ date: e.target.value })} className={inputCls} />
        </div>
        <div>
          <label className={labelCls}>Payee / Merchant</label>
          <input value={d.payee} onChange={(e) => onPatch({ payee: e.target.value })} className={inputCls} placeholder="Who was it with?" />
        </div>
      </div>
    );
  }
  return (
    <div className="grid sm:grid-cols-2 gap-3 mt-4">
      <div>
        <label className={labelCls}>Type</label>
        <select value={d.type} onChange={(e) => onPatch({ type: e.target.value as ItemDraft['type'] })} className={inputCls}>
          {!d.type && <option value="">— Choose income or expense —</option>}
          <option value="expense">Expense</option>
          <option value="income">Income</option>
        </select>
      </div>
      <div>
        <label className={labelCls}>Amount (₹)</label>
        <input type="number" min="0" step="0.01" value={d.amount} onChange={(e) => onPatch({ amount: e.target.value })} className={inputCls} placeholder="0.00" />
      </div>
      <div>
        <label className={labelCls}>Date</label>
        <input type="date" value={d.date} onChange={(e) => onPatch({ date: e.target.value })} className={inputCls} />
      </div>
      <div>
        <label className={labelCls}>Payee / Merchant</label>
        <input value={d.payee} onChange={(e) => onPatch({ payee: e.target.value })} className={inputCls} placeholder="Who was it with?" />
      </div>
      <div>
        <label className={labelCls}>Category</label>
        <input value={d.categoryName} onChange={(e) => onPatch({ categoryName: e.target.value, categoryId: '' })}
          list={`orion-categories-${d.key}`} className={inputCls} placeholder="e.g. Salary, Groceries" />
        <datalist id={`orion-categories-${d.key}`}>
          {categories.filter((c) => c.kind === d.type).map((c) => <option key={c.id} value={c.name} />)}
        </datalist>
      </div>
      {members.length > 1 && (
        <div>
          <label className={labelCls}>Who is this for?</label>
          <select value={d.memberId} onChange={(e) => onPatch({ memberId: e.target.value })} className={inputCls}>
            <option value="">— Shared / not assigned —</option>
            {members.map((m) => (
              <option key={m.id} value={m.id}>
                {m.name}{m.relation ? ` (${m.relation})` : ''}
              </option>
            ))}
          </select>
        </div>
      )}
      {quantityFields}
    </div>
  );
}

/** One entry — the panel as it has always looked. */
function SingleResult({ d, categories, members, saving, onPatch, onDiscard, onConfirm }: {
  d: ItemDraft;
  categories: Category[];
  members: { id: string; name: string | null; relation: string | null }[];
  saving: boolean;
  onPatch: (p: Partial<ItemDraft>) => void;
  onDiscard: () => void;
  onConfirm: () => void;
}) {
  return (
    <div>
      <div className="flex items-center justify-between gap-2 flex-wrap">
        <h3 className="font-bold text-[#24143D] dark:text-[#F5F3FF] flex items-center gap-2">
          <Sparkles size={17} className="text-violet-600" /> Here is what ORION understood
        </h3>
        <ConfidenceBadge confidence={d.confidence} />
      </div>
      {d.quantity && (
        <div className="mt-2 text-sm text-[#24143D] dark:text-[#C4B5FD]">
          Quantity: <span className="font-bold">{qtyPrefix(d).trim() || d.quantity}</span>
        </div>
      )}
      {d.needsConfirmation && <NotSureBanner />}
      <ReasonsList reasons={d.reasons} />
      <KindBanner d={d} />
      <DraftFields d={d} categories={categories} members={members} onPatch={onPatch} />
      <div className="flex flex-wrap justify-end gap-2 mt-5">
        <button className={btnGhost} onClick={onDiscard}>Discard</button>
        <button onClick={onConfirm} disabled={saving} className={btnPrimary}>
          {saving ? <Loader2 size={16} className="animate-spin" /> : <Check size={16} />}
          {saving ? 'Saving…'
            : d.recordKind === 'asset' ? `Confirm & save asset ${d.amount ? inr(parseFloat(d.amount) || 0) : ''}`
            : d.recordKind === 'liability' ? `Confirm & save liability ${d.amount ? inr(parseFloat(d.amount) || 0) : ''}`
            : d.recordKind === 'transfer' ? `Confirm & save transfer ${d.amount ? inr(parseFloat(d.amount) || 0) : ''}`
            : `Confirm & save ${d.amount ? inr(parseFloat(d.amount) || 0) : ''}`}
        </button>
      </div>
    </div>
  );
}

/** Several entries — one card per entry, each editable on its own, one
 *  confirm button that saves them all. */
function MultiResult({ drafts, categories, members, saving, onPatch, onRemove, onDiscard, onConfirm }: {
  drafts: ItemDraft[];
  categories: Category[];
  members: { id: string; name: string | null; relation: string | null }[];
  saving: boolean;
  onPatch: (key: number, p: Partial<ItemDraft>) => void;
  onRemove: (key: number) => void;
  onDiscard: () => void;
  onConfirm: () => void;
}) {
  return (
    <div>
      <div className="flex items-center justify-between gap-2 flex-wrap">
        <h3 className="font-bold text-[#24143D] dark:text-[#F5F3FF] flex items-center gap-2">
          <Sparkles size={17} className="text-violet-600" /> ORION understood {drafts.length} entries
        </h3>
        <span className="text-xs font-bold px-2.5 py-1 rounded-full bg-violet-600/15 text-violet-700 dark:text-violet-300">
          {drafts.length} to confirm
        </span>
      </div>
      <p className="text-sm text-[#6B6390] dark:text-[#C4B5FD] mt-2">
        Check each one — fix anything, remove any that is wrong — then confirm once to save them all.
      </p>
      <div className="space-y-4 mt-4">
        {drafts.map((d, i) => (
          <div key={d.key} className="rounded-xl border border-[#E9E4F5] dark:border-[#3B2A5E] bg-white/60 dark:bg-white/5 p-4">
            <div className="flex items-start justify-between gap-2">
              <div className="min-w-0">
                <div className="font-bold text-[#24143D] dark:text-[#F5F3FF] truncate">
                  <span className="text-[#6B6390] dark:text-[#C4B5FD] font-semibold mr-1.5">{i + 1}.</span>
                  {qtyPrefix(d)}{draftLabel(d)} — {d.amount ? inr(parseFloat(d.amount) || 0) : '—'}
                </div>
                <div className="text-xs text-[#6B6390] dark:text-[#C4B5FD] mt-0.5">
                  {KIND_BADGE[d.recordKind](d)}
                  {d.date ? ` · ${d.date}` : ''}
                  {d.categoryName && d.recordKind === 'transaction' ? ` · ${d.categoryName}` : ''}
                </div>
              </div>
              <div className="flex items-center gap-1.5 shrink-0">
                <ConfidenceBadge confidence={d.confidence} />
                <button onClick={() => onRemove(d.key)} title="Remove this entry"
                  aria-label={`Remove ${draftLabel(d)}`}
                  className="p-1.5 rounded-lg hover:bg-red-600/10 text-[#6B6390] hover:text-red-600">
                  <X size={16} />
                </button>
              </div>
            </div>
            {d.needsConfirmation && <NotSureBanner />}
            {d.error && (
              <div className="mt-3 px-3.5 py-2.5 rounded-xl bg-red-600/10 border border-red-600/30 text-red-600 dark:text-red-300 text-sm flex gap-2">
                <AlertTriangle size={16} className="shrink-0 mt-0.5" />
                <span>Could not save this one: {d.error}</span>
              </div>
            )}
            <ReasonsList reasons={d.reasons} />
            <KindBanner d={d} />
            <DraftFields d={d} categories={categories} members={members} onPatch={(p) => onPatch(d.key, p)} />
          </div>
        ))}
      </div>
      <div className="flex flex-wrap justify-end gap-2 mt-5">
        <button className={btnGhost} onClick={onDiscard}>Discard all</button>
        <button onClick={onConfirm} disabled={saving} className={btnPrimary}>
          {saving ? <Loader2 size={16} className="animate-spin" /> : <Check size={16} />}
          {saving ? 'Saving…' : `Confirm & save ${drafts.length} entries`}
        </button>
      </div>
    </div>
  );
}
