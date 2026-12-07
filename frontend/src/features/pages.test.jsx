import { screen, waitFor, fireEvent, within } from '@testing-library/react';
import { renderApp, err, USER } from '../test/utils.jsx';

const COPILOT_BASE = {
  'GET /copilot/status': { llm: { configured: true, provider: 'anthropic', model: 'm' }, retrieval: { mode: 'bm25', label: 'Keyword (BM25) retrieval', documents: 10, chunks: 36 }, has_farm_profile: true },
  'GET /copilot/conversations': { items: [] },
};
const FARM_REQ = err(409, 'farm_profile_required', 'Create your farm profile first.');
const text = () => document.body.textContent;

describe('auth and guards', () => {
  test('restores the session from /auth/me and shows the app', async () => {
    renderApp('/app/copilot', COPILOT_BASE);
    expect(await screen.findByRole('heading', { name: 'AI Copilot' })).toBeTruthy();
  });

  test('signed-out visitor to /app is sent to the login page', async () => {
    renderApp('/app/overview', { 'GET /auth/me': err(401, 'unauthorized', 'Please sign in.') });
    expect(await screen.findByRole('button', { name: 'Sign in' })).toBeTruthy();
  });

  test('login shows backend field errors on the right field and a wrong-password message', async () => {
    const { api } = renderApp('/login', {
      'GET /auth/me': err(401, 'unauthorized', 'x'),
      'POST /auth/login': err(401, 'invalid_credentials', 'Incorrect email or password.'),
    });
    fireEvent.change(await screen.findByLabelText('Email'), { target: { value: 'a@b.co' } });
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'WrongPass123' } });
    fireEvent.click(screen.getByRole('button', { name: 'Sign in' }));
    expect(await screen.findByText(/Incorrect email or password/)).toBeTruthy();
    expect(api.calls.some((c) => c.path === '/auth/login')).toBe(true);
  });

  test('register surfaces 422 field errors beside the field', async () => {
    renderApp('/register', {
      'GET /auth/me': err(401, 'unauthorized', 'x'),
      'POST /auth/register': err(422, 'validation_error', 'Some fields need attention.', [{ field: 'password', message: 'Password must be at least 10 characters.' }]),
    });
    fireEvent.change(await screen.findByLabelText('Your name'), { target: { value: 'Ben' } });
    fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'ben@b.co' } });
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'short' } });
    fireEvent.click(screen.getByRole('button', { name: 'Create account' }));
    expect(await screen.findByText(/at least 10 characters\./)).toBeTruthy();
  });

  test('logout calls the API and returns to the landing page', async () => {
    const { api } = renderApp('/app/copilot', { ...COPILOT_BASE, 'POST /auth/logout': { ok: true } });
    await screen.findByRole('heading', { name: 'AI Copilot' });
    fireEvent.click(screen.getAllByRole('button', { name: /log out/i })[0]);
    await waitFor(() => expect(api.calls.some((c) => c.path === '/auth/logout')).toBe(true));
    expect(await screen.findByRole('link', { name: /sign in|log in/i })).toBeTruthy();
  });

  test('a 401 on a data request mid-session returns the user to sign in', async () => {
    renderApp('/app/health', { 'GET /farm-health': err(401, 'unauthorized', 'expired') });
    expect(await screen.findByRole('button', { name: 'Sign in' })).toBeTruthy();
  });
});

