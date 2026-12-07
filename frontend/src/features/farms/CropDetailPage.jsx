import { useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { useMutation, useQuery } from '@tanstack/react-query';
import { ArrowLeft, Bot, Check, ClipboardList, Layers, Pencil, Plus, SkipForward, Trash2, TrendingUp, Undo2 } from 'lucide-react';
import PageHeader from '../../components/layout/PageHeader.jsx';
import { Card, CardHeader } from '../../components/ui/Card.jsx';
import Button from '../../components/ui/Button.jsx';
import Badge from '../../components/ui/Badge.jsx';
import Banner from '../../components/ui/Banner.jsx';
import DataBoundary from '../../components/ui/DataBoundary.jsx';
import { ConfirmDialog } from '../../components/ui/Modal.jsx';
import { api } from '../../lib/apiClient.js';
import { fmtArea, fmtDateTime, fmtNum, fmtYmd, titleCase } from '../../lib/format.js';
import { ActivityModal, CycleFormModal, HarvestModal, STAGE_TONE, useActivityActions, useFarms, useInvalidate } from './shared.jsx';
import './farms.css';

function dotClass(a) { return a.status === 'done' ? 'timeline__dot--done' : a.status === 'skipped' ? 'timeline__dot--skipped' : a.is_overdue ? 'timeline__dot--late' : ''; }

export default function CropDetailPage() {
  const { id } = useParams();
  const nav = useNavigate();
  const q = useQuery({ queryKey: ['cycle', id], queryFn: () => api.get(`/crop-cycles/${id}`), retry: false });
  const farms = useFarms();
  const [modal, setModal] = useState(null);
  const inv = useInvalidate();
  const { patch, del } = useActivityActions();
  const delCycle = useMutation({ mutationFn: () => api.del(`/crop-cycles/${id}`), onSuccess: () => { inv(); nav('/app/farms', { replace: true }); } });
  const close = () => setModal(null);
  return (
    <DataBoundary query={q}>{(c) => (
      <>
        <PageHeader title={`${titleCase(c.crop)}${c.variety ? ` · ${c.variety}` : ''}`} subtitle={`${c.farm_name}${c.plot_name ? ` · ${c.plot_name}` : ''}`}
          actions={<div className="row"><Link className="ag-btn ag-btn--ghost ag-btn--md" to="/app/farms"><ArrowLeft size={16} aria-hidden="true" />All crops</Link>
            <Button variant="secondary" icon={Pencil} onClick={() => setModal({ type: 'edit' })}>Edit</Button><Button variant="ghost" icon={Trash2} onClick={() => setModal({ type: 'delete' })}>Delete</Button></div>} />
        <div className="detail-grid">
          <div className="stack">
            <Card><CardHeader title="Crop cycle" action={<Badge tone={STAGE_TONE[c.status]}>{titleCase(c.status)}</Badge>} />
              <dl className="kv">
                <dt>Sowing date</dt><dd>{fmtYmd(c.sowing_date)} <span className="xs">(entered by you)</span></dd>
                <dt>Area</dt><dd>{c.area_ha ? fmtArea(c.area_ha) : 'Not set'}</dd><dt>Season</dt><dd>{c.season ?? 'Not set'}</dd>
                {c.days_since_sowing !== null && <><dt>Since sowing</dt><dd>{c.days_since_sowing} days</dd></>}
                {c.estimated_stage && <><dt>Growth stage</dt><dd>{c.estimated_stage} <span className="xs">(estimated from time since sowing)</span></dd></>}
                <dt>Expected harvest</dt><dd>{c.expected_harvest_start ? `${fmtYmd(c.expected_harvest_start)} to ${fmtYmd(c.expected_harvest_end)}` : 'Not set'} {c.expected_harvest_start && <Badge tone={c.expected_is_estimate ? 'medium' : 'success'}>{c.expected_is_estimate ? 'Estimate' : 'Set by you'}</Badge>}</dd>
                {c.notes && <><dt>Notes</dt><dd>{c.notes}</dd></>}
              </dl>
              {c.guidance_note && <p className="xs mt">{c.guidance_note}</p>}
              {!c.has_calendar_guidance && <p className="xs mt">No built-in calendar guidance exists for this crop, so no dates were generated. Add your own activities below.</p>}
              {c.progress_pct !== null && <div className="dash-progress mt" role="progressbar" aria-valuenow={c.progress_pct} aria-valuemin={0} aria-valuemax={100} aria-label="Estimated season progress"><i style={{ width: `${c.progress_pct}%` }} /></div>}
            </Card>

            <Card><CardHeader title="Activities" subtitle="Planned dates are yours; estimated dates come from general crop guidance." action={<Button size="sm" icon={Plus} onClick={() => setModal({ type: 'activity' })}>Add</Button>} />
              {c.activities.length === 0 ? <p className="small muted">No activities yet.</p> : (
                <ul className="timeline">{c.activities.map((a) => (
                  <li key={a.id}><span className={`timeline__dot ${dotClass(a)}`} aria-hidden="true" />
                    <div><div className="small" style={{ fontWeight: 600, textDecoration: a.status === 'skipped' ? 'line-through' : 'none' }}>{a.title}</div>
                      <div className="xs">{fmtYmd(a.due_date)} · {a.date_label}{a.is_overdue ? ' · overdue' : ''}{a.status === 'done' ? ` · done ${fmtYmd(a.completed_on)}` : ''}{a.status === 'skipped' ? ' · skipped' : ''}</div></div>
                    <div className="row" style={{ flexWrap: 'nowrap', gap: 4 }}>
                      {a.status === 'pending' ? <>
                        <Button size="sm" variant="ghost" aria-label={`Mark ${a.title} done`} onClick={() => patch.mutate({ id: a.id, status: 'done' })}><Check size={16} aria-hidden="true" /></Button>
                        <Button size="sm" variant="ghost" aria-label={`Skip ${a.title}`} onClick={() => patch.mutate({ id: a.id, status: 'skipped' })}><SkipForward size={16} aria-hidden="true" /></Button>
                        <Button size="sm" variant="ghost" aria-label={`Reschedule ${a.title}`} onClick={() => setModal({ type: 'activity', activity: a })}><Pencil size={16} aria-hidden="true" /></Button></>
                        : <Button size="sm" variant="ghost" aria-label={`Reopen ${a.title}`} onClick={() => patch.mutate({ id: a.id, status: 'pending' })}><Undo2 size={16} aria-hidden="true" /></Button>}
                      <Button size="sm" variant="ghost" aria-label={`Delete ${a.title}`} onClick={() => del.mutate(a.id)}><Trash2 size={16} aria-hidden="true" /></Button>
                    </div></li>))}</ul>)}
              {(patch.isError || del.isError) && <Banner tone="error">{(patch.error ?? del.error).message}</Banner>}
            </Card>
          </div>

          <div className="stack">
            <Card><CardHeader title="Analyse this crop" />
              <div className="stack">
                
                <Link className="ag-btn ag-btn--secondary ag-btn--md" to={`/app/yield?cycle=${c.id}`}><TrendingUp size={16} aria-hidden="true" />Forecast yield</Link>
                <Link className="ag-btn ag-btn--secondary ag-btn--md" to="/app/copilot"><Bot size={16} aria-hidden="true" />Ask the Copilot</Link>
              </div>
              {c.analyses.length > 0 && <><hr className="divider" /><p className="eyebrow">Linked analyses</p><ul className="list">{c.analyses.map((r) => (<li key={r.id} className="small"><Link to={`/app/history/${r.id}`}>{r.headline}</Link><div className="xs">{fmtDateTime(r.created_at)}</div></li>))}</ul></>}
            </Card>
            <Card><CardHeader title="Harvest" />
              {c.status === 'harvested' ? (
                <dl className="kv"><dt>Actual harvest</dt><dd>{fmtYmd(c.actual_harvest_date)}</dd><dt>Quantity</dt><dd>{fmtNum(c.harvest_quantity, 2)} {c.harvest_unit}</dd>
                  {c.actual_yield_t_ha !== null && <><dt>Actual yield</dt><dd><strong>{fmtNum(c.actual_yield_t_ha, 2)} t/ha</strong></dd></>}
                  {c.expenses_inr !== null && <><dt>Expenses</dt><dd>₹{fmtNum(c.expenses_inr, 0)}</dd></>}{c.loss_percent !== null && <><dt>Loss</dt><dd>{fmtNum(c.loss_percent)}%{c.loss_notes ? ` · ${c.loss_notes}` : ''}</dd></>}</dl>
              ) : (<><p className="small muted">No harvest recorded yet. Forecasts are predictions; only a recorded harvest is a real result.</p><Button className="mt" icon={ClipboardList} onClick={() => setModal({ type: 'harvest' })}>Record harvest</Button></>)}
            </Card>
          </div>
        </div>
        {modal?.type === 'edit' && <CycleFormModal cycle={c} farms={farms.data?.items ?? []} onClose={close} />}
        {modal?.type === 'harvest' && <HarvestModal cycle={c} onClose={close} />}
        {modal?.type === 'activity' && <ActivityModal activity={modal.activity} cycles={[c]} defaultCycleId={c.id} onClose={close} />}
        {modal?.type === 'delete' && <ConfirmDialog title={`Delete ${c.crop}?`} body="This deletes the crop cycle and its calendar activities." busy={delCycle.isPending} error={delCycle.error?.message} onConfirm={() => delCycle.mutate()} onClose={close} />}
      </>)}
    </DataBoundary>
  );
}
