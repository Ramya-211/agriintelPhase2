import { useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { useMutation } from '@tanstack/react-query';
import { ClipboardList, Eye, Layers, MapPin, Pencil, Plus, Sprout, Trash2, Tractor, Wheat } from 'lucide-react';
import PageHeader from '../../components/layout/PageHeader.jsx';
import { Card } from '../../components/ui/Card.jsx';
import Button from '../../components/ui/Button.jsx';
import Badge from '../../components/ui/Badge.jsx';
import Banner from '../../components/ui/Banner.jsx';
import DataBoundary from '../../components/ui/DataBoundary.jsx';
import { EmptyState } from '../../components/ui/States.jsx';
import { ConfirmDialog } from '../../components/ui/Modal.jsx';
import { api, getSelectedFarm, setSelectedFarm } from '../../lib/apiClient.js';
import { fmtArea, fmtYmd, titleCase } from '../../lib/format.js';
import { CycleFormModal, FarmFormModal, HarvestModal, PlotsModal, STAGE_TONE, useCycles, useFarms, useInvalidate } from './shared.jsx';
import './farms.css';

function FarmCard({ f, selected, filtered, onFilter, onEdit, onPlots, onDelete }) {
  return (
    <Card flush className={`farm-card ${filtered ? 'farm-card--on' : ''}`}>
      <button type="button" className="farm-card__art" onClick={onFilter} aria-pressed={filtered} aria-label={`Show crops of ${f.name}`}>
        <svg viewBox="0 0 200 90" preserveAspectRatio="xMidYMid slice" aria-hidden="true"><rect width="200" height="90" fill="#cfe9f5" /><path d="M0 52 C40 36 80 50 120 42 C150 36 180 44 200 40 V90 H0Z" fill="#6fae5c" /><path d="M0 64 C50 54 100 66 200 56 V90 H0Z" fill="#3f8a45" />
          {[20, 50, 80, 110, 140, 170].map((x) => <path key={x} d={`M${x} 90 L${100 + (x - 100) * 0.35} 62`} stroke="#8fd070" strokeWidth="5" strokeLinecap="round" />)}</svg>
      </button>
      <div className="farm-card__body">
        <div className="row row--between"><h3 className="farm-card__name">{f.name}</h3>{selected && <Badge tone="success">Selected</Badge>}</div>
        <p className="xs"><MapPin size={12} aria-hidden="true" /> {f.state || 'State not set'} · {f.area_ha ? fmtArea(f.area_ha) : 'Area not set'}</p>
        <p className="small farm-card__crops"><Sprout size={14} aria-hidden="true" /> {f.crop_count} {f.crop_count === 1 ? 'crop' : 'crops'} · {f.active_cycles} active · {f.plot_count} {f.plot_count === 1 ? 'plot' : 'plots'}</p>
        <div className="row">
          <Button size="sm" variant="secondary" icon={Pencil} onClick={onEdit} aria-label={`Edit ${f.name}`}>Edit</Button>
          <Button size="sm" variant="ghost" icon={Layers} onClick={onPlots} aria-label={`Plots of ${f.name}`}>Plots</Button>
          <Button size="sm" variant="ghost" icon={Trash2} onClick={onDelete} aria-label={`Delete ${f.name}`}><span className="sr-only">Delete</span></Button>
        </div>
      </div>
    </Card>
  );
}

export default function FarmsPage() {
  const farms = useFarms();
  const [params, setParams] = useSearchParams();
  const [modal, setModal] = useState(null);                // {type, ...}
  const [farmFilter, setFarmFilter] = useState(null);
  const [tab, setTab] = useState('all');
  const inv = useInvalidate();
  const cycles = useCycles(farmFilter ? `?farm_id=${farmFilter}` : '');
  const add = params.get('add');
  const closeAdd = () => { if (add) { params.delete('add'); setParams(params, { replace: true }); } };
  const close = () => { setModal(null); closeAdd(); };

  const delFarm = useMutation({ mutationFn: (id) => api.del(`/farms/${id}`), onSuccess: (_, id) => { if (String(id) === getSelectedFarm()) setSelectedFarm(null); inv(); close(); } });
  const delCycle = useMutation({ mutationFn: (id) => api.del(`/crop-cycles/${id}`), onSuccess: () => { inv(); close(); } });

  const select = (id) => { setSelectedFarm(id); inv(); };
  const items = farms.data?.items ?? [];
  const selectedId = String(items.find((f) => String(f.id) === getSelectedFarm())?.id ?? farms.data?.selected_id ?? '');
  const open = modal ?? (add === 'farm' ? { type: 'farm' } : add === 'crop' && items.length ? { type: 'cycle' } : null);

  return (
    <>
      <PageHeader title="My Farms & Crops" subtitle="Several farms, several crops on each, every season on record."
        actions={<Button icon={Plus} onClick={() => setModal({ type: 'farm' })}>Add Farm</Button>} />
      <DataBoundary query={farms}>{() => items.length === 0 ? (
        <Card><EmptyState icon={Tractor} title="Add your first farm" body="A farm holds your plots and crops. You can add as many farms and crops as you grow."
          action={<Button icon={Plus} onClick={() => setModal({ type: 'farm' })}>Add farm</Button>} /></Card>
      ) : (
        <div className="stack">
          <div className="farm-grid">
            {items.map((f) => (
              <FarmCard key={f.id} f={f} selected={String(f.id) === selectedId} filtered={farmFilter === f.id}
                onFilter={() => { setFarmFilter(farmFilter === f.id ? null : f.id); select(f.id); }}
                onEdit={() => setModal({ type: 'farm', farm: f })} onPlots={() => setModal({ type: 'plots', farm: f })} onDelete={() => setModal({ type: 'delete-farm', farm: f })} />
            ))}
          </div>
          <p className="xs">Select a farm card to focus on it. Weather, soil, forecasts and the Copilot follow the selected farm. <Link to="/app/profile">Edit full farm profile (soil values, current crop)</Link></p>

          <Card flush>
            <div className="farm-crops__head">
              <h2 className="ag-card__title">Crops{farmFilter ? ` in ${items.find((f) => f.id === farmFilter)?.name}` : ' on all farms'}</h2>
              <Button icon={Plus} onClick={() => setModal({ type: 'cycle' })}>Add crop</Button>
            </div>
            <DataBoundary query={cycles} skeleton={<p className="small muted" style={{ padding: 24 }}>Loading crops…</p>}>{(d) => {
              const names = [...new Set(d.items.map((c) => c.crop))].sort();
              const shown = tab === 'all' ? d.items : d.items.filter((c) => c.crop === tab);
              return d.items.length === 0 ? (
                <EmptyState icon={Wheat} title="No crops yet" body="Add a crop with its sowing date to get a lifecycle and calendar." action={<Button icon={Plus} onClick={() => setModal({ type: 'cycle' })}>Add crop</Button>} />
              ) : (
                <>
                  <div className="farm-tabs" role="tablist" aria-label="Filter by crop">
                    {['all', ...names].map((n) => (<button key={n} type="button" role="tab" aria-selected={tab === n} className={`farm-tab ${tab === n ? 'farm-tab--on' : ''}`} onClick={() => setTab(n)}>{n === 'all' ? 'All Crops' : titleCase(n)}</button>))}
                  </div>
                  <div className="table-wrap"><table className="table farm-table">
                    <thead><tr><th>Crop</th><th>Variety</th><th>Farm / plot</th><th>Sowing date</th><th>Growth stage</th><th>Area</th><th>Status</th><th><span className="sr-only">Actions</span></th></tr></thead>
                    <tbody>{shown.map((c) => (
                      <tr key={c.id}>
                        <td><Link to={`/app/crops/${c.id}`} className="farm-crop"><span className="farm-crop__icon"><Sprout size={16} aria-hidden="true" /></span>{titleCase(c.crop)}</Link></td>
                        <td>{c.variety || '—'}</td><td>{c.farm_name}{c.plot_name ? ` · ${c.plot_name}` : ''}</td><td>{fmtYmd(c.sowing_date)}</td>
                        <td>{c.status === 'active' ? (c.estimated_stage ? <span title="Estimated from time since sowing">{c.estimated_stage} <span className="xs">(est.)</span></span> : <span className="xs">No estimate</span>) : '—'}</td>
                        <td className="num">{c.area_ha ? fmtArea(c.area_ha) : '—'}</td>
                        <td><Badge tone={STAGE_TONE[c.status]}>{titleCase(c.status)}</Badge></td>
                        <td><div className="row" style={{ flexWrap: 'nowrap' }}>
                          <Link className="ag-btn ag-btn--ghost ag-btn--sm" to={`/app/crops/${c.id}`} aria-label={`Open ${c.crop}`}><Eye size={16} aria-hidden="true" /></Link>
                          <Button size="sm" variant="ghost" aria-label={`Edit ${c.crop}`} onClick={() => setModal({ type: 'cycle', cycle: c })}><Pencil size={16} aria-hidden="true" /></Button>
                          {c.status !== 'harvested' && <Button size="sm" variant="ghost" aria-label={`Record harvest for ${c.crop}`} onClick={() => setModal({ type: 'harvest', cycle: c })}><ClipboardList size={16} aria-hidden="true" /></Button>}
                          <Button size="sm" variant="ghost" aria-label={`Delete ${c.crop}`} onClick={() => setModal({ type: 'delete-cycle', cycle: c })}><Trash2 size={16} aria-hidden="true" /></Button>
                        </div></td>
                      </tr>))}</tbody></table></div>
                </>);
            }}</DataBoundary>
          </Card>
        </div>)}
      </DataBoundary>

      {open?.type === 'farm' && <FarmFormModal farm={open.farm} onClose={close} />}
      {open?.type === 'plots' && <PlotsModal farm={open.farm} onClose={close} />}
      {open?.type === 'cycle' && <CycleFormModal cycle={open.cycle} farms={items} defaultFarmId={farmFilter ?? Number(selectedId)} onClose={close} />}
      {open?.type === 'harvest' && <HarvestModal cycle={open.cycle} onClose={close} />}
      {open?.type === 'delete-farm' && <ConfirmDialog title={`Delete ${open.farm.name}?`} body="This permanently deletes the farm with its plots, crops, calendar, analyses, weather and alerts. It can't be undone." busy={delFarm.isPending} error={delFarm.error?.message} onConfirm={() => delFarm.mutate(open.farm.id)} onClose={close} />}
      {open?.type === 'delete-cycle' && <ConfirmDialog title={`Delete ${open.cycle.crop}?`} body="This deletes the crop cycle and its calendar activities. Past analyses are kept in History." busy={delCycle.isPending} error={delCycle.error?.message} onConfirm={() => delCycle.mutate(open.cycle.id)} onClose={close} />}
      {add === 'crop' && items.length === 0 && <Banner tone="info" title="Add a farm first">Crops belong to a farm. Add your first farm, then add crops to it.</Banner>}
    </>
  );
}
