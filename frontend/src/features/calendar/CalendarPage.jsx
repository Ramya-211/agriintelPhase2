import { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { AlertTriangle, Check, ChevronLeft, ChevronRight, Pencil, Plus, SkipForward, Trash2, Undo2 } from 'lucide-react';
import PageHeader from '../../components/layout/PageHeader.jsx';
import { Card, CardHeader } from '../../components/ui/Card.jsx';
import Button from '../../components/ui/Button.jsx';
import Badge from '../../components/ui/Badge.jsx';
import Banner from '../../components/ui/Banner.jsx';
import DataBoundary from '../../components/ui/DataBoundary.jsx';
import { api, qs } from '../../lib/apiClient.js';
import { fmtYmd, localYmd } from '../../lib/format.js';
import { ActivityModal, useActivityActions, useCycles } from '../farms/shared.jsx';
import './calendar.css';

const ymd = (d) => localYmd(d);
const parse = (s) => { const [y, m, d] = s.split('-').map(Number); return new Date(y, m - 1, d); };
const addDays = (s, n) => { const d = parse(s); d.setDate(d.getDate() + n); return ymd(d); };
const startOfWeek = (s) => addDays(s, -parse(s).getDay());
const KIND_CLASS = { irrigation: 'k-water', fertilizer: 'k-fert', weeding: 'k-weed', pest_monitoring: 'k-pest', harvest: 'k-harv', sowing: 'k-sow', other: 'k-other' };
const KIND_LABEL = { irrigation: 'Irrigation', fertilizer: 'Fertiliser', weeding: 'Weeding', pest_monitoring: 'Pest monitoring', harvest: 'Harvest', sowing: 'Sowing', other: 'Other' };
const DOW = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];

function Chip({ a }) {
  return <span className={`cal-chip ${KIND_CLASS[a.kind]} ${a.status === 'done' ? 'is-done' : ''} ${a.is_overdue ? 'is-late' : ''}`} title={`${a.title}${a.crop ? ` (${a.crop})` : ''}`}>{a.title}</span>;
}

function DayRow({ a, onEdit, patch, del }) {
  return (
    <li className="cal-row">
      <div style={{ minWidth: 0 }}>
        <div className="small" style={{ fontWeight: 600, textDecoration: a.status === 'skipped' ? 'line-through' : 'none' }}>{a.title}</div>
        <div className="xs">{KIND_LABEL[a.kind]}{a.crop ? ` · ${a.crop}` : ''} · {a.farm_name} · {a.date_label}{a.is_overdue ? ' · overdue' : ''}{a.status === 'done' ? ' · done' : ''}{a.status === 'skipped' ? ' · skipped' : ''}</div>
      </div>
      <div className="row" style={{ flexWrap: 'nowrap', gap: 2 }}>
        {a.status === 'pending' ? <>
          <Button size="sm" variant="ghost" aria-label={`Mark ${a.title} done`} onClick={() => patch.mutate({ id: a.id, status: 'done' })}><Check size={16} aria-hidden="true" /></Button>
          <Button size="sm" variant="ghost" aria-label={`Reschedule ${a.title}`} onClick={() => onEdit(a)}><Pencil size={16} aria-hidden="true" /></Button>
          <Button size="sm" variant="ghost" aria-label={`Skip ${a.title}`} onClick={() => patch.mutate({ id: a.id, status: 'skipped' })}><SkipForward size={16} aria-hidden="true" /></Button></>
          : <Button size="sm" variant="ghost" aria-label={`Reopen ${a.title}`} onClick={() => patch.mutate({ id: a.id, status: 'pending' })}><Undo2 size={16} aria-hidden="true" /></Button>}
        <Button size="sm" variant="ghost" aria-label={`Delete ${a.title}`} onClick={() => del.mutate(a.id)}><Trash2 size={16} aria-hidden="true" /></Button>
      </div>
    </li>
  );
}

