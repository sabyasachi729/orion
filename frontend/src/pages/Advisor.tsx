import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Sparkles, CheckCircle2, Info, AlertTriangle } from 'lucide-react';
import { api } from '../lib/api';
import { useApp } from '../context/AppContext';
import { Card, EmptyState, PageHeader } from '../components/ui';

interface Insight { level: 'good' | 'info' | 'warning'; title: string; detail: string }
/** The backend returns the month as a "YYYY-MM" string plus a readable
 *  label and the user's first name. (An earlier version typed `month`
 *  as {year, month} while the API sent a string — so the header rendered
 *  "Insights for -undefined". The shape below matches the API exactly.) */
interface AdvisorData { month?: string; month_label?: string; first_name?: string | null; insights: Insight[] }

const LEVEL_STYLE: Record<string, { icon: any; ring: string; bg: string; text: string; label: string }> = {
  good: { icon: CheckCircle2, ring: 'border-green-600/40', bg: 'bg-green-600/10', text: 'text-green-700 dark:text-green-300', label: 'Looking good' },
  info: { icon: Info, ring: 'border-violet-600/40', bg: 'bg-violet-600/10', text: 'text-violet-700 dark:text-violet-300', label: 'Worth knowing' },
  warning: { icon: AlertTriangle, ring: 'border-amber-500/40', bg: 'bg-amber-500/10', text: 'text-amber-600 dark:text-amber-300', label: 'Watch out' },
};

export default function Advisor() {
  const { workspace } = useApp();
  const [data, setData] = useState<AdvisorData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setLoading(true);
    api.get<AdvisorData>('/advisor')
      .then((d) => { setData(d); setError(null); })
      .catch((e: any) => setError(e?.message || 'Could not load advice.'))
      .finally(() => setLoading(false));
  }, [workspace?.id]);

  return (
    <div>
      <PageHeader title="Advisor" subtitle="ORION reads your month and tells you plainly what is going well and what needs attention." />

      {loading ? <p className="text-sm text-[#6B6390]">Reading your month…</p>
        : error ? <div className="px-4 py-3 rounded-xl bg-red-600/10 border border-red-600/30 text-red-600 dark:text-red-300 text-sm">{error}</div>
        : !data || data.insights.length === 0 ? (
          <Card><EmptyState icon={<Sparkles size={26} />} title="No insights yet"
            hint="Record income and spending for this month and ORION will spot patterns — savings rate, top categories, budget pressure — and lay them out here in plain words."
            action={<Link to="/" className="gradient-btn text-white font-semibold rounded-xl px-5 py-2.5 text-sm">Go to the Dashboard</Link>} /></Card>
        ) : (
          <div className="space-y-4">
            {data.month_label && (
              <p className="text-sm text-[#6B6390] dark:text-[#C4B5FD]">
                {data.first_name
                  ? `Insights for ${data.first_name} — ${data.month_label}, based on your recorded transactions and budgets.`
                  : `Insights for ${data.month_label}, based on your recorded transactions and budgets.`}
              </p>
            )}
            {data.insights.map((ins, i) => {
              const s = LEVEL_STYLE[ins.level] || LEVEL_STYLE.info;
              const Icon = s.icon;
              return (
                <Card key={i} className={`p-5 border ${s.ring}`}>
                  <div className="flex items-start gap-3">
                    <span className={`w-10 h-10 rounded-xl ${s.bg} ${s.text} flex items-center justify-center shrink-0`}>
                      <Icon size={19} />
                    </span>
                    <div>
                      <div className="flex flex-wrap items-center gap-2">
                        <h3 className="font-bold text-[#24143D] dark:text-[#F5F3FF]">{ins.title}</h3>
                        <span className={`text-[10px] font-bold uppercase tracking-wide px-2 py-0.5 rounded-full ${s.bg} ${s.text}`}>{s.label}</span>
                      </div>
                      <p className="text-sm text-[#24143D] dark:text-[#C4B5FD] mt-1">{ins.detail}</p>
                    </div>
                  </div>
                </Card>
              );
            })}
            <p className="text-xs text-[#6B6390] pt-1">
              These insights are simple rules over your own data — income, spending, assets, savings and budget usage — not financial advice from a person.
            </p>
          </div>
        )}
    </div>
  );
}
