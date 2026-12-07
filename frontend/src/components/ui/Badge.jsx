const LABELS = { critical: 'Critical', high: 'High', medium: 'Medium', low: 'Low', info: 'Info' };

export default function Badge({ tone = 'info', dot = false, children }) {
  return (
    <span className={`ag-badge ag-badge--${tone}`}>
      {dot && <span className="ag-badge__dot" aria-hidden="true" />}
      {children}
    </span>
  );
}

/** Priority/severity chip. Text label always present so colour is never the only signal. */
export function SeverityBadge({ level }) {
  return <Badge tone={level} dot>{LABELS[level] ?? level}</Badge>;
}

/** Marks seeded demonstration records so they can never be mistaken for real model output. */
export function DemoBadge() {
  return <Badge tone="demo">Demo data</Badge>;
}
