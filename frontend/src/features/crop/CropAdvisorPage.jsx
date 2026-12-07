import { Fragment, useState } from 'react';
import PageHeader from '../../components/layout/PageHeader.jsx';
import { Card, CardHeader } from '../../components/ui/Card.jsx';
import Button from '../../components/ui/Button.jsx';
import Banner from '../../components/ui/Banner.jsx';
import NumField from '../../components/analysis/NumField.jsx';
import ModelCard from '../../components/analysis/ModelCard.jsx';
import SavedNote from '../../components/analysis/SavedNote.jsx';
import { QueryError } from '../../components/ui/DataBoundary.jsx';
import { useFarm } from '../../hooks/useFarm.js';
import { useAnalysis } from '../../hooks/useAnalysis.js';
import { buildNumericBody } from '../../lib/forms.js';
import { fieldErrors } from '../../lib/apiClient.js';
import { fmtNum, fmtPct, titleCase } from '../../lib/format.js';

export const CROP_FIELDS = [
  { key: 'N', label: 'Nitrogen', unit: 'dataset units', min: 0, max: 1000, required: true, profile: 'nitrogen' },
  { key: 'P', label: 'Phosphorus', unit: 'dataset units', min: 0, max: 1000, required: true, profile: 'phosphorus' },
  { key: 'K', label: 'Potassium', unit: 'dataset units', min: 0, max: 1000, required: true, profile: 'potassium' },
  { key: 'temperature', label: 'Temperature', unit: '°C', min: -10, max: 60, required: true },
  { key: 'humidity', label: 'Humidity', unit: '%', min: 0, max: 100, required: true },
  { key: 'ph', label: 'Soil pH', unit: '', min: 0, max: 14, required: true, profile: 'soil_ph' },
  { key: 'rainfall', label: 'Rainfall', unit: 'mm', min: 0, max: 5000, required: true },
];
const SOURCE_TEXT = (s) => (s === 'request' ? 'you entered' : s?.startsWith('farm_profile') ? 'from your farm profile' : s);

export function Contribution({ f, maxAbs }) {
  const w = maxAbs ? (Math.abs(f.contribution_pts) / maxAbs) * 50 : 0;
  const neg = f.contribution_pts < 0;
  return (
    <li className="stack" style={{ gap: 4 }}>
      <div className="bar" style={{ gridTemplateColumns: '110px minmax(0,1fr) 72px' }}>
        <span>{f.label}</span>
        <div className="diverge" role="img" aria-label={`${f.label}: ${f.contribution_pts > 0 ? '+' : ''}${f.contribution_pts} percentage points`}>
          <div className={`diverge__fill ${neg ? 'diverge__fill--neg' : ''}`} style={{ width: `${w}%`, left: neg ? `${50 - w}%` : '50%' }} />
        </div>
        <span className="num" style={{ textAlign: 'right' }}>{f.contribution_pts > 0 ? '+' : ''}{fmtNum(f.contribution_pts, 1)} pts</span>
      </div>
      <p className="xs">{f.sentence}</p>
    </li>
  );
}