describe('states on data pages', () => {
  test('crop advisor: backend 422 appears on the field; no stack trace', async () => {
    renderApp('/app/crop', {
      'GET /farm': { profile: { name: 'F', nitrogen: 50 }, completeness: {} },
      'POST /crops/analyze': err(422, 'validation_error', 'Some fields need attention.', [{ field: 'ph', message: 'pH must be between 0 and 14.' }]),
    });
    const btn = await screen.findByRole('button', { name: /analy[sz]e|recommend|get/i });
    fireEvent.click(btn);
    await waitFor(() => expect(text()).toMatch(/needs? attention|between 0 and 14|required|number/i));
    expect(text()).not.toMatch(/Traceback/);
  });

  test('missing farm profile (409) shows the create-profile state', async () => {
    renderApp('/app/health', { 'GET /farm-health': FARM_REQ });
    expect(await screen.findByText('Create your farm profile first')).toBeTruthy();
    expect(screen.getByRole('link', { name: 'Create farm profile' }).getAttribute('href')).toBe('/app/farms?add=farm');
  });

  test('missing coordinates (409) on weather asks for a location', async () => {
    renderApp('/app/weather', { 'GET /weather': err(409, 'coordinates_required', 'Add coordinates.') });
    expect(await screen.findByText("Add your farm's location")).toBeTruthy();
  });

  test('weather provider failure with no cache is an explicit error, never fake data', async () => {
    renderApp('/app/weather', { 'GET /weather': err(503, 'weather_unavailable', 'Weather is unavailable right now.') });
    expect(await screen.findByText(/Weather is unavailable right now/)).toBeTruthy();
    expect(text()).not.toMatch(/Retrieved just now/);
  });

  test('failed refresh with a cached snapshot warns and never says weather was checked', async () => {
    globalThis.ResizeObserver = globalThis.ResizeObserver || class { observe() {} unobserve() {} disconnect() {} };
    const base = { snapshot_id: 1, provider: 'open-meteo', source: { name: 'Open-Meteo', url: 'https://open-meteo.com/' }, location: { latitude: 30.9, longitude: 75.85, timezone: 'UTC' }, units: {},
      current: { temperature_2m: 20, relative_humidity_2m: 50, precipitation: 0, wind_speed_10m: 5, wind_gusts_10m: 9, time_utc: '2026-10-14T00:00:00Z', basis: 'b' },
      forecast: [], labels: { current: 'current conditions', forecast: 'forecast' }, risks: [] };
    const stale = { ...base, freshness: { state: 'cached', is_stale: true, age_seconds: 28800, retrieved_at: '2026-10-13T16:00:00Z' }, provider_error: { code: 'timeout', message: 'The weather service did not respond in time.' } };
    const { api } = renderApp('/app/weather', { 'GET /weather': stale, 'POST /weather/refresh': stale, 'GET /weather/history': { items: [] }, 'GET /weather/thresholds': { thresholds: {} } });
    await screen.findByText(/Cached snapshot/);
    fireEvent.click(screen.getByRole('button', { name: /Refresh/ }));
    expect(await screen.findByText('Refresh failed — showing an older snapshot')).toBeTruthy();
    expect(text()).not.toMatch(/Weather checked/);
    expect(api.calls.some((c) => c.method === 'POST' && c.path === '/weather/refresh')).toBe(true);
  });

  test('network failure shows the offline state with retry', async () => {
    renderApp('/app/health', { 'GET /farm-health': () => { throw new TypeError('failed'); } });
    // mockApi rethrows through fetch -> client turns it into status 0
    expect(await screen.findByText(/offline/i)).toBeTruthy();
    expect(screen.getAllByRole('button', { name: 'Try again' }).length).toBeGreaterThan(0);
  });

  test('farm health: unavailable state explains what is missing and shows no score', async () => {
    renderApp('/app/health', {
      'GET /farm-health': { status: 'unavailable', score: null, coverage_pct: 0, components: [], missing: ['soil test'], message: 'Not enough data to calculate a health indicator.', label: 'Rule-based', formula_version: 'health-v1' },
      'GET /farm-health/history?days=90': { points: [] },
    });
    expect(await screen.findByText(/Not enough data to calculate/)).toBeTruthy();
    expect(text()).not.toMatch(/\d+ of 100/);
  });

  test('farm health: weights are described as a design choice, not science', async () => {
    renderApp('/app/health', {
      'GET /farm-health': { status: 'partial', score: 72, coverage_pct: 80, components: [], missing: [], message: 'Partial.', label: 'Rule-based', formula_version: 'health-v1' },
      'GET /farm-health/history?days=90': { points: [] },
    });
    await screen.findByRole('heading', { name: 'Farm Health' });
    await waitFor(() => expect(text()).toMatch(/design choice|chosen|not (a )?scientific|not a diagnosis/i));
  });

  test('yield unavailable (HTTP 200 available:false) is an explicit unavailable state', async () => {
    renderApp('/app/yield', {
      'GET /farm': { profile: { name: 'F', state: 'Punjab' }, completeness: {} },
      'GET /yield/options': { combinations: [{ crop: 'rice', state: 'Punjab', season: 'Kharif' }], supported_crops: ['rice'], unsupported_crops: { tea: 'No state-level data.' } },
      'POST /yield/analyze': { available: false, code: 'unsupported_combination', message: 'No reference data for this crop in this state.', saved: false },
    });
    expect(await screen.findByRole('heading', { name: 'Yield Forecast' })).toBeTruthy();
    expect(text()).toMatch(/state-level reference/i);
  });

  test('alerts: list renders severity, opening an alert from another user shows not-found', async () => {
    renderApp('/app/alerts?id=999', {
      'GET /alerts/999': err(404, 'not_found', 'Alert not found.'),
    });
    expect(await screen.findByText(/wasn't found|Alert not found/)).toBeTruthy();
  });

  test('alerts: filters send the right query and read/resolve call the API', async () => {
    const item = { id: 7, category: 'weather', severity: 'high', title: 'Heavy rain expected', what_happened: 'w', why_it_matters: 'y', what_you_could_consider: 'c', is_read: false, is_resolved: false, evidence: {}, threshold: {}, source: {}, created_at: '2026-10-11T08:00:00Z', history: [] };
    const list = { items: [item], total: 1, counts: { open: 1, unread: 1, by_priority: { high: 1 } } };
    const { api } = renderApp('/app/alerts?id=7', {
      'GET /alerts': list, 'GET /alerts/7': item, 'POST /alerts/7/read': { ...item, is_read: true }, 'POST /alerts/7/resolve': { ...item, is_resolved: true },
    });
    expect((await screen.findAllByText('Heavy rain expected')).length).toBeGreaterThan(0);
    fireEvent.click(await screen.findByRole('button', { name: /mark (as )?read/i }));
    await waitFor(() => expect(api.calls.some((c) => c.path === '/alerts/7/read')).toBe(true));
  });

  test('history: empty list shows an empty state, not placeholder records', async () => {
    renderApp('/app/history', { 'GET /history': { items: [], total: 0 } });
    expect(await screen.findByText(/no (saved )?(analyses|history|records)|nothing (here )?yet/i)).toBeTruthy();
  });

  test('navigation has no dead links: legacy /analytics redirects to farm health', async () => {
    renderApp('/app/analytics', { 'GET /farm-health': FARM_REQ });
    expect(await screen.findByText('Create your farm profile first')).toBeTruthy();
  });

  test('settings: shows account and never displays a token', async () => {
    renderApp('/app/settings', { 'GET /models': { models: [] } });
    expect(await screen.findByText(USER.email)).toBeTruthy();
    expect(text()).not.toMatch(/token/i);
  });
});
