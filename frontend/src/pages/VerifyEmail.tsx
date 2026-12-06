import { useEffect, useRef, useState } from 'react';
import { useLocation, useNavigate, useSearchParams } from 'react-router-dom';
import { motion } from 'framer-motion';
import { Loader2, Copy, Check, Mail, KeyRound, CheckCircle2 } from 'lucide-react';
import { api } from '../lib/api';
import { useApp } from '../context/AppContext';
import { btnPrimary, inputCls, labelCls } from '../components/ui';
import OrionLogo from '../components/OrionLogo';

interface VerifyState {
  email?: string;
  emailSent?: boolean;
  code?: string | null;
}

interface ResendResult {
  message: string;
  email_sent: boolean;
  code: string | null;
}

export default function VerifyEmail() {
  const [params] = useSearchParams();
  const location = useLocation();
  const state = (location.state || {}) as VerifyState;
  const [email, setEmail] = useState(state.email || '');
  const [code, setCode] = useState('');
  // The on-screen code, when no verification email was sent (no email
  // set up on this app). It arrives from the sign-up screen, or from a
  // resend below.
  const [shownCode, setShownCode] = useState<string | null>(state.code || null);
  const [emailSent] = useState(state.emailSent ?? true);
  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);
  const [cooldown, setCooldown] = useState(0);
  const [copied, setCopied] = useState(false);
  const autoTried = useRef(false);
  const navigate = useNavigate();
  const { refreshAuth } = useApp();

  const tokenParam = params.get('token') || '';

  // Email-link flow: the token in the link identifies the account on
  // its own, so it verifies straight away with no typing.
  useEffect(() => {
    if (!tokenParam || autoTried.current) return;
    autoTried.current = true;
    setBusy(true);
    api.post('/auth/verify-email', { token: tokenParam })
      .then(async () => {
        setDone(true);
        await refreshAuth();
        navigate('/');
      })
      .catch((err: any) => setError(err?.message || 'Something went wrong. Please try again.'))
      .finally(() => setBusy(false));
    // Only ever runs once per link.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tokenParam]);

  useEffect(() => {
    if (cooldown <= 0) return;
    const t = setTimeout(() => setCooldown(cooldown - 1), 1000);
    return () => clearTimeout(t);
  }, [cooldown]);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setInfo(null);
    if (!email.includes('@')) { setError('Enter the email address you signed up with.'); return; }
    if (!/^\d{6}$/.test(code.trim())) { setError('Enter the 6-digit code from your email.'); return; }
    setBusy(true);
    try {
      await api.post('/auth/verify-email', { email: email.trim(), token: code.trim() });
      setDone(true);
      await refreshAuth();
      navigate('/');
    } catch (err: any) {
      setError(err?.message || 'Something went wrong. Please try again.');
    } finally {
      setBusy(false);
    }
  };

  const resend = async () => {
    setError(null);
    setInfo(null);
    if (!email.includes('@')) { setError('Enter the email address you signed up with.'); return; }
    setBusy(true);
    try {
      const res = await api.post<ResendResult>('/auth/resend-verification', { email: email.trim() });
      setInfo(res.message);
      if (res.code) setShownCode(res.code);
      setCooldown(60);
    } catch (err: any) {
      setError(err?.message || 'Something went wrong. Please try again.');
    } finally {
      setBusy(false);
    }
  };

  const copyCode = async () => {
    if (!shownCode) return;
    try {
      await navigator.clipboard.writeText(shownCode);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch { /* clipboard unavailable — the code is visible to type out */ }
  };

  return (
    <div className="min-h-screen app-bg text-[#24143D] dark:text-[#F5F3FF] relative overflow-hidden flex items-center justify-center p-4">
      <div className="absolute w-96 h-96 rounded-full bg-[#7C3AED]/15 blur-3xl -top-20 -left-20" />
      <div className="absolute w-80 h-80 rounded-full bg-[#A78BFA]/15 blur-3xl bottom-0 right-0" />
      <motion.div initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }}
        className="relative w-full max-w-md rounded-3xl orion-panel backdrop-blur-xl p-8 glow-card">
        <div className="flex flex-col items-center text-center mb-7">
          <OrionLogo size={56} className="mb-3 shadow-lg shadow-violet-600/40 rounded-2xl" />
          <h1 className="text-2xl font-black tracking-wide">Verify your email</h1>
          <p className="text-sm text-[#6B6390] dark:text-[#C4B5FD] mt-1">
            {emailSent
              ? 'We sent a 6-digit code to your email. Enter it below to start using ORION.'
              : 'Enter the 6-digit code below to start using ORION.'}
          </p>
        </div>

        {done ? (
          <div className="space-y-4 text-center">
            <CheckCircle2 size={36} className="mx-auto text-green-600 dark:text-green-400" />
            <p className="font-semibold">Email verified.</p>
            <p className="text-sm text-[#6B6390] dark:text-[#C4B5FD]">Welcome to ORION — taking you in…</p>
            <button onClick={() => navigate('/')} className={`${btnPrimary} w-full !py-3`}>Continue</button>
          </div>
        ) : tokenParam && busy ? (
          <div className="space-y-4 text-center">
            <Loader2 size={36} className="mx-auto animate-spin text-violet-600 dark:text-violet-300" />
            <p className="font-semibold">Verifying your email…</p>
          </div>
        ) : (
          <div className="space-y-4">
            {shownCode ? (
              <div className="space-y-4 text-center">
                <KeyRound size={36} className="mx-auto text-violet-600 dark:text-violet-300" />
                <p className="font-semibold">Here is your verification code</p>
                <p className="text-sm text-[#6B6390] dark:text-[#C4B5FD]">
                  Email isn&apos;t set up on this app, so here is your code instead.
                  It works for 30 minutes.
                </p>
                <div className="flex items-center justify-center gap-2">
                  <code className="text-3xl font-black tracking-[0.3em] px-5 py-3 rounded-2xl orion-seg select-all">{shownCode}</code>
                  <button onClick={copyCode} aria-label="Copy code"
                    className="p-3 rounded-xl orion-seg text-violet-600 dark:text-violet-300 hover:opacity-80">
                    {copied ? <Check size={18} /> : <Copy size={18} />}
                  </button>
                </div>
                {copied && <p className="text-xs text-green-600 dark:text-green-400">Copied.</p>}
              </div>
            ) : emailSent ? (
              <div className="flex items-start gap-3 px-4 py-3 rounded-xl bg-violet-600/10 border border-violet-600/30 text-sm">
                <Mail size={18} className="shrink-0 mt-0.5 text-violet-600 dark:text-violet-300" />
                <p className="text-[#6B6390] dark:text-[#C4B5FD]">
                  Check your inbox{email ? <> for <span className="font-semibold text-[#24143D] dark:text-[#F5F3FF]">{email}</span></> : null} —
                  the code works for 30 minutes. If it isn&apos;t there, check spam, or send a new one below.
                </p>
              </div>
            ) : null}

            <form onSubmit={submit} className="space-y-4">
              <div>
                <label className={labelCls}>Email</label>
                <input type="email" className={inputCls} value={email} onChange={(e) => setEmail(e.target.value)}
                  placeholder="you@example.com" required />
              </div>
              <div>
                <label className={labelCls}>6-digit code</label>
                <input className={inputCls} value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, '').slice(0, 6))}
                  placeholder="123456" inputMode="numeric" autoComplete="one-time-code" required />
              </div>
              {error && <div className="px-4 py-3 rounded-xl bg-red-600/10 border border-red-600/30 text-red-600 dark:text-red-300 text-sm">{error}</div>}
              {info && <div className="px-4 py-3 rounded-xl bg-violet-600/10 border border-violet-600/30 text-sm text-[#6B6390] dark:text-[#C4B5FD]">{info}</div>}
              <button type="submit" disabled={busy} className={`${btnPrimary} w-full !py-3`}>
                {busy && <Loader2 size={16} className="animate-spin" />}
                Verify my email
              </button>
            </form>

            <p className="text-center">
              <button type="button" onClick={resend} disabled={busy || cooldown > 0}
                className="text-sm font-semibold text-violet-600 dark:text-violet-300 hover:underline disabled:opacity-50">
                {cooldown > 0 ? `Send a new code (${cooldown}s)` : 'Send a new code'}
              </button>
            </p>
            <p className="text-center">
              <button type="button" onClick={() => navigate('/login')}
                className="text-sm font-semibold text-violet-600 dark:text-violet-300 hover:underline">
                Back to sign in
              </button>
            </p>
          </div>
        )}
      </motion.div>
    </div>
  );
}
