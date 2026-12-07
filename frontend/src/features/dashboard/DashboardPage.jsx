import { Link } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { AlertTriangle, Bot, CalendarCheck, CalendarDays, Droplets, FileText, Layers, Leaf, Lightbulb, Plus, Sprout, Sun, Tractor, TrendingUp, Wind } from 'lucide-react';
import { Card, CardHeader } from '../../components/ui/Card.jsx';
import Banner from '../../components/ui/Banner.jsx';
import Badge from '../../components/ui/Badge.jsx';
import ProgressRing from '../../components/ui/ProgressRing.jsx';
import DataBoundary from '../../components/ui/DataBoundary.jsx';
import { EmptyState } from '../../components/ui/States.jsx';
import { useAuth } from '../../app/auth.jsx';
import { api, qs } from '../../lib/apiClient.js';
import { fmtAge, fmtArea, fmtDateTime, fmtNum, fmtYmd, localYmd } from '../../lib/format.js';
import { describeWeather } from '../../lib/weatherCode.js';
import './dashboard.css';

const greeting = () => { const h = new Date().getHours(); return h < 12 ? 'Good morning' : h < 17 ? 'Good afternoon' : 'Good evening'; };
const dayName = (ymd) => fmtYmd(ymd, { weekday: 'short' });

function StatCard({ to, icon: Icon, label, value, hint }) {
  return (
    <Link to={to} className="dash-stat">
      <div><div className="dash-stat__label">{label}</div><div className="dash-stat__value num">{value}</div>{hint && <div className="xs">{hint}</div>}</div>
      <span className="dash-stat__icon"><Icon size={22} aria-hidden="true" /></span>
    </Link>
  );
}

function WeatherCard({ w, farm }) {
  if (!w.available) {
    return (
      <Card className="dash-weather"><CardHeader title="Current Weather" />
        <EmptyState icon={Sun} title={w.reason === 'coordinates_required' ? "Add your farm's location" : 'No weather yet'} body={w.message ?? 'Weather appears once your farm has a location.'}
          action={<Link className="ag-btn ag-btn--secondary ag-btn--md" to={w.reason === 'coordinates_required' ? '/app/profile' : '/app/weather'}>{w.reason === 'coordinates_required' ? 'Add location' : 'Open Weather'}</Link>} />
      </Card>
    );
  }
  const c = w.current; const d = describeWeather(c.weather_code); const Icon = d.icon; const f = w.freshness;
  return (
    <Card className="dash-weather">
      <CardHeader title={`Current Weather${farm ? ` · ${farm.name}` : ''}`} action={<Link className="small" to="/app/weather">Details</Link>} />
      <div className="dash-weather__main">
        <div className="dash-weather__now"><Icon size={52} color="var(--wheat)" aria-hidden="true" />
          <div><div className="dash-weather__temp num">{fmtNum(c.temperature_2m, 0)}°C</div><div className="muted small">{d.label || 'Model analysis'}</div></div></div>
        <dl className="dash-weather__facts">
          <div><Droplets size={16} aria-hidden="true" /><dt>Humidity</dt><dd className="num">{fmtNum(c.relative_humidity_2m, 0)}%</dd></div>
          <div><Wind size={16} aria-hidden="true" /><dt>Wind</dt><dd className="num">{fmtNum(c.wind_speed_10m)} km/h</dd></div>
          <div><Droplets size={16} aria-hidden="true" /><dt>Rainfall</dt><dd className="num">{fmtNum(c.precipitation)} mm</dd></div>
        </dl>
      </div>
      <div className="dash-forecast">
        {w.forecast.map((x) => (<div key={x.date}><div className="small" style={{ fontWeight: 600 }}>{dayName(x.date)}</div><div className="num xs">{fmtNum(x.temperature_2m_max, 0)}°/{fmtNum(x.temperature_2m_min, 0)}°</div></div>))}
      </div>
      <p className="xs mt">{f.is_stale ? `Cached snapshot, ${fmtAge(f.age_seconds)} (not current)` : `Retrieved ${fmtAge(f.age_seconds)}`} · {w.source.name} · forecast values are predictions</p>
      {w.risks.length > 0 && <div className="row mt">{w.risks.map((r) => <Link key={r.type} to="/app/weather"><Badge tone={r.severity} dot>{r.title}</Badge></Link>)}</div>}
    </Card>
  );
}

