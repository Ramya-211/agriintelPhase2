import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import Field from '../../components/ui/Field.jsx';
import Select from '../../components/ui/Select.jsx';
import Button from '../../components/ui/Button.jsx';
import Banner from '../../components/ui/Banner.jsx';
import Modal from '../../components/ui/Modal.jsx';
import { api, fieldErrors } from '../../lib/apiClient.js';
import { HA_PER_ACRE } from '../../lib/format.js';
import { parseNumber } from '../../lib/forms.js';
import { useFarmOptions } from '../../hooks/useFarm.js';

export const useFarms = () => useQuery({ queryKey: ['farms'], queryFn: () => api.get('/farms'), retry: false });
export const useCycles = (params = '') => useQuery({ queryKey: ['cycles', params], queryFn: () => api.get(`/crop-cycles${params}`), retry: false });

/** After any change to farms, crops or activities every dependent view must refetch. */
export function useInvalidate() {
  const qc = useQueryClient();
  return () => { for (const k of ['farms', 'cycles', 'cycle', 'activities', 'dashboard', 'tip', 'farm', 'farm-health', 'alerts']) qc.invalidateQueries({ queryKey: [k] }); };
}

export const COMMON_CROPS = ['tomato', 'brinjal', 'chilli', 'onion', 'potato', 'wheat', 'sugarcane', 'groundnut', 'soybean', 'millet', 'sorghum', 'mustard', 'sunflower', 'cabbage', 'cauliflower', 'okra'];

/** Area entered in hectares or acres; always sent to the API in hectares. */
export function AreaField({ label = 'Area', value, unit, onChange, error }) {
  return (
    <div className="area-field">
      <Field label={label} inputMode="decimal" value={value} onChange={(e) => onChange({ value: e.target.value, unit })} error={error} placeholder="e.g. 2.5" />
      <Select label="Unit" value={unit} onChange={(u) => onChange({ value, unit: u || 'ha' })} options={[{ value: 'ha', label: 'Hectares' }, { value: 'ac', label: 'Acres' }]} placeholder="Unit" />
    </div>
  );
}
export const areaToHa = (value, unit, label = 'Area') => {
  const r = parseNumber(value, label, { min: 0.0001, max: 1000000 });
  if (r.error || r.value === undefined) return r;
  return { value: Math.round(unit === 'ac' ? r.value * HA_PER_ACRE * 10000 : r.value * 10000) / 10000 };
};
export const haToField = (ha) => (ha === null || ha === undefined ? '' : String(ha));

function useSubmit(mutationFn, onDone) {
  const [errors, setErrors] = useState({}); const [top, setTop] = useState(null);
  const inv = useInvalidate();
  const m = useMutation({ mutationFn, onSuccess: (d) => { inv(); onDone?.(d); }, onError: (e) => { setErrors(fieldErrors(e)); setTop(e.message); } });
  return { m, errors, setErrors, top, setTop };
}

