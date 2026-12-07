export default function Tooltip({ text, children }) {
  return (
    <span className="ag-tip">
      {children}
      <span className="ag-tip__bubble" role="tooltip">{text}</span>
    </span>
  );
}
