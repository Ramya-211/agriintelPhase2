import { render, screen, fireEvent } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { ErrorState } from './States.jsx';
import Button from './Button.jsx';
import AppShell from '../layout/AppShell.jsx';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { AuthProvider } from '../../app/auth.jsx';
import { mockApi, USER } from '../../test/utils.jsx';
import { ALL_NAV_ITEMS } from '../../app/navigation.js';

test('ErrorState shows message and calls retry', () => {
  const onRetry = vi.fn();
  render(<ErrorState error={{ message: 'Boom' }} onRetry={onRetry} />);
  expect(screen.getByRole('alert').textContent).toContain('Boom');
  fireEvent.click(screen.getByText('Try again'));
  expect(onRetry).toHaveBeenCalledTimes(1);
});

test('loading Button is disabled and busy', () => {
  render(<Button loading>Save</Button>);
  const b = screen.getByRole('button');
  expect(b.disabled).toBe(true);
  expect(b.getAttribute('aria-busy')).toBe('true');
});

test('shell renders every approved navigation destination', () => {
  renderShell();
  const sidebar = screen.getByRole('complementary', { name: 'Primary' });
  for (const item of ALL_NAV_ITEMS) expect(sidebar.textContent).toContain(item.label);
  expect(sidebar.textContent).toContain('Log out');
  expect(ALL_NAV_ITEMS).toHaveLength(12);
});

function renderShell() {
  mockApi({ 'GET /auth/me': USER, 'GET /alerts': { items: [], total: 0, counts: { open: 0, unread: 3, by_priority: {} } } });
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={qc}><MemoryRouter initialEntries={['/app/overview']}><AuthProvider><AppShell /></AuthProvider></MemoryRouter></QueryClientProvider>);
}
