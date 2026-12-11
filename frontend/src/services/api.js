const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000';
const CSRF_COOKIE_NAME = 'cdai_csrf';

export function getCsrfToken() {
  if (typeof document === 'undefined' || !document.cookie) {
    return '';
  }
  const cookies = document.cookie.split(';');
  for (const raw of cookies) {
    const [name, ...rest] = raw.trim().split('=');
    if (name === CSRF_COOKIE_NAME) {
      return decodeURIComponent(rest.join('='));
    }
  }
  return '';
}

async function parseErrorMessage(response, fallbackMessage) {
  try {
    const body = await response.json();
    if (typeof body?.detail === 'string') {
      return body.detail;
    }
    if (Array.isArray(body?.detail) && body.detail.length > 0) {
      return body.detail.map((item) => item.msg || JSON.stringify(item)).join('; ');
    }
  } catch {
    // Ignore non-JSON error bodies
  }
  return fallbackMessage;
}

async function requestJson(path, options = {}, fallbackError = 'Request failed') {
  const method = (options.method || 'GET').toUpperCase();
  const isMutating = !['GET', 'HEAD', 'OPTIONS'].includes(method);
  const csrfToken = isMutating ? getCsrfToken() : '';

  const response = await fetch(`${API_BASE_URL}${path}`, {
    credentials: 'include',
    headers: {
      Accept: 'application/json',
      ...(options.body && !(options.body instanceof FormData)
        ? { 'Content-Type': 'application/json' }
        : {}),
      ...(csrfToken ? { 'X-CSRF-Token': csrfToken } : {}),
      ...options.headers,
    },
    ...options,
  });

  if (!response.ok) {
    const message = await parseErrorMessage(response, `${fallbackError} (${response.status})`);
    const err = new Error(message);
    err.status = response.status;
    throw err;
  }

  return response.json();
}

export function fetchApiHealth(signal) {
  return requestJson('/api/health', { method: 'GET', signal }, 'Health check failed');
}

export function fetchRecruitments(signal) {
  return requestJson(
    '/api/recruitments',
    { method: 'GET', signal },
    'Failed to load recruitment opportunities'
  );
}

export function fetchRecruitmentById(recruitmentId, signal) {
  return requestJson(
    `/api/recruitments/${recruitmentId}`,
    { method: 'GET', signal },
    'Failed to load recruitment details'
  );
}

export function uploadRecruitmentPdf(file) {
  const formData = new FormData();
  formData.append('file', file);
  return requestJson(
    '/api/recruitments/upload',
    { method: 'POST', body: formData },
    'PDF upload failed'
  );
}

export function fetchStudents(signal) {
  return requestJson('/api/students', { method: 'GET', signal }, 'Failed to load students');
}

export function createStudent(payload) {
  return requestJson(
    '/api/students',
    { method: 'POST', body: JSON.stringify(payload) },
    'Failed to create student profile'
  );
}

export function updateStudent(studentId, payload) {
  return requestJson(
    `/api/students/${studentId}`,
    { method: 'PUT', body: JSON.stringify(payload) },
    'Failed to update student profile'
  );
}

export function fetchMyStudentProfile(signal) {
  return requestJson(
    '/api/students/me',
    { method: 'GET', signal },
    'Failed to load your student profile'
  );
}

export function createMyStudentProfile(data) {
  return requestJson(
    '/api/students/me',
    { method: 'POST', body: JSON.stringify(data) },
    'Failed to create student profile'
  );
}

export function updateMyStudentProfile(data) {
  return requestJson(
    '/api/students/me',
    { method: 'PUT', body: JSON.stringify(data) },
    'Failed to update student profile'
  );
}

export function fetchTasks(signal) {
  return requestJson('/api/tasks', { method: 'GET', signal }, 'Failed to load preparation tasks');
}

export function updateTaskStatus(taskId, status) {
  return requestJson(
    `/api/tasks/${taskId}`,
    { method: 'PATCH', body: JSON.stringify({ status }) },
    'Failed to update task status'
  );
}

export function runAgentWorkflow(studentId, recruitmentId) {
  return requestJson(
    '/api/agent/run',
    {
      method: 'POST',
      body: JSON.stringify({
        student_id: Number(studentId),
        recruitment_id: Number(recruitmentId),
      }),
    },
    'Agent workflow failed'
  );
}

export function fetchAgentExecutions(signal) {
  return requestJson(
    '/api/agent/executions',
    { method: 'GET', signal },
    'Failed to load agent executions'
  );
}

