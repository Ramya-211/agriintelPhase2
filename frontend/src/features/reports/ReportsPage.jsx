import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { FileDown, FileText, Table2 } from 'lucide-react';
import PageHeader from '../../components/layout/PageHeader.jsx';
import { Card, CardHeader } from '../../components/ui/Card.jsx';
import Button from '../../components/ui/Button.jsx';
import Banner from '../../components/ui/Banner.jsx';
import Select from '../../components/ui/Select.jsx';
import { QueryError } from '../../components/ui/DataBoundary.jsx';
import { useFarms, useCycles } from '../farms/shared.jsx';
import { API_BASE, api, qs, getSelectedFarm } from '../../lib/apiClient.js';
import { titleCase } from '../../lib/format.js';
import './reports.css';

/** Download through fetch so auth cookies are sent and a failure can be shown instead of saving an error page as a file. */
export async function downloadReport(category, fmt, params) {
  let res;
  try {
    res = await fetch(`${API_BASE}/api/reports/${category}.${fmt}${qs(params)}`, {
      credentials: 'include', headers: getSelectedFarm() ? { 'X-Farm-Id': getSelectedFarm() } : undefined });
  } catch { throw new Error("We couldn't reach the server. Check your connection and try again."); }
  if (!res.ok) {
    let msg = 'The report could not be created. Please try again.';
    try { const j = await res.json(); if (j?.error?.message) msg = j.error.message; } catch { /* not JSON */ }
    throw new Error(msg);
  }
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url; a.download = `agriintel-${category}.${fmt}`;
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function ReportRow({ report, params }) {
  const [busy, setBusy] = useState('');
  const [err, setErr] = useState('');
  const [open, setOpen] = useState(false);
  const preview = useQuery({ queryKey: ['report-preview', report.key, params], queryFn: () => api.get(`/reports/preview/${report.key}${qs(params)}`), enabled: open, retry: false });
  const go = async (fmt) => {
    setBusy(fmt); setErr('');
    try { await downloadReport(report.key, fmt, params); } catch (e) { setErr(e.message); } finally { setBusy(''); }
  };
  return (
    <li className="report-row">
      <div className="report-row__icon" aria-hidden="true"><FileText size={20} /></div>
      <div className="report-row__body">
        <div className="report-row__title">{report.title}</div>
        <div className="small muted">{report.description}</div>
        {err && <p className="field__error" role="alert">{err}</p>}
        {open && (
          <div className="report-preview">
            {preview.isLoading && <p className="small muted">Loading preview…</p>}
            {preview.isError && <QueryError error={preview.error} onRetry={() => preview.refetch()} />}
            {preview.isSuccess && (preview.data.total === 0
              ? <p className="small muted">No records match these filters, so the report would be empty.</p>
              : <div className="table-wrap"><table className="table"><caption className="sr-only">Preview of {report.title}</caption>
                <thead><tr>{preview.data.columns.map((c) => <th key={c}>{c}</th>)}</tr></thead>
                <tbody>{preview.data.rows.map((r, i) => <tr key={i}>{r.map((v, j) => <td key={j}>{String(v ?? '')}</td>)}</tr>)}</tbody></table>
                <p className="xs">Showing {preview.data.rows.length} of {preview.data.total} rows.</p></div>)}
          </div>)}
      </div>
      <div className="report-row__actions">
        <Button variant="secondary" size="sm" onClick={() => setOpen((o) => !o)} aria-expanded={open}>{open ? 'Hide preview' : 'Preview'}</Button>
        <Button size="sm" loading={busy === 'pdf'} onClick={() => go('pdf')} aria-label={`Download ${report.title} as PDF`}><FileDown size={14} /> PDF</Button>
        <Button variant="secondary" size="sm" loading={busy === 'csv'} onClick={() => go('csv')} aria-label={`Download ${report.title} as CSV`}><Table2 size={14} /> CSV</Button>
      </div>
    </li>
  );
}

export default function ReportsPage() {
  const catalog = useQuery({ queryKey: ['reports'], queryFn: () => api.get('/reports'), retry: false });
  const farms = useFarms();
  const [f, setF] = useState({ farm_id: '', cycle_id: '', date_from: '', date_to: '' });
  const cycles = useCycles(f.farm_id ? `?farm_id=${f.farm_id}` : '');
  const set = (k) => (v) => setF((s) => ({ ...s, [k]: v, ...(k === 'farm_id' ? { cycle_id: '' } : {}) }));
  const badRange = f.date_from && f.date_to && f.date_from > f.date_to;
  const params = { farm_id: f.farm_id, cycle_id: f.cycle_id, ...(badRange ? {} : { date_from: f.date_from, date_to: f.date_to }) };
  return (
    <>
      <PageHeader title="Reports" subtitle="Generate and download reports about your farms and crops." />
      <div className="stack">
        <Card>
          <CardHeader title="Filters" subtitle="Leave blank to include everything you own." />
          <div className="form-grid">
            <Select label="Farm" value={f.farm_id} onChange={set('farm_id')} placeholder="All farms"
              options={(farms.data?.items ?? []).map((x) => ({ value: String(x.id), label: x.name }))} />
            <Select label="Crop cycle" value={f.cycle_id} onChange={set('cycle_id')} placeholder="All crops"
              options={(cycles.data?.items ?? []).map((c) => ({ value: String(c.id), label: `${titleCase(c.crop)}${c.variety ? ` (${c.variety})` : ''}` }))} />
            <label className="field"><span className="field__label">From</span><input className="input" type="date" value={f.date_from} onChange={(e) => set('date_from')(e.target.value)} /></label>
            <label className="field"><span className="field__label">To</span><input className="input" type="date" value={f.date_to} onChange={(e) => set('date_to')(e.target.value)} /></label>
          </div>
          {badRange && <Banner tone="warn" className="mt" title="Check the dates">“From” is after “To”, so the date filter is being ignored.</Banner>}
        </Card>
        <Card>
          <CardHeader title="Available reports" subtitle="Reports contain only your own records. Estimates and model outputs are labelled as such." />
          {catalog.isLoading && <p className="small muted">Loading…</p>}
          {catalog.isError && <QueryError error={catalog.error} onRetry={() => catalog.refetch()} />}
          {catalog.isSuccess && <ul className="report-list">{catalog.data.reports.map((r) => <ReportRow key={r.key} report={r} params={params} />)}</ul>}
        </Card>
      </div>
    </>
  );
}
