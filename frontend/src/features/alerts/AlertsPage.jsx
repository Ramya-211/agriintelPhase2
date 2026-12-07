import { useState } from 'react';
import { useSearchParams, Link } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { BellRing, Check, CheckCheck } from 'lucide-react';
import PageHeader from '../../components/layout/PageHeader.jsx';
import { Card, CardHeader } from '../../components/ui/Card.jsx';
import Button from '../../components/ui/Button.jsx';
import Banner from '../../components/ui/Banner.jsx';
import Badge, { DemoBadge, SeverityBadge } from '../../components/ui/Badge.jsx';
import Select from '../../components/ui/Select.jsx';
import { EmptyState } from '../../components/ui/States.jsx';
import DataBoundary, { PageSkeleton, QueryError } from '../../components/ui/DataBoundary.jsx';
import { api, qs } from '../../lib/apiClient.js';
import { fmtDateTime, titleCase } from '../../lib/format.js';

const STATES = [['open', 'Open'], ['resolved', 'Resolved'], ['all', 'All']];
const SORTS = [{ value: 'severity', label: 'Severity' }, { value: 'newest', label: 'Newest' }, { value: 'oldest', label: 'Oldest' }, { value: 'updated', label: 'Recently updated' }];
const CATEGORIES = ['weather', 'crop', 'farm', 'yield'].map((c) => ({ value: c, label: titleCase(c) }));
const SEVERITIES = ['critical', 'high', 'medium', 'low', 'info'].map((c) => ({ value: c, label: titleCase(c) }));
const EVENT_TEXT = { created: 'Created', updated: 'Updated (condition changed)', escalated: 'Escalated to a higher severity', read: 'Marked read', resolved: 'Resolved' };

export function StatusBadges({ a }) {
  return (
    <span className="row" style={{ gap: 6 }}>
      <SeverityBadge level={a.severity} />
      <Badge tone="info">{titleCase(a.category)}</Badge>
      {a.is_resolved ? <Badge tone="success">{a.resolved_reason === 'auto' ? 'Resolved — condition cleared' : 'Resolved'}</Badge> : <Badge tone={a.is_read ? 'info' : 'medium'}>{a.is_read ? 'Read' : 'Unread'}</Badge>}
      {a.is_demo && <DemoBadge />}
    </span>
  );
}

function sourceLink(src) {
  if (!src) return null;
  if (src.type === 'weather_snapshot') return <Link to="/app/weather">Weather snapshot #{src.id} ({src.provider}, retrieved {fmtDateTime(src.retrieved_at)})</Link>;
  if (src.type === 'analysis') return <Link to={`/app/history/${src.id}`}>{titleCase(src.kind)} analysis #{src.id}</Link>;
  if (src.type === 'profile') return <Link to="/app/profile">Your farm profile</Link>;
  return null;
}

export function AlertDetail({ id, onClose }) {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ['alerts', 'detail', id], queryFn: () => api.get(`/alerts/${id}`), retry: false });
  const act = useMutation({
    mutationFn: (verb) => api.post(`/alerts/${id}/${verb}`),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['alerts'] }); qc.invalidateQueries({ queryKey: ['intelligence'] }); },
  });
  return (
    <Card aria-label="Alert details">
      <DataBoundary query={q} skeleton={<PageSkeleton rows={2} />}>
        {(a) => (
          <div className="stack">
            <div className="row row--between"><StatusBadges a={a} /><Button variant="ghost" size="sm" onClick={onClose}>Close</Button></div>
            <h2 className="display" style={{ fontSize: 'var(--fs-lg)' }}>{a.title}</h2>
            <section><div className="eyebrow">What happened</div><p>{a.what_happened}</p></section>
            <section><div className="eyebrow">Why it matters</div><p>{a.why_it_matters}</p></section>
            <section><div className="eyebrow">What you could consider</div><p>{a.what_you_could_consider}</p><p className="xs">Advisory only — not a guarantee of any crop outcome.</p></section>
            <section><div className="eyebrow">Evidence</div>
              {a.threshold && <p className="xs">Rule {a.rule_id}: {JSON.stringify(a.threshold)}</p>}
              <div className="evidence"><pre>{JSON.stringify(a.evidence, null, 2)}</pre></div>
              <p className="small mt">Source: {sourceLink(a.source) ?? 'n/a'}</p></section>
            <section><div className="eyebrow">History</div>
              <ol className="list small">{a.history.map((h, i) => <li key={i}>{fmtDateTime(h.at)} — {EVENT_TEXT[h.event] ?? h.event}</li>)}</ol></section>
            {act.isError && <Banner tone="error">{act.error.status === 404 ? "That alert is no longer available." : act.error.message}</Banner>}
            {!a.is_resolved && (
              <div className="row">
                {!a.is_read && <Button variant="secondary" icon={Check} loading={act.isPending && act.variables === 'read'} onClick={() => act.mutate('read')}>Mark as read</Button>}
                <Button icon={CheckCheck} loading={act.isPending && act.variables === 'resolve'} onClick={() => act.mutate('resolve')}>Resolve</Button>
              </div>
            )}
            <p className="xs">Created {fmtDateTime(a.created_at)}{a.resolved_at ? ` · resolved ${fmtDateTime(a.resolved_at)}` : ''}</p>
          </div>
        )}
      </DataBoundary>
    </Card>
  );
}

