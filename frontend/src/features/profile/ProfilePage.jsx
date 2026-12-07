import { useEffect, useState } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { Check, Circle } from 'lucide-react';
import PageHeader from '../../components/layout/PageHeader.jsx';
import { Card, CardHeader } from '../../components/ui/Card.jsx';
import Button from '../../components/ui/Button.jsx';
import Banner from '../../components/ui/Banner.jsx';
import Field from '../../components/ui/Field.jsx';
import Select from '../../components/ui/Select.jsx';
import ProgressRing from '../../components/ui/ProgressRing.jsx';
import DataBoundary from '../../components/ui/DataBoundary.jsx';
import { useFarm, useFarmOptions } from '../../hooks/useFarm.js';
import { api, fieldErrors } from '../../lib/apiClient.js';
import { parseNumber } from '../../lib/forms.js';
import { titleCase } from '../../lib/format.js';

const NUM = {
  latitude: { label: 'Latitude', min: -90, max: 90, hint: 'Decimal degrees, e.g. 30.90' },
  longitude: { label: 'Longitude', min: -180, max: 180, hint: 'Decimal degrees, e.g. 75.85' },
  area_ha: { label: 'Farm area (hectares)', min: 0.0001, max: 1000000 },
  soil_ph: { label: 'Soil pH', min: 0, max: 14 },
  nitrogen: { label: 'Nitrogen (dataset units)', min: 0, max: 1000 },
  phosphorus: { label: 'Phosphorus (dataset units)', min: 0, max: 1000 },
  potassium: { label: 'Potassium (dataset units)', min: 0, max: 1000 },
};
const KEYS = ['name', 'state', 'latitude', 'longitude', 'area_ha', 'soil_type', 'soil_ph', 'nitrogen', 'phosphorus', 'potassium', 'irrigation', 'current_crop', 'season'];
const toText = (p, k) => (p?.[k] === null || p?.[k] === undefined ? '' : String(p[k]));

/** Only changed fields are sent (the server does partial updates); a cleared field is sent as null. */
export function buildProfilePatch(initial, form, isNew) {
  const patch = {}; const errors = {};
  for (const k of KEYS) {
    if (!isNew && form[k] === initial[k]) continue;
    if (isNew && form[k] === '') continue;
    if (NUM[k]) {
      const r = parseNumber(form[k], NUM[k].label.replace(/ \(.*\)/, ''), NUM[k]);
      if (r.error) errors[k] = r.error; else patch[k] = r.value === undefined ? null : r.value;
    } else patch[k] = form[k] === '' ? null : form[k];
  }
  if (('latitude' in patch || 'longitude' in patch) && ((form.latitude === '') !== (form.longitude === ''))) {
    errors.longitude = errors.longitude ?? 'Provide both latitude and longitude, or neither.';
  }
  if (isNew && !form.name.trim()) errors.name = 'Give your farm a name to get started.';
  return { patch, errors };
}

