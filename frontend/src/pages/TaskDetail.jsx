import { useEffect, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { api, streamTask } from '../api';
import { useAuth } from '../auth.jsx';
import StatusMark from '../components/StatusMark.jsx';
import { copyText, fmtDate, fmtDuration, fmtNumber, usePolling } from '../hooks.js';

const FINAL = ['done', 'failed', 'cancelled'];

export default function TaskDetail() {
  const { id } = useParams();
  const { user } = useAuth();
  const navigate = useNavigate();
  const [task, setTask] = useState(null);
  const [live, setLive] = useState('');
  const [error, setError] = useState('');
  const [copied, setCopied] = useState(false);
  const [busy, setBusy] = useState(false);

  const isFinal = task ? FINAL.includes(task.status) : false;

  // Keep status and timings fresh until the task finishes.
  usePolling(
    async () => {
      try {
        const t = await api.task(id);
        setTask(t);
        if (FINAL.includes(t.status)) setLive(t.result || '');
      } catch (err) {
        setError(err.message);
      }
    },
    isFinal ? 3600000 : 2000,
    [id, isFinal],
  );

  // Show the output as it is written.
  useEffect(() => {
    if (!task || isFinal) return undefined;
    const ctrl = new AbortController();
    setLive('');
    streamTask(
      id,
      (ev) => {
        if (ev.t === 'token') setLive((text) => text + ev.d);
      },
      ctrl.signal,
    )
      .then(() =>
        api.task(id).then((t) => {
          setTask(t);
          setLive(t.result || '');
        }),
      )
      .catch(() => {
        /* the polling above still reports the final result */
      });
    return () => ctrl.abort();
    // Open one stream per task; status changes are handled by polling.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id, !!task, isFinal]);

  async function cancel() {
    setBusy(true);
    try {
      setTask(await api.cancel(id));
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  async function runAgain() {
    setBusy(true);
    try {
      const t = await api.createTask({
        title: task.title,
        prompt: task.prompt,
        system_prompt: task.system_prompt,
        model: task.model_key,
        private: task.private,
        browser: !!task.browser,
        portal_id: task.portal_id || null, // keep the saved login, or the rerun has nothing to sign in with
      });
      navigate(`/tasks/${t.id}`);
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  }

  async function copy() {
    if (await copyText(task.result || live)) {
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    }
  }

  if (!task) {
    return error ? (
      <>
        <p className="notice notice-error" role="alert">
          {error}
        </p>
        <Link to="/history">Back to run history</Link>
      </>
    ) : (
      <p className="muted">Loading…</p>
    );
  }

  const output = isFinal ? task.result || '' : live;

  return (
    <>
      <p className="crumb">
        <Link to="/history">Run history</Link>
      </p>
      <div className="page-head">
        <h1>{task.title}</h1>
        <div className="actions">
          {!isFinal && (
            <button className="btn btn-danger" onClick={cancel} disabled={busy}>
              Cancel task
            </button>
          )}
          <button className="btn" onClick={runAgain} disabled={busy}>
            Run again
          </button>
        </div>
      </div>

      {error && (
        <p className="notice notice-error" role="alert">
          {error}
        </p>
      )}

      <dl className="facts">
        <div>
          <dt>Status</dt>
          <dd>
            <StatusMark status={task.status} showLabel />
          </dd>
        </div>
        <div>
          <dt>Model</dt>
          <dd>{task.resolved_model}</dd>
        </div>
        <div>
          <dt>Added</dt>
          <dd>{fmtDate(task.created_at)}</dd>
        </div>
        <div>
          <dt>Took</dt>
          <dd className="num">{task.started_at ? fmtDuration(task.started_at, task.finished_at) : 'Not started'}</dd>
        </div>
        <div>
          <dt>Tokens in and out</dt>
          <dd className="num">
            {fmtNumber(task.prompt_tokens)} and {fmtNumber(task.completion_tokens)}
          </dd>
        </div>
        {user.role === 'admin' && (
          <div>
            <dt>Owner</dt>
            <dd>{task.user_email}</dd>
          </div>
        )}
      </dl>

      {task.status === 'queued' && <p className="muted">Waiting for a free worker. This page updates by itself.</p>}

      {task.error && (
        <section>
          <h2>What went wrong</h2>
          <p className="notice notice-error" role="alert">
            {task.error}
          </p>
        </section>
      )}

      {task.status !== 'queued' && (
        <section>
          <div className="section-head">
            <h2>Output</h2>
            {output && (
              <button className="btn-quiet" onClick={copy}>
                {copied ? 'Copied' : 'Copy output'}
              </button>
            )}
          </div>
          {output || !isFinal ? (
            <div className={`sheet ${!isFinal && task.status === 'running' ? 'streaming' : ''}`} aria-live="off">
              {output}
            </div>
          ) : (
            <p className="muted">This task produced no output.</p>
          )}
        </section>
      )}

      {task.system_prompt && (
        <section>
          <h2>Instructions</h2>
          <div className="sheet sheet-quiet">{task.system_prompt}</div>
        </section>
      )}

      <section>
        <h2>Prompt</h2>
        <div className="sheet sheet-quiet">{task.prompt}</div>
      </section>
    </>
  );
}