// ───────────── Farm ─────────────
export function FarmFormModal({ farm, onClose }) {
  const opts = useFarmOptions().data;
  const [f, setF] = useState({ name: farm?.name ?? '', state: farm?.state ?? '', soil_type: farm?.soil_type ?? '', irrigation: farm?.irrigation ?? '', latitude: farm?.latitude ?? '', longitude: farm?.longitude ?? '' });
  const [area, setArea] = useState({ value: haToField(farm?.area_ha), unit: 'ha' });
  const { m, errors, setErrors, top, setTop } = useSubmit((body) => (farm ? api.patch(`/farms/${farm.id}`, body) : api.post('/farms', body)), onClose);
  const set = (k) => (v) => setF((x) => ({ ...x, [k]: typeof v === 'string' ? v : v.target.value }));
  const submit = (e) => {
    e.preventDefault(); setTop(null);
    const errs = {}; const body = { name: f.name.trim() };
    if (!body.name) errs.name = 'Give your farm a name.';
    for (const k of ['state', 'soil_type', 'irrigation']) body[k] = f[k] || null;
    const a = areaToHa(area.value, area.unit, 'Area'); if (a.error) errs.area_ha = a.error; else body.area_ha = a.value ?? null;
    for (const [k, lim] of [['latitude', 90], ['longitude', 180]]) { const r = parseNumber(f[k], k, { min: -lim, max: lim }); if (r.error) errs[k] = r.error; else body[k] = r.value ?? null; }
    if ((f.latitude === '') !== (f.longitude === '')) errs.longitude = 'Provide both latitude and longitude, or neither.';
    setErrors(errs); if (Object.keys(errs).length) return;
    m.mutate(body);
  };
  return (
    <Modal title={farm ? `Edit ${farm.name}` : 'Add farm'} onClose={onClose} wide>
      <form onSubmit={submit} noValidate id="farm-form" className="form-grid">
        <div className="span-2"><Field label="Farm name" value={f.name} onChange={set('name')} error={errors.name} maxLength={120} /></div>
        <Select label="State" value={f.state} onChange={set('state')} options={opts?.states ?? []} error={errors.state} />
        <AreaField label="Total area" {...area} onChange={setArea} error={errors.area_ha} />
        <Select label="Soil type" value={f.soil_type} onChange={set('soil_type')} options={opts?.soil_types ?? []} error={errors.soil_type} />
        <Select label="Irrigation" value={f.irrigation} onChange={set('irrigation')} options={opts?.irrigation ?? []} error={errors.irrigation} />
        <Field label="Latitude" hint="Needed for weather" inputMode="decimal" value={f.latitude} onChange={set('latitude')} error={errors.latitude} />
        <Field label="Longitude" inputMode="decimal" value={f.longitude} onChange={set('longitude')} error={errors.longitude} />
        {top && <div className="span-2"><Banner tone="error">{top}</Banner></div>}
        <div className="span-2 row" style={{ justifyContent: 'flex-end' }}>
          <Button type="button" variant="secondary" onClick={onClose}>Cancel</Button><Button type="submit" loading={m.isPending}>{farm ? 'Save changes' : 'Add farm'}</Button>
        </div>
      </form>
    </Modal>
  );
}

// ───────────── Plots ─────────────
export function PlotsModal({ farm, onClose }) {
  const q = useQuery({ queryKey: ['plots', farm.id], queryFn: () => api.get(`/farms/${farm.id}/plots`) });
  const qc = useQueryClient(); const inv = useInvalidate();
  const [name, setName] = useState(''); const [area, setArea] = useState({ value: '', unit: 'ha' }); const [err, setErr] = useState({}); const [top, setTop] = useState(null);
  const done = () => { qc.invalidateQueries({ queryKey: ['plots', farm.id] }); inv(); };
  const add = useMutation({ mutationFn: (b) => api.post(`/farms/${farm.id}/plots`, b), onSuccess: () => { setName(''); setArea({ value: '', unit: 'ha' }); setErr({}); setTop(null); done(); }, onError: (e) => { setErr(fieldErrors(e)); setTop(e.message); } });
  const del = useMutation({ mutationFn: (id) => api.del(`/plots/${id}`), onSuccess: done, onError: (e) => setTop(e.message) });
  const submit = (e) => {
    e.preventDefault(); const a = areaToHa(area.value, area.unit, 'Plot area'); const errs = {};
    if (!name.trim()) errs.name = 'Give the plot a name.'; if (a.error) errs.area_ha = a.error; setErr(errs);
    if (!Object.keys(errs).length) add.mutate({ name: name.trim(), area_ha: a.value ?? null });
  };
  return (
    <Modal title={`Plots in ${farm.name}`} onClose={onClose} wide>
      {q.isLoading ? <p className="small muted">Loading…</p> : q.data?.items.length === 0 ? <p className="small muted">No plots yet. Plots are optional: use them when one farm has separate fields.</p> : (
        <ul className="list">{q.data.items.map((p) => (<li key={p.id} className="row row--between plot-row"><span><strong>{p.name}</strong> <span className="xs">{p.area_ha ? `${p.area_ha} ha` : 'area not set'}</span></span>
          <Button size="sm" variant="ghost" aria-label={`Delete plot ${p.name}`} onClick={() => del.mutate(p.id)}>Delete</Button></li>))}</ul>)}
      <hr className="divider" />
      <form onSubmit={submit} noValidate className="form-grid">
        <Field label="New plot name" value={name} onChange={(e) => setName(e.target.value)} error={err.name} maxLength={80} />
        <AreaField label="Plot area (optional)" {...area} onChange={setArea} error={err.area_ha} />
        {top && <div className="span-2"><Banner tone="error">{top}</Banner></div>}
        <div className="span-2 row" style={{ justifyContent: 'flex-end' }}><Button type="submit" loading={add.isPending}>Add plot</Button></div>
      </form>
    </Modal>
  );
}