function TipCard({ tip }) {
  const personal = tip.scope === 'personal';
  return (
    <Card className="dash-tip" aria-label="Daily farming tip">
      <div className="row row--between"><h3 className="ag-card__title row" style={{ gap: 8 }}><Lightbulb size={18} color="var(--wheat)" aria-hidden="true" />Daily Farmer Tip</h3><span className="xs">{fmtYmd(tip.tip_date)}</span></div>
      <p className="dash-tip__title">{tip.title}</p>
      <p className="small">{tip.body}</p>
      <p className="xs"><strong>Why this tip:</strong> {tip.why}</p>
      <div className="row row--between mt">
        <Badge tone={personal ? 'success' : 'info'}>{tip.label}</Badge>
        {tip.link && <Link className="small" to={tip.link}>Open related page</Link>}
      </div>
      <p className="xs">Source: {tip.source}</p>
    </Card>
  );
}

function CropOverview({ cycles }) {
  return (
    <Card><CardHeader title="Crop Overview" action={<Link className="small" to="/app/farms">View all</Link>} />
      {cycles.length === 0 ? <EmptyState icon={Sprout} title="No active crops yet" body="Add a crop to follow its growth and plan its activities." action={<Link className="ag-btn ag-btn--primary ag-btn--md" to="/app/farms">Add a crop</Link>} /> : (
        <ul className="list">{cycles.map((c) => (
          <li key={c.id}><Link to={`/app/crops/${c.id}`} className="dash-crop">
            <span className="dash-crop__icon"><Leaf size={18} aria-hidden="true" /></span>
            <div style={{ minWidth: 0 }}><div className="dash-crop__name">{c.crop[0].toUpperCase() + c.crop.slice(1)}{c.variety ? ` (${c.variety})` : ''}</div>
              <div className="xs">Sown {fmtYmd(c.sowing_date)}{c.estimated_stage ? ` · est. ${c.estimated_stage}` : ''}</div>
              {c.progress_pct !== null ? (<><div className="dash-progress" role="progressbar" aria-valuenow={c.progress_pct} aria-valuemin={0} aria-valuemax={100} aria-label={`${c.crop} estimated progress`}><i style={{ width: `${c.progress_pct}%` }} /></div>
                <div className="xs">{c.progress_pct}% of the estimated season{c.expected_harvest_end ? ` · harvest by about ${fmtYmd(c.expected_harvest_end)}` : ''}</div></>) : <div className="xs">No estimate available for this crop</div>}
            </div></Link></li>))}</ul>)}
    </Card>
  );
}

const STATUS_TONE = { low: 'high', optimal: 'success', high: 'medium' };


const ACT_ICON = { yield: TrendingUp, fertilizer: Layers, crop: Sprout, activity: CalendarCheck, cycle: Leaf };
function RecentCard({ items }) {
  return (
    <Card><CardHeader title="Recent Activity" />
      {items.length === 0 ? <p className="small muted">Your analyses, completed tasks and new crops will appear here.</p> : (
        <ul className="list">{items.map((e, i) => { const Icon = ACT_ICON[e.kind] ?? Leaf; return (
          <li key={i} className="dash-act"><span className="dash-act__icon"><Icon size={16} aria-hidden="true" /></span><div style={{ minWidth: 0 }}><div className="small" style={{ fontWeight: 600 }}>{e.title}</div>{e.detail && <div className="xs">{e.detail}</div>}</div><span className="xs">{fmtAge((Date.now() - new Date(e.at).getTime()) / 1000)}</span></li>); })}</ul>)}
    </Card>
  );
}

function TasksCard({ upcoming, overdue, overdueTotal }) {
  const row = (a) => (<li key={a.id} className="dash-task"><span className="dash-task__date num">{fmtYmd(a.due_date, { day: 'numeric', month: 'short' })}</span><div style={{ minWidth: 0 }}><div className="small" style={{ fontWeight: 600 }}>{a.title}</div><div className="xs">{a.crop ? `${a.crop} · ` : ''}{a.farm_name}{a.is_estimate ? ' · estimated date' : ''}</div></div></li>);
  return (
    <Card><CardHeader title="Upcoming & Overdue Tasks" action={<Link className="small" to="/app/calendar">Open calendar</Link>} />
      {overdue.length > 0 && <><div className="dash-sub dash-sub--bad"><AlertTriangle size={14} aria-hidden="true" /> Overdue ({overdueTotal})</div><ul className="list">{overdue.map(row)}</ul></>}
      <div className="dash-sub"><CalendarDays size={14} aria-hidden="true" /> Next 14 days</div>
      {upcoming.length === 0 ? <p className="small muted">Nothing scheduled. Add activities in your crop calendar.</p> : <ul className="list">{upcoming.map(row)}</ul>}
    </Card>
  );
}

