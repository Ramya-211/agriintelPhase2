export default function Stat({ label, value, hint, tone }) {
  return (
    <div className="ag-stat">
      <div className="ag-stat__label">{label}</div>
      <div className={`ag-stat__value num ${tone ? `ag-stat__value--${tone}` : ''}`}>{value}</div>
      {hint && <div className="ag-stat__hint">{hint}</div>}
    </div>
  );
}