function ProfileForm({ data }) {
  const qc = useQueryClient();
  const opts = useFarmOptions();
  const isNew = !data.profile;
  const initial = Object.fromEntries(KEYS.map((k) => [k, toText(data.profile, k)]));
  const [form, setForm] = useState(initial);
  const [clientErr, setClientErr] = useState({});
  useEffect(() => { setForm(Object.fromEntries(KEYS.map((k) => [k, toText(data.profile, k)]))); }, [data.profile?.updated_at, data.profile?.id]); // eslint-disable-line react-hooks/exhaustive-deps
  const save = useMutation({
    mutationFn: (patch) => api.put('/farm', patch),
    onSuccess: (d) => { qc.setQueryData(['farm'], d); for (const k of [['me'], ['intelligence'], ['weather'], ['alerts'], ['farm-health']]) qc.invalidateQueries({ queryKey: k }); },
  });
  const errors = { ...fieldErrors(save.error), ...clientErr };
  const o = opts.data;
  const set = (k) => (v) => { setForm((f) => ({ ...f, [k]: v })); setClientErr((c) => ({ ...c, [k]: undefined })); save.reset(); };
  const text = (k, label, extra = {}) => <Field label={label ?? NUM[k]?.label} hint={NUM[k]?.hint} error={errors[k]} value={form[k]} onChange={(e) => set(k)(e.target.value)} inputMode={NUM[k] ? 'decimal' : undefined} {...extra} />;

  const submit = (e) => {
    e.preventDefault();
    const { patch, errors: errs } = buildProfilePatch(initial, form, isNew);
    setClientErr(errs);
    if (Object.keys(errs).length) return;
    if (Object.keys(patch).length === 0) return;
    save.mutate(patch);
  };
  const noCoords = !data.profile || data.profile.latitude == null || data.profile.longitude == null;

  return (
    <div className="grid grid--aside">
      <form onSubmit={submit} noValidate className="stack">
        {noCoords && <Banner tone="info" title="Add your farm's location to enable weather">Weather and weather alerts are calculated for your exact coordinates. Enter latitude and longitude below (you can read them from a maps app).</Banner>}
        <Card>
          <CardHeader title="Farm" />
          <div className="form-grid">
            <div className="span-2">{text('name', 'Farm name')}</div>
            <Select label="State" value={form.state} onChange={set('state')} options={o?.states ?? []} error={errors.state} />
            <Select label="Current crop" value={form.current_crop} onChange={set('current_crop')} options={(o?.crops ?? []).map((c) => ({ value: c, label: titleCase(c) }))} error={errors.current_crop} />
            <Select label="Season" value={form.season} onChange={set('season')} options={o?.seasons ?? []} error={errors.season} />
            {text('area_ha')}
            {text('latitude')}{text('longitude')}
          </div>
        </Card>
        <Card>
          <CardHeader title="Soil and water" subtitle="These pre-fill the analyses. Nothing is assumed for blank fields." />
          <div className="form-grid">
            <Select label="Soil type" value={form.soil_type} onChange={set('soil_type')} options={o?.soil_types ?? []} error={errors.soil_type} />
            <Select label="Irrigation" value={form.irrigation} onChange={set('irrigation')} options={o?.irrigation ?? []} error={errors.irrigation} />
            {text('soil_ph')}{text('nitrogen')}{text('phosphorus')}{text('potassium')}
          </div>
        </Card>
        {save.isError && !Object.keys(fieldErrors(save.error)).length && <Banner tone="error" title="Couldn't save">{save.error.message}</Banner>}
        {save.isError && Object.keys(fieldErrors(save.error)).length > 0 && <Banner tone="error" title="Some fields need attention">Fix the highlighted fields. Nothing was changed.</Banner>}
        {save.isSuccess && <Banner tone="success">Profile saved. Completeness is now {save.data.completeness.pct}%.</Banner>}
        <div className="row"><Button type="submit" loading={save.isPending}>{isNew ? 'Create farm profile' : 'Save changes'}</Button></div>
      </form>

      <Card variant="flat">
        <div className="row" style={{ gap: 16 }}>
          <ProgressRing value={data.completeness.pct} size={72} label={`Profile ${data.completeness.pct}% complete`}><span className="num small" style={{ fontWeight: 600 }}>{data.completeness.pct}%</span></ProgressRing>
          <div><div style={{ fontWeight: 600 }}>Profile completeness</div><div className="xs">A weighted checklist, not a score of your farm.</div></div>
        </div>
        <ul className="list mt small">
          {data.completeness.items.map((i) => (
            <li key={i.key} className="row" style={{ alignItems: 'flex-start', flexWrap: 'nowrap' }}>
              {i.done ? <Check size={16} aria-label="done" style={{ color: 'var(--success)', marginTop: 3 }} /> : <Circle size={16} aria-label="missing" style={{ color: 'var(--ink-3)', marginTop: 3 }} />}
              <span><strong>{i.label}</strong> <span className="xs">({i.weight}%)</span>{!i.done && <div className="xs">{i.unlocks}</div>}</span>
            </li>
          ))}
        </ul>
      </Card>
    </div>
  );
}

export default function ProfilePage() {
  const q = useFarm();
  return (
    <>
      <PageHeader title="Farm Profile" subtitle="Context that powers every analysis and alert." />
      {/* A 409/empty profile is a normal state for a new user: the API returns {profile: null} */}
      <DataBoundary query={q}>{(d) => <ProfileForm data={d} />}</DataBoundary>
    </>
  );
}
