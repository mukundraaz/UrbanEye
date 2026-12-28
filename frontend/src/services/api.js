const API_BASE = (import.meta.env.VITE_API_BASE_URL || '').replace(/\/$/, '');
const TOKEN_KEY = 'urbaneye_token';
const USER_KEY = 'urbaneye_user';

export class ApiError extends Error {
  constructor(message, status = 0) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
  }
}

let unauthorizedHandler = null;

export function setUnauthorizedHandler(handler) {
  unauthorizedHandler = handler;
}

export function getToken() {
  return localStorage.getItem(TOKEN_KEY);
}

export function getStoredUser() {
  try {
    const raw = localStorage.getItem(USER_KEY);
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

export function storeSession(token, user) {
  localStorage.setItem(TOKEN_KEY, token);
  localStorage.setItem(USER_KEY, JSON.stringify(user));
}

export function clearSession() {
  localStorage.removeItem(TOKEN_KEY);
  localStorage.removeItem(USER_KEY);
}

async function parseError(response) {
  let detail = '';
  try {
    const data = await response.json();
    if (typeof data.detail === 'string') {
      detail = data.detail;
    } else if (Array.isArray(data.detail)) {
      detail = data.detail.map((item) => item.msg || JSON.stringify(item)).join('; ');
    }
  } catch {
    // Response body was not JSON.
  }
  return detail || `Request failed with status ${response.status}.`;
}

async function request(path, { method = 'GET', body, headers = {}, auth = true, signal } = {}) {
  const finalHeaders = { ...headers };
  if (auth) {
    const token = getToken();
    if (token) finalHeaders.Authorization = `Bearer ${token}`;
  }

  let payload = body;
  if (body !== undefined && body !== null && !(body instanceof FormData) && typeof body !== 'string') {
    finalHeaders['Content-Type'] = 'application/json';
    payload = JSON.stringify(body);
  }

  let response;
  try {
    response = await fetch(`${API_BASE}${path}`, {
      method,
      headers: finalHeaders,
      body: payload,
      signal,
    });
  } catch (error) {
    if (error.name === 'AbortError') throw error;
    throw new ApiError('Cannot reach the Urban Eye server. Make sure the backend is running.', 0);
  }

  if (response.status === 401 && auth) {
    if (unauthorizedHandler) unauthorizedHandler();
  }

  if (!response.ok) {
    throw new ApiError(await parseError(response), response.status);
  }
  if (response.status === 204) return null;

  const contentType = response.headers.get('content-type') || '';
  if (contentType.includes('application/json')) return response.json();
  return response.text();
}

function buildQuery(params = {}) {
  const search = new URLSearchParams();
  Object.entries(params).forEach(([key, value]) => {
    if (value !== undefined && value !== null && value !== '' && value !== 'all') {
      search.set(key, String(value));
    }
  });
  const text = search.toString();
  return text ? `?${text}` : '';
}

/* ------------------------------------------------------------------ auth */

export const authApi = {
  register: (payload) => request('/api/auth/register', { method: 'POST', body: payload, auth: false }),
  login: (payload) => request('/api/auth/login', { method: 'POST', body: payload, auth: false }),
  me: (signal) => request('/api/auth/me', { signal }),
};

/* ---------------------------------------------------------------- system */

export const systemApi = {
  health: (signal) => request('/api/health', { auth: false, signal }),
  modelInfo: (signal) => request('/api/model/info', { auth: false, signal }),
  departments: (signal) => request('/api/departments', { auth: false, signal }),
};

/* ---------------------------------------------------------------- videos */

export function uploadVideo(file, { onProgress, onUploadComplete } = {}) {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open('POST', `${API_BASE}/api/videos/upload`);
    const token = getToken();
    if (token) xhr.setRequestHeader('Authorization', `Bearer ${token}`);

    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable && onProgress) {
        onProgress(Math.round((event.loaded / event.total) * 100));
      }
    };
    xhr.upload.onload = () => {
      if (onUploadComplete) onUploadComplete();
    };
    xhr.onerror = () => reject(new ApiError('Network error while uploading the video.', 0));
    xhr.onabort = () => reject(new ApiError('Upload was cancelled.', 0));
    xhr.onload = () => {
      if (xhr.status === 401 && unauthorizedHandler) unauthorizedHandler();
      let data = null;
      try {
        data = JSON.parse(xhr.responseText);
      } catch {
        data = null;
      }
      if (xhr.status >= 200 && xhr.status < 300 && data) {
        resolve(data);
      } else {
        const detail =
          data && typeof data.detail === 'string'
            ? data.detail
            : `Upload failed with status ${xhr.status}.`;
        reject(new ApiError(detail, xhr.status));
      }
    };

    const form = new FormData();
    form.append('file', file, file.name);
    xhr.send(form);
  });
}

export const videosApi = {
  list: (params, signal) => request(`/api/videos${buildQuery(params)}`, { signal }),
  get: (videoId, signal) => request(`/api/videos/${videoId}`, { signal }),
};

/* -------------------------------------------------------------- analysis */

