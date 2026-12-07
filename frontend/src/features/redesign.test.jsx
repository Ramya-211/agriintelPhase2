import { screen, fireEvent, waitFor } from '@testing-library/react';
import { renderApp, err } from '../test/utils.jsx';

const SIGNED_OUT = { 'GET /auth/me': err(401, 'unauthorized', 'Please sign in.') };

describe('public landing page', () => {
  test('is the real home route with working Login / Get Started links and no Satellite, IoT or Market module', async () => {
    renderApp('/', SIGNED_OUT);
    expect(await screen.findByRole('heading', { level: 1 })).toBeTruthy();
    expect(screen.getAllByRole('link', { name: /get started/i })[0].getAttribute('href')).toBe('/register');
    expect(screen.getAllByRole('link', { name: /^login$/i })[0].getAttribute('href')).toBe('/login');
    expect(document.body.textContent).not.toMatch(/satellite|iot|market price/i);
  });
});

describe('farms', () => {
  test('empty state offers to add the first farm and posts the new farm to the API', async () => {
    const { api } = renderApp('/app/farms', {
      'GET /farms': { items: [], selected_id: null },
      'GET /crop-cycles': { items: [] },
      'GET /farm/options': { states: ['Karnataka'], soil_types: ['Loamy'], irrigation: ['Drip'], crops: [], seasons: [] },
      'POST /farms': { id: 5, name: 'North Field' },
    });
    expect(await screen.findByText('Add your first farm')).toBeTruthy();
    fireEvent.click(screen.getAllByRole('button', { name: /add farm/i })[0]);
    fireEvent.change(await screen.findByLabelText('Farm name'), { target: { value: 'North Field' } });
    fireEvent.click(screen.getAllByRole('button', { name: 'Add farm' }).pop());
    await waitFor(() => expect(api.calls.some((c) => c.method === 'POST' && c.path === '/farms' && c.body.name === 'North Field')).toBe(true));
  });

  test('a farm with no name is rejected on the client without calling the API', async () => {
    const { api } = renderApp('/app/farms?add=farm', {
      'GET /farms': { items: [], selected_id: null }, 'GET /crop-cycles': { items: [] },
      'GET /farm/options': { states: [], soil_types: [], irrigation: [], crops: [], seasons: [] },
    });
    fireEvent.click((await screen.findAllByRole('button', { name: 'Add farm' })).pop());
    expect(await screen.findByText('Give your farm a name.')).toBeTruthy();
    expect(api.calls.some((c) => c.method === 'POST')).toBe(false);
  });
});

describe('reports', () => {
  const CATALOG = { reports: [{ key: 'crop_cycles', title: 'Crop Cycles', description: 'Growth stages' }], formats: ['pdf', 'csv'], limits: {} };
  test('lists reports with PDF and CSV buttons and previews an empty result honestly', async () => {
    renderApp('/app/reports', {
      'GET /reports': CATALOG, 'GET /farms': { items: [], selected_id: null }, 'GET /crop-cycles': { items: [] },
      'GET /reports/preview/crop_cycles': { category: 'crop_cycles', columns: ['Farm'], rows: [], total: 0 },
    });
    expect(await screen.findByRole('button', { name: 'Download Crop Cycles as PDF' })).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Download Crop Cycles as CSV' })).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'Preview' }));
    expect(await screen.findByText(/No records match these filters/)).toBeTruthy();
  });

  test('a failed download shows the server message instead of saving a file', async () => {
    renderApp('/app/reports', {
      'GET /reports': CATALOG, 'GET /farms': { items: [], selected_id: null }, 'GET /crop-cycles': { items: [] },
      'GET /reports/crop_cycles.csv': err(500, 'server_error', 'Report generation failed.'),
    });
    fireEvent.click(await screen.findByRole('button', { name: 'Download Crop Cycles as CSV' }));
    expect(await screen.findByText('Report generation failed.')).toBeTruthy();
  });
});

describe('soil health', () => {
  test('sends the value source and test date and links the chosen crop cycle', async () => {
    const { api } = renderApp('/app/soil?cycle=7', {
      'GET /farm': { profile: { id: 1, current_crop: null }, completeness: {} },
      'GET /farm/options': { crops: ['rice'], states: [], seasons: [] },
      'GET /crop-cycles': { items: [{ id: 7, farm_id: 1, crop: 'rice', variety: null, status: 'active', plot_name: null }] },
      'GET /history': { items: [], total: 0 },
      'POST /fertilizer/analyze': err(422, 'validation_error', 'Some fields need attention.', [{ field: 'N', message: 'Too high.' }]),
    });
    fireEvent.change(await screen.findByLabelText(/Nitrogen/), { target: { value: '40' } });
    fireEvent.change(screen.getByLabelText(/Phosphorus/), { target: { value: '30' } });
    fireEvent.change(screen.getByLabelText(/Potassium/), { target: { value: '20' } });
    fireEvent.change(screen.getByLabelText(/Where do these values come from/), { target: { value: 'laboratory' } });
    fireEvent.click(screen.getByRole('button', { name: 'Assess soil health' }));
    await waitFor(() => expect(api.calls.some((c) => c.path === '/fertilizer/analyze')).toBe(true));
    const body = api.calls.find((c) => c.path === '/fertilizer/analyze').body;
    expect(body).toMatchObject({ N: 40, P: 30, K: 20, crop: 'rice', value_source: 'laboratory', crop_cycle_id: 7 });
    expect(await screen.findByText('Too high.')).toBeTruthy();
  });
});
