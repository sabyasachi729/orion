import { useEffect, useState } from 'react';
import { Settings as SettingsIcon, Plus, Trash2, Loader2, Tags, Bell, Palette, KeyRound } from 'lucide-react';
import { api, type Category, type NotificationItem, type Settings } from '../lib/api';
import { useApp } from '../context/AppContext';
import { Card, ConfirmDialog, EmptyState, Modal, PageHeader, btnGhost, btnPrimary, inputCls, labelCls, showToast } from '../components/ui';

const PALETTE = ['#7C3AED', '#A78BFA', '#C4B5FD', '#16A34A', '#4ADE80', '#DC2626', '#F87171', '#6B6390'];

export default function Settings() {
  const { workspace, theme, setTheme, refreshNotifications } = useApp();
  const [settings, setSettings] = useState<Settings | null>(null);
  const [categories, setCategories] = useState<Category[]>([]);
  const [notifications, setNotifications] = useState<NotificationItem[]>([]);
  const [loading, setLoading] = useState(true);

  const [catOpen, setCatOpen] = useState(false);
  const [catName, setCatName] = useState('');
  const [catKind, setCatKind] = useState<'income' | 'expense'>('expense');
  const [catColor, setCatColor] = useState(PALETTE[0]);
  const [catError, setCatError] = useState<string | null>(null);
  const [catBusy, setCatBusy] = useState(false);
  const [deletingCat, setDeletingCat] = useState<Category | null>(null);

  const [curPw, setCurPw] = useState('');
  const [newPw, setNewPw] = useState('');
  const [confirmPw, setConfirmPw] = useState('');
  const [pwError, setPwError] = useState<string | null>(null);
  const [pwMsg, setPwMsg] = useState<string | null>(null);
  const [pwBusy, setPwBusy] = useState(false);

  const submitPassword = async (e?: React.FormEvent) => {
    e?.preventDefault();
    setPwError(null); setPwMsg(null);
    if (newPw.length < 8) { setPwError('New password must be at least 8 characters.'); return; }
    if (newPw !== confirmPw) { setPwError('The two passwords do not match.'); return; }
    setPwBusy(true);
    try {
      await api.post('/auth/change-password', { current_password: curPw, new_password: newPw });
      setPwMsg('Password changed. You stay signed in here; every other session was signed out.');
      setCurPw(''); setNewPw(''); setConfirmPw('');
    } catch (err: any) {
      setPwError(err?.message || 'Could not change password.');
    } finally {
      setPwBusy(false);
    }
  };

  const load = async () => {
    setLoading(true);
    try {
      const [s, cats, notifs] = await Promise.all([
        api.get<Settings>('/settings'),
        api.get<Category[]>('/categories'),
        api.get<NotificationItem[]>('/notifications'),
      ]);
      setSettings(s); setCategories(cats); setNotifications(notifs);
    } catch { /* keep empty */ } finally { setLoading(false); }
  };
  useEffect(() => { load(); }, [workspace?.id]);

  const saveSettings = async (patch: Partial<Settings>) => {
    if (!settings) return;
    const next = { ...settings, ...patch };
    setSettings(next);
    try {
      await api.put('/settings', next);
      if (patch.theme) setTheme(patch.theme);
      showToast('Settings saved.');
    } catch (e: any) { showToast(e?.message || 'Could not save settings.'); }
  };

  const submitCategory = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!catName.trim()) { setCatError('Give the category a name.'); return; }
    setCatBusy(true); setCatError(null);
    try {
      await api.post('/categories', { name: catName.trim(), kind: catKind, color: catColor, icon: '', keywords: [] });
      showToast('Category added.');
      setCatOpen(false); setCatName(''); load();
    } catch (err: any) { setCatError(err?.message || 'Could not add the category.'); } finally { setCatBusy(false); }
  };

  const doDeleteCategory = async () => {
    if (!deletingCat) return;
    try { await api.del(`/categories/${deletingCat.id}`); showToast('Category deleted.'); load(); }
    catch (e: any) { showToast(e?.message || 'Could not delete.'); }
  };

  const markAllRead = async () => {
    for (const n of notifications.filter((x) => !x.is_read)) {
      try { await api.post(`/notifications/${n.id}/read`); } catch { /* ignore */ }
    }
    load(); refreshNotifications();
  };

  return (
    <div>
      <PageHeader title="Settings" subtitle="Your workspace, categories and how ORION looks." />

      {loading ? <p className="text-sm text-[#6B6390]">Loading settings…</p> : (
        <div className="space-y-6">
          {/* Appearance */}
          <Card className="p-5">
            <h2 className="font-bold flex items-center gap-2 mb-4"><Palette size={18} className="text-violet-600" /> Appearance & preferences</h2>
            <div className="grid sm:grid-cols-3 gap-4">
              <div>
                <label className={labelCls}>Theme</label>
                <div className="flex gap-1 p-1 rounded-xl orion-seg">
                  {(['light', 'dark', 'system'] as const).map((t) => (
                    <button key={t} onClick={() => saveSettings({ theme: t })}
                      className={`flex-1 py-2 rounded-lg text-sm font-semibold capitalize ${theme === t ? 'gradient-btn text-white' : 'text-[#6B6390] dark:text-[#C4B5FD]'}`}>
                      {t}
                    </button>
                  ))}
                </div>
              </div>
              <div>
                <label className={labelCls}>Date format</label>
                <select className={inputCls} value={settings?.date_format || 'DD/MM/YYYY'}
                  onChange={(e) => saveSettings({ date_format: e.target.value })}>
                  <option value="DD/MM/YYYY">DD/MM/YYYY</option>
                  <option value="MM/DD/YYYY">MM/DD/YYYY</option>
                  <option value="YYYY-MM-DD">YYYY-MM-DD</option>
                </select>
              </div>
              <div>
                <label className={labelCls}>Currency display</label>
                <select className={inputCls} value={settings?.currency_display || 'INR'}
                  onChange={(e) => saveSettings({ currency_display: e.target.value })}>
                  <option value="INR">INR (₹)</option>
                  <option value="USD">USD ($)</option>
                </select>
              </div>
            </div>
            <p className="text-xs text-[#6B6390] mt-3">Amounts are always shown in Indian format with ₹ in this build; the currency display setting is saved for future use.</p>
          </Card>

          {/* Password */}
          <Card className="p-5">
            <h2 className="font-bold flex items-center gap-2 mb-1"><KeyRound size={18} className="text-violet-600" /> Password</h2>
            <p className="text-sm text-[#6B6390] dark:text-[#C4B5FD] mb-4">
              Change the password you sign in with. You stay signed in here; every other device and browser is signed out.
            </p>
            <form onSubmit={submitPassword} className="grid sm:grid-cols-3 gap-4">
              <div>
                <label className={labelCls}>Current password</label>
                <input type="password" className={inputCls} value={curPw} onChange={(e) => setCurPw(e.target.value)} placeholder="••••••••" required />
              </div>
              <div>
                <label className={labelCls}>New password</label>
                <input type="password" className={inputCls} value={newPw} onChange={(e) => setNewPw(e.target.value)} placeholder="At least 8 characters" required />
              </div>
              <div>
                <label className={labelCls}>Confirm new password</label>
                <input type="password" className={inputCls} value={confirmPw} onChange={(e) => setConfirmPw(e.target.value)} placeholder="••••••••" required />
              </div>
            </form>
            {pwError && <div className="mt-3 px-4 py-3 rounded-xl bg-red-600/10 border border-red-600/30 text-red-600 dark:text-red-300 text-sm">{pwError}</div>}
            {pwMsg && <div className="mt-3 px-4 py-3 rounded-xl bg-green-600/10 border border-green-600/30 text-green-700 dark:text-green-300 text-sm">{pwMsg}</div>}
            <div className="flex justify-end mt-4">
              <button onClick={() => submitPassword()} disabled={pwBusy} className={btnPrimary}>
                {pwBusy && <Loader2 size={16} className="animate-spin" />} Change password
              </button>
            </div>
          </Card>

          {/* Categories */}
          <Card className="p-5">
            <div className="flex items-center justify-between mb-3">
              <h2 className="font-bold flex items-center gap-2"><Tags size={18} className="text-violet-600" /> Categories</h2>
              <button onClick={() => setCatOpen(true)} className={btnPrimary + ' !px-3.5 !py-2 !text-xs'}><Plus size={14} /> Add category</button>
            </div>
            {categories.length === 0 ? (
              <EmptyState icon={<Tags size={24} />} title="No categories yet"
                hint="Categories are created automatically when you save a transaction with a new category name — or add them here in advance." />
            ) : (
              <div className="flex flex-wrap gap-2">
                {categories.map((c) => (
                  <span key={c.id} className="inline-flex items-center gap-2 pl-2 pr-1 py-1.5 rounded-full border border-[#E9E4F5] dark:border-[#3B2A5E] text-sm">
                    <span className="w-3 h-3 rounded-full" style={{ background: c.color || '#7C3AED' }} />
                    {c.name}
                    <span className="text-[10px] uppercase font-bold text-[#6B6390]">{c.kind}</span>
                    <button onClick={() => setDeletingCat(c)} className="p-1 rounded-full hover:bg-red-600/10 text-[#6B6390] hover:text-red-600" aria-label={`Delete ${c.name}`}><Trash2 size={13} /></button>
                  </span>
                ))}
              </div>
            )}
          </Card>

          {/* Notifications */}
          <Card className="p-5">
            <div className="flex items-center justify-between mb-3">
              <h2 className="font-bold flex items-center gap-2"><Bell size={18} className="text-amber-500" /> Notifications</h2>
              {notifications.some((n) => !n.is_read) && (
                <button onClick={markAllRead} className={btnGhost + ' !px-3.5 !py-2 !text-xs'}>Mark all read</button>
              )}
            </div>
            {notifications.length === 0 ? (
              <EmptyState icon={<Bell size={24} />} title="No notifications"
                hint="Budget warnings and reminders will show up here." />
            ) : (
              <ul className="divide-y divide-[#E9E4F5] dark:divide-[#3B2A5E]">
                {notifications.map((n) => (
                  <li key={n.id} className="py-3">
                    <div className="text-sm font-semibold">{n.title} {!n.is_read && <span className="text-[10px] font-bold text-violet-600 ml-1">NEW</span>}</div>
                    <div className="text-sm text-[#6B6390] dark:text-[#C4B5FD]">{n.message}</div>
                    <div className="text-xs text-[#6B6390] mt-0.5">{n.created_at ? new Date(n.created_at).toLocaleString('en-IN') : ''}</div>
                  </li>
                ))}
              </ul>
            )}
          </Card>

          <p className="text-xs text-[#6B6390] flex items-center gap-1.5"><SettingsIcon size={13} /> Workspace: {workspace?.name || '—'} · Settings are saved per account and apply across your workspaces.</p>
        </div>
      )}

      <Modal open={catOpen} onClose={() => setCatOpen(false)} title="Add category">
        <form onSubmit={submitCategory} className="space-y-4">
          <div>
            <label className={labelCls}>Category name</label>
            <input className={inputCls} value={catName} onChange={(e) => setCatName(e.target.value)} placeholder="e.g. Groceries, Freelance" />
          </div>
          <div>
            <label className={labelCls}>Kind</label>
            <div className="grid grid-cols-2 gap-1 p-1 rounded-xl orion-seg">
              {(['expense', 'income'] as const).map((k) => (
                <button type="button" key={k} onClick={() => setCatKind(k)}
                  className={`py-2 rounded-lg text-sm font-semibold capitalize ${catKind === k ? 'gradient-btn text-white' : 'text-[#6B6390] dark:text-[#C4B5FD]'}`}>{k}</button>
              ))}
            </div>
          </div>
          <div>
            <label className={labelCls}>Colour</label>
            <div className="flex gap-2 flex-wrap">
              {PALETTE.map((c) => (
                <button type="button" key={c} onClick={() => setCatColor(c)} aria-label={`Colour ${c}`}
                  className={`w-8 h-8 rounded-full border-2 ${catColor === c ? 'border-[#24143D] dark:border-white scale-110' : 'border-transparent'}`}
                  style={{ background: c }} />
              ))}
            </div>
          </div>
          {catError && <div className="px-4 py-3 rounded-xl bg-red-600/10 border border-red-600/30 text-red-600 dark:text-red-300 text-sm">{catError}</div>}
          <div className="flex justify-end gap-2">
            <button type="button" className={btnGhost} onClick={() => setCatOpen(false)}>Cancel</button>
            <button type="submit" disabled={catBusy} className={btnPrimary}>{catBusy && <Loader2 size={16} className="animate-spin" />} Add category</button>
          </div>
        </form>
      </Modal>

      <ConfirmDialog open={!!deletingCat} onClose={() => setDeletingCat(null)} onConfirm={doDeleteCategory}
        title="Delete this category?"
        message={`The category “${deletingCat?.name || ''}” will be removed.`} />
    </div>
  );
}