// ───────────── Crop cycle ─────────────
export function CycleFormModal({ cycle, farms, defaultFarmId, onClose }) {
  const opts = useFarmOptions().data;
  const [f, setF] = useState({ farm_id: String(cycle?.farm_id ?? defaultFarmId ?? farms[0]?.id ?? ''), plot_id: cycle?.plot_id ? String(cycle.plot_id) : '', crop: cycle?.crop ?? '', variety: cycle?.variety ?? '', season: cycle?.season ?? '',
    sowing_date: cycle?.sowing_date ?? '', expected_harvest_start: cycle?.expected_harvest_start && !cycle.expected_is_estimate ? cycle.expected_harvest_start : '', expected_harvest_end: cycle?.expected_harvest_end && !cycle.expected_is_estimate ? cycle.expected_harvest_end : '',
    notes: cycle?.notes ?? '', generate_schedule: true });
  const [area, setArea] = useState({ value: haToField(cycle?.area_ha), unit: 'ha' });
  const plots = useQuery({ queryKey: ['plots', Number(f.farm_id)], queryFn: () => api.get(`/farms/${f.farm_id}/plots`), enabled: !!f.farm_id });
  const { m, errors, setErrors, top, setTop } = useSubmit((body) => (cycle ? api.patch(`/crop-cycles/${cycle.id}`, body) : api.post('/crop-cycles', body)), onClose);
  const set = (k) => (v) => setF((x) => ({ ...x, [k]: typeof v === 'string' ? v : v.target.value, ...(k === 'farm_id' ? { plot_id: '' } : {}) }));
  const submit = (e) => {
    e.preventDefault(); setTop(null); const errs = {};
    if (!f.farm_id) errs.farm_id = 'Choose a farm.'; if (!f.crop.trim()) errs.crop = 'Choose or type a crop.';
    const a = areaToHa(area.value, area.unit, 'Area'); if (a.error) errs.area_ha = a.error;
    if (f.expected_harvest_start && f.expected_harvest_end && f.expected_harvest_end < f.expected_harvest_start) errs.expected_harvest_end = 'End can’t be before the start.';
    setErrors(errs); if (Object.keys(errs).length) return;
    const body = { crop: f.crop.trim(), variety: f.variety.trim() || null, season: f.season || null, area_ha: a.value ?? null, sowing_date: f.sowing_date || null, plot_id: f.plot_id ? Number(f.plot_id) : null, notes: f.notes.trim() || null };
    if (f.expected_harvest_start || f.expected_harvest_end) { body.expected_harvest_start = f.expected_harvest_start || null; body.expected_harvest_end = f.expected_harvest_end || null; }
    if (!cycle) { body.farm_id = Number(f.farm_id); body.generate_schedule = f.generate_schedule; }
    m.mutate(body);
  };
  const cropList = [...new Set([...(opts?.crops ?? []), ...COMMON_CROPS])].sort();
  return (
    <Modal title={cycle ? `Edit ${cycle.crop}` : 'Add crop'} onClose={onClose} wide>
      <form onSubmit={submit} noValidate className="form-grid">
        {!cycle && <Select label="Farm" value={f.farm_id} onChange={set('farm_id')} options={farms.map((x) => ({ value: String(x.id), label: x.name }))} error={errors.farm_id} placeholder="Choose a farm" />}
        <Select label="Plot (optional)" value={f.plot_id} onChange={set('plot_id')} options={(plots.data?.items ?? []).map((p) => ({ value: String(p.id), label: p.name }))} placeholder="Whole farm" error={errors.plot_id} />
        <Field label="Crop" list="crop-list" value={f.crop} onChange={set('crop')} error={errors.crop} maxLength={60} autoComplete="off" hint="Pick from the list or type any crop" />
        <datalist id="crop-list">{cropList.map((c) => <option key={c} value={c} />)}</datalist>
        <Field label="Variety (optional)" value={f.variety} onChange={set('variety')} maxLength={80} error={errors.variety} />
        <Select label="Season" value={f.season} onChange={set('season')} options={opts?.seasons ?? []} error={errors.season} placeholder="Not set" />
        <AreaField label="Cultivated area" {...area} onChange={setArea} error={errors.area_ha} />
        <Field label="Sowing / planting date" type="date" value={f.sowing_date} onChange={set('sowing_date')} error={errors.sowing_date} />
        <div />
        <Field label="Expected harvest from (optional)" type="date" value={f.expected_harvest_start} onChange={set('expected_harvest_start')} error={errors.expected_harvest_start} hint="Leave blank to get an estimate where crop guidance exists" />
        <Field label="Expected harvest until (optional)" type="date" value={f.expected_harvest_end} onChange={set('expected_harvest_end')} error={errors.expected_harvest_end} />
        <div className="span-2"><Field label="Notes (optional)" value={f.notes} onChange={set('notes')} maxLength={1000} error={errors.notes} /></div>
        {!cycle && <label className="span-2 small row"><input type="checkbox" checked={f.generate_schedule} onChange={(e) => setF((x) => ({ ...x, generate_schedule: e.target.checked }))} /> Add estimated upcoming activities to my calendar when crop guidance is available</label>}
        {top && <div className="span-2"><Banner tone="error">{top}</Banner></div>}
        <div className="span-2 row" style={{ justifyContent: 'flex-end' }}><Button type="button" variant="secondary" onClick={onClose}>Cancel</Button><Button type="submit" loading={m.isPending}>{cycle ? 'Save changes' : 'Add crop'}</Button></div>
      </form>
    </Modal>
  );
}

