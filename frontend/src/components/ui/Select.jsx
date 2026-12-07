import Field from './Field.jsx';

/** options: array of strings or {value,label}. Controlled. */
export default function Select({ label, hint, error, value, onChange, options, placeholder = 'Choose…', disabled }) {
  return (
    <Field label={label} hint={hint} error={error}>
      {({ id, describedBy }) => (
        <select id={id} className="ag-input ag-select" value={value ?? ''} disabled={disabled} aria-invalid={!!error} aria-describedby={describedBy}
          onChange={(e) => onChange(e.target.value)}>
          <option value="">{placeholder}</option>
          {options.map((o) => { const v = typeof o === 'string' ? o : o.value; const l = typeof o === 'string' ? o : o.label; return <option key={v} value={v}>{l}</option>; })}
        </select>
      )}
    </Field>
  );
}
