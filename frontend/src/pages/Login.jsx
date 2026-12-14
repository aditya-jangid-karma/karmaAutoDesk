import { useState } from 'react';
import { useAuth } from '../auth.jsx';
import { Logo } from '../components/Layout.jsx';

export default function Login() {
  const { login } = useAuth();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  async function submit(e) {
    e.preventDefault();
    setBusy(true);
    setError('');
    try {
      await login(email, password);
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  }

  return (
    <div className="auth">
      <div className="auth-head">
        <span className="brand">
          <Logo />
          karmaAutoDesk
        </span>
      </div>
      <main className="auth-card">
        <header>
          <h1>Sign in to karmaAutoDesk</h1>
          <p className="muted">Run AI tasks for your team and watch the answers arrive live.</p>
        </header>
        <form onSubmit={submit} className="stack">
        <label className="field">
          <span>Email</span>
          <input
            type="text"
            autoComplete="username"
            required
            autoFocus
            value={email}
            onChange={(e) => setEmail(e.target.value)}
          />
        </label>
        <label className="field">
          <span>Password</span>
          <input
            type="password"
            autoComplete="current-password"
            required
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        </label>
        {error && (
          <p className="notice notice-error" role="alert">
            {error}
          </p>
        )}
        <button className="btn btn-primary" disabled={busy}>
          {busy ? 'Signing in…' : 'Sign in to workspace'}
        </button>
        </form>
      </main>
      <p className="auth-foot">Accounts are created by an admin. There is no public sign-up.</p>
    </div>
  );
}
