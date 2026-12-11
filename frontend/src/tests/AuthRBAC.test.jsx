import { act, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { AppRoutes } from '../App';
import { AuthContext, AuthProvider, useAuth } from '../context/AuthContext';
import AdminDashboardPage from '../pages/AdminDashboardPage';
import DashboardPage from '../pages/DashboardPage';
import LoginPage from '../pages/LoginPage';
import RecruitmentPage from '../pages/RecruitmentPage';
import * as api from '../services/api';

const USER_WITH_STUDENT = {
  id: 10,
  email: 'aarav@example.edu',
  full_name: 'Aarav Sharma',
  avatar_url: null,
  role: 'USER',
  is_active: true,
  student: {
    id: 5,
    name: 'Aarav Sharma',
    email: 'aarav@example.edu',
    college: 'NIT',
    batch: '2026',
    cgpa: 8.6,
    timezone: 'Asia/Kolkata',
  },
};

const UNLINKED_USER = {
  id: 11,
  email: 'newcomer@example.edu',
  full_name: 'New Student',
  avatar_url: null,
  role: 'USER',
  is_active: true,
  student: null,
};

const ADMIN_USER = {
  id: 1,
  email: '2315049@nec.edu.in',
  full_name: 'Placement Admin',
  avatar_url: null,
  role: 'ADMIN',
  is_active: true,
  student: null,
};

const HEALTH_OK = {
  loading: false,
  connected: true,
  data: { status: 'ok', database: 'connected', gemini_configured: true },
  error: null,
};

function AuthProbe() {
  const auth = useAuth();
  return (
    <div>
      <span data-testid="auth-loading">{String(auth.loading)}</span>
      <span data-testid="auth-authenticated">{String(auth.isAuthenticated)}</span>
      <span data-testid="auth-email">{auth.user?.email || 'none'}</span>
      <span data-testid="auth-role">{auth.user?.role || 'none'}</span>
      <span data-testid="auth-error">{auth.authError || 'none'}</span>
      <button type="button" onClick={() => auth.loginWithGoogle('mock-cred')}>
        Trigger Login
      </button>
      <button type="button" onClick={() => auth.logout()}>
        Trigger Logout
      </button>
    </div>
  );
}

describe('AuthContext & CSRF forwarding', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    document.cookie = 'cdai_csrf=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/';
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('restores existing session on startup when /api/auth/me succeeds', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
      new Response(JSON.stringify(USER_WITH_STUDENT), { status: 200 })
    );

    render(
      <AuthProvider>
        <AuthProbe />
      </AuthProvider>
    );

    await waitFor(() => {
      expect(screen.getByTestId('auth-loading')).toHaveTextContent('false');
    });
    expect(screen.getByTestId('auth-authenticated')).toHaveTextContent('true');
    expect(screen.getByTestId('auth-email')).toHaveTextContent('aarav@example.edu');
    expect(screen.getByTestId('auth-role')).toHaveTextContent('USER');
  });

  it('treats 401 from /api/auth/me as unauthenticated and preserves error on network failure', async () => {
    const fetchMock = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(new Response(JSON.stringify({ detail: 'Authentication required.' }), { status: 401 }));

    const { unmount } = render(
      <AuthProvider>
        <AuthProbe />
      </AuthProvider>
    );

    await waitFor(() => {
      expect(screen.getByTestId('auth-loading')).toHaveTextContent('false');
    });
    expect(screen.getByTestId('auth-authenticated')).toHaveTextContent('false');
    expect(screen.getByTestId('auth-error')).toHaveTextContent('none');
    unmount();

    fetchMock.mockRejectedValueOnce(new Error('Network offline'));
    render(
      <AuthProvider>
        <AuthProbe />
      </AuthProvider>
    );

    await waitFor(() => {
      expect(screen.getByTestId('auth-loading')).toHaveTextContent('false');
    });
    expect(screen.getByTestId('auth-error')).toHaveTextContent('Network offline');
  });

  it('forwards credentials: include and X-CSRF-Token cookie on state-changing logout request', async () => {
    const user = userEvent.setup();
    document.cookie = 'cdai_csrf=csrf-secret-xyz; path=/';

    const fetchMock = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(new Response(JSON.stringify(USER_WITH_STUDENT), { status: 200 }))
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ message: 'Logged out successfully.' }), { status: 200 })
      );

    render(
      <AuthProvider>
        <AuthProbe />
      </AuthProvider>
    );

    await waitFor(() => {
      expect(screen.getByTestId('auth-authenticated')).toHaveTextContent('true');
    });

    await user.click(screen.getByRole('button', { name: 'Trigger Logout' }));

    await waitFor(() => {
      expect(screen.getByTestId('auth-authenticated')).toHaveTextContent('false');
    });

    const [, logoutInit] = fetchMock.mock.calls[1];
    expect(logoutInit.credentials).toBe('include');
    expect(logoutInit.method).toBe('POST');
    expect(logoutInit.headers['X-CSRF-Token']).toBe('csrf-secret-xyz');
  });
});

