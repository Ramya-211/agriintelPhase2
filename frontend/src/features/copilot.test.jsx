import { screen, waitFor, fireEvent, within } from '@testing-library/react';
import { renderApp, err } from '../test/utils.jsx';

const STATUS = (over = {}) => ({ llm: { configured: true, provider: 'anthropic', model: 'm-1', reason: null }, retrieval: { mode: 'bm25', label: 'Keyword (BM25) retrieval', documents: 10, chunks: 36 }, has_farm_profile: true, ...over });
const CONV = { id: 5, title: 'New conversation', created_at: '2026-10-12T10:00:00Z', updated_at: '2026-10-12T10:00:00Z', message_count: 0 };
const U = (id, content) => ({ id, role: 'user', content, created_at: '2026-10-12T10:00:00Z' });
const A = (id, content, extra = {}) => ({ id, role: 'assistant', content, created_at: '2026-10-12T10:00:01Z', grounding: 'general_knowledge', evidence_status: 'none_needed', sources: [], context: [], retrieval: { status: 'skipped' }, warnings: [], generated_by: { provider: 'anthropic', model: 'm-1' }, ...extra });
const base = (over = {}) => ({ 'GET /copilot/status': STATUS(), 'GET /copilot/conversations': { items: [CONV] }, 'GET /copilot/conversations/5': { ...CONV, messages: [] }, ...over });
const type = async (text) => { const box = await screen.findByLabelText('Message the Copilot'); fireEvent.change(box, { target: { value: text } }); return box; };

test('empty state offers starter questions; farm starters only with a farm profile', async () => {
  renderApp('/app/copilot?c=5', base());
  expect(await screen.findByText(/Ask anything about farming or your farm/)).toBeTruthy();
  expect(screen.getByRole('button', { name: /Explain crop rotation/ })).toBeTruthy();
  expect(screen.getByRole('button', { name: /Summarize my farm/ })).toBeTruthy();
});

test('without a farm profile only general starters are shown', async () => {
  renderApp('/app/copilot?c=5', base({ 'GET /copilot/status': STATUS({ has_farm_profile: false }) }));
  await screen.findByText(/Ask anything about farming/);
  expect(screen.queryByRole('button', { name: /Summarize my farm/ })).toBeNull();
  expect(screen.getByText(/Create your farm profile to unlock/)).toBeTruthy();
});

test('new conversation creates it through the API and selects it', async () => {
  let made = false;
  const { api } = renderApp('/app/copilot', base({ 'GET /copilot/conversations': () => ({ items: made ? [{ ...CONV, id: 9 }] : [] }), 'POST /copilot/conversations': () => { made = true; return { ...CONV, id: 9 }; }, 'GET /copilot/conversations/9': { ...CONV, id: 9, messages: [] } }));
  fireEvent.click((await screen.findAllByRole('button', { name: 'New conversation' }))[0]);
  expect(await screen.findByLabelText('Message the Copilot')).toBeTruthy();
  expect(api.calls.some((c) => c.method === 'POST' && c.path === '/copilot/conversations')).toBe(true);
});

test('sending shows a waiting state, then the saved answer; request carries a client id and no farm id', async () => {
  let saved = [];
  const { api } = renderApp('/app/copilot?c=5', base({
    'GET /copilot/conversations/5': () => ({ ...CONV, messages: saved }),
    'POST /copilot/conversations/5/messages': (_p, init) => { const b = JSON.parse(init.body); saved = [U(1, b.content), A(2, 'Rotation spreads nutrient demand.')]; return { user_message: saved[0], assistant_message: saved[1], replayed: false }; },
  }));
  await type('What is crop rotation?'); fireEvent.click(screen.getByRole('button', { name: 'Send' }));
  expect(await screen.findByText('Rotation spreads nutrient demand.')).toBeTruthy();
  const post = api.calls.find((c) => c.method === 'POST');
  expect(post.body.content).toBe('What is crop rotation?'); expect(post.body.client_message_id).toMatch(/^[0-9a-f-]{36}$/); expect(Object.keys(post.body).sort()).toEqual(['client_message_id', 'content']);
  expect(screen.getAllByText('What is crop rotation?')).toHaveLength(1);
});

test('Enter sends, Shift+Enter does not', async () => {
  const { api } = renderApp('/app/copilot?c=5', base({ 'POST /copilot/conversations/5/messages': { user_message: U(1, 'x'), assistant_message: A(2, 'ok') } }));
  const box = await screen.findByLabelText('Message the Copilot'); fireEvent.change(box, { target: { value: 'hello' } });
  fireEvent.keyDown(box, { key: 'Enter', shiftKey: true });
  expect(api.calls.filter((c) => c.method === 'POST')).toHaveLength(0);
  fireEvent.keyDown(box, { key: 'Enter' });
  await waitFor(() => expect(api.calls.filter((c) => c.method === 'POST')).toHaveLength(1));
});

