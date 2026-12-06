import { useEffect, useMemo, useState } from 'react';
import { BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer, PieChart, Pie, Cell, LineChart, Line, CartesianGrid, Legend } from 'recharts';
import { BarChart3 } from 'lucide-react';
import { api, fmtDate, inr, monthEndISO, monthStartISO } from '../lib/api';
import { useApp } from '../context/AppContext';
import { Card, EmptyState, PageHeader, inputCls, labelCls } from '../components/ui';
import { ChartTooltip, DonutCenter, PieTooltip, CHART_COLORS, HOVER_CURSOR } from '../components/charts';

interface CatRow { category: string; color: string; amount: string | number; share_pct: number }
interface DayRow { date: string; income: string | number; expense: string | number; assets?: string | number }
interface TrendRow { month: string; income: string | number; expense: string | number; assets?: string | number }

export default function Analytics() {
  const { workspace } = useApp();
  const now = new Date();
  const [year, setYear] = useState(now.getFullYear());
  const [month, setMonth] = useState(now.getMonth() + 1);
  const [kind, setKind] = useState<'expense' | 'income'>('expense');
  const [cats, setCats] = useState<CatRow[]>([]);
  const [daily, setDaily] = useState<DayRow[]>([]);
  const [trend, setTrend] = useState<TrendRow[]>([]);
  const [loading, setLoading] = useState(true);

  const start = `${year}-${String(month).padStart(2, '0')}-01`;
  const end = new Date(year, month, 0).toISOString().slice(0, 10);

  const load = async () => {
    setLoading(true);
    try {
      const [c, d, t] = await Promise.all([
        api.get<CatRow[]>(`/analytics/categories?start=${start}&end=${end}&kind=${kind}`),
        api.get<DayRow[]>(`/analytics/daily?start=${start}&end=${end}`),
        api.get<TrendRow[]>(`/analytics/trend?months=12`),
      ]);
      setCats(c); setDaily(d); setTrend(t);
    } catch { /* keep empty */ } finally { setLoading(false); }
  };
  useEffect(() => { load(); }, [workspace?.id, year, month, kind]);

  const total = useMemo(() => cats.reduce((s, c) => s + (parseFloat(String(c.amount)) || 0), 0), [cats]);
  const months = ['January','February','March','April','May','June','July','August','September','October','November','December'];
  // How many months actually have data — the trend line only makes sense
  // with two or more. With one month, the daily running total below is
  // the honest chart instead of two dots floating in an empty chart.
  const monthsWithData = trend.filter((t) => Number(t.income) > 0 || Number(t.expense) > 0 || Number(t.assets || 0) > 0).length;
  const monthLabel = (m: string) => {
    const [y, mo] = m.split('-');
    return `${months[Number(mo) - 1] || ''} ${y}`;
  };
  // Daily running totals for the selected month (cumulative income /
  // expense / assets, day by day).
  const cumulative = useMemo(() => {
    let ci = 0, ce = 0, ca = 0;
    return daily.map((d) => {
      ci += Number(d.income); ce += Number(d.expense); ca += Number(d.assets || 0);
      return { date: d.date, income: ci, expense: ce, assets: ca };
    });
  }, [daily]);

  return (
    <div>
      <PageHeader title="Analytics" subtitle="Patterns in your money — by category, by day, and over the last 12 months." />

      <Card className="p-4 mb-6">
        <div className="flex flex-wrap items-end gap-4">
          <div>
            <label className={labelCls}>Month</label>
            <select className={inputCls} value={month} onChange={(e) => setMonth(parseInt(e.target.value))}>
              {months.map((m, i) => <option key={m} value={i + 1}>{m}</option>)}
            </select>
          </div>
          <div>
            <label className={labelCls}>Year</label>
            <select className={inputCls} value={year} onChange={(e) => setYear(parseInt(e.target.value))}>
              {[0, 1, 2].map((o) => <option key={o} value={now.getFullYear() - o}>{now.getFullYear() - o}</option>)}
            </select>
          </div>
          <div>
            <label className={labelCls}>Show</label>
            <div className="flex gap-1 p-1 rounded-xl orion-seg">
              {(['expense', 'income'] as const).map((k) => (
                <button key={k} onClick={() => setKind(k)}
                  className={`px-4 py-1.5 rounded-lg text-sm font-semibold capitalize ${kind === k ? 'gradient-btn text-white' : 'text-[#6B6390] dark:text-[#C4B5FD]'}`}>
                  {k}
                </button>
              ))}
            </div>
          </div>
          <div className="ml-auto text-sm text-[#6B6390]">Total {kind} in {months[month - 1]} {year}: <b className="text-[#24143D] dark:text-[#F5F3FF]">{inr(total)}</b></div>
        </div>
      </Card>

      {loading ? <p className="text-sm text-[#6B6390]">Crunching the numbers…</p> : (
        <div className="space-y-6">
          <div className="grid lg:grid-cols-2 gap-6">
            <Card className="p-5">
              <h2 className="font-bold mb-2 capitalize">{kind} by category</h2>
              {cats.length === 0 ? (
                <EmptyState icon={<BarChart3 size={24} />} title={`No ${kind} in this month`}
                  hint="Pick another month, or add transactions and come back — the breakdown appears automatically." />
              ) : (
                <>
                  <div className="h-64 relative">
                    <ResponsiveContainer width="100%" height="100%">
                      <PieChart>
                        <Pie data={cats.map((c) => ({ ...c, amount: Number(c.amount) }))} dataKey="amount" nameKey="category" innerRadius={55} outerRadius={85} paddingAngle={2}>
                          {cats.map((c, i) => <Cell key={i} fill={c.color || `hsl(${i * 55 + 250}, 70%, 60%)`} />)}
                        </Pie>
                        <Tooltip content={<PieTooltip />} />
                      </PieChart>
                    </ResponsiveContainer>
                    <DonutCenter total={total} label={`total ${kind}`} />
                  </div>
                  <ul className="space-y-1.5">
                    {cats.map((c) => (
                      <li key={c.category} className="flex items-center gap-2 text-sm">
                        <span className="w-3 h-3 rounded-full shrink-0" style={{ background: c.color || '#7C3AED' }} />
                        <span className="flex-1 truncate">{c.category}</span>
                        <span className="font-semibold">{inr(c.amount)}</span>
                        <span className="text-[#6B6390] w-12 text-right">{Number(c.share_pct).toFixed(0)}%</span>
                      </li>
                    ))}
                  </ul>
                </>
              )}
            </Card>
            <Card className="p-5">
              <h2 className="font-bold mb-2">Daily income vs expense</h2>
              {daily.every((d) => Number(d.income) === 0 && Number(d.expense) === 0 && Number(d.assets || 0) === 0) ? (
                <EmptyState icon={<BarChart3 size={24} />} title="No daily activity in this month"
                  hint="Record a few transactions and this chart will show your day-by-day flow." />
              ) : (
                <div className="h-72">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={daily.map((d) => ({ ...d, income: Number(d.income), expense: Number(d.expense), assets: Number(d.assets || 0) }))}>
                      <XAxis dataKey="date" tickFormatter={(d: string) => d.slice(8)} tick={{ fontSize: 11 }} />
                      <YAxis tickFormatter={(v: number) => `₹${Math.round(v / 1000)}k`} tick={{ fontSize: 11 }} width={48} />
                      <Tooltip content={<ChartTooltip />} cursor={HOVER_CURSOR} />
                      <Bar dataKey="income" fill={CHART_COLORS.income} radius={[3, 3, 0, 0]} />
                      <Bar dataKey="expense" fill={CHART_COLORS.expense} radius={[3, 3, 0, 0]} />
                      <Bar dataKey="assets" fill={CHART_COLORS.assets} radius={[3, 3, 0, 0]} />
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

          <Card className="p-5">
            {monthsWithData < 2 ? (
              <>
                <h2 className="font-bold mb-1">Daily running total — {months[month - 1]} {year}</h2>
                <p className="text-xs text-[#6B6390] mb-2">
                  Only one month of entries so far — add another month of entries to see your 12-month trend.
                </p>
              </>
            ) : (
              <h2 className="font-bold mb-2">12-month trend</h2>
            )}
            {((trend.length === 0 || trend.every((t) => Number(t.income) === 0 && Number(t.expense) === 0 && Number(t.assets || 0) === 0))
              && daily.every((d) => Number(d.income) === 0 && Number(d.expense) === 0 && Number(d.assets || 0) === 0)) ? (
              <EmptyState icon={<BarChart3 size={24} />} title="Not enough history yet"
                hint="The trend line builds up as you record transactions month after month. Keep going — even two months of data starts to show a pattern." />
            ) : monthsWithData < 2 ? (
              <div className="h-72">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={cumulative}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#C4B5FD4" />
                    <XAxis dataKey="date" tickFormatter={(d: string) => d.slice(8)} tick={{ fontSize: 11 }} />
                    <YAxis tickFormatter={(v: number) => `₹${Math.round(v / 1000)}k`} tick={{ fontSize: 11 }} width={48} />
                    <Tooltip content={<ChartTooltip />} />
                    <Legend />
                    <Line type="monotone" dataKey="income" stroke={CHART_COLORS.income} strokeWidth={2.5} dot={false} />
                    <Line type="monotone" dataKey="expense" stroke={CHART_COLORS.expense} strokeWidth={2.5} dot={false} />
                    <Line type="monotone" dataKey="assets" stroke={CHART_COLORS.assets} strokeWidth={2.5} dot={false} />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            ) : (
              <div className="h-72">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={trend.map((t) => ({ ...t, income: Number(t.income), expense: Number(t.expense), assets: Number(t.assets || 0) }))}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#C4B5FD4" />
                    <XAxis dataKey="month" tickFormatter={(m: string) => monthLabel(m)} tick={{ fontSize: 11 }} />
                    <YAxis tickFormatter={(v: number) => `₹${Math.round(v / 1000)}k`} tick={{ fontSize: 11 }} width={48} />
                    <Tooltip content={<ChartTooltip labelFormatter={monthLabel} />} />
                    <Legend />
                    <Line type="monotone" dataKey="income" stroke={CHART_COLORS.income} strokeWidth={2.5} dot={false} />
                    <Line type="monotone" dataKey="expense" stroke={CHART_COLORS.expense} strokeWidth={2.5} dot={false} />
                    <Line type="monotone" dataKey="assets" stroke={CHART_COLORS.assets} strokeWidth={2.5} dot={false} />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            )}
          </Card>
          <p className="text-xs text-[#6B6390]">Range helpers: this month is {monthStartISO()} → {monthEndISO()}.</p>
        </div>
      )}
    </div>
  );
}
