import { Fragment } from 'react';
import { Card, CardHeader } from '../ui/Card.jsx';
import { fmtDateTime } from '../../lib/format.js';

/** Real model metadata and metrics returned by the API. `rows` is [[label, value, hint?]]; nothing here is hard-coded. */
export default function ModelCard({ model, rows = [], notes = [], title = 'About this model' }) {
  if (!model) return null;
  return (
    <Card variant="flat">
      <CardHeader title={title} subtitle={`${model.algorithm} · ${model.version} · trained ${fmtDateTime(model.trained_at)}`} />
      <dl className="kv">
        <dt>Dataset</dt><dd>{model.dataset}{typeof model.rows === 'number' ? ` (${model.rows.toLocaleString()} rows)` : ''}</dd>
        {rows.map(([k, v, hint]) => (<Fragment key={k}><dt>{k}</dt><dd>{v}{hint && <span className="xs"> {hint}</span>}</dd></Fragment>))}
      </dl>
      {notes.length > 0 && <ul className="small muted" style={{ margin: '12px 0 0', paddingLeft: 18 }}>{notes.map((n, i) => <li key={i}>{n}</li>)}</ul>}
    </Card>
  );
}
