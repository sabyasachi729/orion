import { useEffect, useState } from 'react';
import { CloudSun, TrendingUp, TrendingDown, Minus, Info } from 'lucide-react';
import { LineChart, Line, XAxis, YAxis, Tooltip, ResponsiveContainer, CartesianGrid, Legend } from 'recharts';
import { api, inr } from '../lib/api';
import { useApp } from '../context/AppContext';
import { Card, EmptyState, PageHeader, inputCls } from '../components/ui';

interface ForecastData {
  ready: boolean;
  months_used?: number;
  method?: string;
  monthly_change?: number;
  trend_direction?: string;
  uncertainty_std?: number;
  history: { month: string; expense: number }[];
  projections: { month: string; trend_estimate: number; average_estimate: number; low: number; high: number }[];
  note?: string;
  reason?: string;
}

export default function Forecast() {
  const { workspace } = useApp();
  const [monthsAhead, setMonthsAhead] = useState(3);
  const [data, setData] = useState<ForecastData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = async () => {
    setLoading(true);
    try {
      setData(await api.get<ForecastData>(`/forecast?months_ahead=${monthsAhead}`));
      setError(null);
    } catch (e: any) { setError(e?.message || 'Could not load the forecast.'); } finally { setLoading(false); }
  };
  useEffect(() => { load(); }, [workspace?.id, monthsAhead]);

  const chartData = data ? [
    ...(data.history || []).map((h) => ({ month: h.month, actual: Number(h.expense), estimate: null as number | null, low: null as number | null, high: null as number | null })),
    ...(data.projections || []).map((p) => ({ month: p.month, actual: null as number | null, estimate: Number(p.trend_estimate), low: Number(p.low), high: Number(p.high) })),
  ] : [];

  const TrendIcon = data?.trend_direction === 'rising' ? TrendingUp : data?.trend_direction === 'falling' ? TrendingDown : Minus;

  return (
    <div>
      <PageHeader title="Forecast" subtitle="Where your spending is heading, based on your own history — estimates, never facts."
        actions={
          <select className={inputCls + ' !w-auto'} value={monthsAhead} onChange={(e) => setMonthsAhead(parseInt(e.target.value))}>
            <option value={3}>Next 3 months</option>
            <option value={6}>Next 6 months</option>
            <option value={12}>Next 12 months</option>
          </select>
        } />

      {loading ? <p className="text-sm text-[#6B6390]">Looking at your history…</p>
        : error ? <div className="px-4 py-3 rounded-xl bg-red-600/10 border border-red-600/30 text-red-600 dark:text-red-300 text-sm">{error}</div>
        : !data ? null
        : !data.ready ? (
          <Card><EmptyState icon={<CloudSun size={26} />} title="Not enough history to forecast yet"
            hint={data.reason || 'ORION needs at least a few months of spending history before it can project ahead. Keep recording transactions and check back — the forecast appears automatically.'} /></Card>
        ) : (
          <div className="space-y-6">
            <div className="grid sm:grid-cols-3 gap-4">
              <Card className="p-5">
                <div className="flex items-center gap-2 text-xs uppercase tracking-wide text-[#6B6390] font-semibold"><TrendIcon size={15} /> Trend direction</div>
                <div className="text-2xl font-black mt-1 capitalize">{data.trend_direction || '—'}</div>
                <div className="text-xs text-[#6B6390] mt-1">
                  {data.monthly_change !== undefined ? `${data.monthly_change >= 0 ? '+' : ''}${inr(data.monthly_change)} per month` : ''} · based on {data.months_used} month{data.months_used === 1 ? '' : 's'}
                </div>
              </Card>
              <Card className="p-5">
                <div className="text-xs uppercase tracking-wide text-[#6B6390] font-semibold">Next month estimate</div>
                <div className="text-2xl font-black mt-1">{data.projections[0] ? inr(data.projections[0].trend_estimate) : '—'}</div>
                <div className="text-xs text-[#6B6390] mt-1">
                  {data.projections[0] ? `Likely range ${inr(data.projections[0].low)} – ${inr(data.projections[0].high)}` : ''}
                </div>
              </Card>
              <Card className="p-5">
                <div className="text-xs uppercase tracking-wide text-[#6B6390] font-semibold">Uncertainty</div>
                <div className="text-2xl font-black mt-1">{data.uncertainty_std !== undefined ? `± ${inr(data.uncertainty_std)}` : '—'}</div>
                <div className="text-xs text-[#6B6390] mt-1">Month-to-month swing in your spending</div>
              </Card>
            </div>

            <Card className="p-5">
              <h2 className="font-bold mb-1">History vs projection</h2>
              <p className="text-xs text-[#6B6390] mb-3">Solid line: what you actually spent. Dashed line: the projection, with its likely range.</p>
              <div className="h-72">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={chartData}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#C4B5FD4" />
                    <XAxis dataKey="month" tick={{ fontSize: 11 }} />
                    <YAxis tickFormatter={(v: number) => `₹${Math.round(v / 1000)}k`} tick={{ fontSize: 11 }} width={48} />
                    <Tooltip formatter={(v: any) => inr(Number(v))} />
                    <Legend />
                    <Line type="monotone" dataKey="actual" name="Actual spending" stroke="#7C3AED" strokeWidth={2.5} dot={false} connectNulls />
                    <Line type="monotone" dataKey="estimate" name="Projected" stroke="#A78BFA" strokeWidth={2.5} strokeDasharray="6 4" dot={false} connectNulls />
                    <Line type="monotone" dataKey="low" name="Low" stroke="#C4B5FD" strokeWidth={1.5} strokeDasharray="3 3" dot={false} connectNulls />
                    <Line type="monotone" dataKey="high" name="High" stroke="#C4B5FD" strokeWidth={1.5} strokeDasharray="3 3" dot={false} connectNulls />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </Card>

            <Card className="p-5">
              <h2 className="font-bold mb-3">Month-by-month projections</h2>
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead>
                    <tr className="text-left text-xs uppercase tracking-wide text-[#6B6390] border-b border-[#E9E4F5] dark:border-[#3B2A5E]">
                      <th className="py-2 pr-3">Month</th>
                      <th className="py-2 pr-3">Trend estimate</th>
                      <th className="py-2 pr-3">Average estimate</th>
                      <th className="py-2 pr-3">Likely low</th>
                      <th className="py-2">Likely high</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.projections.map((p) => (
                      <tr key={p.month} className="border-b border-[#E9E4F5] dark:border-[#3B2A5E]/70">
                        <td className="py-2.5 pr-3 font-semibold">{p.month}</td>
                        <td className="py-2.5 pr-3">{inr(p.trend_estimate)}</td>
                        <td className="py-2.5 pr-3">{inr(p.average_estimate)}</td>
                        <td className="py-2.5 pr-3 text-[#6B6390]">{inr(p.low)}</td>
                        <td className="py-2.5 text-[#6B6390]">{inr(p.high)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Card>

            <div className="rounded-2xl border border-violet-600/30 bg-violet-600/10 p-4 flex gap-3 text-sm">
              <Info size={18} className="text-violet-600 shrink-0 mt-0.5" />
              <div className="text-[#24143D] dark:text-[#F5F3FF]">
                <span className="font-semibold">How this works: </span>
                {data.method || 'Linear trend on your monthly expenses.'} {data.note || 'These are estimates based on your past spending, not facts — life changes, and so will the numbers.'}
              </div>
            </div>
          </div>
        )}
    </div>
  );
}
