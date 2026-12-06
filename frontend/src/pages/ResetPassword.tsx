import { useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { motion } from 'framer-motion';
import { Loader2, Eye, EyeOff, CheckCircle2 } from 'lucide-react';
import { api } from '../lib/api';
import { btnPrimary, inputCls, labelCls } from '../components/ui';
import OrionLogo from '../components/OrionLogo';

export default function ResetPassword() {
  const [params] = useSearchParams();
  const [token, setToken] = useState(params.get('token') || '');
  const [newPw, setNewPw] = useState('');
  const [confirmPw, setConfirmPw] = useState('');
  const [showPw, setShowPw] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);
  const navigate = useNavigate();

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    if (!token.trim()) { setError('Enter the reset code from your email or from the forgot-password screen.'); return; }
    if (newPw.length < 8) { setError('New password must be at least 8 characters.'); return; }
    if (newPw !== confirmPw) { setError('The two passwords do not match.'); return; }
    setBusy(true);
    try {
      await api.post('/auth/reset-password', { token: token.trim(), new_password: newPw });
      setDone(true);
    } catch (err: any) {
      setError(err?.message || 'Something went wrong. Please try again.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="min-h-screen app-bg text-[#24143D] dark:text-[#F5F3FF] relative overflow-hidden flex items-center justify-center p-4">
      <div className="absolute w-96 h-96 rounded-full bg-[#7C3AED]/15 blur-3xl -top-20 -left-20" />
      <div className="absolute w-80 h-80 rounded-full bg-[#A78BFA]/15 blur-3xl bottom-0 right-0" />
      <motion.div initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }}
        className="relative w-full max-w-md rounded-3xl orion-panel backdrop-blur-xl p-8 glow-card">
        <div className="flex flex-col items-center text-center mb-7">
          <OrionLogo size={56} className="mb-3 shadow-lg shadow-violet-600/40 rounded-2xl" />
          <h1 className="text-2xl font-black tracking-wide">Set a new password</h1>
          <p className="text-sm text-[#6B6390] dark:text-[#C4B5FD] mt-1">The code or link works once, for 30 minutes.</p>
        </div>

        {done ? (
          <div className="space-y-4 text-center">
            <CheckCircle2 size={36} className="mx-auto text-green-600 dark:text-green-400" />
            <p className="font-semibold">Password changed.</p>
            <p className="text-sm text-[#6B6390] dark:text-[#C4B5FD]">
              You are signed out everywhere else. Sign in with your new password.
            </p>
            <button onClick={() => navigate('/login')} className={`${btnPrimary} w-full !py-3`}>Back to sign in</button>
          </div>
        ) : (
          <form onSubmit={submit} className="space-y-4">
            <div>
              <label className={labelCls}>Reset code</label>
              <input className={inputCls} value={token} onChange={(e) => setToken(e.target.value)}
                placeholder="The 6-digit code, or the code from your email link" required />
            </div>
            <div>
              <label className={labelCls}>New password <span className="normal-case font-normal">(at least 8 characters)</span></label>
              <div className="relative">
                <input type={showPw ? 'text' : 'password'} className={`${inputCls} pr-11`} value={newPw}
                  onChange={(e) => setNewPw(e.target.value)} placeholder="••••••••" required />
                <button type="button" onClick={() => setShowPw(!showPw)} className="absolute right-3 top-1/2 -translate-y-1/2 text-[#6B6390]" aria-label="Toggle password visibility">
                  {showPw ? <EyeOff size={17} /> : <Eye size={17} />}
                </button>
              </div>
            </div>
            <div>
              <label className={labelCls}>Confirm new password</label>
              <input type={showPw ? 'text' : 'password'} className={inputCls} value={confirmPw}
                onChange={(e) => setConfirmPw(e.target.value)} placeholder="••••••••" required />
            </div>
            {error && <div className="px-4 py-3 rounded-xl bg-red-600/10 border border-red-600/30 text-red-600 dark:text-red-300 text-sm">{error}</div>}
            <button type="submit" disabled={busy} className={`${btnPrimary} w-full !py-3`}>
              {busy && <Loader2 size={16} className="animate-spin" />}
              Set new password
            </button>
            <p className="text-center">
              <button type="button" onClick={() => navigate('/login')}
                className="text-sm font-semibold text-violet-600 dark:text-violet-300 hover:underline">
                Back to sign in
              </button>
            </p>
          </form>
        )}
      </motion.div>
    </div>
  );
}