export default function AlertsPage() {
  const qc = useQueryClient();
  const [sp, setSp] = useSearchParams();
  const [f, setF] = useState({ state: 'open', category: '', severity: '', unread: false, sort: 'severity' });
  const selected = Number(sp.get('id')) || null;
  const params = { state: f.state, category: f.category, severity: f.severity, unread: f.unread ? 'true' : '', sort: f.sort, limit: 50 };
  const q = useQuery({ queryKey: ['alerts', 'list', params], queryFn: () => api.get(`/alerts${qs(params)}`), retry: false });
  const evalM = useMutation({
    mutationFn: () => api.post('/alerts/evaluate'),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['alerts'] }); qc.invalidateQueries({ queryKey: ['intelligence'] }); },
  });
  const select = (id) => setSp(id ? { id: String(id) } : {});

  return (
    <>
      <PageHeader title="Alerts" subtitle="What happened, why it matters, what you could consider."
        actions={<Button variant="secondary" icon={BellRing} loading={evalM.isPending} onClick={() => evalM.mutate()}>Check now</Button>} />
      <div className="stack">
        {evalM.isSuccess && (
          <Banner tone="success" title="Alert rules re-run on your stored data">
            {evalM.data.counts.created} new, {evalM.data.counts.updated + evalM.data.counts.escalated} updated, {evalM.data.counts.resolved} resolved.
            {evalM.data.skipped.map((s) => <div key={s.scope} className="xs">Skipped {s.scope}: {s.reason.replaceAll('_', ' ')}{s.detail ? ` — ${s.detail}` : ''}</div>)}
          </Banner>
        )}
        {evalM.isError && <Banner tone="error" title="Couldn't check alerts">{evalM.error.message}</Banner>}
        <Card>
          <div className="row" role="group" aria-label="Alert filters">
            {STATES.map(([v, l]) => <button key={v} type="button" className="chip" aria-pressed={f.state === v} onClick={() => setF({ ...f, state: v })}>{l}</button>)}
            <button type="button" className="chip" aria-pressed={f.unread} onClick={() => setF({ ...f, unread: !f.unread })}>Unread only</button>
          </div>
          <div className="form-grid mt">
            <Select label="Category" value={f.category} onChange={(v) => setF({ ...f, category: v })} options={CATEGORIES} placeholder="All categories" />
            <Select label="Severity" value={f.severity} onChange={(v) => setF({ ...f, severity: v })} options={SEVERITIES} placeholder="All severities" />
            <Select label="Sort by" value={f.sort} onChange={(v) => setF({ ...f, sort: v || 'severity' })} options={SORTS} placeholder="Severity" />
          </div>
        </Card>
        <div className={selected ? 'grid grid--2' : ''} style={{ alignItems: 'start' }}>
          <DataBoundary query={q}>
            {(d) => d.items.length === 0 ? (
              <Card><EmptyState title={f.state === 'resolved' ? 'No resolved alerts yet' : 'No alerts match'} body="Alerts are created by rules over your real weather snapshots, analyses and profile. If you haven't checked weather or run an analysis yet, there may be nothing to report." /></Card>
            ) : (
              <ul className="list" aria-label={`${d.total} alerts`}>
                {d.items.map((a) => (
                  <li key={a.id} className={`insight insight--${a.severity}`} aria-current={selected === a.id || undefined}>
                    <div className="row row--between"><span className="insight__title">{a.title}</span><StatusBadges a={a} /></div>
                    <div className="insight__meta">{a.what_happened}</div>
                    <div className="row row--between"><span className="xs">{fmtDateTime(a.updated_at ?? a.created_at)}</span>
                      <Button variant="ghost" size="sm" onClick={() => select(a.id)} aria-label={`View details: ${a.title}`}>Details</Button></div>
                  </li>
                ))}
              </ul>
            )}
          </DataBoundary>
          {selected && <AlertDetail id={selected} onClose={() => select(null)} />}
        </div>
      </div>
    </>
  );
}
