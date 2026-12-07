/** The only place the frontend talks to the backend. Normalises every failure into ApiError.
 *  - Base URL comes from VITE_API_BASE_URL (empty = same origin / dev proxy). No secrets live in frontend env.
 *  - Auth is the backend's httpOnly cookie (credentials: 'include'); tokens are never read or stored by JavaScript.
 *  - Error bodies are not assumed to have one shape: {error:{...}}, FastAPI {detail}, plain text and empty bodies are all handled. */
export const API_BASE = (import.meta.env?.VITE_API_BASE_URL ?? '').replace(/\/$/, '');
const TIMEOUT_MS = 30000;

const FARM_KEY = 'agriintel.farm';
/** The farm the user has selected (an id only; the server verifies ownership on every request). */
export const getSelectedFarm = () => { try { return localStorage.getItem(FARM_KEY) || null; } catch { return null; } };
export const setSelectedFarm = (id) => { try { id ? localStorage.setItem(FARM_KEY, String(id)) : localStorage.removeItem(FARM_KEY); } catch { /* storage unavailable */ } };

export class ApiError extends Error {
  constructor({ status, code, message, details }) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
    this.details = details;
  }
  get retryable() {
    return this.status === 0 || this.status >= 500;
  }
}

const GENERIC = {
  401: 'Please sign in to continue.',
  403: "That request wasn't allowed.",
  404: "We couldn't find what you were looking for.",
  409: 'That conflicts with the current state of your data.',
  422: 'Some fields need attention.',
  429: 'Too many requests. Please wait a moment and try again.',
};
const messageFor = (status) => GENERIC[status] ?? (status >= 500 ? 'The server had a problem. Please try again.' : 'Something went wrong. Please try again.');

let unauthorizedHandler = null;
/** AuthProvider registers here so any expired session (401 on a data request) returns the user to sign-in. */
export const onUnauthorized = (fn) => { unauthorizedHandler = fn; return () => { if (unauthorizedHandler === fn) unauthorizedHandler = null; }; };
const AUTH_PATHS = ['/auth/login', '/auth/register', '/auth/me'];

function normaliseError(status, payload) {
  const e = payload && typeof payload === 'object' ? payload.error : undefined;
  if (e && typeof e === 'object') {
    return { status, code: typeof e.code === 'string' ? e.code : 'unknown_error', message: typeof e.message === 'string' && e.message ? e.message : messageFor(status), details: e.details };
  }
  const d = payload && typeof payload === 'object' ? payload.detail : undefined;
  if (typeof d === 'string') return { status, code: 'http_error', message: d.length < 200 ? d : messageFor(status) };
  if (Array.isArray(d)) {
    const details = d.map((x) => ({ field: Array.isArray(x?.loc) ? x.loc.filter((p) => p !== 'body').join('.') : '', message: String(x?.msg ?? 'Invalid value') }));
    return { status, code: 'validation_error', message: messageFor(422), details };
  }
  return { status, code: 'unknown_error', message: messageFor(status) };   // never surface raw bodies / stack traces
}

async function request(method, path, body, { signal } = {}) {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort('timeout'), TIMEOUT_MS);
  signal?.addEventListener?.('abort', () => ctrl.abort(signal.reason));
  let res;
  try {
    res = await fetch(`${API_BASE}/api${path}`, {
      method,
      credentials: 'include',
      signal: ctrl.signal,
      headers: (body !== undefined || getSelectedFarm()) ? { ...(body !== undefined ? { 'Content-Type': 'application/json' } : {}), ...(getSelectedFarm() ? { 'X-Farm-Id': getSelectedFarm() } : {}) } : undefined,
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });
  } catch (err) {
    if (signal?.aborted) throw err;                                   // caller cancelled: not an error to display
    const timedOut = ctrl.signal.aborted;
    throw new ApiError({
      status: 0, code: timedOut ? 'timeout' : 'network_error',
      message: timedOut ? 'The server took too long to respond. Please try again.' : "We couldn't reach the AgriIntel server. Check your connection and try again.",
    });
  } finally {
    clearTimeout(timer);
  }
  if (res.status === 204) return null;
  let payload = null;
  try { payload = await res.json(); } catch { /* non-JSON body */ }
  if (!res.ok) {
    const err = new ApiError(normaliseError(res.status, payload));
    if (res.status === 401 && !AUTH_PATHS.includes(path)) unauthorizedHandler?.(err);
    throw err;
  }
  if (payload === null) throw new ApiError({ status: res.status, code: 'bad_response', message: 'The server sent an unexpected response. Please try again.' });
  return payload;
}

/** {field: message} from an ApiError carrying validation details; empty when there are none. */
export function fieldErrors(err) {
  const out = {};
  if (err instanceof ApiError && Array.isArray(err.details)) {
    for (const d of err.details) if (d && typeof d.field === 'string' && d.field && !(d.field in out)) out[d.field] = d.message;
  }
  return out;
}

const qs = (params) => {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(params ?? {})) if (v !== undefined && v !== null && v !== '' && v !== 'all') p.set(k, String(v));
  const s = p.toString();
  return s ? `?${s}` : '';
};
export { qs };

export const api = {
  get: (p, o) => request('GET', p, undefined, o),
  post: (p, b = {}, o) => request('POST', p, b, o),
  put: (p, b = {}, o) => request('PUT', p, b, o),
  patch: (p, b = {}, o) => request('PATCH', p, b, o),
  del: (p, o) => request('DELETE', p, undefined, o),
};
