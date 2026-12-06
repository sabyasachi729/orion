import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { motion } from 'framer-motion';
import { Loader2, Copy, Check, Mail, KeyRound } from 'lucide-react';
import { api } from '../lib/api';
import { btnPrimary, inputCls, labelCls } from '../components/ui';
import OrionLogo from '../components/OrionLogo';

interface ForgotResult {
  message: string;
  email_sent: boolean;
  code: string | null;
}

export default function ForgotPassword() {
  const [email, setEmail] = useState('');
  const [result, setResult] = useState<ForgotResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [copied, setCopied] = useState(false);
  const navigate = useNavigate();

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    if (!email.includes('@')) { setError('Enter a valid email address.'); return; }
    setBusy(true);
    try {
      const res = await api.post<ForgotResult>('/auth/forgot-password', { email: email.trim() });
      setResult(res);
    } catch (err: any) {
      setError(err?.message || 'Something went wrong. Please try again.');
    } finally {
      setBusy(false);
    }
  };

  const copyCode = async () => {
    if (!result?.code) return;
    try {
      await navigator.clipboard.writeText(result.code);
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
          <h1 className="text-2xl font-black tracking-wide">Forgot password?</h1>
          <p className="text-sm text-[#6B6390] dark:text-[#C4B5FD] mt-1">We will help you set a new one.</p>
        </div>

        {!result ? (
          <form onSubmit={submit} className="space-y-4">
            <div>
              <label className={labelCls}>Email</label>
              <input type="email" className={inputCls} value={email} onChange={(e) => setEmail(e.target.value)}
                placeholder="The email you signed up with" required />
            </div>
            {error && <div className="px-4 py-3 rounded-xl bg-red-600/10 border border-red-600/30 text-red-600 dark:text-red-300 text-sm">{error}</div>}
            <button type="submit" disabled={busy} className={`${btnPrimary} w-full !py-3`}>
              {busy && <Loader2 size={16} className="animate-spin" />}
              Send reset code
            </button>
            <p className="text-xs text-[#6B6390] dark:text-[#C4B5FD] text-center">
              If email is set up, the reset link is emailed to you;
              if not, the reset code is shown here instead.
            </p>
          </form>
        ) : result.email_sent ? (
          <div className="space-y-4 text-center">
            <Mail size={36} className="mx-auto text-violet-600 dark:text-violet-300" />
            <p className="font-semibold">Check your email</p>
            <p className="text-sm text-[#6B6390] dark:text-[#C4B5FD]">
              We sent a reset link to <span className="font-semibold text-[#24143D] dark:text-[#F5F3FF]">{email.trim()}</span>.
              It works for 30 minutes.
            </p>
            <button onClick={() => navigate('/reset-password')} className={`${btnPrimary} w-full !py-3`}>Go to reset page</button>
            <button onClick={() => navigate('/login')} className="text-sm font-semibold text-violet-600 dark:text-violet-300 hover:underline">Back to sign in</button>
          </div>
        ) : result.code ? (
          <div className="space-y-4 text-center">
            <KeyRound size={36} className="mx-auto text-violet-600 dark:text-violet-300" />
            <p className="font-semibold">Here is your reset code</p>
            <p className="text-sm text-[#6B6390] dark:text-[#C4B5FD]">
              Email isn&apos;t set up on this app, so here is your reset code instead.
              It works for 30 minutes.
            </p>
            <div className="flex items-center justify-center gap-2">
              <code className="text-3xl font-black tracking-[0.3em] px-5 py-3 rounded-2xl orion-seg select-all">{result.code}</code>
              <button onClick={copyCode} aria-label="Copy code"
                className="p-3 rounded-xl orion-seg text-violet-600 dark:text-violet-300 hover:opacity-80">
                {copied ? <Check size={18} /> : <Copy size={18} />}
              </button>
            </div>
            {copied && <p className="text-xs text-green-600 dark:text-green-400">Copied.</p>}
            <button onClick={() => navigate('/reset-password')} className={`${btnPrimary} w-full !py-3`}>Go to reset page</button>
            <button onClick={() => navigate('/login')} className="text-sm font-semibold text-violet-600 dark:text-violet-300 hover:underline">Back to sign in</button>
          </div>
        ) : (
          <div className="space-y-4 text-center">
            <p className="font-semibold">Reset started</p>
            <p className="text-sm text-[#6B6390] dark:text-[#C4B5FD]">
              If an account exists for that email, a password reset has been started.
              If no code appeared, one was already requested a moment ago — use that code,
              or wait a minute and try again.
            </p>
            <button onClick={() => navigate('/reset-password')} className={`${btnPrimary} w-full !py-3`}>Go to reset page</button>
            <button onClick={() => navigate('/login')} className="text-sm font-semibold text-violet-600 dark:text-violet-300 hover:underline">Back to sign in</button>
          </div>
        )}
      </motion.div>
    </div>
  );
}
