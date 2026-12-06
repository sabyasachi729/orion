import { useState } from 'react';
import { Upload, Download, FileSpreadsheet, CheckCircle2, AlertTriangle, Loader2 } from 'lucide-react';
import { api } from '../lib/api';
import { Card, EmptyState, PageHeader, btnGhost, btnPrimary, showToast } from '../components/ui';

interface PreviewRow { date: string; type: string; amount: string | number; category: string; description: string }
interface PreviewResult {
  filename: string; total_rows: number; valid_rows: number;
  problems: string[]; duplicates: number; preview: PreviewRow[];
}
interface ConfirmResult { ok: boolean; accepted: number; skipped: number; problems: string[] }

export default function ImportExport() {
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<PreviewResult | null>(null);
  const [previewBusy, setPreviewBusy] = useState(false);
  const [confirmBusy, setConfirmBusy] = useState(false);
  const [result, setResult] = useState<ConfirmResult | null>(null);
  const [error, setError] = useState<string | null>(null);

  const onFile = (f: File | null) => {
    setFile(f); setPreview(null); setResult(null); setError(null);
    if (f && !f.name.toLowerCase().endsWith('.csv')) setError('Please choose a .csv file.');
  };

  const doPreview = async () => {
    if (!file) { setError('Choose a CSV file first.'); return; }
    const form = new FormData();
    form.append('file', file);
    setPreviewBusy(true); setError(null);
    try {
      const r = await api.postForm<PreviewResult>('/import/preview', form);
      setPreview(r);
    } catch (e: any) { setError(e?.message || 'Could not preview the file.'); } finally { setPreviewBusy(false); }
  };

  const doConfirm = async () => {
    if (!file) return;
    const form = new FormData();
    form.append('file', file);
    setConfirmBusy(true); setError(null);
    try {
      const r = await api.postForm<ConfirmResult>('/import/confirm', form);
      setResult(r);
      showToast(`Import complete — ${r.accepted} accepted, ${r.skipped} skipped.`);
    } catch (e: any) { setError(e?.message || 'Import failed.'); } finally { setConfirmBusy(false); }
  };

  const doExport = () => {
    // Same-origin CSV download; the session cookie goes along automatically.
    window.location.href = '/api/v1/export/transactions';
  };

  const downloadTemplate = () => {
    const csv = 'date,type,amount,category,description\n2026-12-01,expense,850,Groceries,Weekly supermarket run\n2026-12-01,income,50000,Salary,December salary\n';
    const url = URL.createObjectURL(new Blob([csv], { type: 'text/csv' }));
    const a = document.createElement('a');
    a.href = url; a.download = 'orion-import-template.csv'; a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div>
      <PageHeader title="Import / Export" subtitle="Bring transactions in from a CSV, or take all of yours out." />

      <div className="grid lg:grid-cols-2 gap-6">
        <Card className="p-6">
          <h2 className="font-bold flex items-center gap-2 mb-1"><Upload size={18} className="text-violet-600" /> Import from CSV</h2>
          <p className="text-sm text-[#6B6390] dark:text-[#C4B5FD] mb-4">
            Columns: <code className="text-xs orion-seg px-1.5 py-0.5 rounded">date, type, amount, category, description</code>.
            Dates as YYYY-MM-DD or DD/MM/YYYY. Type is <code className="text-xs orion-seg px-1 py-0.5 rounded">income</code> or <code className="text-xs orion-seg px-1 py-0.5 rounded">expense</code>.
          </p>
          <label className="block border-2 border-dashed border-violet-300 dark:border-violet-600/40 rounded-2xl p-6 text-center cursor-pointer hover:bg-violet-600/5 transition">
            <FileSpreadsheet size={28} className="mx-auto text-violet-600 mb-2" />
            <span className="text-sm font-semibold block">{file ? file.name : 'Choose a CSV file'}</span>
            <span className="text-xs text-[#6B6390]">{file ? `${(file.size / 1024).toFixed(1)} KB — click to pick a different file` : 'Only .csv files'}</span>
            <input type="file" accept=".csv" className="hidden" onChange={(e) => onFile(e.target.files?.[0] || null)} />
          </label>
          <div className="flex flex-wrap gap-2 mt-4">
            <button onClick={doPreview} disabled={!file || previewBusy} className={btnPrimary}>
              {previewBusy && <Loader2 size={16} className="animate-spin" />} Preview import
            </button>
            <button onClick={downloadTemplate} className={btnGhost}>Download template</button>
          </div>
          {error && <div className="mt-4 px-4 py-3 rounded-xl bg-red-600/10 border border-red-600/30 text-red-600 dark:text-red-300 text-sm">{error}</div>}

          {preview && (
            <div className="mt-5">
              <div className="flex flex-wrap gap-x-5 gap-y-1 text-sm mb-3">
                <span><b>{preview.total_rows}</b> rows in file</span>
                <span className="text-green-600"><b>{preview.valid_rows}</b> valid</span>
                <span className="text-amber-500"><b>{preview.duplicates}</b> duplicates</span>
              </div>
              {preview.problems?.length > 0 && (
                <div className="mb-3 px-4 py-3 rounded-xl bg-amber-500/10 border border-amber-500/30 text-amber-700 dark:text-amber-300 text-sm">
                  <span className="font-bold flex items-center gap-1.5"><AlertTriangle size={15} /> Problems found:</span>
                  <ul className="list-disc list-inside mt-1 space-y-0.5">
                    {preview.problems.slice(0, 8).map((p, i) => <li key={i}>{p}</li>)}
                    {preview.problems.length > 8 && <li>…and {preview.problems.length - 8} more.</li>}
                  </ul>
                </div>
              )}
              {preview.preview?.length > 0 && (
                <div className="overflow-x-auto rounded-xl border border-[#E9E4F5] dark:border-[#3B2A5E]">
                  <table className="w-full text-sm">
                    <thead>
                      <tr className="text-left text-xs uppercase tracking-wide text-[#6B6390] orion-table-head">
                        <th className="px-3 py-2">Date</th><th className="px-3 py-2">Type</th><th className="px-3 py-2">Amount</th><th className="px-3 py-2">Category</th><th className="px-3 py-2">Description</th>
                      </tr>
                    </thead>
                    <tbody>
                      {preview.preview.slice(0, 10).map((r, i) => (
                        <tr key={i} className="border-t border-[#E9E4F5] dark:border-[#3B2A5E]">
                          <td className="px-3 py-2 whitespace-nowrap">{r.date}</td>
                          <td className={`px-3 py-2 capitalize ${r.type === 'income' ? 'text-green-600' : 'text-red-600'}`}>{r.type}</td>
                          <td className="px-3 py-2">{r.amount}</td>
                          <td className="px-3 py-2">{r.category}</td>
                          <td className="px-3 py-2">{r.description}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
              <button onClick={doConfirm} disabled={confirmBusy || preview.valid_rows === 0} className={btnPrimary + ' mt-4'}>
                {confirmBusy && <Loader2 size={16} className="animate-spin" />}
                Import {preview.valid_rows} valid row{preview.valid_rows === 1 ? '' : 's'}
              </button>
            </div>
          )}

          {result && (
            <div className="mt-5 px-4 py-3 rounded-xl bg-green-600/10 border border-green-600/30 text-green-800 dark:text-green-300 text-sm flex gap-2">
              <CheckCircle2 size={17} className="shrink-0 mt-0.5" />
              <span>Import finished — {result.accepted} accepted, {result.skipped} skipped.
                {result.problems?.length > 0 && ` Problems: ${result.problems.slice(0, 3).join('; ')}`}
              </span>
            </div>
          )}
        </Card>

        <Card className="p-6">
          <h2 className="font-bold flex items-center gap-2 mb-1"><Download size={18} className="text-violet-600" /> Export your data</h2>
          <p className="text-sm text-[#6B6390] dark:text-[#C4B5FD] mb-4">
            Download every transaction in this workspace as a CSV — the same format the importer reads, so you can edit it in a spreadsheet and import it back.
          </p>
          <button onClick={doExport} className={btnPrimary}><Download size={16} /> Download transactions CSV</button>
          <div className="mt-6">
            <EmptyState icon={<FileSpreadsheet size={24} />} title="Your data is yours"
              hint="Exports include date, type, amount, category and description for every transaction in the active workspace. Nothing leaves your account unless you download it." />
          </div>
        </Card>
      </div>
    </div>
  );
}
