// Test-only helpers. Fixtures here are mocked API responses and exist ONLY in tests (never bundled into the app).
import { render } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';
import AppRoutes from '../app/routes.jsx';
import { AuthProvider } from '../app/auth.jsx';

export const USER = { id: 1, name: 'Asha', email: 'asha@example.com', has_farm_profile: true };
export const err = (status, code, message, details) => ({ status, body: { error: { code, message, ...(details ? { details } : {}) } } });

/** routes: { 'GET /path': body | {status, body} | (url, init) => ... }. Unmatched calls fail loudly with 599. */
export function mockApi(routes) {
  const calls = [];
  const impl = async (url, init = {}) => {
    const method = (init.method || 'GET').toUpperCase();
    const path = String(url).replace(/^.*\/api/, '');
    calls.push({ method, path, body: init.body ? JSON.parse(init.body) : undefined, init });
    const key = Object.keys(routes).find((k) => k === `${method} ${path}` || k === `${method} ${path.split('?')[0]}`);
    if (!key) return { ok: false, status: 599, json: async () => ({ error: { code: 'unmocked', message: `unmocked ${method} ${path}` } }) };
    let r = routes[key];
    if (typeof r === 'function') r = await r(path, init);
    const resp = r && typeof r === 'object' && 'status' in r && 'body' in r ? r : { status: 200, body: r };
    return { ok: resp.status < 400, status: resp.status, json: async () => resp.body };
  };
  const spy = vi.spyOn(globalThis, 'fetch').mockImplementation(impl);
  return { calls, spy };
}

export function renderApp(path, routes = {}) {
  const api = mockApi({ 'GET /auth/me': USER, 'GET /alerts': { items: [], total: 0, counts: { open: 0, unread: 0, by_priority: {} } }, ...routes });
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false, refetchOnWindowFocus: false } } });
  const utils = render(
    <QueryClientProvider client={qc}><MemoryRouter initialEntries={[path]}><AuthProvider><AppRoutes /></AuthProvider></MemoryRouter></QueryClientProvider>,
  );
  return { ...utils, api, qc };
}
