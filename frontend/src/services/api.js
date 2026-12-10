const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000';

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
  const response = await fetch(`${API_BASE_URL}${path}`, {
    headers: {
      Accept: 'application/json',
      ...(options.body && !(options.body instanceof FormData)
        ? { 'Content-Type': 'application/json' }
        : {}),
      ...options.headers,
    },
    ...options,
  });

  if (!response.ok) {
    const message = await parseErrorMessage(response, `${fallbackError} (${response.status})`);
    throw new Error(message);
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

export { API_BASE_URL };
