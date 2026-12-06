import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { motion } from 'framer-motion';
import {
  TrendingUp, TrendingDown, PiggyBank, AlertTriangle, Wallet, ArrowRight,
  Rocket, BarChart3,
} from 'lucide-react';
import { PieChart, Pie, Cell, ResponsiveContainer, BarChart, Bar, XAxis, YAxis, Tooltip } from 'recharts';
import { api, inr, fmtDate, type DashboardData, type TransactionOut } from '../lib/api';
import { useApp } from '../context/AppContext';
import DialogBox from '../components/DialogBox';
import { Card, EmptyState, PageHeader } from '../components/ui';
import { ChartTooltip, DonutCenter, PieTooltip, CHART_COLORS, HOVER_CURSOR } from '../components/charts';

const MONTHS = ['January','February','March','April','May','June','July','August','September','October','November','December'];

export default function Dashboard() {
  const { workspace, user } = useApp();
  const [data, setData] = useState<DashboardData | null>(null);
  const [recent, setRecent] = useState<TransactionOut[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [dialogTick, setDialogTick] = useState(0);

  const load = async () => {
    setLoading(true);
    try {
      const [d, txs] = await Promise.all([
        api.get<DashboardData>('/dashboard'),
        api.get<TransactionOut[]>('/transactions?limit=8'),
      ]);
      setData(d); setRecent(txs); setError(null);
    } catch (e: any) {
      setError(e?.message || 'Could not load the dashboard.');
    } finally { setLoading(false); }
  };

  useEffect(() => { load(); }, [workspace?.id]);

  const monthName = data ? `${MONTHS[(data.month.month - 1) % 12]} ${data.month.year}` : '';
  const m = data?.month;
  // Greeting from the user's own clock: morning, afternoon, evening, night.
  const hour = new Date().getHours();
  const greeting = hour >= 5 && hour < 12 ? 'Good morning'
    : hour >= 12 && hour < 17 ? 'Good afternoon'
    : hour >= 17 && hour < 21 ? 'Good evening' : 'Good night';
  const greetingEmoji = greeting === 'Good night' ? '🌙' : '👋';

  const statCards = [
    { label: 'Income this month', value: m ? inr(m.income) : '—', icon: TrendingUp, tint: 'from-green-600 to-violet-400', text: 'text-green-600' },
    { label: 'Spent this month', value: m ? inr(m.expense) : '—', icon: TrendingDown, tint: 'from-red-600 to-red-400', text: 'text-red-600' },
    { label: 'Net this month', value: m ? inr(m.net) : '—', icon: PiggyBank, tint: 'from-violet-600 to-violet-400', text: 'text-violet-600' },
    { label: 'Cash left this month', value: m ? inr(m.cash_left) : '—', icon: Wallet, tint: 'from-violet-600 to-violet-400', text: 'text-violet-600' },
  ];

  return (
    <div>
      <PageHeader
        title={`${greeting}, ${user?.name?.split(' ')[0] || 'traveller'} ${greetingEmoji}`}
        subtitle={`${monthName} · ${workspace?.name || ''} — here is your money universe at a glance.`}
      />

      {error && <div className="mb-5 px-4 py-3 rounded-xl bg-red-600/10 border border-red-600/30 text-red-600 dark:text-red-300 text-sm">{error}</div>}

      {/* Dialog box — the centrepiece */}
      <div className="mb-6">
        <DialogBox inline open={true} onClose={() => {}} onSaved={() => { setDialogTick((t) => t + 1); load(); }} key={dialogTick} />
      </div>

      {loading ? (
        <p className="text-sm text-[#6B6390] dark:text-[#C4B5FD]">Loading your universe…</p>
      ) : !data ? (
        <EmptyState icon={<Rocket size={26} />} title="Your universe is waiting"
          hint="ORION could not load your dashboard yet. Try refreshing, or add your first transaction with the dialog box above."
          action={<button onClick={load} className="gradient-btn text-white font-semibold rounded-xl px-5 py-2.5 text-sm">Retry</button>} />
      ) : (
        <>
          {/* Budget warnings */}
          {data.budget_warnings?.length > 0 && (
            <motion.div initial={{ opacity: 0, y: -8 }} animate={{ opacity: 1, y: 0 }}
              className="mb-6 rounded-2xl border border-amber-500/40 bg-amber-500/10 p-4 flex gap-3">
              <AlertTriangle size={20} className="text-amber-500 shrink-0 mt-0.5" />
              <div className="text-sm">
                <span className="font-bold text-amber-700 dark:text-amber-300">Budget warning: </span>
                <span className="text-[#24143D] dark:text-[#F5F3FF]">
                  {data.budget_warnings.map((b) => `${b.category_name || 'Overall budget'} is ${Math.round(b.pct_used)}% used`).join(' · ')}.
                  You have crossed the 75% warning line.
                </span>
                <Link to="/budgets" className="ml-2 font-semibold text-violet-600 dark:text-violet-300 underline">Review budgets →</Link>
              </div>
            </motion.div>
          )}

          {/* Joint / business: who earned and spent what */}
          {(data.workspace_type === 'joint' || data.workspace_type === 'household') && data.member_breakdown && (
            <Card className="p-5 mb-6">
              <h2 className="font-bold text-[#24143D] dark:text-[#F5F3FF] mb-1">Who earned &amp; spent what — {monthName}</h2>
              <p className="text-xs text-[#6B6390] mb-3">Entries with no person attached count as shared.</p>
              <ul className="divide-y divide-[#E9E4F5] dark:divide-[#3B2A5E]">
                {data.member_breakdown.map((mb) => (
                  <li key={mb.member_id || 'shared'} className="flex items-center gap-3 py-2.5 text-sm">
                    <span className="w-8 h-8 rounded-full bg-gradient-to-br from-violet-600 to-violet-400 flex items-center justify-center text-white font-bold text-xs shrink-0">
                      {(mb.member_name || 'S').charAt(0).toUpperCase()}
                    </span>
                    <span className="flex-1 min-w-0">
                      <span className="font-semibold block truncate">{mb.member_name}</span>
                      {mb.relation && <span className="text-xs text-[#6B6390] capitalize">{mb.relation}</span>}
                    </span>
                    <span className="text-green-600 font-semibold whitespace-nowrap">+{inr(mb.income)}</span>
                    <span className="text-red-600 font-semibold whitespace-nowrap">−{inr(mb.expense)}</span>
                    <span className={`font-bold whitespace-nowrap w-24 text-right ${Number(mb.net) >= 0 ? 'text-green-600' : 'text-red-600'}`}>{inr(mb.net)}</span>
                  </li>
                ))}
              </ul>
            </Card>
          )}

          {/* Business: profit and equity */}
          {data.workspace_type === 'business' && (
            <Card className="p-5 mb-6">
              <h2 className="font-bold text-[#24143D] dark:text-[#F5F3FF] mb-1">Business — {monthName}</h2>
              <p className="text-xs text-[#6B6390] mb-3">Revenue minus expenses is the month’s profit, shared by equity.</p>
              <div className="grid grid-cols-3 gap-3 mb-4">
                <div>
                  <div className="text-xs uppercase tracking-wide text-[#6B6390] font-semibold">Revenue</div>
                  <div className="text-lg sm:text-xl font-black text-green-600 break-words">{m ? inr(m.income) : '—'}</div>
                </div>
                <div>
                  <div className="text-xs uppercase tracking-wide text-[#6B6390] font-semibold">Expenses</div>
                  <div className="text-lg sm:text-xl font-black text-red-600 break-words">{m ? inr(m.expense) : '—'}</div>
                </div>
                <div>
                  <div className="text-xs uppercase tracking-wide text-[#6B6390] font-semibold">Profit</div>
                  <div className={`text-lg sm:text-xl font-black break-words ${data.profit && Number(data.profit) >= 0 ? 'text-green-600' : 'text-red-600'}`}>{data.profit !== undefined ? inr(data.profit) : '—'}</div>
                </div>
              </div>
              {data.equity_overview && data.equity_overview.length > 0 && (
                <ul className="divide-y divide-[#E9E4F5] dark:divide-[#3B2A5E]">
                  {data.equity_overview.map((eq) => (
                    <li key={eq.member_id} className="flex items-center gap-3 py-2.5 text-sm">
                      <span className="w-8 h-8 rounded-full bg-gradient-to-br from-violet-600 to-violet-400 flex items-center justify-center text-white font-bold text-xs shrink-0">
                        {(eq.member_name || '?').charAt(0).toUpperCase()}
                      </span>
                      <span className="flex-1 min-w-0">
                        <span className="font-semibold block truncate">{eq.member_name}</span>
                        {eq.relation && <span className="text-xs text-[#6B6390] capitalize">{eq.relation}</span>}
                      </span>
                      <span className="text-[#6B6390] whitespace-nowrap">{eq.equity_share}% equity</span>
                      <span className="font-bold whitespace-nowrap w-28 text-right">{eq.profit_share !== null && eq.profit_share !== undefined ? inr(eq.profit_share) : '—'}</span>
                    </li>
                  ))}
                </ul>
              )}
            </Card>
          )}

          {/* Overall cash in hand — all-time, not just this month. This is
              the money the user actually has to spend right now; it can
              never go below zero, and a spend that costs more than this
              asks to borrow the shortfall. */}
          <motion.div initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }}
            className="mb-6 rounded-2xl bg-gradient-to-r from-violet-700 via-violet-600 to-violet-500 text-white p-5 sm:p-6 flex items-center gap-4 shadow-lg shadow-violet-600/20">
            <span className="w-12 h-12 rounded-2xl bg-white/20 flex items-center justify-center shrink-0">
              <Wallet size={24} />
            </span>
            <div className="min-w-0 flex-1">
              <div className="text-xs uppercase tracking-widest font-semibold text-violet-100">Cash in hand — overall</div>
              <div className="text-2xl sm:text-3xl font-black break-words">{inr(data.cash_in_hand)}</div>
              <p className="text-xs sm:text-sm text-violet-100 mt-0.5">
                All-time, across everything you have earned, spent, bought and borrowed. It can never go below ₹0.
              </p>
            </div>
            <Link to="/transactions" className="hidden sm:inline-flex shrink-0 text-xs font-semibold bg-white/20 hover:bg-white/30 rounded-full px-4 py-2 transition">
              See transactions →
            </Link>
          </motion.div>

          {/* Stat cards */}
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-4 mb-6">
            {statCards.map((s, i) => (
              <motion.div key={s.label} initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: i * 0.06 }}>
                <Card className="p-5">
                  <div className={`w-10 h-10 rounded-xl bg-gradient-to-br ${s.tint} flex items-center justify-center text-white mb-3`}>
                    <s.icon size={19} />
                  </div>
                  <div className="text-xs uppercase tracking-wide text-[#6B6390] dark:text-[#C4B5FD] font-semibold">{s.label}</div>
                  <div className="text-xl sm:text-2xl font-black text-[#24143D] dark:text-[#F5F3FF] mt-1 break-words">{s.value}</div>
                </Card>
              </motion.div>
            ))}
          </div>

          <div className="grid lg:grid-cols-2 gap-6 mb-6">
            {/* Where the money went — EVERYTHING out, expenses plus assets */}
            <Card className="p-5">
              <div className="flex items-center justify-between mb-2">
                <h2 className="font-bold text-[#24143D] dark:text-[#F5F3FF]">Where your money went</h2>
                <Link to="/analytics" className="text-sm text-violet-600 dark:text-violet-300 font-semibold inline-flex items-center gap-1">Analytics <ArrowRight size={14} /></Link>
              </div>
              {(() => {
                const slices = (data.money_out_categories?.length ? data.money_out_categories : null)
                  || (data.top_expense_categories || []).map((c) => ({ ...c, kind: 'expense' as const }));
                const totalOut = slices.reduce((s, c) => s + (parseFloat(String(c.amount)) || 0), 0);
                if (slices.length === 0) {
                  return (
                    <EmptyState icon={<BarChart3 size={24} />} title="No spending yet this month"
                      hint="Add an expense with the dialog box above and it will show up here, broken down by category." />
                  );
                }
                return (
                  <>
                    <div className="h-64 relative">
                      <ResponsiveContainer width="100%" height="100%">
                        <PieChart>
                          <Pie data={slices.map((c) => ({ ...c, amount: Number(c.amount) }))} dataKey="amount" nameKey="category" innerRadius={55} outerRadius={85} paddingAngle={2}>
                            {slices.map((c, i) => <Cell key={i} fill={c.color || `hsl(${i * 60 + 260}, 70%, 60%)`} />)}
                          </Pie>
                          <Tooltip content={<PieTooltip />} />
                        </PieChart>
                      </ResponsiveContainer>
                      <DonutCenter total={totalOut} label="money out" />
                    </div>
                    <ul className="mt-2 space-y-1.5">
                      {slices.map((c) => (
                        <li key={c.category} className="flex items-center gap-2 text-sm">
                          <span className="w-3 h-3 rounded-full shrink-0" style={{ background: c.color || '#7C3AED' }} />
                          <span className="flex-1 truncate text-[#24143D] dark:text-[#F5F3FF]">{c.category}</span>
                          {c.kind === 'asset' && (
                            <span className="text-[10px] font-bold uppercase tracking-wide px-1.5 py-0.5 rounded-full bg-violet-600/10 text-violet-700 dark:text-violet-300">asset</span>
                          )}
                          <span className="font-semibold">{inr(c.amount)}</span>
                          <span className="text-[#6B6390] w-12 text-right">{Number(c.share_pct).toFixed(0)}%</span>
                        </li>
                      ))}
                    </ul>
                  </>
                );
              })()}
            </Card>

            {/* Daily flow — income, expenses AND assets */}
            <Card className="p-5">
              <h2 className="font-bold text-[#24143D] dark:text-[#F5F3FF] mb-2">Daily flow — {monthName}</h2>
              {(!data.daily || data.daily.every((d) => Number(d.income) === 0 && Number(d.expense) === 0 && Number(d.assets || 0) === 0)) ? (
                <EmptyState icon={<BarChart3 size={24} />} title="No daily activity yet"
                  hint="Once you record income or spending, this chart shows your day-by-day flow for the month." />
              ) : (
                <div className="h-64">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={data.daily.map((d) => ({ ...d, income: Number(d.income), expense: Number(d.expense), assets: Number(d.assets || 0) }))}>
                      <XAxis dataKey="date" tickFormatter={(d: string) => d.slice(8)} tick={{ fontSize: 11 }} />
                      <YAxis tickFormatter={(v: number) => `₹${Math.round(v / 1000)}k`} tick={{ fontSize: 11 }} width={48} />
                      <Tooltip content={<ChartTooltip />} cursor={HOVER_CURSOR} />
                      <Bar dataKey="income" fill={CHART_COLORS.income} radius={[4, 4, 0, 0]} />
                      <Bar dataKey="expense" fill={CHART_COLORS.expense} radius={[4, 4, 0, 0]} />
                      <Bar dataKey="assets" fill={CHART_COLORS.assets} radius={[4, 4, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              )}
              <div className="flex flex-wrap gap-4 text-xs text-[#6B6390] mt-2">
                <span className="flex items-center gap-1.5"><span className="w-3 h-3 rounded" style={{ background: CHART_COLORS.income }} /> Income</span>
                <span className="flex items-center gap-1.5"><span className="w-3 h-3 rounded" style={{ background: CHART_COLORS.expense }} /> Expense</span>
                <span className="flex items-center gap-1.5"><span className="w-3 h-3 rounded" style={{ background: CHART_COLORS.assets }} /> Assets</span>
              </div>
            </Card>
          </div>

          {/* Recent transactions */}
          <Card className="p-5">
            <div className="flex items-center justify-between mb-3">
              <h2 className="font-bold text-[#24143D] dark:text-[#F5F3FF]">Recent transactions</h2>
              <Link to="/transactions" className="text-sm text-violet-600 dark:text-violet-300 font-semibold inline-flex items-center gap-1">View all <ArrowRight size={14} /></Link>
            </div>
            {recent.length === 0 ? (
              <EmptyState icon={<Rocket size={24} />} title="Nothing recorded yet"
                hint="Your first transaction is one sentence away — type it in the “Tell ORION…” box at the top." />
            ) : (
              <ul className="divide-y divide-[#E9E4F5] dark:divide-[#3B2A5E]">
                {recent.map((t) => (
                  <li key={t.id} className="flex items-center gap-3 py-3">
                    <span className="w-2.5 h-2.5 rounded-full shrink-0" style={{ background: t.category_color || (t.type === 'income' ? '#16A34A' : '#DC2626') }} />
                    <div className="flex-1 min-w-0">
                      <div className="text-sm font-semibold text-[#24143D] dark:text-[#F5F3FF] truncate">{t.description || t.category_name || t.type}</div>
                      <div className="text-xs text-[#6B6390]">{fmtDate(t.date)}{t.category_name ? ` · ${t.category_name}` : ''}</div>
                    </div>
                    <span className={`text-sm font-bold ${t.type === 'income' ? 'text-green-600' : 'text-red-600'}`}>
                      {t.type === 'income' ? '+' : '−'}{inr(t.amount)}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </>
      )}
    </div>
  );
}