export function CropResult({ r }) {
  const maxAbs = Math.max(...r.explanation.factors.map((f) => Math.abs(f.contribution_pts)), 0);
  const m = r.model?.metrics?.test;
  return (
    <div className="stack" aria-live="polite">
      <Card>
        <div className="eyebrow">Best match for these conditions</div>
        <h2 className="display" style={{ fontSize: 'var(--fs-2xl)', margin: '4px 0' }}>{titleCase(r.recommended.crop)}</h2>
        <div className="row"><span className="num" style={{ fontSize: 'var(--fs-lg)', fontWeight: 600 }}>{fmtPct(r.recommended.probability)}</span><span className="muted small">model vote share (uncalibrated)</span></div>
        <p className="mt">{r.explanation.summary}</p>
        <Banner tone="info" className="mt" title="How to read this percentage">{r.probability_semantics.text}</Banner>
        <div className="mt"><SavedNote result={r} /></div>
      </Card>

      {r.warnings.length > 0 && <Banner tone="warn" title="Check these inputs">{r.warnings.map((w) => <div key={w.feature}>{w.message}</div>)}</Banner>}

      <Card>
        <CardHeader title="Other crops the model considered" subtitle="Vote shares for the next best matches" />
        <ul className="list">
          {r.alternatives.map((a) => (
            <li key={a.crop} className="bar">
              <span>{titleCase(a.crop)}</span>
              <div className="bar__track"><div className="bar__fill" style={{ width: `${a.probability * 100}%` }} /></div>
              <span className="num" style={{ textAlign: 'right' }}>{fmtPct(a.probability)}</span>
            </li>
          ))}
        </ul>
      </Card>

      <Card>
        <CardHeader title={`Why ${titleCase(r.explanation.target_crop)}?`}
          subtitle={`SHAP contributions in percentage points of the vote share. Base rate ${fmtNum(r.explanation.base_rate_pct, 1)}% + contributions = ${fmtPct(r.recommended.probability)}.`} />
        <ul className="list">{r.explanation.factors.map((f) => <Contribution key={f.feature} f={f} maxAbs={maxAbs} />)}</ul>
        <p className="xs mt">{r.explanation.method} — {r.explanation.method_note}</p>
      </Card>

      <Card variant="flat">
        <CardHeader title="Inputs used" />
        <dl className="kv">
          {CROP_FIELDS.map((f) => (<Fragment key={f.key}><dt>{f.label}</dt><dd className="num">{fmtNum(r.input[f.key], 2)} {f.unit !== 'dataset units' ? f.unit : ''}<span className="xs"> · {SOURCE_TEXT(r.input_sources[f.key])}</span></dd></Fragment>))}
        </dl>
      </Card>

      <ModelCard model={r.model} notes={r.model.notes}
        rows={m ? [['Held-out accuracy', fmtPct(m.accuracy, 1), 'on an idealised, balanced dataset; not field accuracy'], ['Log-loss', fmtNum(m.log_loss, 3)],
          ['Reliability (ECE)', fmtNum(m.ece_top1, 3), 'lower is better; the model is slightly under-confident']] : []} />
    </div>
  );
}

export default function CropAdvisorPage() {
  const farm = useFarm();
  const run = useAnalysis('/crops/analyze');
  const [vals, setVals] = useState({});
  const [clientErr, setClientErr] = useState({});
  const [useProfile, setUseProfile] = useState(false);
  const profile = farm.data?.profile;
  const apiErr = fieldErrors(run.error);
  const errors = { ...apiErr, ...clientErr };

  const submit = (e) => {
    e.preventDefault();
    const { body, errors: errs } = buildNumericBody(CROP_FIELDS, vals, { allowBlank: useProfile });
    setClientErr(errs);
    if (Object.keys(errs).length) return;
    run.mutate({ ...body, use_profile: useProfile });
  };
  const set = (k) => (v) => { setVals((s) => ({ ...s, [k]: v })); setClientErr((c) => ({ ...c, [k]: undefined })); };

  if (farm.isError && farm.error.code !== 'farm_profile_required') return <><PageHeader title="Crop Advisor" /><QueryError error={farm.error} onRetry={() => farm.refetch()} /></>;
  return (
    <>
      <PageHeader title="Crop Advisor" subtitle="Find the best-suited crop for your soil and climate conditions." />
      <div className="grid grid--aside">
        <div className="stack">
          <Card>
            <form onSubmit={submit} noValidate className="stack">
              <div className="form-grid">
                {CROP_FIELDS.map((f) => (
                  <NumField key={f.key} label={f.label} unit={f.unit} value={vals[f.key] ?? ''} onChange={set(f.key)} error={errors[f.key]}
                    hint={profile?.[f.profile] != null ? `Your profile has ${fmtNum(profile[f.profile], 2)}` : undefined} />
                ))}
              </div>
              <label className="row small">
                <input type="checkbox" checked={useProfile} onChange={(e) => setUseProfile(e.target.checked)} />
                Fill blank soil fields (N, P, K, pH) from my farm profile — values you type always win
              </label>
              {run.isError && !Object.keys(apiErr).length && <QueryError error={run.error} />}
              <div className="row"><Button type="submit" loading={run.isPending}>Analyse conditions</Button></div>
            </form>
          </Card>
          {run.isError && Object.keys(apiErr).length > 0 && <Banner tone="error" title="Some values need attention">Fix the highlighted fields and try again. Nothing was saved.</Banner>}
          {run.isSuccess && <CropResult r={run.data} />}
        </div>
        <Card variant="flat">
          <CardHeader title="What this does" />
          <p className="small muted">The Crop Advisor compares your N, P, K, temperature, humidity, pH and rainfall with conditions typical for 22 crops in a reference dataset, using a random-forest model.</p>
          <p className="small muted mt">Percentages are the share of trees voting for a crop. They rank crops against each other; they are <strong>not</strong> calibrated probabilities or suitability scores.</p>
          <p className="small muted mt">Each successful analysis is saved to your history by the server.</p>
        </Card>
      </div>
    </>
  );
}
