 import { Fragment, useEffect, useMemo, useState } from 'react';
 import { useQuery } from '@tanstack/react-query';
 import { useSearchParams } from 'react-router-dom';
 import { useCycles } from '../farms/shared.jsx';
 import PageHeader from '../../components/layout/PageHeader.jsx';
 import { Card, CardHeader } from '../../components/ui/Card.jsx';
 import Button from '../../components/ui/Button.jsx';
 import Banner from '../../components/ui/Banner.jsx';
 import Select from '../../components/ui/Select.jsx';
 import NumField from '../../components/analysis/NumField.jsx';
 import ModelCard from '../../components/analysis/ModelCard.jsx';
 import SavedNote from '../../components/analysis/SavedNote.jsx';
 import DataBoundary, { QueryError } from '../../components/ui/DataBoundary.jsx';
 import { useFarm } from '../../hooks/useFarm.js';
 import { useAnalysis } from '../../hooks/useAnalysis.js';
 import { api, fieldErrors } from '../../lib/apiClient.js';
 import { buildNumericBody } from '../../lib/forms.js';
 import { fmtNum, fmtPct, titleCase } from '../../lib/format.js';
 import './yield-page.css';
 
 const OVERRIDES = [
   { key: 'rainfall_mm', label: 'Annual rainfall', unit: 'mm', min: 0, max: 10000 },
   { key: 'temp_avg', label: 'Average temperature', unit: '°C', min: -10, max: 50 },
   { key: 'temp_max', label: 'Maximum temperature', unit: '°C', min: -10, max: 60 },
   { key: 'temp_min', label: 'Minimum temperature', unit: '°C', min: -30, max: 50 },
   { key: 'fert_kg_per_ha', label: 'State fertilizer use', unit: 'kg/ha', min: 0, max: 2000 },
   { key: 'pest_kg_per_ha', label: 'State pesticide use', unit: 'kg/ha', min: 0, max: 100 },
 ];
 
 export function YieldResult({ r }) {
   const cov = r.model?.metrics?.test_app_supported_crops;
   if (r.available === false) {
     return (
       <Banner tone="warn" title="Forecast unavailable for this combination">
         <p>{r.message}</p>
         <p className="xs">Reason code: {r.code}. Nothing was saved. {r.scope}</p>
       </Banner>
     );
   }
   const maxAbs = Math.max(...r.explanation.factors.map((f) => Math.abs(f.log_effect)), 0.0001);
   return (
     <div className="stack" aria-live="polite">
       <Banner tone="warn" title="State-level reference estimate — not your farm's yield">{r.scope_warning}</Banner>
       <Card>
         <div className="eyebrow">Typical yield · {titleCase(r.crop)} in {r.state} · {r.season}</div>
         <div className="row" style={{ alignItems: 'baseline', marginTop: 4 }}>
           <span className="display num" style={{ fontSize: 'var(--fs-3xl)', lineHeight: 1 }}>{fmtNum(r.estimate_t_ha, 2)}</span>
           <span className="muted">tonnes per hectare</span>
         </div>
         {r.interval_available ? (
           <p className="mt small">Likely range of <strong className="num">{fmtNum(r.interval.low, 2)}–{fmtNum(r.interval.high, 2)} t/ha</strong> ({Math.round(r.interval.nominal * 100)}% nominal).
             On held-out years (2015–19), ranges built this way contained the actual state-level yield {cov ? fmtPct(cov.interval_coverage, 0) : 'most'} of the time for these crops. It is not a guarantee, and says nothing certain about a single farm.</p>
         ) : <p className="mt small muted">No uncertainty range is shown because it could not be validated well enough.</p>}
         <p className="mt">{r.explanation.summary}</p>
         <div className="mt"><SavedNote result={r} /></div>
       </Card>
 
       {r.warnings.length > 0 && <Banner tone="warn" title="Check these inputs">{r.warnings.map((w) => <div key={w.feature}>{w.message}</div>)}</Banner>}
 
       <Card>
         <CardHeader title="What drives the estimate" subtitle={`Effects relative to the dataset-wide average of ${fmtNum(r.explanation.dataset_average_t_ha, 2)} t/ha. Weather and input levels account for about ${fmtNum(r.explanation.weather_and_inputs_share_pct, 0)}% of the explanation.`} />
         <ul className="list">
           {r.explanation.factors.map((f) => {
             const w = (Math.abs(f.log_effect) / maxAbs) * 50; const neg = f.log_effect < 0;
             return (
               <li key={f.factor} className="stack" style={{ gap: 4 }}>
                 <div className="bar" style={{ gridTemplateColumns: '170px minmax(0,1fr) 64px' }}>
                   <span className="small">{f.factor}</span>
                   <div className="diverge" role="img" aria-label={`${f.factor} ${f.direction} the estimate, multiplier ${f.multiplier}`}>
                     <div className={`diverge__fill ${neg ? 'diverge__fill--neg' : ''}`} style={{ width: `${w}%`, left: neg ? `${50 - w}%` : '50%' }} />
                   </div>
                   <span className="num" style={{ textAlign: 'right' }}>×{fmtNum(f.multiplier, 2)}</span>
                 </div>
                 <p className="xs">{f.sentence}</p>
               </li>
             );
           })}
         </ul>
         <p className="xs mt">{r.explanation.method}. The model does not show that rainfall or fertilizer <em>cause</em> yield changes.</p>
       </Card>
 
       <Card variant="flat">
         <CardHeader title="Inputs used" subtitle={`Reference history: ${r.history.records} records, typical ${fmtNum(r.history.typical_t_ha, 2)} t/ha (${r.history.basis}).`} />
         <dl className="kv">
           {Object.entries(r.inputs).map(([k, i]) => (<Fragment key={k}><dt>{i.label}</dt><dd className="num">{fmtNum(i.value, 2)}<span className="xs"> · {i.source}</span></dd></Fragment>))}
         </dl>
       </Card>
 
       <ModelCard model={r.model} notes={[r.scope, ...(r.model.notes ?? [])]} title="How well does this model do?"
         rows={cov ? [
           ['Typical error (median)', `${fmtNum(cov.model.median_ape_pct, 1)}%`, `vs ${fmtNum(cov.baseline_crop_state_mean.median_ape_pct, 1)}% for simply using the crop-in-state average`],
           ['Mean absolute error', `${fmtNum(cov.model.mae, 2)} t/ha`, `baseline ${fmtNum(cov.baseline_crop_state_mean.mae, 2)} t/ha`],
           ['Held-out records', cov.n.toLocaleString(), 'supported crops, years 2015–19 (never used for training)'],
         ] : []} />
     </div>
   );
 }
 
 export default function YieldPage() {
   const opts = useQuery({ queryKey: ['yield', 'options'], queryFn: () => api.get('/yield/options'), staleTime: Infinity });
   const farm = useFarm();
   const run = useAnalysis('/yield/analyze');
   const [form, setForm] = useState({ crop: '', state: '', season: '' });
   const [adv, setAdv] = useState({});
   const [clientErr, setClientErr] = useState({});
   const [prefilled, setPrefilled] = useState(false);
   const [sp] = useSearchParams();
   const [cycleId, setCycleId] = useState(sp.get('cycle') || '');
   const cyclesQ = useCycles('');
 
   const combos = opts.data?.combinations ?? [];
   const crops = opts.data?.supported_crops ?? [];
   const states = useMemo(() => [...new Set(combos.filter((c) => c.crop === form.crop).map((c) => c.state))].sort(), [combos, form.crop]);
   const seasons = useMemo(() => [...new Set(combos.filter((c) => c.crop === form.crop && c.state === form.state).map((c) => c.season))].sort(), [combos, form.crop, form.state]);
 
   // One visible, editable prefill from the profile (only values the model supports); never re-applied over user edits.
   useEffect(() => {
     const p = farm.data?.profile;
     if (!prefilled && p && opts.data) {
       const crop = crops.includes(p.current_crop) ? p.current_crop : '';
       const ok = crop && combos.some((c) => c.crop === crop && c.state === p.state);
       const season = ok && combos.some((c) => c.crop === crop && c.state === p.state && c.season === p.season) ? p.season : '';
       setForm({ crop, state: ok ? p.state : '', season });
       setPrefilled(!!(crop || p.state));
     }
   }, [farm.data, opts.data]); // eslint-disable-line react-hooks/exhaustive-deps
 
   const myCycles = (cyclesQ.data?.items ?? []).filter((c) => c.farm_id === farm.data?.profile?.id);
   const cycle = myCycles.find((c) => String(c.id) === String(cycleId));
   // Choosing a crop cycle fills crop and season from it (only where the model supports them); everything stays editable.
   useEffect(() => {
     if (!cycle || !opts.data) return;
     const p = farm.data?.profile;
     const crop = crops.includes(cycle.crop) ? cycle.crop : '';
     const state = crop && p?.state && combos.some((c) => c.crop === crop && c.state === p.state) ? p.state : '';
     const season = state && cycle.season && combos.some((c) => c.crop === crop && c.state === state && c.season === cycle.season) ? cycle.season : '';
     setForm({ crop, state, season }); setPrefilled(true);
   }, [cycle?.id, opts.data]); // eslint-disable-line react-hooks/exhaustive-deps
 
   const apiErr = fieldErrors(run.error);
   const errors = { ...apiErr, ...clientErr };
   const submit = (e) => {
     e.preventDefault();
     const { body, errors: errs } = buildNumericBody(OVERRIDES, adv);
     for (const k of ['crop', 'state', 'season']) if (!form[k]) errs[k] = `${titleCase(k)} is required.`;
     setClientErr(errs);
     if (Object.keys(errs).length) return;
     run.mutate({ ...form, ...body, ...(cycle ? { crop_cycle_id: cycle.id } : {}) });
   };
   const pick = (k) => (v) => { setForm((f) => ({ ...f, [k]: v, ...(k === 'crop' ? { state: '', season: '' } : k === 'state' ? { season: '' } : {}) })); setClientErr((c) => ({ ...c, [k]: undefined })); };
 
   return (
     <div className="yield-pro">
       <div className="yield-pro__hero">
         <div className="yield-pro__hero-mark">🌿</div>
         <div><div className="yield-pro__eyebrow">AGRIINTEL AI · SMART FARMING</div><PageHeader title="Yield Prediction" subtitle="Estimate crop yield using historical data and farm conditions. Plan better. Harvest smarter." /></div>
         <div className="yield-pro__hero-note">Better decisions<br/><strong>Higher yields</strong></div>
       </div>
       <DataBoundary query={opts}>
         {(o) => (
           <div className="grid grid--aside yield-pro__layout">
             <div className="stack yield-pro__inputs">
                
               <Card>
                 <form onSubmit={submit} noValidate className="stack">
                   {prefilled && <p className="xs">Prefilled from your farm profile — change anything you like.</p>}
                   <div className="form-grid">
                     <div className="span-2"><Select label="Crop cycle (optional)" value={cycleId} onChange={setCycleId} placeholder="Not linked to a crop cycle"
                       options={myCycles.map((c) => ({ value: String(c.id), label: `${titleCase(c.crop)}${c.variety ? ` (${c.variety})` : ''} · sown ${c.sowing_date ?? 'date not set'}` }))}
                       hint={cycle && !crops.includes(cycle.crop) ? `${titleCase(cycle.crop)} has no yield model (see "Crops without a forecast"); pick a supported crop to continue.` : 'Links the forecast to that crop so it appears in its record and in reports.'} /></div>
                     <Select label="Crop" value={form.crop} onChange={pick('crop')} options={crops.map((c) => ({ value: c, label: titleCase(c) }))} error={errors.crop} />
                     <Select label="State" value={form.state} onChange={pick('state')} options={states} error={errors.state} disabled={!form.crop}
                       hint={form.crop ? `${states.length} state(s) have records for ${titleCase(form.crop)}` : 'Choose a crop first'} />
                     <Select label="Season" value={form.season} onChange={pick('season')} options={seasons} error={errors.season} disabled={!form.state} />
                   </div>
                   <details>
                     <summary>Advanced: replace the state averages (optional)</summary>
                     <p className="xs mt">By default the model uses the state's recent average rainfall, temperature, fertilizer and pesticide use. Entering your own values changes the estimate only slightly.</p>
                     <div className="form-grid mt">
                       {OVERRIDES.map((f) => <NumField key={f.key} label={f.label} unit={f.unit} value={adv[f.key] ?? ''} onChange={(v) => { setAdv((a) => ({ ...a, [f.key]: v })); setClientErr((c) => ({ ...c, [f.key]: undefined })); }} error={errors[f.key]} />)}
                     </div>
                   </details>
                   {run.isError && !Object.keys(apiErr).length && <QueryError error={run.error} />}
                   <div className="row"><Button type="submit" loading={run.isPending}>🌾 Predict Yield</Button></div>
                 </form>
               </Card>
               {run.isSuccess && <YieldResult r={run.data} />}
               {run.isSuccess && cycle?.status === 'harvested' && cycle.actual_yield_t_ha !== null && run.data.available !== false && (
                 <Banner tone="info" title="Your recorded harvest for this crop">Actual yield recorded: <strong>{fmtNum(cycle.actual_yield_t_ha, 2)} t/ha</strong> on {cycle.actual_harvest_date}. The estimate above is a state-level reference, so the two are not expected to match.</Banner>)}
             </div>
             <div className="stack yield-pro__side">
               <Card variant="flat">
                 <CardHeader title="Supported crops" />
                 <p className="small muted">{crops.map(titleCase).join(', ')}.</p>
                 <details className="mt"><summary>Crops without a forecast</summary>
                   <ul className="small muted" style={{ paddingLeft: 18 }}>{Object.entries(o.unsupported_crops).map(([c, why]) => <li key={c}><strong>{titleCase(c)}</strong>: {why}</li>)}</ul>
                 </details>
               </Card>
               <Card variant="flat">
                 <CardHeader title="Scope" />
                 <p className="small muted">{o.scope}</p>
               </Card>
             </div>
           </div>
         )}
       </DataBoundary>
     </div>
   );
 }
 