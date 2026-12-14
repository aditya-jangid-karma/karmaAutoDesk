import { useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { api } from '../api';
import Icon from '../components/Icon.jsx';
import Modal from '../components/Modal.jsx';
import { usePolling } from '../hooks.js';

export default function Skills() {
  const navigate = useNavigate();
  const [skills, setSkills] = useState(null);
  const [search, setSearch] = useState('');
  const [editing, setEditing] = useState(null);
  const [confirm, setConfirm] = useState(null);
  const [error, setError] = useState('');

  const load = () => api.skills().then(setSkills).catch((e) => setError(e.message));
  usePolling(load, 15000);

  const rows = useMemo(() => {
    const q = search.trim().toLowerCase();
    return (skills || []).filter((s) => !q || `${s.name} ${s.description} ${s.instructions}`.toLowerCase().includes(q));
  }, [skills, search]);

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Reusable skills</h1>
          <p className="muted lead">Save instructions once, then reuse them in any task or automation.</p>
        </div>
        <button className="btn btn-primary" onClick={() => setEditing({})}>
          <Icon name="plus" /> Create new skill
        </button>
      </div>
      {error && <p className="notice notice-error">{error}</p>}

      <div className="toolbar">
        <input type="search" placeholder="Search saved skills" aria-label="Search skills" value={search} onChange={(e) => setSearch(e.target.value)} />
        <span className="spacer" />
        <span className="muted">{skills ? `${skills.length} saved` : ''}</span>
      </div>

      {skills && skills.length === 0 ? (
        <div className="empty">
          <p>
            <strong>No skills yet.</strong>
          </p>
          <p className="muted">For example: “Summarize these notes as five bullet points.”</p>
          <button className="btn btn-primary" onClick={() => setEditing({})}>
            <Icon name="plus" /> Create new skill
          </button>
        </div>
      ) : (
        <div className="cards">
          {rows.map((s) => (
            <article className="card" key={s.id}>
              <header className="card-head">
                <span className="card-icon">
                  <Icon name="sparkle" />
                </span>
                <h3>{s.name}</h3>
              </header>
              {s.description && <p className="muted">{s.description}</p>}
              <div className="instructions">
                <span className="instructions-label">Instructions</span>
                <p className="clamp3">{s.instructions}</p>
              </div>
              <footer className="card-foot">
                <button
                  className="btn btn-sm btn-primary"
                  onClick={() => navigate('/new', { state: { prompt: s.instructions, title: s.name } })}
                >
                  <Icon name="play" size={14} /> Use in task
                </button>
                <span className="spacer" />
                <button className="icon-btn" aria-label={`Edit ${s.name}`} onClick={() => setEditing(s)}>
                  <Icon name="edit" size={16} />
                </button>
                {confirm === s.id ? (
                  <span className="inline-confirm">
                    <button
                      className="btn btn-sm btn-danger"
                      onClick={() => api.deleteSkill(s.id).then(() => (setConfirm(null), load()))}
                    >
                      Delete
                    </button>
                    <button className="btn btn-sm" onClick={() => setConfirm(null)}>
                      Keep
                    </button>
                  </span>
                ) : (
                  <button className="icon-btn danger" aria-label={`Delete ${s.name}`} onClick={() => setConfirm(s.id)}>
                    <Icon name="trash" size={16} />
                  </button>
                )}
              </footer>
            </article>
          ))}
        </div>
      )}

      {editing && (
        <SkillEditor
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

function SkillEditor({ initial, onClose, onSaved }) {
  const [f, setF] = useState({ name: initial.name || '', description: initial.description || '', instructions: initial.instructions || '' });
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const set = (k, v) => setF((p) => ({ ...p, [k]: v }));

  async function save(e) {
    e.preventDefault();
    setBusy(true);
    try {
      await api.saveSkill(initial.id, f);
      onSaved();
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  }

  return (
    <Modal title={initial.id ? 'Edit skill' : 'Create new skill'} onClose={onClose}>
      <form onSubmit={save} className="stack">
        <label className="field">
          <span>Name</span>
          <input required maxLength={120} value={f.name} onChange={(e) => set('name', e.target.value)} placeholder="Weekly sales digest" />
        </label>
        <label className="field">
          <span>Short description (optional)</span>
          <input maxLength={300} value={f.description} onChange={(e) => set('description', e.target.value)} />
        </label>
        <label className="field">
          <span>Instructions</span>
          <textarea required rows={7} value={f.instructions} onChange={(e) => set('instructions', e.target.value)} />
        </label>
        {error && <p className="notice notice-error">{error}</p>}
        <div className="modal-foot">
          <button type="button" className="btn" onClick={onClose}>
            Cancel
          </button>
          <button className="btn btn-primary" disabled={busy}>
            {busy ? 'Saving…' : 'Save skill'}
          </button>
        </div>
      </form>
    </Modal>
  );
}
