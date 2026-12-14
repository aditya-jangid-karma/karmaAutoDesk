import { useEffect, useMemo, useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { api } from '../api';
import { fmtNumber } from '../hooks.js';

export default function NewTask() {
  const navigate = useNavigate();
  const prefill = useLocation().state; // set by "Use in task" on the Skills page
  const [mode, setMode] = useState('one');
  const [models, setModels] = useState([]);
  const [model, setModel] = useState('auto');
  const [priv, setPriv] = useState(false);
  const [title, setTitle] = useState(prefill?.title || '');
  const [prompt, setPrompt] = useState(prefill?.prompt || '');
  const [many, setMany] = useState('');
  const [prefix, setPrefix] = useState('Task');
  const [system, setSystem] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [useBrowser, setUseBrowser] = useState(false);
  const [portals, setPortals] = useState([]);
  const [portalId, setPortalId] = useState('');

  useEffect(() => {
    api
      .models()
      .then(setModels)
      .catch((e) => setError(e.message));
    api.portals().then(setPortals).catch(() => {});
  }, []);

  const lines = useMemo(
    () =>
      many
        .split('\n')
        .map((l) => l.trim())
        .filter(Boolean),
    [many],
  );

  async function loadFile(e) {
    const file = e.target.files?.[0];
    if (!file) return;
    const text = await file.text();
    setMany((prev) => (prev.trim() ? `${prev.trimEnd()}\n${text.trim()}` : text.trim()));
    e.target.value = '';
  }

  async function submit(e) {
    e.preventDefault();
    setBusy(true);
    setError('');
    try {
      if (mode === 'one') {
        const t = await api.createTask({
          title, prompt, system_prompt: system, model, private: priv,
          browser: useBrowser, portal_id: portalId || null,
        });
        navigate(`/tasks/${t.id}`);
      } else {
        const r = await api.createBulk({
          title_prefix: prefix,
          prompts: lines,
          system_prompt: system,
          model,
          private: priv,
        });
        navigate(`/history?batch=${r.batch_id}&created=${r.created}`);
      }
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  }

  const canSubmit = mode === 'one' ? prompt.trim() : lines.length > 0;

  return (
    <>
      <div className="page-head">
        <h1>New task</h1>
      </div>

      <div className="tabs" role="tablist" aria-label="How many tasks">
        <button role="tab" aria-selected={mode === 'one'} onClick={() => setMode('one')}>
          One task
        </button>
        <button role="tab" aria-selected={mode === 'many'} onClick={() => setMode('many')}>
          Many tasks
        </button>
      </div>

      <form onSubmit={submit} className="new-grid">
        <div className="stack">
          {mode === 'one' ? (
            <>
              <label className="field">
                <span>Name (optional)</span>
                <input
                  value={title}
                  maxLength={200}
                  onChange={(e) => setTitle(e.target.value)}
                  placeholder="Shown in your task list"
                />
              </label>
              <label className="field">
                <span>Prompt</span>
                <textarea rows={10} required value={prompt} onChange={(e) => setPrompt(e.target.value)} />
              </label>
            </>
          ) : (
            <>
              <label className="field">
                <span>Prompts, one per line</span>
                <textarea rows={12} value={many} onChange={(e) => setMany(e.target.value)} />
                <small className="muted num">
                  {lines.length
                    ? `${fmtNumber(lines.length)} ${lines.length === 1 ? 'prompt' : 'prompts'}`
                    : 'Nothing added yet.'}
                </small>
              </label>
              <label className="field">
                <span>Or load them from a .txt or .csv file</span>
                <input type="file" accept=".txt,.csv,text/plain,text/csv" onChange={loadFile} />
              </label>
              <label className="field narrow">
                <span>Name the tasks</span>
                <input value={prefix} maxLength={150} onChange={(e) => setPrefix(e.target.value)} />
                <small className="muted">
                  Becomes “{prefix.trim() || 'Task'} 1”, “{prefix.trim() || 'Task'} 2”, and so on.
                </small>
              </label>
            </>
          )}
        </div>

        <aside className="stack">
          <label className="field">
            <span>Model</span>
            <select value={priv ? 'local' : model} disabled={priv} onChange={(e) => setModel(e.target.value)}>
              {models.map((m) => (
                <option key={m.key} value={m.key} disabled={!m.available}>
                  {m.label}
                  {m.available ? '' : ' (not set up)'}
                </option>
              ))}
            </select>
          </label>
          <label className="check">
            <input type="checkbox" checked={priv} onChange={(e) => setPriv(e.target.checked)} />
            <span>
              Keep this on the local model
              <small className="muted">The text never goes to Claude or Grok.</small>
            </span>
          </label>
          {mode === 'one' && (
            <>
              <label className="check">
                <input type="checkbox" checked={useBrowser} onChange={(e) => setUseBrowser(e.target.checked)} />
                <span>
                  Run in a browser
                  <small className="muted">
                    The model opens the website and clicks, types and downloads step by step. Put the web address in the
                    prompt, or pick a saved login below.
                  </small>
                </span>
              </label>
              <label className="field">
                <span>Portal credentials (optional)</span>
                <select value={portalId} onChange={(e) => setPortalId(e.target.value)}>
                  <option value="">None</option>
                  {portals.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name}
                    </option>
                  ))}
                </select>
                <small className="muted">The password is typed in by the app and never shown to the model.</small>
              </label>
            </>
          )}
          <label className="field">
            <span>Instructions for the model (optional)</span>
            <textarea
              rows={5}
              value={system}
              onChange={(e) => setSystem(e.target.value)}
              placeholder="For example: answer in two sentences."
            />
          </label>
        </aside>

        <div className="form-foot">
          {error && (
            <p className="notice notice-error" role="alert">
              {error}
            </p>
          )}
          <button className="btn btn-primary" disabled={busy || !canSubmit}>
            {busy
              ? 'Creating…'
              : mode === 'one'
                ? 'Create task'
                : `Create ${fmtNumber(lines.length)} ${lines.length === 1 ? 'task' : 'tasks'}`}
          </button>
        </div>
      </form>
    </>
  );
}
