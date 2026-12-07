import { api, ApiError, fieldErrors, onUnauthorized, qs } from './apiClient.js';

afterEach(() => { vi.restoreAllMocks(); vi.useRealTimers(); });
const mockFetch = (status, body, json = true) =>
  vi.spyOn(globalThis, 'fetch').mockResolvedValue({ ok: status < 400, status, json: json ? async () => body : async () => { throw new SyntaxError('not json'); } });

test.each([[403, /wasn't allowed/], [404, /couldn't find/i], [409, /conflicts/], [422, /fields need attention/], [429, /too many requests/i], [503, /server had a problem/i]])(
  'status %i maps to a human message and keeps the status', async (status, re) => {
    mockFetch(status, {});
    const e = await api.get('/x').catch((x) => x);
    expect(e).toBeInstanceOf(ApiError); expect(e.status).toBe(status); expect(e.message).toMatch(re);
  });

test('503 is retryable, 4xx is not', async () => {
  mockFetch(503, {}); expect((await api.get('/x').catch((e) => e)).retryable).toBe(true);
  mockFetch(429, {}); expect((await api.get('/x').catch((e) => e)).retryable).toBe(false);
});

test('FastAPI {detail: string} and {detail: [..]} shapes are normalised', async () => {
  mockFetch(404, { detail: 'Not Found' });
  expect((await api.get('/x').catch((e) => e)).message).toBe('Not Found');
  mockFetch(422, { detail: [{ loc: ['body', 'soil_ph'], msg: 'Input should be <= 14' }] });
  const e = await api.post('/x', {}).catch((x) => x);
  expect(e.code).toBe('validation_error');
  expect(fieldErrors(e)).toEqual({ soil_ph: 'Input should be <= 14' });
});

test('non-JSON and stack-trace bodies never reach the message', async () => {
  mockFetch(500, null, false);
  const e = await api.get('/x').catch((x) => x);
  expect(e.message).not.toMatch(/Traceback|SyntaxError/);
  mockFetch(500, { trace: 'Traceback (most recent call last) ...' });
  expect((await api.get('/x').catch((x) => x)).message).not.toMatch(/Traceback/);
});

test('empty 204 body resolves', async () => {
  vi.spyOn(globalThis, 'fetch').mockResolvedValue({ ok: true, status: 204, json: async () => { throw new Error('empty'); } });
  await expect(api.post('/auth/logout')).resolves.toBeDefined();
});

test('sends cookies, never an Authorization header, and touches no web storage', async () => {
  const spy = mockFetch(200, {}); const set = vi.spyOn(Storage.prototype, 'setItem');
  await api.post('/crops/analyze', { a: 1 });
  const init = globalThis.fetch.mock.calls[0][1];
  expect(init.credentials).toBe('include');
  expect(JSON.stringify(init.headers ?? {})).not.toMatch(/authorization/i);
  expect(set).not.toHaveBeenCalled(); spy.mockRestore?.();
});

test('401 on a data request fires the unauthorized handler; 401 on login does not', async () => {
  const h = vi.fn(); const off = onUnauthorized(h);
  mockFetch(401, {});
  await api.get('/alerts').catch(() => {}); expect(h).toHaveBeenCalledTimes(1);
  await api.post('/auth/login', {}).catch(() => {}); await api.get('/auth/me').catch(() => {});
  expect(h).toHaveBeenCalledTimes(1); off();
});

test('timeout aborts a hung request with a retryable error', async () => {
  vi.useFakeTimers();
  vi.spyOn(globalThis, 'fetch').mockImplementation((_u, init) => new Promise((_, rej) => init.signal.addEventListener('abort', () => rej(Object.assign(new Error('aborted'), { name: 'AbortError' })))));
  const p = api.get('/slow').catch((e) => e);
  await vi.advanceTimersByTimeAsync(31000);
  const e = await p; expect(e).toBeInstanceOf(ApiError); expect(e.retryable).toBe(true);
});

test('qs skips blanks, all and null', () => {
  expect(qs({ a: 'x', b: '', c: 'all', d: null, e: 0 })).toBe('?a=x&e=0');
  expect(qs({})).toBe('');
});
