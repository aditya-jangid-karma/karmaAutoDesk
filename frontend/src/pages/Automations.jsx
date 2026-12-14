import { useEffect, useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { api } from '../api';
import Icon from '../components/Icon.jsx';
import Modal from '../components/Modal.jsx';
import { fmtAgo, fmtDuration, fmtNext, usePolling } from '../hooks.js';

const FILTERS = ['all', 'running', 'pending', 'paused', 'completed', 'failed'];
const PILL = { running: 'Running', pending: 'Pending', paused: 'Paused', completed: 'Completed', failed: 'Failed', cancelled: 'Cancelled' };
const FROM_TASK = { queued: 'pending', running: 'running', done: 'completed', failed: 'failed', cancelled: 'cancelled' };
const WEEKDAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'];

export function statusOf(a) {
  if (!a.active) return 'paused';
  return a.last_status ? FROM_TASK[a.last_status] : 'pending';
}


export default function Automations() {
  const navigate = useNavigate();
  const [items, setItems] = useState(null);
  const [connectors, setConnectors] = useState([]);
  const [filter, setFilter] = useState('all');
  const [search, setSearch] = useState('');
  const [editing, setEditing] = useState(null); // null | {} (new) | automation
  const [confirmDelete, setConfirmDelete] = useState(null);
  const [error, setError] = useState('');

  async function load() {
    const [a, c] = await Promise.all([api.automations(), api.connectors()]);
    setItems(a);
    setConnectors(c);
  }
  usePolling(load, 4000);

  const rows = useMemo(() => {
    const q = search.trim().toLowerCase();
    return (items || []).filter(
      (a) =>
        (filter === 'all' || statusOf(a) === filter) &&
        (!q || a.name.toLowerCase().includes(q) || a.prompt.toLowerCase().includes(q)),
    );
  }, [items, filter, search]);

  const stats = useMemo(() => {
    const list = items || [];
    const next = list.filter((a) => a.active && a.next_run_at).sort((x, y) => x.next_run_at.localeCompare(y.next_run_at))[0];
    return {
      total: list.length,
      running: list.filter((a) => statusOf(a) === 'running').length,
      active: list.filter((a) => a.active).length,
      next,
      ready: connectors.filter((c) => c.status === 'connected').length,
    };
  }, [items, connectors]);

  async function act(fn) {
    setError('');
    try {
      await fn();
      await load();
    } catch (e) {
      setError(e.message);
    }
  }

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Automations</h1>
          <p className="muted lead">Describe a task in plain English, pick a schedule, and watch each run.</p>
        </div>
        <button className="btn btn-primary" onClick={() => setEditing({})}>
          <Icon name="plus" /> New automation
        </button>
      </div>

      {error && (
        <p className="notice notice-error" role="alert">
          {error}
        </p>
      )}

      <section className="stats" aria-label="Summary">
        <div className="stat">
          <div className="stat-top">
            <span className="label">Total automations</span>
            <Icon name="check" />
          </div>
          <span className="figure">{stats.total}</span>
        </div>
        <div className="stat">
          <div className="stat-top">
            <span className="label">Running now</span>
            <span className="dot dot-run" />
          </div>
          <span className="figure">{stats.running}</span>
        </div>
        <div className="stat">
          <div className="stat-top">
            <span className="label">Connected apps</span>
            <span className="dot dot-ok" />
          </div>
          <span className="figure">
            {stats.ready}
            <small> of {connectors.length || 6} ready</small>
          </span>
        </div>
        <div className="stat">
          <div className="stat-top">
            <span className="label">Scheduled</span>
            <span className="dot dot-warn" />
          </div>
          <span className="figure">{stats.active}</span>
          {stats.next && <span className="stat-sub">Next: {fmtNext(stats.next.next_run_at)}</span>}
        </div>
      </section>

      <div className="toolbar">
        <input
          type="search"
          placeholder="Search automations"
          aria-label="Search automations"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
        <span className="spacer" />
        <div className="chips" role="group" aria-label="Filter by status">
          {FILTERS.map((f) => (
            <button key={f} className="chip" aria-pressed={filter === f} onClick={() => setFilter(f)}>
              {f === 'all' ? 'All' : PILL[f]}
            </button>
          ))}
        </div>
      </div>

      {items && items.length === 0 ? (
        <div className="empty">
          <p>
            <strong>No automations yet.</strong>
          </p>
          <p className="muted">Create one to run a task every day, week or month. Or just run a task once from New task.</p>
          <button className="btn btn-primary" onClick={() => setEditing({})}>
            <Icon name="plus" /> New automation
          </button>
        </div>
      ) : (
        <div className="table-wrap">
          <table className="ledger auto-table">
            <thead>
              <tr>
                <th>Task</th>
                <th>Schedule and next run</th>
                <th>Status</th>
                <th>Last run</th>
                <th className="num-col">Actions</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((a) => {
                const st = statusOf(a);
                return (
                  <tr key={a.id} onClick={() => a.last_task_id && navigate(`/tasks/${a.last_task_id}`)}>
                    <td className="cell-title">
                      <strong>{a.name}</strong>
                      <span className="sub clamp">{a.prompt}</span>
                    </td>
                    <td className="nowrap">
                      {a.schedule_label}
                      <span className="sub">{a.next_run_at ? `Next: ${fmtNext(a.next_run_at)}` : 'Not scheduled'}</span>
                    </td>
                    <td>
                      <span className={`pill pill-${st}`}>
                        <span className="dot" />
                        {PILL[st]}
                      </span>
                    </td>
                    <td className="nowrap">
                      {a.last_run_at ? fmtAgo(a.last_run_at) : 'Not run yet'}
                      <span className="sub">
                        {a.last_started_at ? fmtDuration(a.last_started_at, a.last_finished_at) : '—'}
                      </span>
                    </td>
                    <td className="row-actions" onClick={(e) => e.stopPropagation()}>
                      <button
                        className="btn btn-sm btn-primary"
                        onClick={() => act(() => api.runAutomation(a.id))}
                        disabled={a.last_status === 'running' || a.last_status === 'queued'}
                        title={a.last_status === 'running' || a.last_status === 'queued' ? 'Already running. Wait for it to finish.' : undefined}
                      >
                        <Icon name={st === 'failed' ? 'retry' : 'play'} size={14} />{' '}
                        {a.last_status === 'running' ? 'Running…' : a.last_status === 'queued' ? 'Waiting…' : st === 'failed' ? 'Retry' : 'Run now'}
                      </button>
                      <button
                        className="btn btn-sm"
                        onClick={() => act(() => api.setAutomationActive(a.id, !a.active))}
                      >
                        <Icon name={a.active ? 'pause' : 'play'} size={14} /> {a.active ? 'Pause' : 'Resume'}
                      </button>
                      <button className="icon-btn" aria-label={`Edit ${a.name}`} onClick={() => setEditing(a)}>
                        <Icon name="edit" size={16} />
                      </button>
                      {confirmDelete === a.id ? (
                        <span className="inline-confirm">
                          <button
                            className="btn btn-sm btn-danger"
                            onClick={() => act(() => api.deleteAutomation(a.id)).then(() => setConfirmDelete(null))}
                          >
                            Delete
                          </button>
                          <button className="btn btn-sm" onClick={() => setConfirmDelete(null)}>
                            Keep
                          </button>
                        </span>
                      ) : (
                        <button className="icon-btn danger" aria-label={`Delete ${a.name}`} onClick={() => setConfirmDelete(a.id)}>
                          <Icon name="trash" size={16} />
                        </button>
                      )}
                    </td>
                  </tr>
                );
              })}
              {items && rows.length === 0 && items.length > 0 && (
                <tr>
                  <td colSpan={5} className="muted">
                    No automations match.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      )}

      {editing && (
        <AutomationEditor
          initial={editing}
          onClose={() => setEditing(null)}
          onSaved={() => {
            setEditing(null);
            load();
          }}
        />
      )}
    </>
  );
}

function AutomationEditor({ initial, onClose, onSaved }) {
  const isNew = !initial.id;
  const [f, setF] = useState({
    name: initial.name || '',
    prompt: initial.prompt || '',
    system_prompt: initial.system_prompt || '',
    model: initial.model || 'auto',
    private: !!initial.private,
    portal_id: initial.portal_id || '',
    browser: !!initial.browser,
    frequency: initial.frequency || 'daily',
    time_of_day: initial.time_of_day || '09:00',
    weekday: initial.weekday ?? 0,
    month_day: initial.month_day ?? 1,
    active: initial.active ?? true,
  });
  const [models, setModels] = useState([]);
  const [skills, setSkills] = useState([]);
  const [portals, setPortals] = useState([]);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const set = (k, v) => setF((p) => ({ ...p, [k]: v }));

  useEffect(() => {
    api.models().then(setModels).catch(() => {});
    api.skills().then(setSkills).catch(() => {});
    api.portals().then(setPortals).catch(() => {});
  }, []);

  async function save(e) {
    e.preventDefault();
    setBusy(true);
    setError('');
    try {
      await api.saveAutomation(initial.id, {
        ...f,
        portal_id: f.portal_id || null,
        weekday: f.frequency === 'weekly' ? Number(f.weekday) : null,
        month_day: f.frequency === 'monthly' ? Number(f.month_day) : null,
      });
      onSaved();
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  }

  return (
    <Modal title={isNew ? 'New automation' : 'Edit automation'} onClose={onClose} wide>
      <form onSubmit={save} className="stack">
        <label className="field">
          <span>Name</span>
          <input required maxLength={120} value={f.name} onChange={(e) => set('name', e.target.value)} placeholder="Daily weather for Surat" />
        </label>
        {skills.length > 0 && (
          <label className="field">
            <span>Start from a saved skill (optional)</span>
            <select
              value=""
              onChange={(e) => {
                const s = skills.find((x) => x.id === e.target.value);
                if (s) setF((p) => ({ ...p, prompt: s.instructions, name: p.name || s.name }));
              }}
            >
              <option value="">Choose a skill…</option>
              {skills.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name}
                </option>
              ))}
            </select>
          </label>
        )}
        <label className="field">
          <span>What should it do?</span>
          <textarea required rows={5} value={f.prompt} onChange={(e) => set('prompt', e.target.value)} placeholder="Give me the weather forecast for Surat, India and say if I need an umbrella." />
        </label>
        <label className="check">
          <input type="checkbox" checked={f.browser} onChange={(e) => set('browser', e.target.checked)} />
          <span>
            Run in a browser
            <small className="muted">
              Each run opens the website and the model clicks, types and downloads step by step, following your
              instructions. Payments, deletes and orders are blocked unless the instructions ask for them.
            </small>
          </span>
        </label>
        <label className="field">
          <span>Portal credentials (optional)</span>
          <select value={f.portal_id} onChange={(e) => set('portal_id', e.target.value)}>
            <option value="">None</option>
            {portals.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </select>
          <small className="muted">
            {portals.length === 0
              ? 'No portals saved yet. Add one on the Portals page.'
              : f.portal_id
                ? 'Each run signs in to this portal, reads the page, and answers from it. The saved password is never sent to a model, but the page text is: tick "Keep this on the local model" if it must stay on this PC.'
                : 'Pick a saved login and each run will sign in and read that portal.'}
          </small>
        </label>
        <div className="row-fields">
          <label className="field">
            <span>Repeats</span>
            <select value={f.frequency} onChange={(e) => set('frequency', e.target.value)}>
              <option value="daily">Every day</option>
              <option value="weekly">Every week</option>
              <option value="monthly">Every month</option>
            </select>
          </label>
          {f.frequency === 'weekly' && (
            <label className="field">
              <span>On</span>
              <select value={f.weekday} onChange={(e) => set('weekday', e.target.value)}>
                {WEEKDAYS.map((d, i) => (
                  <option key={d} value={i}>
                    {d}
                  </option>
                ))}
              </select>
            </label>
          )}
          {f.frequency === 'monthly' && (
            <label className="field">
              <span>Day of month</span>
              <input type="number" min={1} max={31} value={f.month_day} onChange={(e) => set('month_day', e.target.value)} />
            </label>
          )}
          <label className="field">
            <span>At</span>
            <input type="time" required value={f.time_of_day} onChange={(e) => set('time_of_day', e.target.value)} />
          </label>
          <label className="field">
            <span>Model</span>
            <select value={f.private ? 'local' : f.model} disabled={f.private} onChange={(e) => set('model', e.target.value)}>
              {models.map((m) => (
                <option key={m.key} value={m.key} disabled={!m.available}>
                  {m.label}
                  {m.available ? '' : ' (not set up)'}
                </option>
              ))}
            </select>
          </label>
        </div>
        <label className="check">
          <input type="checkbox" checked={f.private} onChange={(e) => set('private', e.target.checked)} />
          <span>
            Keep this on the local model
            <small className="muted">The text never goes to Claude or Grok.</small>
          </span>
        </label>
        <label className="field">
          <span>Instructions for the model (optional)</span>
          <textarea rows={2} value={f.system_prompt} onChange={(e) => set('system_prompt', e.target.value)} placeholder="For example: answer in two sentences." />
        </label>
        <label className="check">
          <input type="checkbox" checked={f.active} onChange={(e) => set('active', e.target.checked)} />
          <span>
            Active
            <small className="muted">Times use this computer's clock. Untick to keep it saved but paused.</small>
          </span>
        </label>
        {error && (
          <p className="notice notice-error" role="alert">
            {error}
          </p>
        )}
        <div className="modal-foot">
          <button type="button" className="btn" onClick={onClose}>
            Cancel
          </button>
          <button className="btn btn-primary" disabled={busy}>
            {busy ? 'Saving…' : isNew ? 'Create automation' : 'Save changes'}
          </button>
        </div>
      </form>
    </Modal>
  );
}
