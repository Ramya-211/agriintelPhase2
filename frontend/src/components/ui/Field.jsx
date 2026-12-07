import { useId } from 'react';

export default function Field({ label, hint, error, children, ...inputProps }) {
  const id = useId();
  const describedBy = error ? `${id}-err` : hint ? `${id}-hint` : undefined;
  return (
    <div className="ag-field">
      <label className="ag-field__label" htmlFor={id}>{label}</label>
      {children ? children({ id, describedBy }) : (
        <input id={id} className="ag-input" aria-invalid={!!error} aria-describedby={describedBy} {...inputProps} />
      )}
      {error ? <p id={`${id}-err`} className="ag-field__error">{error}</p>
             : hint ? <p id={`${id}-hint`} className="ag-field__hint">{hint}</p> : null}
    </div>
  );
}
