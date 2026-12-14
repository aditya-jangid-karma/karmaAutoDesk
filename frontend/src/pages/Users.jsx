import { useEffect, useState } from 'react';
import { api } from '../api';
import { useAuth } from '../auth.jsx';
import { fmtNumber } from '../hooks.js';

const EMPTY = { email: '', name: '', password: '', role: 'user', daily_limit: '' };

export default function Users() {
  const { user: me } = useAuth();
  const [users, setUsers] = useState(null);
  const [form, setForm] = useState(EMPTY);
  const [editing, setEditing] = useState(null); // { id, name, role, daily_limit, password }
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  const load = () =>
    api
      .users()
      .then(setUsers)
      .catch((e) => setError(e.message));
  useEffect(() => {
    load();
  }, []);

  const limitValue = (v) => (v === '' || v === null ? null : Number(v));

  async function add(e) {
    e.preventDefault();
    setBusy(true);
    setError('');
    try {
      await api.createUser({ ...form, daily_limit: limitValue(form.daily_limit) });
      setForm(EMPTY);
      await load();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  async function save() {
    setBusy(true);
    setError('');
    const body = { name: editing.name, role: editing.role, daily_limit: limitValue(editing.daily_limit) };
    if (editing.password) body.password = editing.password;
    try {
      await api.updateUser(editing.id, body);
      setEditing(null);
      await load();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  async function toggle(u) {
    setError('');
    try {
      await api.updateUser(u.id, { is_active: !u.is_active });
      await load();
    } catch (err) {
      setError(err.message);
    }
  }

  return (
    <>
      <div className="page-head">
        <h1>Users</h1>
      </div>

      {error && (
        <p className="notice notice-error" role="alert">
          {error}
        </p>
      )}

      <div className="table-wrap">
        <table className="ledger">
          <thead>
            <tr>
              <th>Person</th>
              <th>Role</th>
              <th className="num-col">Tasks, last 24 hours</th>
              <th className="num-col">Daily limit</th>
              <th>
                <span className="sr-only">Actions</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {(users || []).map((u) =>
              editing?.id === u.id ? (
                <tr key={u.id} className="editing">
                  <td>
                    <input
                      aria-label="Name"
                      value={editing.name}
                      onChange={(e) => setEditing({ ...editing, name: e.target.value })}
                    />
                    <div className="muted">{u.email}</div>
                    <input
                      aria-label="New password"
                      type="password"
                      autoComplete="new-password"
                      placeholder="New password (leave blank to keep)"
                      value={editing.password}
                      onChange={(e) => setEditing({ ...editing, password: e.target.value })}
                    />
                  </td>
                  <td>
                    <select
                      aria-label="Role"
                      value={editing.role}
                      onChange={(e) => setEditing({ ...editing, role: e.target.value })}
                    >
                      <option value="user">User</option>
                      <option value="admin">Admin</option>
                    </select>
                  </td>
                  <td className="num-col">{fmtNumber(u.used_24h)}</td>
                  <td className="num-col">
                    <input
                      aria-label="Daily limit"
                      className="short"
                      type="number"
                      min="0"
                      placeholder="Default"
                      value={editing.daily_limit ?? ''}
                      onChange={(e) => setEditing({ ...editing, daily_limit: e.target.value })}
                    />
                  </td>
                  <td className="row-actions">
                    <button className="btn btn-primary" onClick={save} disabled={busy}>
                      Save
                    </button>
                    <button className="btn-quiet" onClick={() => setEditing(null)}>
                      Cancel
                    </button>
                  </td>
                </tr>
              ) : (
                <tr key={u.id} className={u.is_active ? '' : 'inactive'}>
                  <td>
                    <strong>{u.name || u.email}</strong>
                    {u.name && <div className="muted">{u.email}</div>}
                    {!u.is_active && <div className="muted">Disabled</div>}
                  </td>
                  <td>{u.role === 'admin' ? 'Admin' : 'User'}</td>
                  <td className="num-col">{fmtNumber(u.used_24h)}</td>
                  <td className="num-col">{u.role === 'admin' ? 'No limit' : (u.daily_limit ?? 'Default')}</td>
                  <td className="row-actions">
                    <button
                      className="btn-quiet"
                      onClick={() =>
                        setEditing({
                          id: u.id,
                          name: u.name,
                          role: u.role,
                          daily_limit: u.daily_limit ?? '',
                          password: '',
                        })
                      }
                    >
                      Edit
                    </button>
                    {u.id !== me.id && (
                      <button className="btn-quiet" onClick={() => toggle(u)}>
                        {u.is_active ? 'Disable' : 'Enable'}
                      </button>
                    )}
                  </td>
                </tr>
              ),
            )}
          </tbody>
        </table>
      </div>

      <section>
        <h2>Add a user</h2>
        <form onSubmit={add} className="add-user">
          <label className="field">
            <span>Email</span>
            <input
              type="email"
              required
              value={form.email}
              onChange={(e) => setForm({ ...form, email: e.target.value })}
            />
          </label>
          <label className="field">
            <span>Name</span>
            <input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
          </label>
          <label className="field">
            <span>Password (8 or more characters)</span>
            <input
              type="password"
              autoComplete="new-password"
              minLength={8}
              required
              value={form.password}
              onChange={(e) => setForm({ ...form, password: e.target.value })}
            />
          </label>
          <label className="field">
            <span>Role</span>
            <select value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value })}>
              <option value="user">User</option>
              <option value="admin">Admin</option>
            </select>
          </label>
          <label className="field">
            <span>Daily task limit</span>
            <input
              type="number"
              min="0"
              placeholder="Server default"
              value={form.daily_limit}
              onChange={(e) => setForm({ ...form, daily_limit: e.target.value })}
            />
          </label>
          <div className="form-foot">
            <button className="btn btn-primary" disabled={busy}>
              Add user
            </button>
          </div>
        </form>
      </section>
    </>
  );
}