// ───────────── Harvest ─────────────
export function HarvestModal({ cycle, onClose }) {
  const [f, setF] = useState({ actual_harvest_date: '', harvest_quantity: '', harvest_unit: 'kg', expenses_inr: '', loss_percent: '', loss_notes: '' });
  const { m, errors, setErrors, top, setTop } = useSubmit((b) => api.post(`/crop-cycles/${cycle.id}/harvest`, b), onClose);
  const set = (k) => (v) => setF((x) => ({ ...x, [k]: typeof v === 'string' ? v : v.target.value }));
  const submit = (e) => {
    e.preventDefault(); setTop(null); const errs = {}; const body = { actual_harvest_date: f.actual_harvest_date, harvest_unit: f.harvest_unit };
    if (!f.actual_harvest_date) errs.actual_harvest_date = 'Enter the harvest date.';
    const q = parseNumber(f.harvest_quantity, 'Quantity', { min: 0 }); if (q.error || q.value === undefined) errs.harvest_quantity = q.error ?? 'Enter the harvested quantity.'; else body.harvest_quantity = q.value;
    for (const [k, l, mx] of [['expenses_inr', 'Expenses', 1e9], ['loss_percent', 'Loss', 100]]) { const r = parseNumber(f[k], l, { min: 0, max: mx }); if (r.error) errs[k] = r.error; else if (r.value !== undefined) body[k] = r.value; }
    if (f.loss_notes.trim()) body.loss_notes = f.loss_notes.trim();
    setErrors(errs); if (!Object.keys(errs).length) m.mutate(body);
  };
  return (
    <Modal title={`Record harvest · ${cycle.crop}`} onClose={onClose} wide>
      <p className="small muted" style={{ marginBottom: 12 }}>This is the ACTUAL harvest. It is stored separately from any estimate or forecast.</p>
      <form onSubmit={submit} noValidate className="form-grid">
        <Field label="Actual harvest date" type="date" value={f.actual_harvest_date} onChange={set('actual_harvest_date')} error={errors.actual_harvest_date} />
        <div className="area-field"><Field label="Quantity harvested" inputMode="decimal" value={f.harvest_quantity} onChange={set('harvest_quantity')} error={errors.harvest_quantity} />
          <Select label="Unit" value={f.harvest_unit} onChange={(u) => set('harvest_unit')(u || 'kg')} options={['kg', 'quintal', 'tonne']} placeholder="Unit" /></div>
        <Field label="Total expenses, ₹ (optional)" inputMode="decimal" value={f.expenses_inr} onChange={set('expenses_inr')} error={errors.expenses_inr} />
        <Field label="Loss, % (optional)" inputMode="decimal" value={f.loss_percent} onChange={set('loss_percent')} error={errors.loss_percent} />
        <div className="span-2"><Field label="Loss notes (optional)" value={f.loss_notes} onChange={set('loss_notes')} maxLength={500} error={errors.loss_notes} /></div>
        {top && <div className="span-2"><Banner tone="error">{top}</Banner></div>}
        <div className="span-2 row" style={{ justifyContent: 'flex-end' }}><Button type="button" variant="secondary" onClick={onClose}>Cancel</Button><Button type="submit" loading={m.isPending}>Save harvest</Button></div>
      </form>
    </Modal>
  );
}

