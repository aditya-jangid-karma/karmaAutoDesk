const TOKEN_KEY = 'taskdesk.token';

export const getToken = () => localStorage.getItem(TOKEN_KEY);
export const setToken = (t) => (t ? localStorage.setItem(TOKEN_KEY, t) : localStorage.removeItem(TOKEN_KEY));

export class ApiError extends Error {
  constructor(message, status) {
    super(message);
    this.status = status;
  }
}

function messageFrom(body, fallback) {
  const d = body && body.detail;
  if (typeof d === 'string') return d;
  if (Array.isArray(d) && d.length) return d.map((e) => e.msg).join(' ');
  return fallback;
}

async function send(path, { method = 'GET', body, signal } = {}) {
  const headers = {};
  const token = getToken();
  if (token) headers.Authorization = `Bearer ${token}`;
  if (body !== undefined) headers['Content-Type'] = 'application/json';

  let res;
  try {
    res = await fetch(`/api${path}`, {
      method,
      headers,
      signal,
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });
  } catch (err) {
    if (err.name === 'AbortError') throw err;
    throw new ApiError('Cannot reach the server. Check your connection and try again.', 0);
  }

  if (res.status === 401 && path !== '/auth/login') {
    setToken(null);
    window.dispatchEvent(new Event('taskdesk:signed-out'));
  }
  if (!res.ok) {
    let parsed = null;
    try {
      parsed = await res.json();
    } catch {
      /* not JSON */
    }
    throw new ApiError(messageFrom(parsed, `Something went wrong (${res.status}).`), res.status);
  }
  return res;
}

const json = async (path, opts) => (await send(path, opts)).json();

const qs = (params) => {
  const p = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== null && v !== '') p.set(k, v);
  });
  const s = p.toString();
  return s ? `?${s}` : '';
};

export const api = {
  login: (email, password) => json('/auth/login', { method: 'POST', body: { email, password } }),
  me: () => json('/auth/me'),
  models: () => json('/models'),
  stats: (params) => json(`/stats${qs(params)}`),
  lanes: () => json('/admin/lanes'),
  tasks: (params) => json(`/tasks${qs(params)}`),
  task: (id) => json(`/tasks/${id}`),
  createTask: (body) => json('/tasks', { method: 'POST', body }),
  createBulk: (body) => json('/tasks/bulk', { method: 'POST', body }),
  cancel: (id) => json(`/tasks/${id}/cancel`, { method: 'POST' }),
  cancelQueued: (batch_id) => json(`/tasks/cancel-queued${qs({ batch_id })}`, { method: 'POST' }),
  automations: () => json('/automations'),
  saveAutomation: (id, body) => json(id ? `/automations/${id}` : '/automations', { method: id ? 'PUT' : 'POST', body }),
  setAutomationActive: (id, active) => json(`/automations/${id}`, { method: 'PATCH', body: { active } }),
  runAutomation: (id) => json(`/automations/${id}/run`, { method: 'POST' }),
  deleteAutomation: (id) => send(`/automations/${id}`, { method: 'DELETE' }),
  skills: () => json('/skills'),
  saveSkill: (id, body) => json(id ? `/skills/${id}` : '/skills', { method: id ? 'PUT' : 'POST', body }),
  deleteSkill: (id) => send(`/skills/${id}`, { method: 'DELETE' }),
  portals: () => json('/portals'),
  savePortal: (id, body) => json(id ? `/portals/${id}` : '/portals', { method: id ? 'PUT' : 'POST', body }),
  portalSecret: (id) => json(`/portals/${id}/secret`),
  deletePortal: (id) => send(`/portals/${id}`, { method: 'DELETE' }),
  connectors: () => json('/connectors'),
  saveConnector: (key, fields) => json(`/connectors/${key}`, { method: 'PUT', body: { fields } }),
  testConnector: (key) => json(`/connectors/${key}/test`, { method: 'POST' }),
  disconnectConnector: (key) => json(`/connectors/${key}/disconnect`, { method: 'POST' }),
  users: () => json('/users'),
  createUser: (body) => json('/users', { method: 'POST', body }),
  updateUser: (id, body) => json(`/users/${id}`, { method: 'PATCH', body }),

  async downloadCsv(params) {
    const res = await send(`/tasks/export.csv${qs(params)}`);
    const url = URL.createObjectURL(await res.blob());
    const a = document.createElement('a');
    a.href = url;
    a.download = 'tasks.csv';
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  },
};

/** Read a task's live output. Calls onEvent({t, d}) for each event until a final one arrives. */
export async function streamTask(id, onEvent, signal) {
  const res = await send(`/tasks/${id}/stream`, { signal });
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  for (;;) {
    const { value, done } = await reader.read();
    if (done) return;
    buffer += decoder.decode(value, { stream: true });
    let cut;
    while ((cut = buffer.indexOf('\n\n')) !== -1) {
      const block = buffer.slice(0, cut);
      buffer = buffer.slice(cut + 2);
      const line = block.split('\n').find((l) => l.startsWith('data: '));
      if (line) {
        const event = JSON.parse(line.slice(6));
        onEvent(event);
        if (['done', 'failed', 'cancelled'].includes(event.t)) return;
      }
    }
  }
}
