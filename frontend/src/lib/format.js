const dtf = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' });
const df = new Intl.DateTimeFormat(undefined, { weekday: 'short', day: 'numeric', month: 'short' });

export const fmtDateTime = (iso) => (iso ? dtf.format(new Date(iso)) : '—');
/** Forecast dates arrive as plain YYYY-MM-DD (local to the farm): format without timezone shifting. */
export const fmtDay = (ymd) => { if (!ymd) return '—'; const [y, m, d] = ymd.split('-').map(Number); return df.format(new Date(y, m - 1, d)); };
export const fmtNum = (v, digits = 1) => (v === null || v === undefined || Number.isNaN(v) ? '—' : Number(v).toLocaleString(undefined, { maximumFractionDigits: digits }));
export const fmtPct = (p, digits = 1) => (p === null || p === undefined ? '—' : `${(p * 100).toFixed(digits)}%`);

export function fmtAge(seconds) {
  if (seconds === null || seconds === undefined) return '—';
  if (seconds < 90) return 'just now';
  const m = Math.round(seconds / 60);
  if (m < 90) return `${m} min ago`;
  const h = Math.round(seconds / 3600);
  if (h < 48) return `${h} h ago`;
  return `${Math.round(seconds / 86400)} days ago`;
}
export const titleCase = (s) => (s ? s.charAt(0).toUpperCase() + s.slice(1) : s);
export const KIND_LABEL = { crop: 'Crop Advisor', yield: 'Yield Forecast', fertilizer: 'Soil Health' };

export const localYmd = (d = new Date()) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
export const fmtYmd = (ymd, opts = { day: 'numeric', month: 'short', year: 'numeric' }) => { if (!ymd) return '—'; const [y, m, d] = ymd.split('-').map(Number); return new Intl.DateTimeFormat(undefined, opts).format(new Date(y, m - 1, d)); };
export const HA_PER_ACRE = 0.404686;
/** Areas are stored in hectares; farmers often think in acres, so show both. */
export const fmtArea = (ha) => (ha === null || ha === undefined ? '—' : `${fmtNum(ha, 2)} ha (${fmtNum(ha / HA_PER_ACRE, 1)} ac)`);
export const KIND_LABEL_NEW = { crop: 'Crop Advisor', yield: 'Yield Forecast', fertilizer: 'Soil Health' };
