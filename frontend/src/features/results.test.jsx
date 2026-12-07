import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { CropResult } from './crop/CropAdvisorPage.jsx';
import { YieldResult } from './yield/YieldPage.jsx';
import { FertilizerResult } from './fertilizer/FertilizerPage.jsx';
import { FreshnessBanner } from './weather/WeatherPage.jsx';
import { buildProfilePatch } from './profile/ProfilePage.jsx';
import { parseNumber } from '../lib/forms.js';

const wrap = (ui) => render(<MemoryRouter>{ui}</MemoryRouter>);
const MODEL = { version: 'v1', algorithm: 'RandomForest', trained_at: '2026-01-01', dataset: 'ds', rows: 100, metrics: { test: { accuracy: 0.9, log_loss: 0.4, ece_top1: 0.05, n: 20 } }, notes: [] };

test('crop result: uncalibrated vote-share label and real SHAP factors', () => {
  wrap(<CropResult r={{
    id: 5, created_at: '2026-10-11T10:00:00Z', is_demo: false, headline: 'Rice', recommended: { crop: 'rice', probability: 0.62 }, alternatives: [{ crop: 'jute', probability: 0.2 }],
    probability_semantics: { calibrated: false, text: 'Share of trees voting for this crop. Not a calibrated probability.' }, input: {}, input_sources: {}, warnings: [],
    explanation: { summary: 'Rainfall pushed this up.', base_rate_pct: 4.5, method: 'TreeSHAP', method_note: 'n', target_crop: 'rice', factors: [{ label: 'Rainfall', contribution_pts: 12.3, sentence: 'High rainfall raised the rice share.', value: 220 }] },
    model: MODEL }} />);
  expect(document.body.textContent).toMatch(/not a calibrated probability/i);
  expect(document.body.textContent).toMatch(/vote share/i);
  expect(screen.getByText(/High rainfall raised the rice share/)).toBeTruthy();
  expect(document.body.textContent).not.toMatch(/\bconfidence\b/i);
});

const YBASE = { warnings: [], inputs: [], history: [], interval_available: true, scope_warning: 'This is a state-level reference built from historical data.',
  estimate_t_ha: 2.8, interval: { low: 2.1, high: 3.5, nominal: 0.8 },
  explanation: { factors: [], dataset_average_t_ha: 2.5, weather_and_inputs_share_pct: 30, summary: 's', method: 'm' },
  model: { version: 'y1', algorithm: 'GBR', trained_at: '2026-01-01', metrics: { test_app_supported_crops: { n: 50, model: { mae: 0.3, median_ape_pct: 9 }, baseline_crop_state_mean: { mae: 0.5 }, interval_coverage: { interval_coverage: 0.78, nominal: 0.8 } } }, notes: [] } };

test('yield result: prominent state-level warning and an interval', () => {
  wrap(<YieldResult r={{ ...YBASE, available: true, id: 3, created_at: '2026-10-11T10:00:00Z' }} />);
  expect(document.body.textContent).toMatch(/State-level reference estimate/);
  expect(document.body.textContent).toMatch(/2\.1/); expect(document.body.textContent).toMatch(/3\.5/);
});

const FERT = { method: 'rule_based', method_note: 'Rules.', headline: 'Nitrogen is low.', caveat: 'c', limitations: [], derived_from: {},
  nutrients: [{ nutrient: 'N', label: 'Nitrogen', value: 20, status: 'low', typical_band: [40, 80], sentence: 'Low versus typical band.' }],
  guidance: { source: 'rule', method: 'Products named in the dataset for this pattern.', not_a_model: true, products: [{ product: 'Urea', reason: 'seen with low N', composition_share: 0.4, dataset_soil_note: 'x' }] } };

test('fertilizer result: rule-based label and no-dosage notice', () => {
  wrap(<FertilizerResult r={{ ...FERT, id: 1, created_at: '2026-10-11T10:00:00Z' }} />);
  expect(screen.getByText(/Rule-based, not machine learning/)).toBeTruthy();
  expect(screen.getByText(/Not a dosage recommendation/)).toBeTruthy();
  expect(document.body.textContent).not.toMatch(/\bkg\/ha\b|\bkg per\b/i);
});

const W = (f, extra = {}) => ({ source: { name: 'Open-Meteo' }, location: { latitude: 30.9, longitude: 75.8, timezone: 'Asia/Kolkata' }, freshness: { retrieved_at: '2026-10-11T08:00:00Z', ...f }, ...extra });

test('weather banner: cached data is labelled "not current weather" with age and provider error', () => {
  render(<FreshnessBanner w={W({ state: 'cached', is_stale: true, age_seconds: 7200 }, { provider_error: { message: 'Provider unavailable' } })} />);
  expect(document.body.textContent).toMatch(/Cached snapshot/); expect(document.body.textContent).toMatch(/not current weather/); expect(document.body.textContent).toMatch(/Provider unavailable/);
});
test('weather banner: live data names the source and never says cached', () => {
  render(<FreshnessBanner w={W({ state: 'live', is_stale: false, age_seconds: 5 })} />);
  expect(document.body.textContent).toMatch(/Retrieved just now from Open-Meteo/); expect(document.body.textContent).not.toMatch(/not current weather/);
});

test('health components: unavailable component shows its reason, not a score', () => {
  render(<HealthComponents h={{ components: [
    { key: 'n', label: 'Nutrient balance', available: true, score: 80, weight_in_score_pct: 66.7, explanation: 'ok', points_contributed: 53, points_lost: 13 },
    { key: 'y', label: 'Yield vs baseline', available: false, reason: 'No saved yield analysis yet.' }] }} />);
  expect(screen.getByText('No saved yield analysis yet.')).toBeTruthy(); expect(screen.getByText('Not available')).toBeTruthy();
});

test('buildProfilePatch sends only changed fields, null for cleared, and requires coordinate pairs', () => {
  const initial = { name: 'F', state: 'Punjab', latitude: '30', longitude: '75', soil_ph: '6.5' };
  const base = { name: 'F', state: 'Punjab', latitude: '30', longitude: '75', soil_ph: '6.5' };
  expect(buildProfilePatch(initial, { ...base, soil_ph: '7' }, false).patch).toEqual({ soil_ph: 7 });
  expect(buildProfilePatch(initial, { ...base, state: '' }, false).patch).toEqual({ state: null });
  expect(buildProfilePatch(initial, { ...base, latitude: '' }, false).errors.longitude).toMatch(/both latitude and longitude/i);
  expect(buildProfilePatch({}, { name: '' }, true).errors.name).toBeTruthy();
  expect(buildProfilePatch(initial, { ...base, soil_ph: '20' }, false).errors.soil_ph).toBeTruthy();
});

test('parseNumber rejects non-numbers and out-of-range values', () => {
  expect(parseNumber('abc', 'pH').error).toBeTruthy();
  expect(parseNumber('15', 'pH', { min: 0, max: 14 }).error).toBeTruthy();
  expect(parseNumber('6.5', 'pH', { min: 0, max: 14 }).value).toBe(6.5);
});
