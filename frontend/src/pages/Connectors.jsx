import { useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { api } from '../api';
import Icon, { CONNECTOR_ICON } from '../components/Icon.jsx';

const LABEL = { connected: 'Connected', needs_attention: 'Needs attention', disconnected: 'Not connected' };

export default function Connectors() {
  const [params, setParams] = useSearchParams();
  const [list, setList] = useState(null);
  const [error, setError] = useState('');
  const selected = params.get('app') || 'quickbooks';

  const load = () => api.connectors().then(setList).catch((e) => setError(e.message));
  useEffect(() => {
    load();
  }, []);

  const current = list?.find((c) => c.key === selected);

  return (
    <>
      <Link to="/" className="crumb back">
        <Icon name="back" size={14} /> Back to automations
      </Link>
      <div className="page-head">
        <div>
          <h1>Connector configuration</h1>
          <p className="muted lead">Choose an app and enter its API key, client ID, secret or access token.</p>
        </div>
      </div>
      {error && <p className="notice notice-error">{error}</p>}

      <div className="connector-layout">
        <aside className="panel">
          <h2 className="panel-title">Integrations</h2>
          <ul className="side-list">
            {(list || []).map((c) => (
              <li key={c.key}>
                <button className={c.key === selected ? 'side-item active' : 'side-item'} onClick={() => setParams({ app: c.key })}>
                  <span className="side-name">
                    <Icon name={CONNECTOR_ICON[c.key]} /> {c.label.replace(/ \(.*\)/, '')}
                  </span>
                  <span className={`pill pill-${c.status}`}>{LABEL[c.status]}</span>
                </button>
              </li>
            ))}
            <li className="side-sep">
              <Link to="/portals" className="side-item">
                <span className="side-name">
                  <Icon name="key" /> Portal credentials
                </span>
                <span style={{ display: 'inline-flex', transform: 'rotate(180deg)' }}>
                  <Icon name="back" size={14} />
                </span>
              </Link>
            </li>
          </ul>
        </aside>

        {current && <ConnectorForm key={current.key} connector={current} onChange={(c) => setList((l) => l.map((x) => (x.key === c.key ? c : x)))} />}
      </div>
    </>
  );
}

function ConnectorForm({ connector, onChange }) {
  const [values, setValues] = useState(() => Object.fromEntries(connector.fields.map((f) => [f.name, f.value])));
  const [msg, setMsg] = useState(null);
  const [busy, setBusy] = useState(false);

  async function save(e) {
    e.preventDefault();
    setBusy(true);
    setMsg(null);
    try {
      const c = await api.saveConnector(connector.key, values);
      onChange(c);
      setValues(Object.fromEntries(c.fields.map((f) => [f.name, f.value])));
      setMsg(
        c.status === 'connected'
          ? { ok: true, text: 'Saved and encrypted.' }
          : { ok: false, text: 'Saved, but some required details are still missing.' },
      );
    } catch (err) {
      setMsg({ ok: false, text: err.message });
    }
    setBusy(false);
  }

  async function test() {
    setMsg(null);
    try {
      const r = await api.testConnector(connector.key);
      setMsg({ ok: r.ok, text: r.message });
    } catch (err) {
      setMsg({ ok: false, text: err.message });
    }
  }

  async function disconnect() {
    const c = await api.disconnectConnector(connector.key);
    onChange(c);
    setValues(Object.fromEntries(c.fields.map((f) => [f.name, f.value])));
    setMsg({ ok: true, text: 'Disconnected. The saved details were deleted.' });
  }

  return (
    <form className="panel" onSubmit={save} autoComplete="off">
      <header className="panel-head">
        <span className="card-icon">
          <Icon name={CONNECTOR_ICON[connector.key]} />
        </span>
        <div>
          <h2>{connector.label}</h2>
          <p className="muted">{connector.blurb}</p>
        </div>
        <span className="spacer" />
        <span className={`pill pill-${connector.status}`}>
          <span className="dot" />
          {LABEL[connector.status]}
        </span>
      </header>

      <div className="form-grid">
        {connector.fields.map((f) => (
          <label className="field" key={f.name}>
            <span>{f.label}</span>
            <input
              type={f.secret ? 'password' : 'text'}
              autoComplete="new-password"
              value={values[f.name] ?? ''}
              onChange={(e) => setValues((v) => ({ ...v, [f.name]: e.target.value }))}
              placeholder={f.secret && f.set ? '•••••••• saved. Leave blank to keep it' : f.hint}
            />
          </label>
        ))}
      </div>

      <p className="muted fine">
        Details are encrypted on this computer. Tasks can't call these apps yet. This page keeps the details ready.
      </p>
      {msg && (
        <p className={msg.ok ? 'notice notice-ok' : 'notice notice-error'} role="status">
          {msg.text}
        </p>
      )}

      <div className="modal-foot spread">
        <div className="actions">
          <button type="button" className="btn" onClick={test}>
            Test connection
          </button>
          {connector.status !== 'disconnected' && (
            <button type="button" className="btn btn-danger" onClick={disconnect}>
              Disconnect
            </button>
          )}
        </div>
        <button className="btn btn-primary" disabled={busy}>
          {busy ? 'Saving…' : 'Save and connect'}
        </button>
      </div>
    </form>
  );
}
