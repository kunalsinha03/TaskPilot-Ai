const DEFAULT_API_BASE = import.meta.env.PROD ? '' : 'http://127.0.0.1:8000';
const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || DEFAULT_API_BASE).replace(/\/+$/, '');

async function request(path, options = {}) {
  const response = await fetch(`${API_BASE_URL}${path}`, {
    headers: {
      'Content-Type': 'application/json',
      ...(options.headers || {}),
    },
    ...options,
  });

  if (!response.ok) {
    let message = `Request failed (${response.status})`;
    try {
      const payload = await response.json();
      if (payload?.detail) {
        message = typeof payload.detail === 'string' ? payload.detail : JSON.stringify(payload.detail);
      }
    } catch {
      // Ignore JSON parse error for non-JSON error responses
    }
    throw new Error(message);
  }

  return response.json();
}

export function fetchHealth() {
  return request('/api/health');
}

export function fetchTools() {
  return request('/api/tools');
}

export function testToolConnection(toolName) {
  return request(`/api/tools/${encodeURIComponent(toolName)}/test`, {
    method: 'POST',
  });
}

export function startGoogleOAuth() {
  return request('/api/oauth/google/start');
}

export function fetchTasks({ status = '', search = '' } = {}) {
  const params = new URLSearchParams();
  if (status) params.set('status', status);
  if (search) params.set('search', search);
  const qs = params.toString();
  return request(`/api/tasks${qs ? `?${qs}` : ''}`);
}

export function createTask({ objective, priority }) {
  return request('/api/tasks', {
    method: 'POST',
    body: JSON.stringify({ objective, priority }),
  });
}

export function fetchTask(taskId) {
  return request(`/api/tasks/${encodeURIComponent(taskId)}`);
}

export function approveTaskStep(taskId, { approved, note = '' }) {
  return request(`/api/tasks/${encodeURIComponent(taskId)}/approve`, {
    method: 'POST',
    body: JSON.stringify({ approved, note: note || null }),
  });
}

export function clarifyTask(taskId, answer) {
  return request(`/api/tasks/${encodeURIComponent(taskId)}/clarify`, {
    method: 'POST',
    body: JSON.stringify({ answer }),
  });
}

export function cancelTask(taskId) {
  return request(`/api/tasks/${encodeURIComponent(taskId)}/cancel`, {
    method: 'POST',
  });
}

export function fetchAnalytics() {
  return request('/api/analytics');
}

export function fetchMemories({ category = '', search = '' } = {}) {
  const params = new URLSearchParams();
  if (category) params.set('category', category);
  if (search) params.set('search', search);
  const qs = params.toString();
  return request(`/api/memories${qs ? `?${qs}` : ''}`);
}

export function createMemory(payload) {
  return request('/api/memories', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export function deleteMemory(memoryId) {
  return fetch(
    `${API_BASE_URL}/api/memories/${encodeURIComponent(memoryId)}`,
    { method: 'DELETE' }
  ).then((res) => {
    if (!res.ok) throw new Error(`Failed to delete memory (${res.status})`);
  });
}

export function fetchSettings() {
  return request('/api/settings');
}

export function updateSettings(payload) {
  return request('/api/settings', {
    method: 'PUT',
    body: JSON.stringify(payload),
  });
}
