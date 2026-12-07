import { Link } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip as RTooltip, XAxis, YAxis } from 'recharts';
import PageHeader from '../../components/layout/PageHeader.jsx';
import { Card, CardHeader } from '../../components/ui/Card.jsx';
import Banner from '../../components/ui/Banner.jsx';
import Badge, { DemoBadge, SeverityBadge } from '../../components/ui/Badge.jsx';
import ProgressRing from '../../components/ui/ProgressRing.jsx';
import Skeleton from '../../components/ui/Skeleton.jsx';
import DataBoundary, { PageSkeleton, QueryError } from '../../components/ui/DataBoundary.jsx';
import { useAuth } from '../../app/auth.jsx';
import { api } from '../../lib/apiClient.js';
import { appLink } from '../../lib/links.js';
import { KIND_LABEL, fmtAge, fmtDateTime, fmtNum, titleCase } from '../../lib/format.js';

const small = <Skeleton height={96} radius={12} />;

export function InsightCard({ c }) {
  const link = appLink(c.reference?.href);
  return (
    <li className={`insight insight--${c.priority}`}>
      <div className="row row--between"><span className="insight__title">{c.finding}</span><SeverityBadge level={c.priority} /></div>
      <div className="insight__meta"><strong>Why it matters:</strong> {c.why_it_matters}</div>
      <div className="insight__meta"><strong>Suggested next step:</strong> {c.suggested_action}</div>
      {c.data_freshness?.is_stale && <div className="xs">Based on a cached weather snapshot ({fmtAge(c.data_freshness.age_seconds)}).</div>}
      <details><summary>Evidence</summary><div className="evidence"><pre>{JSON.stringify(c.evidence, null, 2)}</pre></div></details>
      {link && <Link className="small" to={link}>Open the source: {titleCase(c.reference.type.replace('_', ' '))}{c.reference.id ? ` #${c.reference.id}` : ''}</Link>}
    </li>
  );
}

function WeatherTile() {
  const q = useQuery({ queryKey: ['weather'], queryFn: () => api.get('/weather'), retry: false });
  return (
    <Card>
      <CardHeader title="Weather" action={<Link to="/app/weather" className="small">Details</Link>} />
      <DataBoundary query={q} skeleton={small}>
        {(w) => (
          <div className="stack" style={{ gap: 6 }}>
            <div className="row" style={{ alignItems: 'baseline' }}><span className="display num" style={{ fontSize: 'var(--fs-2xl)' }}>{fmtNum(w.current.temperature_2m, 0)}°C</span>
              <span className="small muted">now · {fmtNum(w.current.relative_humidity_2m, 0)}% humidity</span></div>
            <p className="xs">Current conditions (model analysis) · retrieved {fmtAge(w.freshness.age_seconds)} from {w.source.name}</p>
            {w.freshness.is_stale && <Banner tone="warn">Cached snapshot — not current weather.</Banner>}
            <p className="small">{w.risks.length ? `${w.risks.length} forecast risk(s) in the next 7 days` : 'No forecast risks against documented thresholds'}</p>
          </div>
        )}
      </DataBoundary>
    </Card>
  );
}

 

function AlertsTile() {
  const q = useQuery({ queryKey: ['alerts', 'list', 'overview'], queryFn: () => api.get('/alerts?state=open&sort=severity&limit=3'), retry: false });
  return (
    <Card>
      <CardHeader title="Active alerts" action={<Link to="/app/alerts" className="small">All alerts</Link>} />
      <DataBoundary query={q} skeleton={small}>
        {(d) => d.items.length === 0 ? <p className="small muted">No open alerts.</p> : (
          <ul className="list">{d.items.map((a) => (
            <li key={a.id} className="row row--between"><Link to={`/app/alerts?id=${a.id}`} className="small">{a.title}</Link><span className="row" style={{ gap: 6 }}><SeverityBadge level={a.severity} />{!a.is_read && <Badge tone="medium">Unread</Badge>}</span></li>
          ))}</ul>
        )}
      </DataBoundary>
    </Card>
  );
}

function RecentHistory() {
  const q = useQuery({ queryKey: ['history', 'list', 'overview'], queryFn: () => api.get('/history?limit=5'), retry: false });
  return (
    <Card>
      <CardHeader title="Recent analyses" action={<Link to="/app/history" className="small">All history</Link>} />
      <DataBoundary query={q} skeleton={small}>
        {(d) => d.items.length === 0 ? <p className="small muted">Nothing saved yet. Run an analysis and it will appear here.</p> : (
          <ul className="list">{d.items.map((h) => (
            <li key={h.id}><Link to={`/app/history/${h.id}`} className="small">{h.headline}</Link>
              <div className="xs">{KIND_LABEL[h.kind]} · {fmtDateTime(h.created_at)} {h.is_demo && <DemoBadge />}</div></li>
          ))}</ul>
        )}
      </DataBoundary>
    </Card>
  );
}

 

export default function OverviewPage() {
  const { user } = useAuth();
  const intel = useQuery({ queryKey: ['intelligence'], queryFn: () => api.get('/intelligence'), retry: false });
  return (
    <>
      <PageHeader title={`Hello, ${user?.name?.split(' ')[0] ?? 'farmer'}`} subtitle="Here's what your farm intelligence looks like today." />
      <DataBoundary query={intel}>
        {(d) => (
          <div className="stack" style={{ gap: 24 }}>
            <Card>
              <div className="row" style={{ gap: 20 }}>
                <ProgressRing value={d.completeness.pct} size={72} label={`Profile ${d.completeness.pct}% complete`}><span className="num small" style={{ fontWeight: 600 }}>{d.completeness.pct}%</span></ProgressRing>
                <div className="stack" style={{ gap: 2 }}>
                  <span className="display" style={{ fontSize: 'var(--fs-lg)' }}>{d.farm.name} {d.is_demo && <DemoBadge />}</span>
                  <span className="small muted">{[d.farm.state, d.farm.current_crop && titleCase(d.farm.current_crop)].filter(Boolean).join(' · ') || 'Add your state and crop in Farm Profile'}</span>
                  <Link to="/app/profile" className="small">{d.completeness.pct < 100 ? 'Complete your profile' : 'Edit profile'}</Link>
                </div>
              </div>
              {!d.is_complete && <Banner tone="info" className="mt" title="Some intelligence is not available yet">Still missing: {d.incomplete.join(', ')}. Nothing is estimated for missing data.</Banner>}
            </Card>

            <div className="grid grid--2">
  <WeatherTile />
  <AlertsTile />
</div>

            <Card>
              <CardHeader title="What the data says" subtitle="Evidence-backed findings, highest priority first. Generated by rules over your real data, not by a language model." />
              <ul className="list">{d.insights.map((c) => <InsightCard key={c.id} c={c} />)}</ul>
            </Card>

            <div className="grid">
  <RecentHistory />
</div>
          </div>
        )}
      </DataBoundary>
    </>
  );
}