export const analysisApi = {
  start: (videoId, { force = false } = {}) =>
    request(`/api/analysis/${videoId}${force ? '?force=true' : ''}`, { method: 'POST' }),
  status: (videoId, signal) => request(`/api/analysis/${videoId}/status`, { signal }),
  results: (videoId, signal) => request(`/api/analysis/${videoId}/results`, { signal }),
};

/* ------------------------------------------------------------ detections */

export const detectionsApi = {
  list: (params, signal) => request(`/api/detections${buildQuery(params)}`, { signal }),
  get: (detectionId, signal) => request(`/api/detections/${detectionId}`, { signal }),
};

export const mapApi = {
  detections: (params, signal) => request(`/api/map/detections${buildQuery(params)}`, { signal }),
};

export const dashboardApi = {
  stats: (signal) => request('/api/dashboard/stats', { signal }),
};

/* ---------------------------------------------------------------- issues */

export const issuesApi = {
  list: (params, signal) => request(`/api/issues${buildQuery(params)}`, { signal }),
  get: (issueId, signal) => request(`/api/issues/${issueId}`, { signal }),
  updateStatus: (issueId, issueStatus) =>
    request(`/api/issues/${issueId}/status`, {
      method: 'PUT',
      body: { issue_status: issueStatus },
    }),
  assign: (issueId, departmentId) =>
    request(`/api/issues/${issueId}/assign`, {
      method: 'PUT',
      body: { department_id: Number(departmentId) },
    }),
};

/* ------------------------------------------------------------------- gps */

export const gpsApi = {
  summary: (videoId, signal) => request(`/api/gps/${videoId}`, { signal }),
  upload: ({ videoId, file, videoStartUtc, timeOffsetSeconds = 0 }) => {
    const form = new FormData();
    form.append('video_id', String(videoId));
    form.append('file', file, file.name);
    if (videoStartUtc) form.append('video_start_utc', videoStartUtc);
    form.append('time_offset_seconds', String(timeOffsetSeconds || 0));
    return request('/api/gps/upload', { method: 'POST', body: form });
  },
};

/* --------------------------------------------------------------- reports */

export async function downloadReport(path, fallbackFilename) {
  const token = getToken();
  const headers = {};
  if (token) headers.Authorization = `Bearer ${token}`;

  let response;
  try {
    response = await fetch(`${API_BASE}${path}`, { headers });
  } catch {
    throw new ApiError('Cannot reach the Urban Eye server. Make sure the backend is running.', 0);
  }
  if (response.status === 401) {
    if (unauthorizedHandler) unauthorizedHandler();
  }
  if (!response.ok) {
    throw new ApiError(await parseError(response), response.status);
  }

  const disposition = response.headers.get('content-disposition') || '';
  const match = /filename="?([^";]+)"?/i.exec(disposition);
  const filename = match ? match[1] : fallbackFilename;

  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1500);
  return { filename, size: blob.size };
}

export const reportPaths = {
  detectionsCsv: (params) => `/api/reports/detections.csv${buildQuery(params)}`,
  detectionsJson: (params) => `/api/reports/detections.json${buildQuery(params)}`,
  issuesCsv: (params) => `/api/reports/issues.csv${buildQuery(params)}`,
  issuesJson: (params) => `/api/reports/issues.json${buildQuery(params)}`,
};

/* ------------------------------------------------------------- formatting */

export function formatDateTime(value) {
  if (!value) return '—';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return String(value);
  return date.toLocaleString(undefined, {
    year: 'numeric',
    month: 'short',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  });
}

export function formatDuration(seconds) {
  if (seconds === null || seconds === undefined || Number.isNaN(Number(seconds))) return '—';
  const total = Math.max(0, Number(seconds));
  const minutes = Math.floor(total / 60);
  const rest = total - minutes * 60;
  return `${minutes}:${rest.toFixed(1).padStart(4, '0')}`;
}

export function formatBytes(bytes) {
  if (bytes === null || bytes === undefined) return '—';
  const value = Number(bytes);
  if (value < 1024) return `${value} B`;
  if (value < 1024 * 1024) return `${(value / 1024).toFixed(1)} KB`;
  if (value < 1024 * 1024 * 1024) return `${(value / (1024 * 1024)).toFixed(2)} MB`;
  return `${(value / (1024 * 1024 * 1024)).toFixed(2)} GB`;
}

export function formatPercent(value) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return '—';
  return `${(Number(value) * 100).toFixed(1)}%`;
}

export function formatCoord(value) {
  if (value === null || value === undefined) return '—';
  return Number(value).toFixed(6);
}

export function titleCase(value) {
  if (!value) return '';
  return String(value)
    .replace(/_/g, ' ')
    .replace(/\b\w/g, (letter) => letter.toUpperCase());
}

export function locationStatusLabel(status) {
  if (status === 'gps_exact') return 'GPS exact timestamp';
  if (status === 'gps_interpolated') return 'GPS interpolated';
  if (status === 'unavailable') return 'Location unavailable';
  return status || 'Unknown';
}

export const SEVERITY_ORDER = ['low', 'medium', 'high', 'critical'];
export const ISSUE_STATUSES = ['open', 'assigned', 'in_progress', 'resolved'];

export const SEVERITY_COLORS = {
  low: '#2a9d8f',
  medium: '#e9a23b',
  high: '#e76f51',
  critical: '#c1121f',
};
