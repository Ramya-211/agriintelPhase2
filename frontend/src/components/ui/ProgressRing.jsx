/** value: 0-100. Children render in the centre. */
export default function ProgressRing({ value, size = 96, stroke = 8, color, label, children }) {
  const r = (size - stroke) / 2;
  const c = 2 * Math.PI * r;
  const pct = Math.max(0, Math.min(100, value));
  return (
    <div className="ag-ring" style={{ width: size, height: size }} role="img" aria-label={label ?? `${Math.round(pct)} percent`}>
      <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} style={{ transform: 'rotate(-90deg)' }}>
        <circle className="ag-ring__track" cx={size / 2} cy={size / 2} r={r} fill="none" strokeWidth={stroke} />
        <circle className="ag-ring__bar" cx={size / 2} cy={size / 2} r={r} fill="none" strokeWidth={stroke}
          strokeDasharray={c} strokeDashoffset={c * (1 - pct / 100)} style={color ? { stroke: color } : undefined} />
      </svg>
      <div className="ag-ring__label">{children}</div>
    </div>
  );
}
