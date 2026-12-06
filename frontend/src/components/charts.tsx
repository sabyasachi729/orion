import { fmtDate, inr } from '../lib/api';

/** Series colours — the same everywhere, so a colour always means the
 *  same thing: green income, red expense, blue assets. */
export const CHART_COLORS = { income: '#16A34A', expense: '#DC2626', assets: '#38BDF8' };

/** The hover highlight for bar charts. Recharts' default cursor is a
 *  solid light rectangle that reads as a data bar on the dark theme —
 *  this is a faint violet tint that can never be mistaken for a bar. */
export const HOVER_CURSOR = { fill: 'rgba(124, 58, 237, 0.08)' };

const TOOLTIP_BOX =
  'rounded-xl border border-[#E9E4F5] dark:border-[#3B2A5E] bg-white dark:bg-[#211633] ' +
  'px-3 py-2 shadow-lg text-sm min-w-[170px]';
const TOOLTIP_TITLE = 'font-bold text-[#24143D] dark:text-[#F5F3FF] mb-1';
const TOOLTIP_ROW = 'flex items-center gap-2 text-[#24143D] dark:text-[#F5F3FF]';

const SERIES_LABEL: Record<string, string> = {
  income: 'Income',
  expense: 'Expense',
  assets: 'Assets',
};

/** Shared tooltip for the daily bar charts (Dashboard + Analytics).
 *  Every line is readable in both themes, amounts are Indian-formatted,
 *  and a day with no activity says so instead of showing useless zeros.
 *  `labelFormatter` overrides the date header (the trend chart passes a
 *  month label instead of a day). */
export function ChartTooltip({ active, payload, label, labelFormatter }: any) {
  if (!active || !payload || payload.length === 0) return null;
  const allZero = payload.every((p: any) => Number(p.value) === 0);
  const title = labelFormatter ? labelFormatter(label) : fmtDate(label);
  if (allZero) {
    return (
      <div className={TOOLTIP_BOX}>
        <div className={TOOLTIP_TITLE}>{title}</div>
        <div className="text-[#6B6390] dark:text-[#C4B5FD]">No activity on this day</div>
      </div>
    );
  }
  return (
    <div className={TOOLTIP_BOX}>
      <div className={TOOLTIP_TITLE}>{title}</div>
      {payload.map((p: any) => (
        <div key={String(p.dataKey)} className={TOOLTIP_ROW}>
          <span className="w-2.5 h-2.5 rounded-full shrink-0" style={{ background: p.fill || p.color || p.stroke }} />
          <span>{SERIES_LABEL[String(p.dataKey)] || String(p.name)}</span>
          <span className="ml-auto font-semibold pl-3">{inr(Number(p.value))}</span>
        </div>
      ))}
    </div>
  );
}

/** Shared tooltip for the donuts: name, Indian-formatted amount and share. */
export function PieTooltip({ active, payload }: any) {
  if (!active || !payload || payload.length === 0) return null;
  const p = payload[0];
  const d = p.payload || {};
  return (
    <div className={TOOLTIP_BOX}>
      <div className={TOOLTIP_ROW}>
        <span className="w-2.5 h-2.5 rounded-full shrink-0" style={{ background: d.color || p.fill }} />
        <span className="font-semibold">{p.name}</span>
        {d.kind === 'asset' && (
          <span className="text-[10px] font-bold uppercase tracking-wide px-1.5 py-0.5 rounded-full bg-violet-600/10 text-violet-700 dark:text-violet-300">asset</span>
        )}
      </div>
      <div className="flex items-center gap-2 mt-1 text-[#24143D] dark:text-[#F5F3FF]">
        <span>{inr(Number(p.value))}</span>
        <span className="ml-auto text-[#6B6390] dark:text-[#C4B5FD]">
          {Number(d.share_pct ?? 0).toFixed(1)}%{d.kind ? ' of money out' : ''}
        </span>
      </div>
    </div>
  );
}

/** Centre label for a donut: the total, sitting in the hole. Rendered as
 *  an overlay inside the (relative) chart container. */
export function DonutCenter({ total, label }: { total: number; label: string }) {
  return (
    <div className="absolute inset-0 flex flex-col items-center justify-center pointer-events-none">
      <div className="text-xl font-black text-[#24143D] dark:text-[#F5F3FF]">{inr(total)}</div>
      <div className="text-[11px] text-[#6B6390] dark:text-[#C4B5FD] font-semibold">{label}</div>
    </div>
  );
}
