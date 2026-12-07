import Field from '../ui/Field.jsx';

/** Text input that accepts decimals; validation text comes from lib/forms.js or the API (shown next to the field). */
export default function NumField({ label, unit, hint, error, value, onChange }) {
  return (
    <Field label={unit ? `${label} (${unit})` : label} hint={hint} error={error} inputMode="decimal" autoComplete="off" value={value}
      onChange={(e) => onChange(e.target.value)} />
  );
}