// ───────────── Activity ─────────────
export const ACTIVITY_KINDS = [{ value: 'irrigation', label: 'Irrigation' }, { value: 'fertilizer', label: 'Fertiliser' }, { value: 'weeding', label: 'Weeding' }, { value: 'pest_monitoring', label: 'Pest monitoring' }, { value: 'harvest', label: 'Harvest' }, { value: 'sowing', label: 'Sowing' }, { value: 'other', label: 'Other' }];
export function ActivityModal({ activity, cycles, defaultCycleId, defaultDate, onClose }) {
  const [f, setF] = useState({ cycle_id: String(activity?.cycle_id ?? defaultCycleId ?? ''), kind: activity?.kind ?? '', title: activity?.title ?? '', due_date: activity?.due_date ?? defaultDate ?? '', notes: activity?.notes ?? '' });
  const { m, errors, setErrors, top, setTop } = useSubmit((b) => (activity ? api.patch(`/activities/${activity.id}`, b) : api.post('/activities', b)), onClose);
  const set = (k) => (v) => setF((x) => ({ ...x, [k]: typeof v === 'string' ? v : v.target.value }));
  const submit = (e) => {
    e.preventDefault(); setTop(null); const errs = {};
    if (!f.kind) errs.kind = 'Choose a type.'; if (!f.title.trim()) errs.title = 'Describe the activity.'; if (!f.due_date) errs.due_date = 'Choose a date.';
    setErrors(errs); if (Object.keys(errs).length) return;
    const body = { kind: f.kind, title: f.title.trim(), due_date: f.due_date, notes: f.notes.trim() || null };
    if (!activity && f.cycle_id) body.cycle_id = Number(f.cycle_id);
    m.mutate(body);
  };
  return (
    <Modal title={activity ? 'Edit activity' : 'Add activity'} onClose={onClose}>
      <form onSubmit={submit} noValidate className="stack">
        <Select label="Type" value={f.kind} onChange={set('kind')} options={ACTIVITY_KINDS} error={errors.kind} />
        <Field label="What needs doing" value={f.title} onChange={set('title')} maxLength={160} error={errors.title} />
        <Field label="Date" type="date" value={f.due_date} onChange={set('due_date')} error={errors.due_date} />
        {!activity && <Select label="Crop (optional)" value={f.cycle_id} onChange={set('cycle_id')} options={cycles.map((c) => ({ value: String(c.id), label: `${c.crop}${c.variety ? ` (${c.variety})` : ''} · ${c.farm_name}` }))} placeholder="Not tied to a crop" error={errors.cycle_id} />}
        <Field label="Notes (optional)" value={f.notes} onChange={set('notes')} maxLength={500} error={errors.notes} />
        {top && <Banner tone="error">{top}</Banner>}
        <div className="row" style={{ justifyContent: 'flex-end' }}><Button type="button" variant="secondary" onClick={onClose}>Cancel</Button><Button type="submit" loading={m.isPending}>{activity ? 'Save' : 'Add activity'}</Button></div>
      </form>
    </Modal>
  );
}

export function useActivityActions() {
  const inv = useInvalidate();
  const patch = useMutation({ mutationFn: ({ id, ...b }) => api.patch(`/activities/${id}`, b), onSuccess: inv });
  const del = useMutation({ mutationFn: (id) => api.del(`/activities/${id}`), onSuccess: inv });
  return { patch, del };
}

export const STAGE_TONE = { active: 'success', planned: 'info', harvested: 'medium', abandoned: 'info' };
