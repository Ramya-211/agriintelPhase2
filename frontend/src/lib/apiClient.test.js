import { api, ApiError } from './apiClient.js';

afterEach(() => vi.restoreAllMocks());

const mockFetch = (status, body) =>
  vi.spyOn(globalThis, 'fetch').mockResolvedValue({ ok: status < 400, status, json: async () => body });

test('returns parsed JSON on success', async () => {
  mockFetch(200, { status: 'ok' });
  expect(await api.get('/health')).toEqual({ status: 'ok' });
});

test('normalises structured backend errors', async () => {
  mockFetch(422, { error: { code: 'validation_error', message: 'Some fields need attention.', details: [{ field: 'email' }] } });
  await expect(api.post('/auth/register', {})).rejects.toMatchObject({ status: 422, code: 'validation_error', retryable: false });
});

test('network failure becomes a retryable human-readable error', async () => {
  vi.spyOn(globalThis, 'fetch').mockRejectedValue(new TypeError('failed'));
  const err = await api.get('/x').catch((e) => e);
  expect(err).toBeInstanceOf(ApiError);
  expect(err.retryable).toBe(true);
  expect(err.message).toMatch(/couldn't reach/i);
});
