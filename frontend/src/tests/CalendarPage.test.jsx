import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import CalendarPage from '../pages/CalendarPage';
import * as api from '../services/api';

vi.mock('../services/api', async () => {
  const actual = await vi.importActual('../services/api');
  return {
    ...actual,
    fetchStudents: vi.fn(),
    fetchCalendarStatus: vi.fn(),
    fetchCalendarAuthUrl: vi.fn(),
    disconnectCalendar: vi.fn(),
    fetchCalendarAvailability: vi.fn(),
    proposeCalendarSchedule: vi.fn(),
    fetchCalendarProposals: vi.fn(),
    approveCalendarProposal: vi.fn(),
    rejectCalendarProposal: vi.fn(),
    updateStudent: vi.fn(),
  };
});

const STUDENT = {
  id: 1,
  name: 'Aarav Sharma',
  email: 'aarav@example.edu',
  college: 'NIT',
  batch: '2026',
  cgpa: 8.5,
  skills: 'Python, SQL',
  timezone: 'Asia/Kolkata',
};

const PENDING_PROPOSAL = {
  id: 10,
  student_id: 1,
  preparation_task_id: 5,
  approval_id: 2,
  deterministic_event_id: 'cdai123456',
  summary: 'Study: Practice SQL',
  description: 'Review joins',
  start_time: '2026-12-10T13:30:00Z',
  end_time: '2026-12-10T14:30:00Z',
  start_time_local: '2026-12-10T19:00:00+05:30',
  end_time_local: '2026-12-10T20:00:00+05:30',
  timezone: 'Asia/Kolkata',
  status: 'pending_approval',
  google_event_id: null,
  google_event_link: null,
  error_message: null,
  created_at: '2026-12-10T10:00:00Z',
};

function renderCalendarPage(initialRoute = '/calendar') {
  return render(
    <MemoryRouter initialEntries={[initialRoute]}>
      <CalendarPage />
    </MemoryRouter>
  );
}

