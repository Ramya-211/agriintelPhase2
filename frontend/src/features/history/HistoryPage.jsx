import { useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import PageHeader from '../../components/layout/PageHeader.jsx';
import { Card, CardHeader } from '../../components/ui/Card.jsx';
import Button from '../../components/ui/Button.jsx';
import Badge, { DemoBadge } from '../../components/ui/Badge.jsx';
import Banner from '../../components/ui/Banner.jsx';
import { EmptyState } from '../../components/ui/States.jsx';
import DataBoundary from '../../components/ui/DataBoundary.jsx';
import { CropResult } from '../crop/CropAdvisorPage.jsx';
import { YieldResult } from '../yield/YieldPage.jsx';
import { api, qs } from '../../lib/apiClient.js';
import { KIND_LABEL, fmtDateTime } from '../../lib/format.js';

const PAGE = 15;

export function HistoryDetail() {
  const { id } = useParams();
  const q = useQuery({ queryKey: ['history', 'detail', id], queryFn: () => api.get(`/history/${id}`), retry: false });
  return (
    <>
      <PageHeader title="Saved analysis" subtitle="Exactly as it was run." actions={<Link className="ag-btn ag-btn--secondary ag-btn--md" to="/app/history">All history</Link>} />
      <DataBoundary query={q}>
        {(h) => {
          const r = { ...h.output, id: h.id, created_at: h.created_at, is_demo: h.is_demo };
          return (
            <div className="stack">
              <Card variant="flat">
                <div className="row row--between"><span className="insight__title">{h.headline}</span><span className="row"><Badge tone="info">{KIND_LABEL[h.kind]}</Badge>{h.is_demo && <DemoBadge />}</span></div>
                <p className="small muted">Run {fmtDateTime(h.created_at)}{h.model ? ` · model ${h.model.version} (${h.model.algorithm}), trained ${fmtDateTime(h.model.trained_at)}` : ' · rule-based, no model'}</p>
              </Card>
              {h.kind === 'crop' && <CropResult r={r} />}
              {h.kind === 'yield' && <YieldResult r={r} />}
  
              <Card variant="flat"><CardHeader title="Original inputs" /><div className="evidence"><pre>{JSON.stringify(h.input, null, 2)}</pre></div></Card>
            </div>
          );
        }}
      </DataBoundary>
    </>
  );
}

export default function HistoryPage() {
  const [kind, setKind] = useState('all');
  const [page, setPage] = useState(0);
  const params = { kind, limit: PAGE, offset: page * PAGE };
  const q = useQuery({ queryKey: ['history', 'list', params], queryFn: () => api.get(`/history${qs(params)}`), retry: false, placeholderData: (p) => p });
  return (
    <>
      <PageHeader title="History" subtitle="Every analysis, exactly as it was run." />
      <div className="stack">
        <div className="row" role="group" aria-label="Filter by type">
          {[['all', 'All'], ['crop', 'Crop Advisor'], ['yield', 'Yield Forecast']].map(([v, l]) => (
            <button key={v} type="button" className="chip" aria-pressed={kind === v} onClick={() => { setKind(v); setPage(0); }}>{l}</button>
          ))}
        </div>
        <DataBoundary query={q}>
          {(d) => d.items.length === 0 ? (
            <Card><EmptyState title="No saved analyses yet" body="Run the Crop Advisor, Yield Forecast or Fertilizer analysis and the server will save each result here."
              action={<Link className="ag-btn ag-btn--primary ag-btn--md" to="/app/crop">Open Crop Advisor</Link>} /></Card>
          ) : (
            <>
              <Card flush><div className="table-wrap"><table className="table">
                <thead><tr><th>When</th><th>Type</th><th>Result</th><th /></tr></thead>
                <tbody>{d.items.map((h) => (
                  <tr key={h.id}><td className="num">{fmtDateTime(h.created_at)}</td><td><Badge tone="info">{KIND_LABEL[h.kind]}</Badge>{h.is_demo && <> <DemoBadge /></>}</td>
                    <td>{h.headline}</td><td><Link to={`/app/history/${h.id}`} aria-label={`Open ${h.headline}`}>Open</Link></td></tr>
                ))}</tbody></table></div></Card>
              <div className="row row--between">
                <span className="small muted">Showing {d.offset + 1}–{d.offset + d.items.length} of {d.total}</span>
                <span className="row"><Button variant="secondary" size="sm" disabled={page === 0} onClick={() => setPage(page - 1)}>Previous</Button>
                  <Button variant="secondary" size="sm" disabled={d.offset + d.items.length >= d.total} onClick={() => setPage(page + 1)}>Next</Button></span>
              </div>
            </>
          )}
        </DataBoundary>
        <Banner tone="info">Only analyses the server confirmed as saved appear here.</Banner>
      </div>
    </>
  );
}
