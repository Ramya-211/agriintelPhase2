import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { Bar, CartesianGrid, ComposedChart, Legend, Line, ResponsiveContainer, Tooltip as RTooltip, XAxis, YAxis } from 'recharts';
import { RefreshCw } from 'lucide-react';
import PageHeader from '../../components/layout/PageHeader.jsx';
import { Card, CardHeader } from '../../components/ui/Card.jsx';
import Button from '../../components/ui/Button.jsx';
import Banner from '../../components/ui/Banner.jsx';
import { SeverityBadge } from '../../components/ui/Badge.jsx';
import Stat from '../../components/ui/Stat.jsx';
import DataBoundary, { QueryError } from '../../components/ui/DataBoundary.jsx';
import { api } from '../../lib/apiClient.js';
import { fmtAge, fmtDateTime, fmtDay, fmtNum, titleCase } from '../../lib/format.js';

export function FreshnessBanner({ w }) {
  const f = w.freshness;
  if (f.is_stale) {
    return (
      <Banner tone="warn" title={`Cached snapshot — retrieved ${fmtAge(f.age_seconds)}`}>
        <p>This is stored data, <strong>not current weather</strong>. Retrieved {fmtDateTime(f.retrieved_at)} from {w.source.name}.</p>
        {w.provider_error && <p className="xs">Couldn't refresh: {w.provider_error.message}</p>}
      </Banner>
    );
  }
  return <Banner tone="info" title={`${f.state === 'live' ? 'Retrieved just now' : `Retrieved ${fmtAge(f.age_seconds)}`} from ${w.source.name}`}>Stored {fmtDateTime(f.retrieved_at)}. Coordinates {w.location.latitude}, {w.location.longitude} · {w.location.timezone}.</Banner>;
}

export function WeatherView({ w }) {
  const c = w.current;
  const chart = w.forecast.map((d) => ({ day: fmtDay(d.date), rain: d.precipitation_sum, tmax: d.temperature_2m_max, tmin: d.temperature_2m_min }));
  return (
    <div className="stack">
      <FreshnessBanner w={w} />
      <Card>
        <CardHeader title="Current conditions" subtitle={`${w.labels.current} · as of ${fmtDateTime(c.time_utc)}`} />
        <div className="grid grid--3" style={{ gap: 16 }}>
          <Stat label="Temperature" value={`${fmtNum(c.temperature_2m)} °C`} />
          <Stat label="Humidity" value={`${fmtNum(c.relative_humidity_2m, 0)} %`} />
          <Stat label="Rain now" value={`${fmtNum(c.precipitation)} mm`} />
          <Stat label="Wind" value={`${fmtNum(c.wind_speed_10m)} km/h`} />
          <Stat label="Gusts" value={`${fmtNum(c.wind_gusts_10m)} km/h`} />
        </div>
        <p className="xs mt">{c.basis}</p>
      </Card>

      <Card>
        <CardHeader title="7-day forecast" subtitle={`${titleCase(w.labels.forecast)} · values are model predictions and can change`} />
        <div className="forecast">
          {w.forecast.map((d) => (
            <div key={d.date} className="forecast__day">
              <div className="small" style={{ fontWeight: 600 }}>{fmtDay(d.date)}</div>
              <div className="num">{fmtNum(d.temperature_2m_min, 0)}–{fmtNum(d.temperature_2m_max, 0)} °C</div>
              <div className="xs">Rain {fmtNum(d.precipitation_sum)} mm</div>
              {d.wind_speed_10m_max != null && <div className="xs">Wind {fmtNum(d.wind_speed_10m_max, 0)} km/h</div>}
              <div className="xs">Gust {fmtNum(d.wind_gusts_10m_max, 0)} km/h</div>
              {d.precipitation_probability_max != null && <div className="xs">{fmtNum(d.precipitation_probability_max, 0)}% chance</div>}
            </div>
          ))}
        </div>
        <div style={{ height: 240, marginTop: 16 }} role="img" aria-label="Forecast chart: daily maximum and minimum temperature and rainfall">
          <ResponsiveContainer width="100%" height="100%">
            <ComposedChart data={chart} margin={{ top: 8, right: 8, left: -12, bottom: 0 }}>
              <CartesianGrid stroke="#e7e2d8" vertical={false} />
              <XAxis dataKey="day" tick={{ fontSize: 11 }} /><YAxis yAxisId="t" tick={{ fontSize: 11 }} unit="°" /><YAxis yAxisId="r" orientation="right" tick={{ fontSize: 11 }} unit="mm" />
              <RTooltip /><Legend />
              <Bar yAxisId="r" dataKey="rain" name="Rain (mm)" fill="#3b7ea1" opacity={0.55} radius={[3, 3, 0, 0]} />
              <Line yAxisId="t" dataKey="tmax" name="Max (°C)" stroke="#c0523b" strokeWidth={2} dot={false} />
              <Line yAxisId="t" dataKey="tmin" name="Min (°C)" stroke="#d6a23e" strokeWidth={2} dot={false} />
            </ComposedChart>
          </ResponsiveContainer>
        </div>
      </Card>

      <Card>
        <CardHeader title="Weather risks for your farm" subtitle="Compared with documented thresholds. Advisory only — not a prediction of crop outcomes." />
        {w.risks.length === 0 ? <p className="small muted">No risks against the documented thresholds in this forecast.</p> : (
          <ul className="list">
            {w.risks.map((r) => (
              <li key={r.type} className={`insight insight--${r.severity}`}>
                <div className="row row--between"><span className="insight__title">{r.title}</span><SeverityBadge level={r.severity} /></div>
                <div className="insight__meta">{r.explanation}</div>
                <div className="xs"><strong>{r.data_basis === 'current' ? 'Uses current conditions' : 'Uses the forecast'}</strong> — {r.data_basis_label}</div>
                <div className="xs">Threshold: {r.threshold.value} {r.threshold.unit} — {r.threshold.basis}{r.crop_aware ? ' · crop-aware (uses your current crop)' : ''}</div>
                <details><summary>Forecast values behind this</summary>
                  <div className="evidence"><pre>{JSON.stringify(r.evidence, null, 2)}</pre></div></details>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}

function History() {
  const q = useQuery({ queryKey: ['weather', 'history'], queryFn: () => api.get('/weather/history') });
  return (
    <Card flush>
      <div style={{ padding: 24, paddingBottom: 0 }}><CardHeader title="Stored snapshots" subtitle="Each row is a real retrieval from the provider, with the time it was fetched." /></div>
      <DataBoundary query={q} skeleton={<p className="small muted" style={{ padding: 24 }}>Loading…</p>}>
        {(d) => d.items.length === 0 ? <p className="small muted" style={{ padding: 24 }}>No snapshots yet.</p> : (
          <div className="table-wrap"><table className="table">
            <thead><tr><th>Retrieved</th><th>Temp</th><th>Humidity</th><th>Rain</th><th>Wind</th><th>Risks</th></tr></thead>
            <tbody>{d.items.map((s) => (
              <tr key={s.snapshot_id}><td>{fmtDateTime(s.retrieved_at)}</td><td className="num">{fmtNum(s.temp_c)} °C</td><td className="num">{fmtNum(s.humidity_pct, 0)} %</td>
                <td className="num">{fmtNum(s.rain_mm)} mm</td><td className="num">{fmtNum(s.wind_kmh)} km/h</td><td className="num">{s.risk_count}</td></tr>
            ))}</tbody></table></div>
        )}
      </DataBoundary>
    </Card>
  );
}

function Thresholds() {
  const q = useQuery({ queryKey: ['weather', 'thresholds'], queryFn: () => api.get('/weather/thresholds'), staleTime: Infinity });
  return (
    <Card>
      <CardHeader title="How risks are decided" subtitle="The thresholds used for every weather alert and risk" />
      <DataBoundary query={q} skeleton={<p className="small muted">Loading…</p>}>
        {(d) => (
          <div className="table-wrap"><table className="table">
            <thead><tr><th>Risk</th><th>Levels</th><th>Basis</th></tr></thead>
            <tbody>{Object.entries(d.thresholds).map(([k, t]) => (
              <tr key={k}><td>{titleCase(k.replace('_', ' '))}</td><td className="num">{t.levels.map(([sev, v]) => `${sev}: ${v}`).join(' · ')}<div className="xs">{t.unit}</div></td><td className="small">{t.basis}</td></tr>
            ))}</tbody></table></div>
        )}
      </DataBoundary>
    </Card>
  );
}

export default function WeatherPage() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ['weather'], queryFn: () => api.get('/weather'), retry: false });
  const refresh = useMutation({
    mutationFn: () => api.post('/weather/refresh'),
    onSuccess: (d) => { qc.setQueryData(['weather'], d); for (const k of [['weather', 'history'], ['alerts'], ['intelligence'], ['farm-health']]) qc.invalidateQueries({ queryKey: k }); },
  });
  return (
    <>
      <PageHeader title="Weather" subtitle="Weather, interpreted for your farm."
        actions={<Button variant="secondary" icon={RefreshCw} loading={refresh.isPending || q.isFetching} onClick={() => refresh.mutate()}>Refresh</Button>} />
      <div className="stack">
        {refresh.isSuccess && !refresh.isPending && (refresh.data.provider_error || refresh.data.freshness.is_stale) && (
          <Banner tone="warn" title="Refresh failed — showing an older snapshot">The weather service couldn't be reached{refresh.data.provider_error ? `: ${refresh.data.provider_error.message}` : ''}. The data below is from {fmtDateTime(refresh.data.freshness.retrieved_at)} and is not current.</Banner>)}
        {refresh.isSuccess && !refresh.isPending && !refresh.data.provider_error && !refresh.data.freshness.is_stale && <Banner tone="success">Weather checked {refresh.data.freshness.state === 'live' ? 'just now' : `— the stored snapshot is only ${fmtAge(refresh.data.freshness.age_seconds)} old, so it was kept`}.</Banner>}
        {refresh.isError && <Banner tone="error" title="Couldn't refresh weather">{refresh.error.message}</Banner>}
        <DataBoundary query={q}>{(w) => <WeatherView w={w} />}</DataBoundary>
        {q.isError && q.error?.code === 'weather_unavailable' && q.error.details?.message && <p className="xs">Provider said: {q.error.details.message}</p>}
        {!q.isError && <><History /></>}
        <Thresholds />
      </div>
    </>
  );
}