describe('CalendarPage', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('renders empty state when no students exist', async () => {
    api.fetchStudents.mockResolvedValue([]);
    renderCalendarPage();

    expect(await screen.findByText(/Create a student profile first/i)).toBeInTheDocument();
  });

  it('displays connection status and triggers OAuth connect action', async () => {
    const user = userEvent.setup();
    api.fetchStudents.mockResolvedValue([STUDENT]);
    api.fetchCalendarStatus.mockResolvedValue({
      student_id: 1,
      configured: true,
      connected: false,
      google_email: null,
      token_expiry: null,
      scopes: [],
    });
    api.fetchCalendarProposals.mockResolvedValue([]);
    api.fetchCalendarAuthUrl.mockResolvedValue({
      student_id: 1,
      authorization_url: 'https://accounts.google.com/o/oauth2/auth?state=abc',
    });

    const assignMock = vi.fn();
    Object.defineProperty(window, 'location', {
      value: { assign: assignMock },
      writable: true,
    });

    renderCalendarPage();

    expect(await screen.findByText('Disconnected')).toBeInTheDocument();
    expect(screen.getByText('Configured')).toBeInTheDocument();
    expect(screen.getByText(/No calendar event proposals yet/i)).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: /Connect Google Calendar/i }));

    await waitFor(() => {
      expect(api.fetchCalendarAuthUrl).toHaveBeenCalledWith('1');
      expect(assignMock).toHaveBeenCalledWith('https://accounts.google.com/o/oauth2/auth?state=abc');
    });
  });

  it('retrieves and displays FreeBusy availability without private details', async () => {
    const user = userEvent.setup();
    api.fetchStudents.mockResolvedValue([STUDENT]);
    api.fetchCalendarStatus.mockResolvedValue({
      student_id: 1,
      configured: true,
      connected: true,
      google_email: 'student@gmail.com',
      token_expiry: '2026-12-10T23:00:00Z',
      scopes: ['https://www.googleapis.com/auth/calendar.freebusy'],
    });
    api.fetchCalendarProposals.mockResolvedValue([]);
    api.fetchCalendarAvailability.mockResolvedValue({
      student_id: 1,
      timezone: 'Asia/Kolkata',
      time_min: '2026-12-10T00:00:00Z',
      time_max: '2026-12-24T23:59:59Z',
      busy_intervals: [
        {
          start: '2026-12-10T12:30:00Z',
          end: '2026-12-10T13:30:00Z',
          start_local: '2026-12-10T18:00:00+05:30',
          end_local: '2026-12-10T19:00:00+05:30',
        },
      ],
    });

    renderCalendarPage();
    expect(await screen.findByText('Connected')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: /Check Availability/i }));

    expect(await screen.findByText(/Busy:/i)).toBeInTheDocument();
  });

  it('generates schedule proposals and displays unschedulable tasks', async () => {
    const user = userEvent.setup();
    api.fetchStudents.mockResolvedValue([STUDENT]);
    api.fetchCalendarStatus.mockResolvedValue({
      student_id: 1,
      configured: true,
      connected: true,
      google_email: null,
      token_expiry: '2026-12-10T23:00:00Z',
      scopes: [],
    });
    api.fetchCalendarProposals
      .mockResolvedValueOnce([])
      .mockResolvedValueOnce([PENDING_PROPOSAL]);

    api.proposeCalendarSchedule.mockResolvedValue({
      student_id: 1,
      timezone: 'Asia/Kolkata',
      proposals: [PENDING_PROPOSAL],
      unschedulable_tasks: [
        { task_id: 9, title: 'Expired Task', reason: 'Task due date is in the past.' },
      ],
      skipped_existing_count: 0,
      execution_id: 1,
    });

    renderCalendarPage();
    expect(await screen.findByText('Connected')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: /Generate Schedule Proposals/i }));

    expect(await screen.findByText('Study: Practice SQL')).toBeInTheDocument();
    expect(screen.getByText(/pending approval/i)).toBeInTheDocument();
    expect(screen.getByText(/1 task\(s\) could not be scheduled/i)).toBeInTheDocument();
    expect(screen.getByText(/Expired Task:/i)).toBeInTheDocument();
  });

  it('requires confirmation before approving and displays created Google event link', async () => {
    const user = userEvent.setup();
    api.fetchStudents.mockResolvedValue([STUDENT]);
    api.fetchCalendarStatus.mockResolvedValue({
      student_id: 1,
      configured: true,
      connected: true,
      google_email: null,
      token_expiry: '2026-12-10T23:00:00Z',
      scopes: [],
    });
    const createdProposal = {
      ...PENDING_PROPOSAL,
      status: 'created',
      google_event_id: 'cdai123456',
      google_event_link: 'https://calendar.google.com/event?eid=cdai123456',
    };
    api.fetchCalendarProposals
      .mockResolvedValueOnce([PENDING_PROPOSAL])
      .mockResolvedValueOnce([createdProposal]);

    api.approveCalendarProposal.mockResolvedValue({
      proposal: createdProposal,
      already_created: false,
      recovered: false,
    });

    renderCalendarPage();
    expect(await screen.findByText('Study: Practice SQL')).toBeInTheDocument();

    // First click opens confirmation — must NOT call API yet
    await user.click(screen.getByRole('button', { name: 'Approve' }));
    expect(api.approveCalendarProposal).not.toHaveBeenCalled();

    // Confirm click calls approve endpoint
    await user.click(screen.getByRole('button', { name: /Confirm Create Event/i }));

    await waitFor(() => {
      expect(api.approveCalendarProposal).toHaveBeenCalledWith(10, '1');
    });
    expect(await screen.findByRole('link', { name: /View in Google Calendar/i })).toHaveAttribute(
      'href',
      'https://calendar.google.com/event?eid=cdai123456'
    );
  });

  it('rejects a pending proposal and never shows created state on failure', async () => {
    const user = userEvent.setup();
    api.fetchStudents.mockResolvedValue([STUDENT]);
    api.fetchCalendarStatus.mockResolvedValue({
      student_id: 1,
      configured: true,
      connected: true,
      google_email: null,
      token_expiry: '2026-12-10T23:00:00Z',
      scopes: [],
    });

    const rejectedProposal = { ...PENDING_PROPOSAL, status: 'rejected' };
    api.fetchCalendarProposals
      .mockResolvedValueOnce([PENDING_PROPOSAL])
      .mockResolvedValueOnce([rejectedProposal]);
    api.rejectCalendarProposal.mockResolvedValue({
      proposal: rejectedProposal,
      already_created: false,
      recovered: false,
    });

    renderCalendarPage();
    expect(await screen.findByText('Study: Practice SQL')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Reject' }));

    await waitFor(() => {
      expect(api.rejectCalendarProposal).toHaveBeenCalledWith(10, '1');
    });
    expect(await screen.findByText('rejected')).toBeInTheDocument();
    expect(screen.queryByRole('link', { name: /View in Google Calendar/i })).not.toBeInTheDocument();
  });

  it('shows error banner and no false created state when approval API fails', async () => {
    const user = userEvent.setup();
    api.fetchStudents.mockResolvedValue([STUDENT]);
    api.fetchCalendarStatus.mockResolvedValue({
      student_id: 1,
      configured: true,
      connected: true,
      google_email: null,
      token_expiry: '2026-12-10T23:00:00Z',
      scopes: [],
    });
    const failedProposal = {
      ...PENDING_PROPOSAL,
      status: 'failed',
      error_message: 'Google Calendar API returned HTTP 503.',
    };
    api.fetchCalendarProposals
      .mockResolvedValueOnce([PENDING_PROPOSAL])
      .mockResolvedValueOnce([failedProposal]);
    api.approveCalendarProposal.mockRejectedValue(
      new Error('Google Calendar API returned HTTP 503.')
    );

    renderCalendarPage();
    expect(await screen.findByText('Study: Practice SQL')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Approve' }));
    await user.click(screen.getByRole('button', { name: /Confirm Create Event/i }));

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Google Calendar API returned HTTP 503.'
    );
    expect(screen.queryByRole('link', { name: /View in Google Calendar/i })).not.toBeInTheDocument();
  });
});
