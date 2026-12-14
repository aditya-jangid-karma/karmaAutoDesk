import { useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { api } from '../api';
import { useAuth } from '../auth.jsx';
import StatusMark from '../components/StatusMark.jsx';
import { fmtDate, fmtDuration, fmtNumber, useDebounced, usePolling } from '../hooks.js';

const STATUSES = ['queued', 'running', 'done', 'failed', 'cancelled'];
const LABEL = { queued: 'Queued', running: 'Running', done: 'Done', failed: 'Failed', cancelled: 'Cancelled' };
const LANE_LABEL = { local: 'Local model', anthropic: 'Claude', xai: 'Grok' };
const PAGE = 50;

export default function Dashboard() {
  const { user } = useAuth();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();

  const status = params.get('status') || '';
  const batch = params.get('batch') || '';
  const created = Number(params.get('created') || 0);
  const scope = user.role === 'admin' && params.get('scope') === 'all' ? 'all' : 'mine';

  const [search, setSearch] = useState('');
  const q = useDebounced(search, 300);
  const [page, setPage] = useState(0);
  const [stats, setStats] = useState(null);
  const [list, setList] = useState(null);
  const [lanes, setLanes] = useState(null);
  const [error, setError] = useState('');
  const [confirmCancel, setConfirmCancel] = useState(false);
  const [busy, setBusy] = useState(false);

  function setParam(key, value) {
    const next = new URLSearchParams(params);
    if (value) next.set(key, value);
    else next.delete(key);
    if (key !== 'created') next.delete('created');
    setParams(next, { replace: true });
    setPage(0);
  }

  usePolling(
    async () => {
      try {
        const filters = { scope, batch_id: batch };
        const [s, l, ln] = await Promise.all([
          api.stats(filters),
          api.tasks({ ...filters, status, q, limit: PAGE, offset: page * PAGE }),
          user.role === 'admin' ? api.lanes() : Promise.resolve(null),
        ]);
        setStats(s);
        setList(l);
        setLanes(ln);
        setError('');
      } catch (err) {
        setError(err.message);
      }
    },
    3000,
    [status, batch, scope, q, page],
  );

  async function cancelQueued() {
    setBusy(true);
    try {
      await api.cancelQueued(batch);
      setConfirmCancel(false);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  async function exportCsv() {
    setBusy(true);
    try {
      await api.downloadCsv({ scope, batch_id: batch, status, q });
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  const counts = stats?.counts || {};
  const total = list?.total ?? 0;
  const from = total ? page * PAGE + 1 : 0;
  const to = Math.min(total, (page + 1) * PAGE);
  const filtered = Boolean(status || q || batch);
  const showOwner = scope === 'all';

  return (
    <>
      <div className="page-head">
        <h1>Run history</h1>
        <div className="actions">
          {user.role === 'admin' && (
            <div className="segmented" role="group" aria-label="Whose tasks">
              <button aria-pressed={scope === 'mine'} onClick={() => setParam('scope', '')}>
                Mine
              </button>
              <button aria-pressed={scope === 'all'} onClick={() => setParam('scope', 'all')}>
                Everyone
              </button>
            </div>
          )}
          <button className="btn" onClick={exportCsv} disabled={busy || !total}>
            Export CSV
          </button>
          <Link className="btn btn-primary" to="/new">
            New task
          </Link>
        </div>
      </div>

      {created > 0 && (
        <p className="notice" role="status">
          {fmtNumber(created)} {created === 1 ? 'task' : 'tasks'} created. They run in the order they were added.
        </p>
      )}
      {batch && (
        <p className="notice">
          Showing one batch.{' '}
          <button className="link" onClick={() => setParam('batch', '')}>
            Show all tasks
          </button>
        </p>
      )}
      {error && (
        <p className="notice notice-error" role="alert">
          {error}
        </p>
      )}

      <section className="totals" aria-label="Task totals. Select one to filter.">
        {STATUSES.map((s) => (
          <button
            key={s}
            className={`total total-${s}`}
            aria-pressed={status === s}
            onClick={() => setParam('status', status === s ? '' : s)}
          >
            <span className="label">{LABEL[s]}</span>
            <span className="figure">{fmtNumber(counts[s])}</span>
          </button>
        ))}
        <button className="total sum" aria-pressed={!status} onClick={() => setParam('status', '')}>
          <span className="label">All tasks</span>
          <span className="figure">{fmtNumber(stats?.total)}</span>
        </button>
      </section>

      {lanes && (
        <p className="lanes">
          {Object.entries(lanes).map(([lane, v]) => (
            <span key={lane} className={v.workers === 0 ? 'lane lane-down' : 'lane'}>
              <strong>{LANE_LABEL[lane] || lane}</strong> {fmtNumber(v.waiting)} waiting, {v.workers}{' '}
              {v.workers === 1 ? 'worker' : 'workers'}
              {v.workers === 0 && ' (not running)'}
            </span>
          ))}
        </p>
      )}

      <div className="toolbar">
        <input
          type="search"
          placeholder="Search titles and prompts"
          aria-label="Search tasks"
          value={search}
          onChange={(e) => {
            setSearch(e.target.value);
            setPage(0);
          }}
        />
        <span className="spacer" />
        {counts.queued > 0 &&
          scope === 'mine' &&
          (confirmCancel ? (
            <span className="inline-confirm">
              Cancel {fmtNumber(counts.queued)} queued {counts.queued === 1 ? 'task' : 'tasks'}?
              <button className="btn btn-danger" onClick={cancelQueued} disabled={busy}>
                Cancel them
              </button>
              <button className="btn-quiet" onClick={() => setConfirmCancel(false)}>
                Keep them
              </button>
            </span>
          ) : (
            <button className="btn-quiet" onClick={() => setConfirmCancel(true)}>
              Cancel queued tasks
            </button>
          ))}
      </div>

      {list && list.items.length === 0 ? (
        <div className="empty">
          {filtered ? (
            <p>No tasks match these filters.</p>
          ) : (
            <>
              <p>No tasks yet.</p>
              <p className="muted">
                <Link to="/new">Create one</Link>, or paste a list of prompts to run many at once.
              </p>
            </>
          )}
        </div>
      ) : (
        <div className="table-wrap">
          <table className="ledger">
            <thead>
              <tr>
                <th className="gutter">
                  <span className="sr-only">Status</span>
                </th>
                <th>Task</th>
                {showOwner && <th>Owner</th>}
                <th className="col-model">Model</th>
                <th>Added</th>
                <th className="num-col">Took</th>
                <th className="num-col col-tokens">Tokens</th>
              </tr>
            </thead>
            <tbody>
              {(list?.items || []).map((t) => (
                <tr key={t.id} onClick={() => navigate(`/tasks/${t.id}`)}>
                  <td className="gutter">
                    <StatusMark status={t.status} />
                  </td>
                  <td className="cell-title">
                    <Link to={`/tasks/${t.id}`} onClick={(e) => e.stopPropagation()}>
                      {t.title}
                    </Link>
                  </td>
                  {showOwner && <td className="muted">{t.user_email}</td>}
                  <td className="col-model muted">{t.model_key}</td>
                  <td className="muted nowrap">{fmtDate(t.created_at)}</td>
                  <td className="num-col nowrap">{t.started_at ? fmtDuration(t.started_at, t.finished_at) : ''}</td>
                  <td className="num-col col-tokens muted">
                    {t.prompt_tokens || t.completion_tokens ? fmtNumber(t.prompt_tokens + t.completion_tokens) : ''}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {total > PAGE && (
        <div className="pager">
          <span className="muted num">
            {fmtNumber(from)} to {fmtNumber(to)} of {fmtNumber(total)}
          </span>
          <span className="spacer" />
          <button className="btn" disabled={page === 0} onClick={() => setPage(page - 1)}>
            Previous
          </button>
          <button className="btn" disabled={to >= total} onClick={() => setPage(page + 1)}>
            Next
          </button>
        </div>
      )}
    </>
  );
}