describe('Protected routes, LoginPage, and Role-based Navigation', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    delete window.google;
  });

  it('redirects unauthenticated users to /login', async () => {
    vi.spyOn(api, 'fetchCurrentUser').mockRejectedValue(
      Object.assign(new Error('Authentication required.'), { status: 401 })
    );

    render(
      <MemoryRouter initialEntries={['/']}>
        <AuthProvider>
          <AppRoutes healthState={HEALTH_OK} onRefreshHealth={vi.fn()} />
        </AuthProvider>
      </MemoryRouter>
    );

    expect(await screen.findByRole('heading', { name: 'CampusDrive AI' })).toBeInTheDocument();
    expect(screen.getByText(/Verified Google accounts are registered automatically/i)).toBeInTheDocument();
  });

  it('renders LoginPage loading and error states during Google Sign-In', async () => {
    let capturedCallback;
    window.google = {
      accounts: {
        id: {
          initialize: vi.fn((opts) => {
            capturedCallback = opts.callback;
          }),
          renderButton: vi.fn(),
        },
      },
    };

    let resolveLogin;
    const loginMock = vi
      .fn()
      .mockRejectedValueOnce(new Error('Google account email is not verified.'))
      .mockImplementationOnce(
        () =>
          new Promise((resolve) => {
            resolveLogin = resolve;
          })
      );

    render(
      <MemoryRouter initialEntries={['/login']}>
        <AuthContext.Provider
          value={{
            user: null,
            loading: false,
            isAuthenticated: false,
            loginWithGoogle: loginMock,
            logout: vi.fn(),
            refreshUser: vi.fn(),
          }}
        >
          <LoginPage googleClientId="test-google-client-id.apps.googleusercontent.com" />
        </AuthContext.Provider>
      </MemoryRouter>
    );

    // Cancelled sign-in (missing credential)
    await act(async () => {
      await capturedCallback({});
    });
    expect(screen.getByRole('alert')).toHaveTextContent(/cancelled/i);

    // Backend rejection
    await act(async () => {
      await capturedCallback({ credential: 'bad-token' });
    });
    expect(screen.getByRole('alert')).toHaveTextContent('Google account email is not verified.');

    // Loading state + successful sign-in
    let pending;
    act(() => {
      pending = capturedCallback({ credential: 'good-admin-token' });
    });
    expect(await screen.findByText('Signing in with Google...')).toBeInTheDocument();
    await act(async () => {
      resolveLogin({ user: ADMIN_USER });
      await pending;
    });
    expect(loginMock).toHaveBeenCalledWith('good-admin-token');
  });

  it('supports email/password Sign In and Create Account tabs on LoginPage', async () => {
    const user = userEvent.setup();
    const loginPasswordMock = vi.fn().mockResolvedValue({ user: USER_WITH_STUDENT });
    const registerPasswordMock = vi.fn().mockResolvedValue({ user: UNLINKED_USER });

    render(
      <MemoryRouter initialEntries={['/login']}>
        <AuthContext.Provider
          value={{
            user: null,
            loading: false,
            isAuthenticated: false,
            loginWithGoogle: vi.fn(),
            loginWithPassword: loginPasswordMock,
            registerWithPassword: registerPasswordMock,
            logout: vi.fn(),
            refreshUser: vi.fn(),
          }}
        >
          <LoginPage googleClientId="test-client-id" />
        </AuthContext.Provider>
      </MemoryRouter>
    );

    // Sign In tab
    await user.type(screen.getByLabelText('Email Address'), 'aarav@example.edu');
    await user.type(screen.getByLabelText('Password'), 'SecretPass123');
    await user.click(screen.getByRole('button', { name: 'Sign In' }));

    await waitFor(() => {
      expect(loginPasswordMock).toHaveBeenCalledWith({
        email: 'aarav@example.edu',
        password: 'SecretPass123',
      });
    });

    // Switch to Create Account tab
    await user.click(screen.getByRole('tab', { name: 'Create Account' }));
    await user.type(screen.getByLabelText('Full Name'), 'Priya Verma');
    await user.clear(screen.getByLabelText('Email Address'));
    await user.type(screen.getByLabelText('Email Address'), 'priya@example.edu');
    await user.type(screen.getByLabelText('Password'), 'Password123');
    await user.type(screen.getByLabelText('Confirm Password'), 'Mismatch123');
    await user.click(screen.getByRole('button', { name: 'Create Account' }));

    expect(screen.getByRole('alert')).toHaveTextContent('Passwords do not match.');
    expect(registerPasswordMock).not.toHaveBeenCalled();

    await user.clear(screen.getByLabelText('Confirm Password'));
    await user.type(screen.getByLabelText('Confirm Password'), 'Password123');
    await user.click(screen.getByRole('button', { name: 'Create Account' }));

    await waitFor(() => {
      expect(registerPasswordMock).toHaveBeenCalledWith({
        fullName: 'Priya Verma',
        email: 'priya@example.edu',
        password: 'Password123',
      });
    });
  });

  it('blocks USER from /admin route and hides Admin navigation & PDF upload for USER', async () => {
    vi.spyOn(api, 'fetchCurrentUser').mockResolvedValue(USER_WITH_STUDENT);
    vi.spyOn(api, 'fetchDashboardSummary').mockResolvedValue({
      total_opportunities: 1,
      eligible_opportunities: 1,
      upcoming_deadlines_count: 1,
      pending_preparation_tasks: 0,
      upcoming_deadlines: [],
      recent_executions: [],
    });
    vi.spyOn(api, 'fetchCalendarStatus').mockResolvedValue({ configured: true, connected: false });
    vi.spyOn(api, 'fetchCalendarProposals').mockResolvedValue([]);
    vi.spyOn(api, 'fetchPriorityRecommendations').mockResolvedValue({
      student_id: 5,
      top_recommendation: null,
      items: [],
    });

    render(
      <MemoryRouter initialEntries={['/admin']}>
        <AuthProvider>
          <AppRoutes healthState={HEALTH_OK} onRefreshHealth={vi.fn()} />
        </AuthProvider>
      </MemoryRouter>
    );

    // Redirected away from /admin to / (Dashboard)
    expect(await screen.findByRole('heading', { name: 'Dashboard' })).toBeInTheDocument();
    expect(screen.queryByText('Admin Dashboard')).not.toBeInTheDocument();
    expect(screen.getByText('Aarav Sharma')).toBeInTheDocument();
    expect(screen.getByText('USER')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Sign out/i })).toBeInTheDocument();
  });

  it('allows ADMIN to access /admin and renders AdminDashboardPage overview and user table', async () => {
    vi.spyOn(api, 'fetchAdminOverview').mockResolvedValue({
      total_users: 4,
      active_users: 4,
      total_students: 3,
      linked_students: 2,
      unlinked_students: 1,
      total_recruitments: 5,
      total_applications: 6,
      eligible_applications: 4,
      total_preparation_tasks: 12,
    });
    vi.spyOn(api, 'fetchAdminUsers').mockResolvedValue({
      total: 2,
      limit: 20,
      offset: 0,
      items: [
        {
          id: 1,
          email: '2315049@nec.edu.in',
          full_name: 'Placement Admin',
          role: 'ADMIN',
          is_active: true,
          created_at: '2026-12-01T00:00:00Z',
          last_login_at: '2026-12-11T00:00:00Z',
          student_id: null,
        },
        {
          id: 10,
          email: 'aarav@example.edu',
          full_name: 'Aarav Sharma',
          role: 'USER',
          is_active: true,
          created_at: '2026-12-02T00:00:00Z',
          last_login_at: '2026-12-11T00:00:00Z',
          student_id: 5,
        },
      ],
    });

    render(
      <MemoryRouter initialEntries={['/admin']}>
        <AuthContext.Provider
          value={{
            user: ADMIN_USER,
            loading: false,
            isAuthenticated: true,
            loginWithGoogle: vi.fn(),
            logout: vi.fn(),
            refreshUser: vi.fn(),
          }}
        >
          <AdminDashboardPage />
        </AuthContext.Provider>
      </MemoryRouter>
    );

    expect(await screen.findByText('4')).toBeInTheDocument();
    expect(screen.getByText('2 linked · 1 unlinked')).toBeInTheDocument();
    expect(screen.getByText('Placement Admin')).toBeInTheDocument();
    expect(screen.getByText('Student #5')).toBeInTheDocument();
  });
});