export default function CalendarPage() {
  const today = localYmd();
  const [view, setView] = useState('month');
  const [cursor, setCursor] = useState(today);
  const [selected, setSelected] = useState(today);
  const [modal, setModal] = useState(null);
  const [cycleFilter, setCycleFilter] = useState('');
  const { patch, del } = useActivityActions();
  const cycles = useCycles('');

  const range = useMemo(() => {
    if (view === 'week') { const s = startOfWeek(cursor); return { from: s, to: addDays(s, 6) }; }
    const first = ymd(new Date(parse(cursor).getFullYear(), parse(cursor).getMonth(), 1));
    const s = startOfWeek(first); return { from: s, to: addDays(s, 41) };
  }, [view, cursor]);
  const acts = useQuery({ queryKey: ['activities', 'range', range.from, range.to, cycleFilter], queryFn: () => api.get(`/activities${qs({ date_from: range.from, date_to: range.to, cycle_id: cycleFilter })}`), retry: false });
  const overdue = useQuery({ queryKey: ['activities', 'overdue', cycleFilter], queryFn: () => api.get(`/activities${qs({ status: 'pending', date_to: addDays(today, -1), cycle_id: cycleFilter })}`), retry: false });
  const upcoming = useQuery({ queryKey: ['activities', 'upcoming', cycleFilter], queryFn: () => api.get(`/activities${qs({ status: 'pending', date_from: today, date_to: addDays(today, 14), cycle_id: cycleFilter })}`), retry: false });

  const byDay = useMemo(() => { const m = {}; for (const a of acts.data?.items ?? []) (m[a.due_date] ??= []).push(a); return m; }, [acts.data]);
  const days = useMemo(() => Array.from({ length: view === 'week' ? 7 : 42 }, (_, i) => addDays(range.from, i)), [range, view]);
  const month = parse(cursor);
  const step = (dir) => { const d = parse(cursor); if (view === 'week') d.setDate(d.getDate() + 7 * dir); else d.setMonth(d.getMonth() + dir, 1); setCursor(ymd(d)); };
  const title = view === 'week' ? `${fmtYmd(range.from, { day: 'numeric', month: 'short' })} – ${fmtYmd(range.to, { day: 'numeric', month: 'short', year: 'numeric' })}` : new Intl.DateTimeFormat(undefined, { month: 'long', year: 'numeric' }).format(month);
  const cycleItems = cycles.data?.items ?? [];
  const noCrops = cycles.isSuccess && cycleItems.length === 0;
  const close = () => setModal(null);

  return (
    <>
      <PageHeader title="Crop Calendar" subtitle="Plan, complete and reschedule farm activities across all your crops."
        actions={<div className="row"><select className="ag-input ag-select" style={{ width: 220 }} aria-label="Filter by crop" value={cycleFilter} onChange={(e) => setCycleFilter(e.target.value)}>
          <option value="">All crops</option>{cycleItems.map((c) => <option key={c.id} value={c.id}>{c.crop}{c.variety ? ` (${c.variety})` : ''} · {c.farm_name}</option>)}</select>
          <Button icon={Plus} onClick={() => setModal({ type: 'add', date: selected })}>Add activity</Button></div>} />
      {noCrops && <Banner tone="info" title="No crops yet" action={<Link className="ag-btn ag-btn--primary ag-btn--sm" to="/app/farms?add=crop">Add a crop</Link>}>Adding a crop with its sowing date fills this calendar with its activities, shown as estimates where crop guidance exists.</Banner>}
      <div className="cal-layout mt">
        <Card className="cal-main">
          <div className="row row--between cal-bar">
            <div className="row" style={{ gap: 4 }}><Button size="sm" variant="secondary" aria-label="Previous" onClick={() => step(-1)}><ChevronLeft size={16} aria-hidden="true" /></Button>
              <Button size="sm" variant="secondary" onClick={() => { setCursor(today); setSelected(today); }}>Today</Button>
              <Button size="sm" variant="secondary" aria-label="Next" onClick={() => step(1)}><ChevronRight size={16} aria-hidden="true" /></Button><h2 className="cal-title">{title}</h2></div>
            <div className="row" role="group" aria-label="Calendar view">{['month', 'week', 'list'].map((v) => <button key={v} type="button" className="chip" aria-pressed={view === v} onClick={() => setView(v)}>{v[0].toUpperCase() + v.slice(1)}</button>)}</div>
          </div>
          <DataBoundary query={acts} skeleton={<p className="small muted">Loading…</p>}>{() => view === 'list' ? (
            (acts.data.items.length === 0) ? <p className="small muted">No activities in this period.</p> :
              <ul className="list">{acts.data.items.map((a) => <div key={a.id}><div className="xs" style={{ fontWeight: 700 }}>{fmtYmd(a.due_date, { weekday: 'short', day: 'numeric', month: 'short' })}</div><DayRow a={a} onEdit={(x) => setModal({ type: 'edit', activity: x })} patch={patch} del={del} /></div>)}</ul>
          ) : (
            <div className={`cal-grid cal-grid--${view}`} role="grid" aria-label={title}>
              {DOW.map((d) => <div key={d} className="cal-dow" role="columnheader">{d}</div>)}
              {days.map((d) => { const list = byDay[d] ?? []; const inMonth = view === 'week' || parse(d).getMonth() === month.getMonth();
                return (
                  <button type="button" role="gridcell" key={d} className={`cal-cell ${inMonth ? '' : 'is-out'} ${d === today ? 'is-today' : ''} ${d === selected ? 'is-sel' : ''}`} onClick={() => setSelected(d)} aria-label={`${fmtYmd(d, { weekday: 'long', day: 'numeric', month: 'long' })}, ${list.length} ${list.length === 1 ? 'activity' : 'activities'}`}>
                    <span className="cal-cell__n num">{parse(d).getDate()}</span>
                    {list.slice(0, view === 'week' ? 8 : 3).map((a) => <Chip key={a.id} a={a} />)}{list.length > (view === 'week' ? 8 : 3) && <span className="xs">+{list.length - 3} more</span>}
                  </button>); })}
            </div>)}
          </DataBoundary>
          <div className="cal-legend xs">{Object.entries(KIND_LABEL).map(([k, l]) => <span key={k}><i className={KIND_CLASS[k]} />{l}</span>)}</div>
        </Card>

        <div className="stack">
          <Card><CardHeader title={fmtYmd(selected, { weekday: 'long', day: 'numeric', month: 'long' })} action={<Button size="sm" variant="secondary" icon={Plus} onClick={() => setModal({ type: 'add', date: selected })}>Add</Button>} />
            {(byDay[selected] ?? []).length === 0 ? <p className="small muted">Nothing planned for this day.</p> : <ul className="list">{byDay[selected].map((a) => <DayRow key={a.id} a={a} onEdit={(x) => setModal({ type: 'edit', activity: x })} patch={patch} del={del} />)}</ul>}
          </Card>
          <Card><CardHeader title="Overdue" subtitle="Pending and past their date" />
            <DataBoundary query={overdue} skeleton={<p className="small muted">Loading…</p>}>{(d) => d.items.length === 0 ? <p className="small muted">Nothing overdue.</p> : <ul className="list">{d.items.slice(0, 8).map((a) => <div key={a.id}><div className="xs" style={{ color: 'var(--critical)', fontWeight: 700 }}><AlertTriangle size={12} aria-hidden="true" /> {fmtYmd(a.due_date)}</div><DayRow a={a} onEdit={(x) => setModal({ type: 'edit', activity: x })} patch={patch} del={del} /></div>)}</ul>}</DataBoundary></Card>
          <Card><CardHeader title="Next 14 days" />
            <DataBoundary query={upcoming} skeleton={<p className="small muted">Loading…</p>}>{(d) => d.items.length === 0 ? <p className="small muted">No upcoming activities.</p> : <ul className="list">{d.items.slice(0, 8).map((a) => <div key={a.id}><div className="xs" style={{ fontWeight: 700 }}>{fmtYmd(a.due_date, { weekday: 'short', day: 'numeric', month: 'short' })} {a.is_estimate && <Badge tone="medium">Estimate</Badge>}</div><DayRow a={a} onEdit={(x) => setModal({ type: 'edit', activity: x })} patch={patch} del={del} /></div>)}</ul>}</DataBoundary></Card>
          {(patch.isError || del.isError) && <Banner tone="error">{(patch.error ?? del.error).message}</Banner>}
        </div>
      </div>
      {modal?.type === 'add' && <ActivityModal cycles={cycleItems} defaultDate={modal.date} defaultCycleId={cycleFilter || undefined} onClose={close} />}
      {modal?.type === 'edit' && <ActivityModal activity={modal.activity} cycles={cycleItems} onClose={close} />}
    </>
  );
}
