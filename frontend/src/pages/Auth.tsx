import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { motion } from 'framer-motion';
import { Loader2, Eye, EyeOff } from 'lucide-react';
import { api } from '../lib/api';
import { useApp } from '../context/AppContext';
import { btnPrimary, inputCls, labelCls } from '../components/ui';
import OrionLogo from '../components/OrionLogo';

interface RegisterResult {
  id: string;
  name: string;
  email: string;
  email_verified: boolean;
  email_sent: boolean;
  code: string | null;
}

export default function Auth() {
  const [mode, setMode] = useState<'login' | 'register'>('login');
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [showPw, setShowPw] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [needsVerify, setNeedsVerify] = useState(false);
  const [busy, setBusy] = useState(false);
  const navigate = useNavigate();
  const { refreshAuth } = useApp();

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setNeedsVerify(false);
    if (mode === 'register' && password.length < 8) { setError('Password must be at least 8 characters.'); return; }
    if (!email.includes('@')) { setError('Enter a valid email address.'); return; }
    setBusy(true);
    try {
      if (mode === 'register') {
        // The account is created, but signing in stays blocked until
        // the email is verified — go to the verify screen (which shows
        // the code on screen when no email is set up on this app).
        const res = await api.post<RegisterResult>('/auth/register', { name: name.trim(), email: email.trim(), password });
        navigate('/verify-email', { state: { email: res.email, emailSent: res.email_sent, code: res.code } });
        return;
      }
      await api.post('/auth/login', { email: email.trim(), password });
      await refreshAuth();
      navigate('/');
    } catch (err: any) {
      setError(err?.message || 'Something went wrong. Please try again.');
      // 403 means the password was right but the email is not verified
      // yet — point at the verify screen instead of a dead end.
      if (err?.status === 403) setNeedsVerify(true);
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
          <h1 className="text-3xl font-black tracking-wide gradient-text">ORION</h1>
          <p className="text-sm text-[#6B6390] dark:text-[#C4B5FD] mt-1">Your Money. Your Universe. Your Future.</p>
        </div>

        <div className="grid grid-cols-2 gap-1 p-1 rounded-xl orion-seg mb-6">
          {(['login', 'register'] as const).map((m) => (
            <button key={m} onClick={() => { setMode(m); setError(null); }}
              className={`py-2 rounded-lg text-sm font-semibold capitalize transition ${mode === m ? 'gradient-btn text-white' : 'text-[#6B6390] dark:text-[#C4B5FD] hover:text-[#24143D] dark:hover:text-[#F5F3FF]'}`}>
              {m === 'login' ? 'Sign in' : 'Create account'}
            </button>
          ))}
        </div>

        <form onSubmit={submit} className="space-y-4">
          {mode === 'register' && (
            <div>
              <label className={labelCls}>Your name</label>
              <input className={inputCls} value={name} onChange={(e) => setName(e.target.value)} placeholder="What should ORION call you?" required />
            </div>
          )}
          <div>
            <label className={labelCls}>Email</label>
            <input type="email" className={inputCls} value={email} onChange={(e) => setEmail(e.target.value)} placeholder="you@example.com" required />
          </div>
          <div>
            <label className={labelCls}>Password {mode === 'register' && <span className="normal-case font-normal">(at least 8 characters)</span>}</label>
            <div className="relative">
              <input type={showPw ? 'text' : 'password'} className={`${inputCls} pr-11`} value={password}
                onChange={(e) => setPassword(e.target.value)} placeholder="••••••••" required />
              <button type="button" onClick={() => setShowPw(!showPw)} className="absolute right-3 top-1/2 -translate-y-1/2 text-[#6B6390]" aria-label="Toggle password visibility">
                {showPw ? <EyeOff size={17} /> : <Eye size={17} />}
              </button>
            </div>
          </div>
          {error && <div className="px-4 py-3 rounded-xl bg-red-600/10 border border-red-600/30 text-red-600 dark:text-red-300 text-sm">{error}</div>}
          {needsVerify && (
            <button type="button" onClick={() => navigate('/verify-email', { state: { email: email.trim() } })}
              className={`${btnPrimary} w-full !py-3`}>
              Verify my email
            </button>
          )}
          {mode === 'login' && (
            <p className="text-center">
              <button type="button" onClick={() => navigate('/forgot-password')}
                className="text-sm font-semibold text-violet-600 dark:text-violet-300 hover:underline">
                Forgot password?
              </button>
            </p>
          )}
          <button type="submit" disabled={busy} className={`${btnPrimary} w-full !py-3`}>
            {busy && <Loader2 size={16} className="animate-spin" />}
            {mode === 'login' ? 'Sign in to ORION' : 'Create my account'}
          </button>
        </form>
        <p className="text-xs text-[#6B6390] text-center mt-5">
          One account, one personal finance universe. Your data stays in your workspace.
        </p>
      </motion.div>
    </div>
  );
}
