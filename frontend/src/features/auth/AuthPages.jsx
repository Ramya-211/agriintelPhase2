import { useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import Logo from '../../components/layout/Logo.jsx';
import Field from '../../components/ui/Field.jsx';
import Button from '../../components/ui/Button.jsx';
import Banner from '../../components/ui/Banner.jsx';
import { useAuth } from '../../app/auth.jsx';
import { fieldErrors } from '../../lib/apiClient.js';

function Frame({ title, subtitle, children, footer }) {
  return (
    <div className="auth">
      <div className="auth__card">
        <Link to="/" aria-label="AgriIntel home"><Logo /></Link>
        <h1 className="display auth__title">{title}</h1>
        <p className="muted">{subtitle}</p>
        {children}
        <p className="auth__foot muted">{footer}</p>
      </div>
    </div>
  );
}

export function LoginPage() {
  const { login, expired } = useAuth();
  const loc = useLocation();
  const [f, setF] = useState({ email: '', password: '' });
  const [err, setErr] = useState(null);
  const [busy, setBusy] = useState(false);
  const fe = fieldErrors(err);

  const submit = async (e) => {
    e.preventDefault();
    if (busy) return;
    setBusy(true); setErr(null);
    try { await login({ email: f.email.trim(), password: f.password }); /* RedirectIfAuthed routes the now-signed-in user */ }
    catch (x) { setErr(x); } finally { setBusy(false); }
  };

  return (
    <Frame title="Welcome back" subtitle="Sign in to your farm intelligence." footer={<>New to AgriIntel? <Link to="/register">Create an account</Link></>}>
      <form onSubmit={submit} className="auth__form" noValidate>
        {(expired || loc.state?.from) && !err && <Banner tone="info">{expired ? 'Your session ended. Please sign in again.' : 'Please sign in to continue.'}</Banner>}
        {loc.state?.offline && !err && <Banner tone="warn">We couldn't check your session because the server is unreachable.</Banner>}
        {err && !Object.keys(fe).length && <Banner tone="error">{err.message}</Banner>}
        <Field label="Email" type="email" autoComplete="email" value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} error={fe.email} required />
        <Field label="Password" type="password" autoComplete="current-password" value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} error={fe.password} required />
        <Button type="submit" size="lg" loading={busy}>Sign in</Button>
      </form>
    </Frame>
  );
}

export function RegisterPage() {
  const { register } = useAuth();
  const [f, setF] = useState({ name: '', email: '', password: '' });
  const [err, setErr] = useState(null);
  const [busy, setBusy] = useState(false);
  const fe = fieldErrors(err);

  const submit = async (e) => {
    e.preventDefault();
    if (busy) return;
    setBusy(true); setErr(null);
    try { await register({ name: f.name.trim(), email: f.email.trim(), password: f.password }); }
    catch (x) { setErr(x); } finally { setBusy(false); }
  };

  return (
    <Frame title="Create your account" subtitle="Then set up your farm profile to unlock analyses." footer={<>Already registered? <Link to="/login">Sign in</Link></>}>
      <form onSubmit={submit} className="auth__form" noValidate>
        {err && !Object.keys(fe).length && <Banner tone="error">{err.message}</Banner>}
        <Field label="Your name" autoComplete="name" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} error={fe.name} required />
        <Field label="Email" type="email" autoComplete="email" value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} error={fe.email} required />
        <Field label="Password" type="password" autoComplete="new-password" hint="At least 10 characters, with a letter and a number." value={f.password}
          onChange={(e) => setF({ ...f, password: e.target.value })} error={fe.password} required />
        <Button type="submit" size="lg" loading={busy}>Create account</Button>
      </form>
    </Frame>
  );
}
