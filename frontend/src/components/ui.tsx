import { useEffect, useState, type ReactNode } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import { X, Sparkles, AlertTriangle } from 'lucide-react';

export const inputCls =
  'w-full rounded-xl orion-input px-3.5 py-2.5 text-sm placeholder:text-[#6B6390] dark:placeholder:text-[#C4B5FD] transition min-w-0';
export const labelCls = 'block text-xs font-semibold uppercase tracking-wide text-[#6B6390] dark:text-[#C4B5FD] mb-1.5';
export const btnPrimary =
  'gradient-btn text-white font-semibold rounded-xl px-5 py-2.5 text-sm inline-flex items-center justify-center gap-2 disabled:opacity-50 disabled:cursor-not-allowed min-h-11 whitespace-nowrap';
export const btnGhost =
  'rounded-xl px-4 py-2.5 text-sm font-medium border border-[#E9E4F5] dark:border-[#3B2A5E] text-[#24143D] dark:text-[#F5F3FF] hover:bg-violet-600/10 inline-flex items-center justify-center gap-2 whitespace-nowrap shrink-0';
export const btnDanger =
  'rounded-xl px-4 py-2.5 text-sm font-semibold bg-[#DC2626] hover:bg-[#B91C1C] dark:bg-[#F87171] dark:hover:bg-[#FCA5A5] text-white dark:text-[#100B1D] inline-flex items-center justify-center gap-2 min-h-11 whitespace-nowrap';

export function Card({ children, className = '' }: { children: ReactNode; className?: string }) {
  return (
    <div className={`orion-card anim-rise ${className}`}>
      {children}
    </div>
  );
}

export function PageHeader({ title, subtitle, actions }: { title: string; subtitle?: string; actions?: ReactNode }) {
  return (
    <div className="flex flex-wrap items-end justify-between gap-3 mb-6 anim-rise">
      <div>
        <h1 className="text-2xl sm:text-3xl font-bold text-[#24143D] dark:text-[#F5F3FF]">{title}</h1>
        {subtitle && <p className="text-sm text-[#6B6390] dark:text-[#C4B5FD] mt-1">{subtitle}</p>}
      </div>
      {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
    </div>
  );
}

export function EmptyState({ icon, title, hint, action }: { icon: ReactNode; title: string; hint: string; action?: ReactNode }) {
  return (
    <div className="text-center py-12 px-6">
      <div className="mx-auto w-14 h-14 rounded-2xl bg-gradient-to-br from-violet-600/20 to-violet-600/20 flex items-center justify-center text-violet-600 dark:text-violet-300 mb-4">
        {icon}
      </div>
      <h3 className="font-semibold text-[#24143D] dark:text-[#F5F3FF]">{title}</h3>
      <p className="text-sm text-[#6B6390] dark:text-[#C4B5FD] mt-1 max-w-md mx-auto">{hint}</p>
      {action && <div className="mt-5 flex justify-center">{action}</div>}
    </div>
  );
}

export function Modal({ open, onClose, title, children, wide }: { open: boolean; onClose: () => void; title: string; children: ReactNode; wide?: boolean }) {
  return (
    <AnimatePresence>
      {open && (
        <motion.div className="fixed inset-0 z-50 flex items-end sm:items-center justify-center p-0 sm:p-4"
          initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}>
          <div className="absolute inset-0 bg-slate-950/70 backdrop-blur-sm" onClick={onClose} />
          <motion.div
            initial={{ y: 40, opacity: 0, scale: 0.98 }} animate={{ y: 0, opacity: 1, scale: 1 }} exit={{ y: 40, opacity: 0 }}
            transition={{ type: 'spring', damping: 26, stiffness: 300 }}
            className={`relative w-full ${wide ? 'max-w-2xl' : 'max-w-lg'} max-h-[92vh] overflow-y-auto rounded-t-3xl sm:rounded-3xl orion-panel shadow-2xl p-6`}>
            <div className="flex items-center justify-between mb-4">
              <h2 className="text-lg font-bold text-[#24143D] dark:text-[#F5F3FF]">{title}</h2>
              <button onClick={onClose} className="p-2 rounded-full hover:bg-violet-600/10 text-[#6B6390]" aria-label="Close">
                <X size={18} />
              </button>
            </div>
            {children}
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}

export function ConfirmDialog({ open, onClose, onConfirm, title, message, confirmLabel = 'Delete' }: {
  open: boolean; onClose: () => void; onConfirm: () => void; title: string; message: string; confirmLabel?: string;
}) {
  return (
    <Modal open={open} onClose={onClose} title={title}>
      <div className="flex items-start gap-3">
        <div className="shrink-0 w-10 h-10 rounded-full bg-red-600/15 text-red-600 dark:bg-red-400/15 dark:text-red-400 flex items-center justify-center"><AlertTriangle size={20} /></div>
        <p className="text-sm text-[#24143D] dark:text-[#C4B5FD] pt-2">{message}</p>
      </div>
      <div className="flex justify-end gap-2 mt-6">
        <button className={btnGhost} onClick={onClose}>Cancel</button>
        <button className={btnDanger} onClick={() => { onConfirm(); onClose(); }}>{confirmLabel}</button>
      </div>
    </Modal>
  );
}

export function Toast({ msg }: { msg: string | null }) {
  return (
    <AnimatePresence>
      {msg && (
        <motion.div initial={{ y: 20, opacity: 0 }} animate={{ y: 0, opacity: 1 }} exit={{ y: 20, opacity: 0 }}
          className="fixed bottom-5 left-1/2 -translate-x-1/2 z-[60] px-5 py-3 rounded-2xl gradient-btn text-white text-sm font-medium shadow-2xl flex items-center gap-2 max-w-[90vw]">
          <Sparkles size={16} className="text-violet-400 dark:text-violet-700 shrink-0" />
          <span className="break-words">{msg}</span>
        </motion.div>
      )}
    </AnimatePresence>
  );
}

// Tiny global toast bus
type Listener = (msg: string) => void;
const listeners = new Set<Listener>();
export function showToast(msg: string) {
  listeners.forEach((l) => l(msg));
}
export function useToast() {
  const [msg, setMsg] = useState<string | null>(null);
  useEffect(() => {
    const l: Listener = (m) => {
      setMsg(m);
      window.setTimeout(() => setMsg((cur) => (cur === m ? null : cur)), 3500);
    };
    listeners.add(l);
    return () => { listeners.delete(l); };
  }, []);
  return msg;
}