test('source panel renders only backend metadata: document, record, cached weather; unsafe URLs are not linked', async () => {
  const msg = A(2, 'Rotation helps [S1]. Your weather is old [S2].', { grounding: 'evidence_backed', evidence_status: 'sufficient',
    sources: [{ id: 'S1', kind: 'document', title: 'Crop rotation guide', publisher: 'Test Publisher', source_kind: 'authored', url: 'javascript:alert(1)', section: 'Why', excerpt: 'Rotation alternates cereals with legumes', relevance: { coverage: 0.8, cosine: null } },
      { id: 'S2', kind: 'weather_snapshot', label: 'Weather snapshot (Cached snapshot from 5 h ago)', retrieved_at: '2026-10-12T05:00:00Z', age_seconds: 18000, is_stale: true, href: '/app/weather' }],
    context: [{ id: 'S1', kind: 'document', label: 'Crop rotation guide', cited: true }, { id: 'S3', kind: 'alert', label: 'Alert #4', cited: false }],
    retrieval: { status: 'retrieved', passages: 1, label: 'keyword (BM25) retrieval' } });
  renderApp('/app/copilot?c=5', base({ 'GET /copilot/conversations/5': { ...CONV, messages: [U(1, 'q'), msg] } }));
  const panel = (await screen.findByText(/Sources & references/)).closest('details');
  const t = panel.textContent;
  expect(t).toMatch(/Crop rotation guide/); expect(t).toMatch(/Test Publisher/); expect(t).toMatch(/project-authored note, not peer-reviewed/); expect(t).toMatch(/section “Why”/);
  expect(t).toMatch(/cached, not current weather/); expect(t).toMatch(/keyword overlap, not a probability/); expect(t).toMatch(/Alert #4.*not cited/); expect(t).toMatch(/keyword \(BM25\) retrieval/);
  expect(within(panel).queryByRole('link', { name: 'source link' })).toBeNull();                       // javascript: URL never becomes a link
  expect(within(panel).getByRole('link', { name: 'open' }).getAttribute('href')).toBe('/app/weather');
  expect(screen.getByText('Uses your records and/or retrieved documents')).toBeTruthy();
});

test('https source URLs are linked with noopener', async () => {
  const msg = A(2, 'x [S1]', { grounding: 'evidence_backed', sources: [{ id: 'S1', kind: 'document', title: 'Guide', publisher: 'P', url: 'https://example.org/guide', excerpt: 'e' }] });
  renderApp('/app/copilot?c=5', base({ 'GET /copilot/conversations/5': { ...CONV, messages: [U(1, 'q'), msg] } }));
  const a = await screen.findByRole('link', { name: 'source link' });
  expect(a.getAttribute('href')).toBe('https://example.org/guide'); expect(a.getAttribute('rel')).toMatch(/noopener/); expect(a.getAttribute('target')).toBe('_blank');
});

test('no-evidence answer is labelled general knowledge and insufficient evidence is explained', async () => {
  const msg = A(2, 'Here is general information.', { evidence_status: 'insufficient', grounding: 'general_knowledge' });
  renderApp('/app/copilot?c=5', base({ 'GET /copilot/conversations/5': { ...CONV, messages: [U(1, 'Explain my latest crop recommendation'), msg] } }));
  expect(await screen.findByText(/General model knowledge — not verified/)).toBeTruthy();
  expect(screen.getByText(/isn’t enough saved farm data/)).toBeTruthy();
  expect(screen.getAllByText(/Sources & references/).length).toBe(1);
});

test('model output is rendered safely: no script, no raw HTML, no javascript links, no images; citations become chips', async () => {
  const evil = 'Hello <script>window.__pwned=1</script><img src=x onerror="window.__pwned=2"> [click](javascript:window.__pwned=3) [ok](https://example.org) cited [S1]';
  const { container } = renderApp('/app/copilot?c=5', base({ 'GET /copilot/conversations/5': { ...CONV, messages: [U(1, 'q'), A(2, evil, { sources: [{ id: 'S1', kind: 'document', title: 'T', publisher: 'P' }] })] } }));
  await screen.findByText(/Hello/);
  expect(container.querySelector('script')).toBeNull(); expect(container.querySelector('img')).toBeNull(); expect(window.__pwned).toBeUndefined();
  const links = [...container.querySelectorAll('.cp-msg__md a')].map((a) => a.getAttribute('href'));
  expect(links).toEqual(['https://example.org/']);
  expect(container.querySelector('.cp-msg__md .cp-chip').textContent).toBe('S1');
});

test('unconfigured provider: clear banner, input disabled, nothing can be sent', async () => {
  const { api } = renderApp('/app/copilot?c=5', base({ 'GET /copilot/status': STATUS({ llm: { configured: false, provider: 'anthropic', model: null, reason: 'LLM_MODEL is not set', code: 'llm_not_configured' } }) }));
  expect(await screen.findByText('The AI assistant isn’t available')).toBeTruthy();
  expect(screen.getByText(/will not substitute saved or pre-written answers/)).toBeTruthy();
  const box = await screen.findByLabelText('Message the Copilot'); expect(box.disabled).toBe(true);
  expect(screen.getByRole('button', { name: 'Send' }).disabled).toBe(true);
  expect(screen.getByRole('button', { name: /Explain crop rotation/ }).disabled).toBe(true);
  expect(api.calls.filter((c) => c.method === 'POST')).toHaveLength(0);
});

test('timeout shows an error with Retry; retry reuses the same client_message_id and shows one user message', async () => {
  let n = 0; let saved = [];
  const { api } = renderApp('/app/copilot?c=5', base({
    'GET /copilot/conversations/5': () => ({ ...CONV, messages: saved }),
    'POST /copilot/conversations/5/messages': (_p, init) => {
      n += 1; const b = JSON.parse(init.body);
      if (n === 1) return err(504, 'llm_timeout', 'The AI provider took too long to respond. Please try again.', { retryable: true, user_message_id: 1 });
      saved = [U(1, b.content), A(2, 'Recovered answer.')]; return { user_message: saved[0], assistant_message: saved[1], replayed: false };
    },
  }));
  await type('Why is my soil acidic?'); fireEvent.click(screen.getByRole('button', { name: 'Send' }));
  expect(await screen.findByText('The AI provider timed out')).toBeTruthy();
  expect(screen.getByText(/took too long to respond/)).toBeTruthy(); expect(screen.getByText('Not answered')).toBeTruthy();
  expect(screen.queryByText('Recovered answer.')).toBeNull();
  fireEvent.click(screen.getByRole('button', { name: 'Retry' }));
  expect(await screen.findByText('Recovered answer.')).toBeTruthy();
  const posts = api.calls.filter((c) => c.method === 'POST');
  expect(posts).toHaveLength(2); expect(posts[0].body.client_message_id).toBe(posts[1].body.client_message_id);
  expect(screen.getAllByText('Why is my soil acidic?')).toHaveLength(1);
  expect(screen.queryByText('Not answered')).toBeNull();
});

test.each([['llm_not_configured', 503, 'The AI assistant isn’t configured'], ['copilot_rate_limited', 429, 'Slow down a little'], ['llm_auth_failed', 503, 'The AI provider rejected the server’s credentials'], ['conversation_busy', 409, 'Still answering your previous message']])(
  'error code %s is shown with its own title', async (code, status, title) => {
    renderApp('/app/copilot?c=5', base({ 'POST /copilot/conversations/5/messages': err(status, code, 'Backend message.', { retry_after_seconds: 7 }) }));
    await type('hello'); fireEvent.click(await screen.findByRole('button', { name: 'Send' }));
    expect(await screen.findByText(title)).toBeTruthy(); expect(screen.getByText(/Backend message\./)).toBeTruthy();
  });

test('network failure while sending is retryable and says so', async () => {
  renderApp('/app/copilot?c=5', base({ 'POST /copilot/conversations/5/messages': () => { throw new TypeError('failed'); } }));
  await type('hello'); fireEvent.click(await screen.findByRole('button', { name: 'Send' }));
  expect(await screen.findByText('Couldn’t reach the server')).toBeTruthy(); expect(screen.getByRole('button', { name: 'Retry' })).toBeTruthy();
});

test('loading state and unknown conversation', async () => {
  renderApp('/app/copilot?c=77', base({ 'GET /copilot/conversations': { items: [] } }));
  expect(await screen.findByText(/That conversation was not found/)).toBeTruthy();
});

test('conversation list: delete needs confirmation and calls the API', async () => {
  const { api } = renderApp('/app/copilot?c=5', base({ 'DELETE /copilot/conversations/5': { status: 204, body: null } }));
  fireEvent.click(await screen.findByRole('button', { name: /Delete conversation/ }));
  expect(api.calls.some((c) => c.method === 'DELETE')).toBe(false);
  fireEvent.click(screen.getByRole('button', { name: 'Delete' }));
  await waitFor(() => expect(api.calls.some((c) => c.method === 'DELETE' && c.path === '/copilot/conversations/5')).toBe(true));
});

test('mobile: the conversation list is behind a toggle', async () => {
  renderApp('/app/copilot?c=5', base());
  const t = await screen.findByRole('button', { name: /Conversations/ });
  expect(t.getAttribute('aria-expanded')).toBe('false'); fireEvent.click(t); expect(t.getAttribute('aria-expanded')).toBe('true');
});

test('copy answer button is available on assistant messages', async () => {
  Object.assign(navigator, { clipboard: { writeText: vi.fn().mockResolvedValue() } });
  renderApp('/app/copilot?c=5', base({ 'GET /copilot/conversations/5': { ...CONV, messages: [U(1, 'q'), A(2, 'Copy me')] } }));
  fireEvent.click(await screen.findByRole('button', { name: 'Copy answer' }));
  await waitFor(() => expect(navigator.clipboard.writeText).toHaveBeenCalledWith('Copy me'));
});
