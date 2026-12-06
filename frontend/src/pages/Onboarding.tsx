import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { motion } from 'framer-motion';
import {
  Loader2, Home, Users, Building2, Sparkles, ArrowLeft, ArrowRight,
  Minus, Plus, Check, Percent,
} from 'lucide-react';
import { api } from '../lib/api';
import { useApp } from '../context/AppContext';
import { btnPrimary, btnGhost, inputCls, labelCls } from '../components/ui';
import OrionLogo from '../components/OrionLogo';

const TYPES = [
  { id: 'personal', label: 'Personal', desc: 'Just for you', icon: Home },
  { id: 'joint', label: 'Joint', desc: 'Shared with family', icon: Users },
  { id: 'business', label: 'Business', desc: 'A company or shop', icon: Building2 },
  { id: 'custom', label: 'Custom', desc: 'Something else', icon: Sparkles },
];

interface MemberDraft {
  name: string;
  relation: string;
  role: string;
  equity: string;
}

const blankMember = (name = '', relation = ''): MemberDraft => ({ name, relation, role: 'member', equity: '' });

export default function Onboarding() {
  const [step, setStep] = useState(1);
  const [name, setName] = useState('');
  const [type, setType] = useState('personal');
  const [description, setDescription] = useState('');
  const [businessKind, setBusinessKind] = useState<'single' | 'group'>('single');
  const [memberCount, setMemberCount] = useState(2);
  const [members, setMembers] = useState<MemberDraft[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const navigate = useNavigate();
  const { refreshWorkspaces, user } = useApp();

  const firstName = user?.name || '';

  // Keep the member rows in sync with the chosen type / count.
  const startDetails = () => {
    if (!name.trim()) { setError('Give your workspace a name.'); return; }
    setError(null);
    if (type === 'personal' || type === 'custom') {
      setMembers([blankMember(firstName, 'self')]);
    } else if (type === 'joint') {
      setMembers(Array.from({ length: memberCount }, (_, i) =>
        i === 0 ? blankMember(firstName, 'self') : blankMember('', '')));
    } else if (type === 'business') {
      if (businessKind === 'single') setMembers([blankMember(firstName, 'owner')]);
      else setMembers([blankMember(firstName, 'owner'), blankMember('', 'partner')]);
    }
    setStep(2);
  };

  const setMemberCountAndRows = (n: number) => {
    const next = Math.min(10, Math.max(2, n));
    setMemberCount(next);
    setMembers((prev) => {
      const rows = [...prev];
      while (rows.length < next) rows.push(blankMember());
      return rows.slice(0, next);
    });
  };

  const setMember = (i: number, patch: Partial<MemberDraft>) =>
    setMembers((prev) => prev.map((m, j) => (j === i ? { ...m, ...patch } : m)));

  const equityTotal = members.reduce((s, m) => s + (parseFloat(m.equity) || 0), 0);
  const equityOk = Math.abs(equityTotal - 100) < 0.01;

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    const cleaned = members.map((m) => ({
      name: m.name.trim(),
      relation: m.relation.trim() || undefined,
      role: m.role.trim() || 'member',
      equity_share: m.equity || undefined,
    }));
    if (cleaned.some((m) => !m.name)) { setError('Every member needs a name.'); return; }
    if (type === 'joint' && cleaned.length < 2) { setError('A joint workspace needs at least 2 members.'); return; }
    if (type === 'business' && businessKind === 'group') {
      if (cleaned.length < 2) { setError('A business group needs at least 2 members.'); return; }
      if (cleaned.some((m) => m.equity_share === undefined)) { setError('Every member needs an equity share.'); return; }
      if (!equityOk) { setError(`Equity shares must add up to 100% (they add up to ${equityTotal}%).`); return; }
    }
    setBusy(true); setError(null);
    try {
      await api.post('/workspaces', {
        name: name.trim(),
        type,
        description: description.trim() || undefined,
        business_kind: type === 'business' ? businessKind : undefined,
        members: cleaned,
      });
      await refreshWorkspaces();
      navigate('/');
    } catch (err: any) {
      setError(err?.message || 'Could not create the workspace. Please try again.');
    } finally {
      setBusy(false);
    }
  };

  const typeLabel = TYPES.find((t) => t.id === type)?.label || type;
  const step2Title =
    type === 'personal' || type === 'custom' ? 'Your details'
    : type === 'joint' ? 'Who is in this workspace?'
    : businessKind === 'single' ? 'Your details'
    : 'The people in this business';
  const step2Hint =
    type === 'personal' || type === 'custom'
      ? 'This workspace is just for you — confirm your name and you are done.'
      : type === 'joint'
        ? 'Everyone who earns or spends in this shared workspace. Entries can be tagged to a person later.'
        : businessKind === 'single'
          ? 'This business is run by you alone.'
          : 'Each person’s share of the business — this is what equity features will use later, so get it right.';

  return (
    <div className="min-h-screen app-bg text-[#24143D] dark:text-[#F5F3FF] relative overflow-hidden flex items-center justify-center p-4">
      <motion.div initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }}
        className="relative w-full max-w-xl rounded-3xl orion-panel backdrop-blur-xl p-8 glow-card">
        <div className="flex items-center gap-3 mb-2">
          <OrionLogo size={44} className="shrink-0" />
          <div>
            <h1 className="text-2xl font-black">Welcome to ORION{user ? `, ${user.name.split(' ')[0]}` : ''}</h1>
            <p className="text-sm text-[#6B6390] dark:text-[#C4B5FD]">
              {step === 1 ? 'First, create your workspace — the home for all your money.' : `${typeLabel} workspace — ${step2Hint}`}
            </p>
          </div>
        </div>

        {/* Step dots */}
        <div className="flex items-center gap-2 mt-4">
          {[1, 2].map((s) => (
            <div key={s} className={`h-1.5 flex-1 rounded-full ${step >= s ? 'bg-gradient-to-r from-violet-600 to-violet-400' : 'bg-violet-200 dark:bg-violet-600/25'}`} />
          ))}
        </div>

        {step === 1 ? (
          <form onSubmit={(e) => { e.preventDefault(); startDetails(); }} className="mt-6 space-y-5">
            <div>
              <label className={labelCls}>Workspace name</label>
              <input className={inputCls} value={name} onChange={(e) => setName(e.target.value)}
                placeholder="e.g. My Money, Home Budget, Studio" />
            </div>
            <div>
              <label className={labelCls}>What kind of workspace is this?</label>
              <div className="grid grid-cols-2 gap-2">
                {TYPES.map((t) => (
                  <button type="button" key={t.id} onClick={() => setType(t.id)}
                    className={`rounded-2xl border p-3 text-left transition ${
                      type === t.id
                        ? 'border-violet-400 bg-violet-600/20 shadow-lg shadow-violet-600/20'
                        : 'border-violet-300/40 dark:border-violet-600/25 bg-violet-100/60 dark:bg-violet-600/10 hover:border-violet-600/50'}`}>
                    <t.icon size={18} className={type === t.id ? 'text-violet-300' : 'text-[#6B6390] dark:text-[#C4B5FD]'} />
                    <div className="text-sm font-semibold mt-1.5">{t.label}</div>
                    <div className="text-[11px] text-[#6B6390] dark:text-[#C4B5FD]">{t.desc}</div>
                  </button>
                ))}
              </div>
            </div>
            {type === 'business' && (
              <div>
                <label className={labelCls}>Is this business run by one person or a group?</label>
                <div className="grid grid-cols-2 gap-1 p-1 rounded-xl orion-seg">
                  {(['single', 'group'] as const).map((k) => (
                    <button type="button" key={k} onClick={() => setBusinessKind(k)}
                      className={`py-2.5 rounded-lg text-sm font-semibold capitalize ${businessKind === k ? 'gradient-btn text-white' : 'text-[#6B6390] dark:text-[#C4B5FD]'}`}>
                      {k === 'single' ? 'Single person' : 'A group'}
                    </button>
                  ))}
                </div>
              </div>
            )}
            {type === 'joint' && (
              <div>
                <label className={labelCls}>How many members?</label>
                <div className="flex items-center gap-3">
                  <button type="button" onClick={() => setMemberCountAndRows(memberCount - 1)}
                    className="w-10 h-10 rounded-xl border border-violet-300/40 dark:border-violet-600/25 bg-violet-100/60 dark:bg-violet-600/10 flex items-center justify-center hover:border-violet-600/50" aria-label="Fewer members">
                    <Minus size={16} />
                  </button>
                  <span className="text-2xl font-black w-10 text-center">{memberCount}</span>
                  <button type="button" onClick={() => setMemberCountAndRows(memberCount + 1)}
                    className="w-10 h-10 rounded-xl border border-violet-300/40 dark:border-violet-600/25 bg-violet-100/60 dark:bg-violet-600/10 flex items-center justify-center hover:border-violet-600/50" aria-label="More members">
                    <Plus size={16} />
                  </button>
                  <span className="text-xs text-[#6B6390] dark:text-[#C4B5FD]">You will enter each person’s details next.</span>
                </div>
              </div>
            )}
            <div>
              <label className={labelCls}>Description (optional)</label>
              <input className={inputCls} value={description} onChange={(e) => setDescription(e.target.value)}
                placeholder="A short note about this workspace" />
            </div>
            {error && <div className="px-4 py-3 rounded-xl bg-red-600/10 border border-red-600/30 text-red-600 dark:text-red-400 text-sm">{error}</div>}
            <button type="submit" className={`${btnPrimary} w-full !py-3`}>
              Continue <ArrowRight size={16} />
            </button>
            <p className="text-xs text-[#6B6390] text-center">You can create more workspaces later from the workspace switcher.</p>
          </form>
        ) : (
          <form onSubmit={submit} className="mt-6 space-y-4">
            <h2 className="text-lg font-bold">{step2Title}</h2>
            <div className="space-y-3 max-h-[46vh] overflow-y-auto pr-1">
              {members.map((m, i) => (
                <div key={i} className="orion-card p-4 space-y-3">
                  <div className="flex items-center gap-2">
                    <span className="w-7 h-7 rounded-full gradient-btn text-white text-xs font-bold flex items-center justify-center shrink-0">{i + 1}</span>
                    <span className="text-sm font-semibold">{i === 0 ? 'You' : `Member ${i + 1}`}</span>
                    {type === 'business' && businessKind === 'group' && (
                      <span className="ml-auto flex items-center gap-1 text-xs text-[#6B6390] dark:text-[#C4B5FD]">
                        <Percent size={12} /> equity
                      </span>
                    )}
                  </div>
                  <div className={`grid gap-3 ${type === 'business' && businessKind === 'group' ? 'sm:grid-cols-[1fr_1fr_90px]' : 'sm:grid-cols-2'}`}>
                    <div>
                      <label className={labelCls}>Name</label>
                      <input className={inputCls} value={m.name} onChange={(e) => setMember(i, { name: e.target.value })}
                        placeholder={i === 0 ? 'Your name' : 'Member name'} />
                    </div>
                    <div>
                      <label className={labelCls}>{type === 'business' ? 'Role' : 'Relation'}</label>
                      <input className={inputCls} value={m.relation} onChange={(e) => setMember(i, { relation: e.target.value })}
                        placeholder={type === 'business' ? 'e.g. partner, co-founder' : 'e.g. spouse, child, parent'} />
                    </div>
                    {type === 'business' && businessKind === 'group' && (
                      <div>
                        <label className={labelCls}>Equity %</label>
                        <input type="number" min="0" max="100" step="0.01" className={inputCls}
                          value={m.equity} onChange={(e) => setMember(i, { equity: e.target.value })} placeholder="0" />
                      </div>
                    )}
                  </div>
                </div>
              ))}
            </div>
            {type === 'business' && businessKind === 'group' && (
              <div className={`px-4 py-3 rounded-xl border text-sm flex items-center gap-2 ${
                equityOk ? 'bg-green-600/10 border-green-600/30 text-green-600 dark:text-green-400' : 'bg-amber-500/10 border-amber-500/30 text-amber-700 dark:text-amber-300'}`}>
                {equityOk ? <Check size={16} /> : <Percent size={16} />}
                Equity shares add up to {equityTotal}% — they must add up to 100%.
              </div>
            )}
            {(type === 'joint' || (type === 'business' && businessKind === 'group')) && (
              <div className="flex items-center gap-2">
                <button type="button" onClick={() => setMemberCountAndRows(memberCount - 1)} className={btnGhost + ' !py-2 !text-xs'}>− Remove one</button>
                <button type="button" onClick={() => setMemberCountAndRows(memberCount + 1)} className={btnGhost + ' !py-2 !text-xs'}>+ Add a member</button>
              </div>
            )}
            {error && <div className="px-4 py-3 rounded-xl bg-red-600/10 border border-red-600/30 text-red-600 dark:text-red-400 text-sm">{error}</div>}
            <div className="flex gap-2">
              <button type="button" onClick={() => setStep(1)} className={btnGhost + ' !py-3'}>
                <ArrowLeft size={16} /> Back
              </button>
              <button type="submit" disabled={busy} className={`${btnPrimary} flex-1 !py-3`}>
                {busy && <Loader2 size={16} className="animate-spin" />}
                Create workspace &amp; start exploring
              </button>
            </div>
          </form>
        )}
      </motion.div>
    </div>
  );
}
