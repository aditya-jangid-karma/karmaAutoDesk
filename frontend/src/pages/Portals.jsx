import { useMemo, useState } from 'react';
import { api } from '../api';
import Icon from '../components/Icon.jsx';
import Modal from '../components/Modal.jsx';
import { usePolling } from '../hooks.js';

export default function Portals() {
  const [portals, setPortals] = useState(null);
  const [search, setSearch] = useState('');
  const [editing, setEditing] = useState(null);
  const [shown, setShown] = useState({}); // id -> revealed password
  const [confirm, setConfirm] = useState(null);
  const [error, setError] = useState('');

  const load = () => api.portals().then(setPortals).catch((e) => setError(e.message));
  usePolling(load, 20000);

  const rows = useMemo(() => {
    const q = search.trim().toLowerCase();
    return (portals || []).filter((p) => !q || `${p.name} ${p.url} ${p.username}`.toLowerCase().includes(q));
  }, [portals, search]);

  async function toggle(p) {
    if (shown[p.id] !== undefined) {
      setShown(({ [p.id]: _drop, ...rest }) => rest);
      return;
    }
    try {
      const { password } = await api.portalSecret(p.id);
      setShown((s) => ({ ...s, [p.id]: password }));
      setTimeout(() => setShown(({ [p.id]: _drop, ...rest }) => rest), 15000); // hide again by itself
    } catch (e) {
      setError(e.message);
    }
  }

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Portal credentials</h1>
          <p className="muted lead">Keep website logins in an encrypted vault, and pick them when you build an automation.</p>
        </div>
        <button className="btn btn-primary" onClick={() => setEditing({})}>
          <Icon name="plus" /> Add portal
        </button>
      </div>
      {error && <p className="notice notice-error">{error}</p>}

      <div className="vault-strip">
        <span className="tag tag-ok">
          <Icon name="shield" size={15} /> Only you can see these
        </span>
        <span className="tag tag-info">
          <Icon name="lock" size={15} /> AES-256-GCM encrypted · stored on this computer
        </span>
        <span className="spacer" />
        <span className="muted">{portals ? `${portals.length} stored` : ''}</span>
      </div>

      <div className="toolbar">
        <input type="search" placeholder="Search by portal name, URL or user ID" aria-label="Search portals" value={search} onChange={(e) => setSearch(e.target.value)} />
      </div>

      {portals && portals.length === 0 ? (
        <div className="empty">
          <p>
            <strong>No portals saved.</strong>
          </p>
          <p className="muted">Add a website login to keep it in the vault.</p>
          <button className="btn btn-primary" onClick={() => setEditing({})}>
            <Icon name="plus" /> Add portal
          </button>
        </div>
      ) : (
        <div className="table-wrap">
          <table className="ledger">
            <thead>
              <tr>
                <th>Portal name</th>
                <th>Portal URL</th>
                <th>User ID</th>
                <th>Password</th>
                <th className="num-col">Actions</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((p) => (
                <tr key={p.id}>
                  <td className="cell-title">
                    <span className="row-icon">
                      <Icon name="key" size={16} />
                    </span>
                    <strong>{p.name}</strong>
                  </td>
                  <td>
                    {p.url ? (
                      <a className="mono" href={p.url} target="_blank" rel="noreferrer noopener">
                        {p.url}
                      </a>
                    ) : (
                      <span className="muted">—</span>
                    )}
                  </td>
                  <td className="mono">{p.username || '—'}</td>
                  <td className="mono nowrap">
                    {!p.has_password ? <span className="muted">Not set</span> : shown[p.id] !== undefined ? shown[p.id] : '••••••••••••'}{' '}
                    {p.has_password && (
                      <button className="icon-btn" aria-label={shown[p.id] !== undefined ? 'Hide password' : 'Show password'} onClick={() => toggle(p)}>
                        <Icon name={shown[p.id] !== undefined ? 'eyeoff' : 'eye'} size={16} />
                      </button>
                    )}
                  </td>
                  <td className="row-actions">
                    <button className="icon-btn" aria-label={`Edit ${p.name}`} onClick={() => setEditing(p)}>
                      <Icon name="edit" size={16} />
                    </button>
                    {confirm === p.id ? (
                      <span className="inline-confirm">
                        <button className="btn btn-sm btn-danger" onClick={() => api.deletePortal(p.id).then(() => (setConfirm(null), load()))}>
                          Delete
                        </button>
                        <button className="btn btn-sm" onClick={() => setConfirm(null)}>
                          Keep
                        </button>
                      </span>
                    ) : (
                      <button className="icon-btn danger" aria-label={`Delete ${p.name}`} onClick={() => setConfirm(p.id)}>
                        <Icon name="trash" size={16} />
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <p className="muted fine">
        Passwords are encrypted with a key made from this app's SECRET_KEY. If you change SECRET_KEY, saved passwords can no longer be read and must be entered again.
      </p>

      {editing && (
        <PortalEditor
          initial={editing}
          onClose={() => setEditing(null)}
          onSaved={() => {
            setEditing(null);
            setShown({});
            load();
          }}
        />
      )}
    </>
  );
}

function PortalEditor({ initial, onClose, onSaved }) {
  const [f, setF] = useState({ name: initial.name || '', url: initial.url || '', username: initial.username || '', password: '' });
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const set = (k, v) => setF((p) => ({ ...p, [k]: v }));

  async function save(e) {
    e.preventDefault();
    setBusy(true);
    try {
      await api.savePortal(initial.id, f);
      onSaved();
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  }

  return (
    <Modal title={initial.id ? 'Edit portal' : 'Add portal'} onClose={onClose}>
      <form onSubmit={save} className="stack" autoComplete="off">
        <label className="field">
          <span>Portal name</span>
          <input required maxLength={120} value={f.name} onChange={(e) => set('name', e.target.value)} placeholder="Vendor billing portal" />
        </label>
        <label className="field">
          <span>Portal URL</span>
          <input maxLength={500} value={f.url} onChange={(e) => set('url', e.target.value)} placeholder="https://billing.example.com/login" />
        </label>
        <label className="field">
          <span>User ID</span>
          <input autoComplete="off" value={f.username} onChange={(e) => set('username', e.target.value)} />
        </label>
        <label className="field">
          <span>Password</span>
          <input
            type="password"
            autoComplete="new-password"
            value={f.password}
            onChange={(e) => set('password', e.target.value)}
            placeholder={initial.has_password ? '•••••••• saved. Leave blank to keep it' : ''}
          />
        </label>
        {error && <p className="notice notice-error">{error}</p>}
        <div className="modal-foot">
          <button type="button" className="btn" onClick={onClose}>
            Cancel
          </button>
          <button className="btn btn-primary" disabled={busy}>
            {busy ? 'Saving…' : 'Save portal'}
          </button>
        </div>
      </form>
    </Modal>
  );
}