function YieldCard({ y }) {
  return (
    <Card><CardHeader title="Yield Forecast" action={<Link className="small" to="/app/yield">Open</Link>} />
      {!y ? <EmptyState icon={TrendingUp} title="No forecast yet" body="Forecast a crop's yield to see it here." action={<Link className="ag-btn ag-btn--primary ag-btn--md" to="/app/yield">Forecast yield</Link>} /> : (
        <><div className="dash-yield num">{fmtNum(y.predicted_t_ha, 2)} <span className="small muted">t/ha</span></div>
          <p className="small">{y.crop} · {y.state} · {y.season}</p>
          {y.interval_low !== null && <p className="xs">Expected range {fmtNum(y.interval_low, 2)} to {fmtNum(y.interval_high, 2)} t/ha</p>}
          <p className="xs mt">State-level reference estimate made {fmtDateTime(y.created_at)}. A prediction, not a harvest result.</p></>)}
    </Card>
  );
}

const ACTIONS = [
  { to: '/app/farms?add=farm', icon: Tractor, label: 'Add farm' }, { to: '/app/farms?add=crop', icon: Plus, label: 'Add crop' }, { to: '/app/soil', icon: Layers, label: 'Analyse soil' },
  { to: '/app/yield', icon: TrendingUp, label: 'Forecast yield' }, { to: '/app/copilot', icon: Bot, label: 'Ask AI Copilot' }, { to: '/app/reports', icon: FileText, label: 'Generate report' },
];

export default function DashboardPage() {
  const { user } = useAuth() ?? {};
  const q = useQuery({ queryKey: ['dashboard'], queryFn: () => api.get(`/dashboard${qs({ today: localYmd() })}`), retry: false });
  const first = (user?.name || '').split(' ')[0];
  return (
    <>
      <header className="dash-head">
        <div><h1 className="ag-page-head__title">{greeting()}{first ? `, ${first}` : ''} 👋</h1><p className="ag-page-head__sub">Here&apos;s what&apos;s happening with your farms today.</p></div>
      </header>
      <DataBoundary query={q}>{(d) => (
        <div className="stack">
          {!d.has_any_records && (
            <Banner tone="info" title="Welcome to AgriIntel AI" action={<Link className="ag-btn ag-btn--primary ag-btn--sm" to="/app/farms?add=farm">Add your first farm</Link>}>
              Everything on this page is built from your own records, so it starts empty. Add a farm and your crops to begin.
            </Banner>)}
          <div className="dash-stats">
            <StatCard to="/app/farms" icon={Tractor} label="Total Farms" value={d.totals.farms} hint={d.totals.farms ? fmtArea(d.totals.area_ha) : 'Add your first farm'} />
            <StatCard to="/app/farms" icon={Sprout} label="Total Crops" value={d.totals.crops} hint="Different crops grown" />
            <StatCard to="/app/calendar" icon={CalendarDays} label="Active Crop Cycles" value={d.totals.active_cycles} hint={d.totals.cultivated_ha ? `${fmtArea(d.totals.cultivated_ha)} cultivated` : undefined} />
            <StatCard to="/app/calendar" icon={CalendarCheck} label="Upcoming Harvests" value={d.totals.harvests_next_30_days} hint="Estimated, next 30 days" />
          </div>
          {d.overdue_total > 0 && <Banner tone="warn" title={`${d.overdue_total} overdue ${d.overdue_total === 1 ? 'task' : 'tasks'}`} action={<Link className="ag-btn ag-btn--secondary ag-btn--sm" to="/app/calendar">Review</Link>}>Mark them done or move them to a new date.</Banner>}
          <div className="dash-grid dash-grid--2"><WeatherCard w={d.weather} farm={d.farm} /><TipCard tip={d.tip} /></div>
          <div className="dash-grid dash-grid--3"><TasksCard upcoming={d.upcoming} overdue={d.overdue} overdueTotal={d.overdue_total} /><YieldCard y={d.yield} />
            <Card><CardHeader title="Quick Actions" /><div className="dash-actions">{ACTIONS.map(({ to, icon: Icon, label }) => (<Link key={label} to={to} className="dash-action"><Icon size={18} aria-hidden="true" />{label}</Link>))}</div>
              {d.alerts_open > 0 && <p className="small mt"><Link to="/app/alerts">{d.alerts_open} open alert{d.alerts_open === 1 ? '' : 's'}</Link></p>}</Card></div>
        </div>)}
      </DataBoundary>
    </>
  );
}
