import { Fragment } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip as RTooltip, XAxis, YAxis } from 'recharts';
import PageHeader from '../../components/layout/PageHeader.jsx';
import { Card, CardHeader } from '../../components/ui/Card.jsx';
import Button from '../../components/ui/Button.jsx';
import Banner from '../../components/ui/Banner.jsx';
import Badge from '../../components/ui/Badge.jsx';
import ProgressRing from '../../components/ui/ProgressRing.jsx';
import DataBoundary from '../../components/ui/DataBoundary.jsx';
import { api } from '../../lib/apiClient.js';
import { fmtDateTime, fmtNum, titleCase } from '../../lib/format.js';

export const STATUS_TEXT = { complete: 'Complete', partial: 'Partial', unavailable: 'Unavailable' };
const STATUS_TONE = { complete: 'success', partial: 'medium', unavailable: 'info' };

export function HealthRing({ h, size = 120 }) {
  if (h.score === null || h.score === undefined) {
    return <div className="ag-ring" style={{ width: size, height: size }}><div className="ag-ring__label"><div className="small muted">No score</div></div></div>;
  }
  return <ProgressRing value={h.score} size={size} label={`Farm health ${h.score} out of 100, ${h.status}`}><div className="display num" style={{ fontSize: size / 3.4 }}>{fmtNum(h.score, 0)}</div><div className="xs">of 100</div></ProgressRing>;
}

export function HealthComponents({ h }) {
  return (
    <ul className="list">
      {h.components.map((c) => (
        <li key={c.key} className="insight">
          <div className="row row--between">
            <span className="insight__title">{c.label}{c.available ? <span className="xs"> · weight {c.weight_in_score_pct ?? c.weight}% of this score</span> : ''}</span>
            {c.available ? <span className="num" style={{ fontWeight: 600 }}>{fmtNum(c.score, 1)} / 100</span> : <Badge tone="info">Not available</Badge>}
          </div>
          {c.available ? (
            <>
              <div className="insight__meta">{c.explanation}</div>
              <div className="xs">Adds {fmtNum(c.points_contributed, 1)} points; the gap to a perfect component costs {fmtNum(c.points_lost, 1)}.</div>
            </>
          ) : <div className="insight__meta">{c.reason}</div>}
        </li>
      ))}
    </ul>
  );
}

function Trend() {
  const q = useQuery({ queryKey: ['farm-health', 'history'], queryFn: () => api.get('/farm-health/history?days=90') });
  return (
    <Card>
      <CardHeader title="Saved snapshots" subtitle="Last 90 days. Only snapshots you saved are shown — nothing is estimated or filled in." />
      <DataBoundary query={q} skeleton={<p className="small muted">Loading…</p>}>
        {(d) => d.points.length === 0 ? <p className="small muted">No snapshots saved yet. Use “Save snapshot” to start a history.</p> : (
          <div className="stack">
            {d.points.length >= 2 ? (
              <div style={{ height: 220 }} role="img" aria-label="Farm health score over time">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={d.points.map((p) => ({ t: fmtDateTime(p.created_at), score: p.score }))} margin={{ top: 8, right: 8, left: -16, bottom: 0 }}>
                    <CartesianGrid stroke="#e7e2d8" vertical={false} /><XAxis dataKey="t" tick={{ fontSize: 10 }} /><YAxis domain={[0, 100]} tick={{ fontSize: 11 }} /><RTooltip />
                    <Line dataKey="score" name="Score" stroke="#2f6b4f" strokeWidth={2} dot />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            ) : <p className="small muted">A trend line appears once you have at least two snapshots.</p>}
            {d.latest_change !== null && <p className="small">Change since the previous comparable snapshot: <strong className="num">{d.latest_change > 0 ? '+' : ''}{fmtNum(d.latest_change, 1)}</strong></p>}
            <div className="table-wrap"><table className="table"><thead><tr><th>Saved</th><th>Score</th><th>Status</th><th>Coverage</th></tr></thead>
              <tbody>{[...d.points].reverse().map((p) => <tr key={p.id}><td>{fmtDateTime(p.created_at)}</td><td className="num">{fmtNum(p.score, 1)}</td><td>{titleCase(p.status)}</td><td className="num">{p.coverage_pct}%</td></tr>)}</tbody></table></div>
            <p className="xs">{d.note}</p>
          </div>
        )}
      </DataBoundary>
    </Card>
  );
}

export default function HealthPage() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ['farm-health'], queryFn: () => api.get('/farm-health') });
  const save = useMutation({
    mutationFn: () => api.post('/farm-health/snapshots'),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['farm-health'] }),
  });
  return (
    <>
      <PageHeader title="Farm Health" subtitle="A transparent, rule-based summary of the data you've given us." />
      <div className="stack">
        <DataBoundary query={q}>
          {(h) => (
            <>
              <Banner tone="info" title="What this is">{h.label} The weights below (40 / 40 / 20) are design choices, not scientifically validated agricultural weights.</Banner>
              <Card>
                <div className="row" style={{ gap: 24, alignItems: 'center' }}>
                  <HealthRing h={h} size={132} />
                  <div className="stack" style={{ gap: 6 }}>
                    <span className="row"><Badge tone={STATUS_TONE[h.status]}>{STATUS_TEXT[h.status]}</Badge><span className="small muted">Data coverage {h.coverage_pct}%</span></span>
                    <p className="small">{h.message}</p>
                    <p className="xs">Formula {h.formula_version}. Missing data is never counted as zero or as perfect: unavailable components are left out and the rest re-weighted.</p>
                  </div>
                </div>
                <div className="row mt">
                  <Button onClick={() => save.mutate()} loading={save.isPending} disabled={h.score === null}>Save snapshot</Button>
                  {h.score === null && <span className="xs">Snapshots are only saved when a valid score can be calculated.</span>}
                </div>
                {save.isSuccess && (save.data.saved ? <Banner tone="success" className="mt">Snapshot #{save.data.snapshot_id} saved.</Banner>
                  : <Banner tone="info" className="mt">Not saved again: an identical snapshot (#{save.data.snapshot_id}) was saved within the last hour.</Banner>)}
                {save.isError && <Banner tone="error" className="mt" title="Snapshot not saved">{save.error.message}</Banner>}
              </Card>
              <Card><CardHeader title="How the score is built" subtitle="Each component, its score and what it does to the total" /><HealthComponents h={h} /></Card>
              <Card variant="flat"><CardHeader title="Formula" />
                <p className="small">Overall = Σ(weight × score) ÷ Σ(weight) over the components that could be calculated: nutrient fit 40, weather conditions 40, profile completeness 20. Yield vs baseline is deliberately excluded because the yield forecast is a state-level reference, not a measure of this farm.</p></Card>
            </>
          )}
        </DataBoundary>
        <Trend />
      </div>
    </>
  );
}
 