export function fetchApprovals(signal) {
  return requestJson(
    '/api/agent/approvals',
    { method: 'GET', signal },
    'Failed to load approval requests'
  );
}

export function decideApproval(approvalId, status) {
  return requestJson(
    `/api/agent/approvals/${approvalId}/decision`,
    { method: 'POST', body: JSON.stringify({ status }) },
    'Failed to record approval decision'
  );
}

export function fetchDashboardSummary(signal) {
  return requestJson(
    '/api/dashboard/summary',
    { method: 'GET', signal },
    'Failed to load dashboard summary'
  );
}

export function fetchCalendarStatus(studentId, signal) {
  return requestJson(
    `/api/calendar/status?student_id=${encodeURIComponent(studentId)}`,
    { method: 'GET', signal },
    'Failed to load Google Calendar connection status'
  );
}

export function fetchCalendarAuthUrl(studentId) {
  return requestJson(
    `/api/calendar/auth/url?student_id=${encodeURIComponent(studentId)}`,
    { method: 'GET' },
    'Failed to generate Google authorization URL'
  );
}

export function disconnectCalendar(studentId) {
  return requestJson(
    `/api/calendar/auth/disconnect?student_id=${encodeURIComponent(studentId)}`,
    { method: 'POST' },
    'Failed to disconnect Google Calendar'
  );
}

export function fetchCalendarAvailability(studentId, timeMin, timeMax, signal) {
  const params = new URLSearchParams({ student_id: String(studentId) });
  if (timeMin) params.set('time_min', timeMin);
  if (timeMax) params.set('time_max', timeMax);
  return requestJson(
    `/api/calendar/availability?${params.toString()}`,
    { method: 'GET', signal },
    'Failed to fetch Google Calendar availability'
  );
}

export function proposeCalendarSchedule(payload) {
  return requestJson(
    '/api/calendar/propose',
    { method: 'POST', body: JSON.stringify(payload) },
    'Failed to generate calendar schedule proposals'
  );
}

export function fetchCalendarProposals(studentId, signal) {
  return requestJson(
    `/api/calendar/proposals?student_id=${encodeURIComponent(studentId)}`,
    { method: 'GET', signal },
    'Failed to load calendar event proposals'
  );
}

export function approveCalendarProposal(proposalId, studentId) {
  return requestJson(
    `/api/calendar/proposals/${proposalId}/approve`,
    { method: 'POST', body: JSON.stringify({ student_id: Number(studentId) }) },
    'Failed to approve calendar proposal'
  );
}

export function rejectCalendarProposal(proposalId, studentId) {
  return requestJson(
    `/api/calendar/proposals/${proposalId}/reject`,
    { method: 'POST', body: JSON.stringify({ student_id: Number(studentId) }) },
    'Failed to reject calendar proposal'
  );
}

export function fetchPriorityRecommendations(studentId, signal) {
  return requestJson(
    `/api/priority/recommendations?student_id=${encodeURIComponent(studentId)}`,
    { method: 'GET', signal },
    'Failed to load priority recommendations'
  );
}

export function loginWithGoogle(credential) {
  return requestJson(
    '/api/auth/google',
    { method: 'POST', body: JSON.stringify({ credential }) },
    'Google sign-in failed'
  );
}

export function registerWithPassword(payload) {
  return requestJson(
    '/api/auth/register',
    { method: 'POST', body: JSON.stringify(payload) },
    'Registration failed'
  );
}

export function loginWithPassword(payload) {
  return requestJson(
    '/api/auth/login',
    { method: 'POST', body: JSON.stringify(payload) },
    'Sign in failed'
  );
}

export function fetchCurrentUser(signal) {
  return requestJson('/api/auth/me', { method: 'GET', signal }, 'Failed to fetch current user');
}

export function logoutUser() {
  return requestJson('/api/auth/logout', { method: 'POST' }, 'Failed to sign out');
}

export function fetchAdminOverview(signal) {
  return requestJson(
    '/api/admin/overview',
    { method: 'GET', signal },
    'Failed to load admin overview'
  );
}

export function fetchAdminUsers(limit = 50, offset = 0, signal) {
  return requestJson(
    `/api/admin/users?limit=${encodeURIComponent(limit)}&offset=${encodeURIComponent(offset)}`,
    { method: 'GET', signal },
    'Failed to load users'
  );
}

export { API_BASE_URL };
