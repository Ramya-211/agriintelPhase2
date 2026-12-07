import { useState } from 'react';
import { useMutation, useQuery } from '@tanstack/react-query';
import { useNavigate } from 'react-router-dom';
import PageHeader from '../../components/layout/PageHeader.jsx';
import { Card, CardHeader } from '../../components/ui/Card.jsx';
import Button from '../../components/ui/Button.jsx';
import Banner from '../../components/ui/Banner.jsx';
import Badge, { DemoBadge } from '../../components/ui/Badge.jsx';
import Field from '../../components/ui/Field.jsx';
import DataBoundary from '../../components/ui/DataBoundary.jsx';
import { useAuth } from '../../app/auth.jsx';
import { api, fieldErrors } from '../../lib/apiClient.js';
import { fmtDateTime } from '../../lib/format.js';

function PasswordForm() {
  const [f, setF] = useState({ current_password: '', new_password: '' });
  const m = useMutation({ mutationFn: (b) => api.post('/auth/password', b), onSuccess: () => setF({ current_password: '', new_password: '' }) });
  const fe = fieldErrors(m.error);
  return (
    <form className="stack" noValidate onSubmit={(e) => { e.preventDefault(); if (!m.isPending) m.mutate(f); }}>
      <Field label="Current password" type="password" autoComplete="current-password" value={f.current_password} error={fe.current_password} onChange={(e) => setF({ ...f, current_password: e.target.value })} />
      <Field label="New password" type="password" autoComplete="new-password" hint="At least 10 characters, with a letter and a number." value={f.new_password} error={fe.new_password} onChange={(e) => setF({ ...f, new_password: e.target.value })} />
      {m.isError && !Object.keys(fe).length && <Banner tone="error">{m.error.message}</Banner>}
      {m.isSuccess && <Banner tone="success">Password changed. Your other devices were signed out.</Banner>}
      <div className="row"><Button type="submit" loading={m.isPending}>Change password</Button></div>
    </form>
  );
}

function Models() {
  const q = useQuery({ queryKey: ['models'], queryFn: () => api.get('/models'), staleTime: 300000 });
  return (
    <Card>
      <CardHeader title="Models and data" subtitle="What powers the analyses, straight from the model registry" />
      <DataBoundary query={q} skeleton={<p className="small muted">Loading…</p>}>
        {(d) => (
          <ul className="list">
            {d.models.map((m) => (
              <li key={m.task} className="insight">
                <div className="row row--between"><span className="insight__title">{m.task === 'crop' ? 'Crop Advisor' : m.task === 'yield' ? 'Yield Forecast' : 'Fertilizer'}</span>
                  <Badge tone={m.type === 'rule_based' ? 'info' : m.available ? 'success' : 'high'}>{m.type === 'rule_based' ? 'Rule-based (no ML)' : m.available ? 'Available' : 'Unavailable'}</Badge></div>
                {m.type === 'rule_based'
                  ? <div className="insight__meta">{m.why_not_ml}</div>
                  : m.available ? <div className="insight__meta">{m.name} · {m.version} · trained {fmtDateTime(m.trained_at)} · {m.dataset}<div className="xs">Registry checks: {Object.entries(m.verification).map(([k, v]) => `${k.replaceAll('_', ' ')} ${v ? '✓' : '✗'}`).join(' · ')}</div></div>
                    : <div className="insight__meta">{m.error?.message}</div>}
              </li>
            ))}
          </ul>
        )}
      </DataBoundary>
    </Card>
  );
}

export default function SettingsPage() {
  const { user, logout } = useAuth();
  const nav = useNavigate();
  return (
    <>
      <PageHeader title="Settings" subtitle="Your account and the models behind your results." />
      <div className="stack">
        <Card>
          <CardHeader title="Account" />
          <dl className="kv"><dt>Name</dt><dd>{user.name}</dd><dt>Email</dt><dd>{user.email}</dd>{user.is_demo && <><dt>Data</dt><dd><DemoBadge /> This account holds demonstration data.</dd></>}</dl>
          <div className="mt"><Button variant="secondary" onClick={async () => { await logout(); nav('/', { replace: true }); }}>Sign out</Button></div>
        </Card>
        <Card><CardHeader title="Change password" /><PasswordForm /></Card>
        <Models />
      </div>
    </>
  );
}
