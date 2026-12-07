/** Parse a numeric text field. '' → {value: undefined}; invalid → {error}. Range limits mirror the backend's hard limits (the server stays authoritative). */
export function parseNumber(text, label, { min, max } = {}) {
  const t = String(text ?? '').trim();
  if (t === '') return { value: undefined };
  const v = Number(t.replace(',', '.'));
  if (!Number.isFinite(v)) return { error: `${label} must be a number.` };
  if (min !== undefined && v < min) return { error: `${label} must be at least ${min}.` };
  if (max !== undefined && v > max) return { error: `${label} must be at most ${max}.` };
  return { value: v };
}

/** fields: [{key,label,min,max,required}] → {body, errors}. Required fields can be left blank when `allowBlank` (server fills them from the profile). */
export function buildNumericBody(fields, values, { allowBlank = false } = {}) {
  const body = {}; const errors = {};
  for (const f of fields) {
    const r = parseNumber(values[f.key], f.label, f);
    if (r.error) errors[f.key] = r.error;
    else if (r.value === undefined) { if (f.required && !allowBlank) errors[f.key] = `${f.label} is required.`; }
    else body[f.key] = r.value;
  }
  return { body, errors };
}