describe('USER student isolation and unlinked onboarding states', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it('shows unlinked USER onboarding state on DashboardPage and RecruitmentPage without calling fetchStudents or priority API', async () => {
    const fetchStudentsSpy = vi.spyOn(api, 'fetchStudents');
    const fetchPrioritySpy = vi.spyOn(api, 'fetchPriorityRecommendations');
    vi.spyOn(api, 'fetchDashboardSummary').mockResolvedValue({
      total_opportunities: 1,
      eligible_opportunities: 0,
      upcoming_deadlines_count: 1,
      pending_preparation_tasks: 0,
      upcoming_deadlines: [],
      recent_executions: [],
    });
    vi.spyOn(api, 'fetchRecruitments').mockResolvedValue([]);

    render(
      <MemoryRouter>
        <AuthContext.Provider
          value={{
            user: UNLINKED_USER,
            loading: false,
            isAuthenticated: true,
            loginWithGoogle: vi.fn(),
            logout: vi.fn(),
            refreshUser: vi.fn(),
          }}
        >
          <DashboardPage healthState={HEALTH_OK} />
          <RecruitmentPage />
        </AuthContext.Provider>
      </MemoryRouter>
    );

    expect(await screen.findByText('No student profile configured')).toBeInTheDocument();
    expect(
      screen.getByText(/Link or create your student profile to view personalized priority recommendations/i)
    ).toBeInTheDocument();
    expect(screen.queryByText(/Upload Recruitment Notification PDF/i)).not.toBeInTheDocument();
    expect(fetchStudentsSpy).not.toHaveBeenCalled();
    expect(fetchPrioritySpy).not.toHaveBeenCalled();
  });

  it('scopes RecruitmentPage to USER linked student without student selector or upload dropzone', async () => {
    const fetchStudentsSpy = vi.spyOn(api, 'fetchStudents');
    const fetchPrioritySpy = vi.spyOn(api, 'fetchPriorityRecommendations').mockResolvedValue({
      student_id: 5,
      top_recommendation: null,
      items: [],
    });
    vi.spyOn(api, 'fetchRecruitments').mockResolvedValue([
      {
        id: 101,
        company_name: 'Acme Tech',
        role: 'SDE',
        eligible_batch: '2026',
        minimum_cgpa: 7.5,
        location: 'Bengaluru',
        application_deadline: null,
      },
    ]);
    vi.spyOn(api, 'fetchRecruitmentById').mockResolvedValue({
      id: 101,
      company_name: 'Acme Tech',
      role: 'SDE',
      required_skills: ['Python'],
    });

    render(
      <MemoryRouter>
        <AuthContext.Provider
          value={{
            user: USER_WITH_STUDENT,
            loading: false,
            isAuthenticated: true,
            loginWithGoogle: vi.fn(),
            logout: vi.fn(),
            refreshUser: vi.fn(),
          }}
        >
          <RecruitmentPage />
        </AuthContext.Provider>
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(fetchPrioritySpy).toHaveBeenCalledWith('5', expect.any(AbortSignal));
    });
    expect(fetchStudentsSpy).not.toHaveBeenCalled();
    expect(screen.queryByLabelText('Select student for priority')).not.toBeInTheDocument();
    expect(screen.queryByText(/Upload Recruitment Notification PDF/i)).not.toBeInTheDocument();
  });
});
