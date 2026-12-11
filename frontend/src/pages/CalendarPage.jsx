import { useCallback, useEffect, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import {
  AlertCircle,
  Calendar,
  CheckCircle2,
  Clock,
  ExternalLink,
  Link2,
  Loader2,
  RefreshCw,
  ShieldCheck,
  Unlink,
} from 'lucide-react';
import EmptyState from '../components/EmptyState';
import PageHeader from '../components/PageHeader';
import { useAuth } from '../context/AuthContext';
import {
  approveCalendarProposal,
  disconnectCalendar,
  fetchCalendarAuthUrl,
  fetchCalendarAvailability,
  fetchCalendarProposals,
  fetchCalendarStatus,
  fetchStudents,
  proposeCalendarSchedule,
  rejectCalendarProposal,
  updateStudent,
} from '../services/api';

const COMMON_TIMEZONES = [
  'UTC',
  'Asia/Kolkata',
  'America/New_York',
  'America/Chicago',
  'America/Los_Angeles',
  'Europe/London',
  'Europe/Berlin',
  'Asia/Singapore',
];

const PROPOSAL_BADGE = {
  pending_approval: 'bg-amber-50 text-amber-700 border-amber-200',
  created: 'bg-emerald-50 text-emerald-700 border-emerald-200',
  rejected: 'bg-slate-100 text-slate-600 border-slate-200',
  failed: 'bg-rose-50 text-rose-700 border-rose-200',
};

const AUTH_ERROR_MESSAGES = {
  access_denied: 'Google Calendar authorization was cancelled.',
  invalid_request: 'Invalid OAuth callback request.',
  invalid_state: 'OAuth state expired or was invalid. Please try connecting again.',
  not_configured: 'Google Calendar OAuth is not configured on the server.',
  oauth_failed: 'Failed to complete Google Calendar authorization.',
  oauth_error: 'Google Calendar authorization failed.',
};

function formatDateTime(value) {
  if (!value) return 'Not specified';
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return String(value);
  return d.toLocaleString(undefined, {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
}

function defaultDateRange() {
  const start = new Date();
  const end = new Date(start.getTime() + 14 * 86400 * 1000);
  return {
    startDate: start.toISOString().slice(0, 10),
    endDate: end.toISOString().slice(0, 10),
  };
}

export default function CalendarPage() {
  const auth = useAuth();
  const isAuthManaged = auth !== undefined;
  const linkedStudent = auth?.user?.student || null;

  const [searchParams, setSearchParams] = useSearchParams();
  const initialRange = defaultDateRange();

  const [students, setStudents] = useState([]);
  const [selectedStudentId, setSelectedStudentId] = useState('');
  const [calendarStatus, setCalendarStatus] = useState(null);
  const [proposals, setProposals] = useState([]);
  const [unschedulable, setUnschedulable] = useState([]);
  const [availability, setAvailability] = useState(null);

  const [timezoneValue, setTimezoneValue] = useState('UTC');
  const [prefs, setPrefs] = useState({
    study_start_hour: 18,
    study_end_hour: 21,
    session_duration_minutes: 60,
    lookahead_days: 14,
  });
  const [dateRange, setDateRange] = useState(initialRange);

  const [loading, setLoading] = useState(true);
  const [connecting, setConnecting] = useState(false);
  const [confirmDisconnect, setConfirmDisconnect] = useState(false);
  const [disconnecting, setDisconnecting] = useState(false);
  const [savingTimezone, setSavingTimezone] = useState(false);
  const [checkingAvailability, setCheckingAvailability] = useState(false);
  const [proposing, setProposing] = useState(false);
  const [confirmApproveId, setConfirmApproveId] = useState(null);
  const [actionProposalId, setActionProposalId] = useState(null);

  const [error, setError] = useState(null);
  const [success, setSuccess] = useState(null);

  // Handle OAuth callback query params safely
  useEffect(() => {
    const authStatus = searchParams.get('calendar_auth');
    if (!authStatus) return;

    if (authStatus === 'success') {
      setSuccess('Google Calendar connected successfully.');
      setError(null);
    } else if (authStatus === 'error') {
      const reason = searchParams.get('reason') || 'oauth_failed';
      setError(AUTH_ERROR_MESSAGES[reason] || AUTH_ERROR_MESSAGES.oauth_failed);
      setSuccess(null);
    }

    const next = new URLSearchParams(searchParams);
    next.delete('calendar_auth');
    next.delete('reason');
    setSearchParams(next, { replace: true });
  }, [searchParams, setSearchParams]);

  const loadStudentCalendarData = useCallback(async (studentId, signal) => {
    if (!studentId) return;
    const [statusData, proposalList] = await Promise.all([
      fetchCalendarStatus(studentId, signal),
      fetchCalendarProposals(studentId, signal),
    ]);
    setCalendarStatus(statusData);
    setProposals(proposalList);
  }, []);

  const loadInitial = useCallback(async (signal) => {
    setLoading(true);
    setError(null);
    try {
      if (isAuthManaged) {
        if (!linkedStudent) {
          setStudents([]);
          setSelectedStudentId('');
          setCalendarStatus(null);
          setProposals([]);
          return;
        }
        setStudents([linkedStudent]);
        setSelectedStudentId(String(linkedStudent.id));
        setTimezoneValue(linkedStudent.timezone || 'UTC');
        await loadStudentCalendarData(linkedStudent.id, signal);
        return;
      }

      const studentList = await fetchStudents(signal);
      setStudents(studentList);
      if (studentList.length > 0) {
        const first = studentList[0];
        setSelectedStudentId(String(first.id));
        setTimezoneValue(first.timezone || 'UTC');
        await loadStudentCalendarData(first.id, signal);
      }
    } catch (err) {
      if (err.name === 'AbortError') return;
      setError(err.message || 'Failed to load calendar workspace.');
    } finally {
      setLoading(false);
    }
  }, [isAuthManaged, linkedStudent, loadStudentCalendarData]);

  useEffect(() => {
    const controller = new AbortController();
    loadInitial(controller.signal);
    return () => controller.abort();
  }, [loadInitial]);

  const handleStudentChange = async (nextId) => {
    setSelectedStudentId(nextId);
    setAvailability(null);
    setUnschedulable([]);
    setConfirmDisconnect(false);
    setConfirmApproveId(null);
    setError(null);
    setSuccess(null);

    const matched = students.find((s) => String(s.id) === String(nextId));
    setTimezoneValue(matched?.timezone || 'UTC');

    if (nextId) {
      try {
        await loadStudentCalendarData(nextId);
      } catch (err) {
        setError(err.message || 'Failed to load calendar data for student.');
      }
    }
  };

  const handleConnect = async () => {
    if (!selectedStudentId) return;
    setError(null);
    setSuccess(null);
    setConnecting(true);
    try {
      const data = await fetchCalendarAuthUrl(selectedStudentId);
      window.location.assign(data.authorization_url);
    } catch (err) {
      setError(err.message || 'Unable to start Google Calendar authorization.');
      setConnecting(false);
    }
  };

  const handleDisconnect = async () => {
    if (!selectedStudentId) return;
    setError(null);
    setSuccess(null);
    setDisconnecting(true);
    try {
      await disconnectCalendar(selectedStudentId);
      setConfirmDisconnect(false);
      setAvailability(null);
      setSuccess('Google Calendar disconnected.');
      await loadStudentCalendarData(selectedStudentId);
    } catch (err) {
      setError(err.message || 'Failed to disconnect Google Calendar.');
    } finally {
      setDisconnecting(false);
    }
  };

  const handleSaveTimezone = async () => {
    if (!selectedStudentId) return;
    setError(null);
    setSuccess(null);
    setSavingTimezone(true);
    try {
      const updated = await updateStudent(selectedStudentId, { timezone: timezoneValue });
      setStudents((prev) => prev.map((s) => (s.id === updated.id ? updated : s)));
      setSuccess(`Student timezone updated to ${updated.timezone}.`);
    } catch (err) {
      setError(err.message || 'Failed to update timezone.');
    } finally {
      setSavingTimezone(false);
    }
  };

  const handleCheckAvailability = async (event) => {
    event.preventDefault();
    if (!selectedStudentId) return;
    setError(null);

    if (!dateRange.startDate || !dateRange.endDate || dateRange.startDate >= dateRange.endDate) {
      setError('End date must be after start date.');
      return;
    }

    setCheckingAvailability(true);
    try {
      const timeMin = `${dateRange.startDate}T00:00:00Z`;
      const timeMax = `${dateRange.endDate}T23:59:59Z`;
      const data = await fetchCalendarAvailability(selectedStudentId, timeMin, timeMax);
      setAvailability(data);
    } catch (err) {
      setError(err.message || 'Failed to fetch availability.');
    } finally {
      setCheckingAvailability(false);
    }
  };

  const handleProposeSchedule = async (event) => {
    event.preventDefault();
    if (!selectedStudentId || proposing) return;
    setError(null);
    setSuccess(null);

    const startH = Number(prefs.study_start_hour);
    const endH = Number(prefs.study_end_hour);
    const duration = Number(prefs.session_duration_minutes);
    const lookahead = Number(prefs.lookahead_days);

    if (Number.isNaN(startH) || Number.isNaN(endH) || startH < 0 || endH > 24 || startH >= endH) {
      setError('Study start hour must be less than study end hour (0–24).');
      return;
    }
    if (Number.isNaN(duration) || duration < 15 || duration > 240) {
      setError('Session duration must be between 15 and 240 minutes.');
      return;
    }

    setProposing(true);
    try {
      const result = await proposeCalendarSchedule({
        student_id: Number(selectedStudentId),
        study_start_hour: startH,
        study_end_hour: endH,
        session_duration_minutes: duration,
        lookahead_days: lookahead,
      });
      setUnschedulable(result.unschedulable_tasks || []);
      setSuccess(
        `Generated ${result.proposals.length} proposal(s) awaiting approval` +
          (result.skipped_existing_count > 0
            ? ` (${result.skipped_existing_count} already proposed).`
            : '.')
      );
      await loadStudentCalendarData(selectedStudentId);
    } catch (err) {
      setError(err.message || 'Failed to generate schedule proposals.');
    } finally {
      setProposing(false);
    }
  };

  const handleApprove = async (proposalId) => {
    if (!selectedStudentId || actionProposalId) return;
    setError(null);
    setSuccess(null);
    setActionProposalId(proposalId);
    try {
      const res = await approveCalendarProposal(proposalId, selectedStudentId);
      setConfirmApproveId(null);
      if (res.proposal?.status === 'created') {
        setSuccess(
          res.already_created
            ? 'Calendar event was already created.'
            : res.recovered
              ? 'Recovered existing Google Calendar event.'
              : 'Google Calendar event created successfully.'
        );
      }
      await loadStudentCalendarData(selectedStudentId);
    } catch (err) {
      setError(err.message || 'Failed to create Google Calendar event.');
      await loadStudentCalendarData(selectedStudentId);
    } finally {
      setActionProposalId(null);
    }
  };

  const handleReject = async (proposalId) => {
    if (!selectedStudentId || actionProposalId) return;
    setError(null);
    setSuccess(null);
    setActionProposalId(proposalId);
    try {
      await rejectCalendarProposal(proposalId, selectedStudentId);
      setConfirmApproveId(null);
      setSuccess('Calendar event proposal rejected.');
      await loadStudentCalendarData(selectedStudentId);
    } catch (err) {
      setError(err.message || 'Failed to reject calendar proposal.');
    } finally {
      setActionProposalId(null);
    }
  };

  return (
    <div>
      <PageHeader
        title="Google Calendar Sync"
        subtitle="Connect Google Calendar, check FreeBusy availability, propose study slots, and approve event creation."
        rightContent={
          selectedStudentId && (
            <button
              type="button"
              onClick={() => loadStudentCalendarData(selectedStudentId)}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              Refresh
            </button>
          )
        }
      />

      {error && (
        <div
          role="alert"
          className="mb-6 flex items-start gap-3 rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-800"
        >
          <AlertCircle className="mt-0.5 h-5 w-5 shrink-0 text-rose-600" />
          <p>{error}</p>
        </div>
      )}

      {success && (
        <div
          role="status"
          className="mb-6 flex items-start gap-3 rounded-xl border border-emerald-200 bg-emerald-50 p-4 text-sm text-emerald-800"
        >
          <CheckCircle2 className="mt-0.5 h-5 w-5 shrink-0 text-emerald-600" />
          <p>{success}</p>
        </div>
      )}

      {loading ? (
        <div className="flex items-center justify-center rounded-xl border border-slate-200 bg-white py-12 text-sm text-slate-500">
          <Loader2 className="mr-2 h-4 w-4 animate-spin" />
          Loading calendar settings...
        </div>
      ) : students.length === 0 ? (
        <EmptyState
          icon={Calendar}
          badgeText="No Student Profile"
          title="Create a student profile first"
          description="Add a student profile on the Student Profile page before connecting Google Calendar or proposing study events."
        />
      ) : (
        <div className="space-y-6">
          {/* Student & Connection Row */}
          <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            {/* Connection Card */}
            <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-xs">
              <div className="flex items-center justify-between gap-2">
                <h2 className="text-base font-semibold text-slate-900">Google Calendar Connection</h2>
                <span
                  className={`rounded-full px-2.5 py-0.5 text-xs font-medium ${
                    calendarStatus?.connected
                      ? 'bg-emerald-50 text-emerald-700'
                      : 'bg-slate-100 text-slate-600'
                  }`}
                >
                  {calendarStatus?.connected ? 'Connected' : 'Disconnected'}
                </span>
              </div>

              <div className="mt-4">
                <label className="block text-xs font-medium text-slate-700">Student</label>
                {isAuthManaged ? (
                  <p className="mt-1 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-sm text-slate-700">
                    {linkedStudent?.name} ({linkedStudent?.timezone || 'UTC'})
                  </p>
                ) : (
                  <select
                    aria-label="Select student"
                    value={selectedStudentId}
                    onChange={(e) => handleStudentChange(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none"
                  >
                    {students.map((s) => (
                      <option key={s.id} value={s.id}>
                        {s.name} ({s.timezone || 'UTC'})
                      </option>
                    ))}
                  </select>
                )}
              </div>

              <div className="mt-4 rounded-lg bg-slate-50 p-3 text-xs text-slate-600">
                <p>
                  Server OAuth Configuration:{' '}
                  <span className="font-semibold text-slate-900">
                    {calendarStatus?.configured ? 'Configured' : 'Not Configured'}
                  </span>
                </p>
                {calendarStatus?.connected && (
                  <>
                    {calendarStatus.google_email && (
                      <p className="mt-1">Account: {calendarStatus.google_email}</p>
                    )}
                    <p className="mt-1">
                      Token Expiry: {formatDateTime(calendarStatus.token_expiry)}
                    </p>
                  </>
                )}
              </div>

              <div className="mt-4 flex flex-wrap items-center gap-3">
                {!calendarStatus?.connected ? (
                  <button
                    type="button"
                    onClick={handleConnect}
                    disabled={connecting || !calendarStatus?.configured}
                    className="inline-flex items-center gap-2 rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-700 disabled:cursor-not-allowed disabled:opacity-60"
                  >
                    {connecting ? (
                      <Loader2 className="h-4 w-4 animate-spin" />
                    ) : (
                      <Link2 className="h-4 w-4" />
                    )}
                    Connect Google Calendar
                  </button>
                ) : !confirmDisconnect ? (
                  <button
                    type="button"
                    onClick={() => setConfirmDisconnect(true)}
                    className="inline-flex items-center gap-2 rounded-lg border border-rose-200 bg-rose-50 px-4 py-2 text-sm font-medium text-rose-700 hover:bg-rose-100"
                  >
                    <Unlink className="h-4 w-4" />
                    Disconnect
                  </button>
                ) : (
                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      onClick={handleDisconnect}
                      disabled={disconnecting}
                      className="rounded-lg bg-rose-600 px-3 py-2 text-xs font-medium text-white hover:bg-rose-700 disabled:opacity-60"
                    >
                      {disconnecting ? 'Disconnecting...' : 'Confirm Disconnect'}
                    </button>
                    <button
                      type="button"
                      onClick={() => setConfirmDisconnect(false)}
                      className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50"
                    >
                      Cancel
                    </button>
                  </div>
                )}
              </div>
            </div>

            {/* Preferences & Timezone Card */}
            <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-xs">
              <h2 className="text-base font-semibold text-slate-900">Scheduling Preferences</h2>
              <div className="mt-4 space-y-4">
                <div>
                  <label className="block text-xs font-medium text-slate-700">
                    Student IANA Timezone
                  </label>
                  <div className="mt-1 flex gap-2">
                    <select
                      aria-label="Student timezone"
                      value={timezoneValue}
                      onChange={(e) => setTimezoneValue(e.target.value)}
                      className="flex-1 rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none"
                    >
                      {COMMON_TIMEZONES.map((tz) => (
                        <option key={tz} value={tz}>
                          {tz}
                        </option>
                      ))}
                    </select>
                    <button
                      type="button"
                      onClick={handleSaveTimezone}
                      disabled={savingTimezone}
                      className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-60"
                    >
                      {savingTimezone ? 'Saving...' : 'Save TZ'}
                    </button>
                  </div>
                </div>

                <form onSubmit={handleProposeSchedule} className="space-y-3">
                  <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                    <div>
                      <label className="block text-xs font-medium text-slate-700">
                        Start Hour
                      </label>
                      <input
                        type="number"
                        min="0"
                        max="23"
                        value={prefs.study_start_hour}
                        onChange={(e) =>
                          setPrefs({ ...prefs, study_start_hour: e.target.value })
                        }
                        className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5 text-sm"
                      />
                    </div>
                    <div>
                      <label className="block text-xs font-medium text-slate-700">End Hour</label>
                      <input
                        type="number"
                        min="1"
                        max="24"
                        value={prefs.study_end_hour}
                        onChange={(e) => setPrefs({ ...prefs, study_end_hour: e.target.value })}
                        className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5 text-sm"
                      />
                    </div>
                    <div>
                      <label className="block text-xs font-medium text-slate-700">
                        Minutes
                      </label>
                      <input
                        type="number"
                        min="15"
                        max="240"
                        step="15"
                        value={prefs.session_duration_minutes}
                        onChange={(e) =>
                          setPrefs({ ...prefs, session_duration_minutes: e.target.value })
                        }
                        className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5 text-sm"
                      />
                    </div>
                    <div>
                      <label className="block text-xs font-medium text-slate-700">
                        Days Ahead
                      </label>
                      <input
                        type="number"
                        min="1"
                        max="60"
                        value={prefs.lookahead_days}
                        onChange={(e) => setPrefs({ ...prefs, lookahead_days: e.target.value })}
                        className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5 text-sm"
                      />
                    </div>
                  </div>

                  <button
                    type="submit"
                    disabled={proposing || !calendarStatus?.connected}
                    className="inline-flex w-full items-center justify-center gap-2 rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-700 disabled:cursor-not-allowed disabled:opacity-60"
                  >
                    {proposing ? (
                      <Loader2 className="h-4 w-4 animate-spin" />
                    ) : (
                      <Calendar className="h-4 w-4" />
                    )}
                    {proposing ? 'Generating Proposals...' : 'Generate Schedule Proposals'}
                  </button>
                </form>
              </div>
            </div>
          </div>

          {/* FreeBusy Availability Card */}
          <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-xs">
            <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
              <div>
                <h2 className="text-base font-semibold text-slate-900">
                  Calendar Availability (FreeBusy)
                </h2>
                <p className="text-xs text-slate-500">
                  Reads busy intervals only — private event titles and descriptions are never
                  retrieved.
                </p>
              </div>
              <form onSubmit={handleCheckAvailability} className="flex flex-wrap items-center gap-2">
                <input
                  type="date"
                  aria-label="Availability start date"
                  value={dateRange.startDate}
                  onChange={(e) => setDateRange({ ...dateRange, startDate: e.target.value })}
                  className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs"
                />
                <span className="text-xs text-slate-400">to</span>
                <input
                  type="date"
                  aria-label="Availability end date"
                  value={dateRange.endDate}
                  onChange={(e) => setDateRange({ ...dateRange, endDate: e.target.value })}
                  className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs"
                />
                <button
                  type="submit"
                  disabled={checkingAvailability || !calendarStatus?.connected}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
                >
                  {checkingAvailability ? (
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  ) : (
                    <Clock className="h-3.5 w-3.5" />
                  )}
                  Check Availability
                </button>
              </form>
            </div>

            {availability && (
              <div className="mt-4">
                {availability.busy_intervals.length === 0 ? (
                  <p className="text-sm text-slate-500">
                    No busy intervals found in the selected range ({availability.timezone}).
                  </p>
                ) : (
                  <ul className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-3">
                    {availability.busy_intervals.map((slot, idx) => (
                      <li
                        key={idx}
                        className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-xs text-slate-700"
                      >
                        <span className="font-semibold">Busy:</span>{' '}
                        {formatDateTime(slot.start_local || slot.start)} –{' '}
                        {formatDateTime(slot.end_local || slot.end)}
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            )}
          </div>

          {/* Unschedulable Tasks Warning */}
          {unschedulable.length > 0 && (
            <div className="rounded-xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-900">
              <p className="font-semibold">
                {unschedulable.length} task(s) could not be scheduled
              </p>
              <ul className="mt-1.5 list-disc space-y-1 pl-5 text-xs">
                {unschedulable.map((item) => (
                  <li key={item.task_id}>
                    <span className="font-medium">{item.title}:</span> {item.reason}
                  </li>
                ))}
              </ul>
            </div>
          )}

          {/* Proposed Calendar Events & Human Approval */}
          <section>
            <h2 className="mb-3 text-base font-semibold text-slate-900">
              Proposed Calendar Events ({proposals.length})
            </h2>

            {proposals.length === 0 ? (
              <EmptyState
                icon={ShieldCheck}
                badgeText="0 Proposals"
                title="No calendar event proposals yet"
                description="Generate schedule proposals above to review proposed study sessions before any Google Calendar event is created."
              />
            ) : (
              <div className="space-y-3">
                {proposals.map((prop) => {
                  const canDecide =
                    prop.status === 'pending_approval' || prop.status === 'failed';
                  const isActing = actionProposalId === prop.id;

                  return (
                    <div
                      key={prop.id}
                      className="flex flex-col justify-between gap-4 rounded-xl border border-slate-200 bg-white p-5 shadow-xs sm:flex-row sm:items-center"
                    >
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <h3 className="text-sm font-semibold text-slate-900">{prop.summary}</h3>
                          <span
                            className={`rounded-full border px-2.5 py-0.5 text-xs font-medium ${
                              PROPOSAL_BADGE[prop.status] || PROPOSAL_BADGE.pending_approval
                            }`}
                          >
                            {prop.status.replace('_', ' ')}
                          </span>
                        </div>
                        {prop.description && (
                          <p className="mt-1 text-sm text-slate-600">{prop.description}</p>
                        )}
                        <p className="mt-2 text-xs text-slate-500">
                          {formatDateTime(prop.start_time_local || prop.start_time)} –{' '}
                          {formatDateTime(prop.end_time_local || prop.end_time)} ({prop.timezone})
                        </p>
                        {prop.error_message && prop.status === 'failed' && (
                          <p className="mt-1 text-xs text-rose-600">{prop.error_message}</p>
                        )}
                        {prop.status === 'created' && prop.google_event_link && (
                          <a
                            href={prop.google_event_link}
                            target="_blank"
                            rel="noreferrer"
                            className="mt-2 inline-flex items-center gap-1 text-xs font-medium text-indigo-600 hover:text-indigo-700"
                          >
                            View in Google Calendar
                            <ExternalLink className="h-3 w-3" />
                          </a>
                        )}
                      </div>

                      {canDecide && (
                        <div className="flex shrink-0 items-center gap-2">
                          {confirmApproveId === prop.id ? (
                            <>
                              <button
                                type="button"
                                disabled={isActing}
                                onClick={() => handleApprove(prop.id)}
                                className="rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-emerald-700 disabled:opacity-60"
                              >
                                {isActing ? 'Creating...' : 'Confirm Create Event'}
                              </button>
                              <button
                                type="button"
                                disabled={isActing}
                                onClick={() => setConfirmApproveId(null)}
                                className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
                              >
                                Cancel
                              </button>
                            </>
                          ) : (
                            <>
                              <button
                                type="button"
                                disabled={isActing}
                                onClick={() => setConfirmApproveId(prop.id)}
                                className="rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-emerald-700 disabled:opacity-60"
                              >
                                Approve
                              </button>
                              <button
                                type="button"
                                disabled={isActing}
                                onClick={() => handleReject(prop.id)}
                                className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-60"
                              >
                                Reject
                              </button>
                            </>
                          )}
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            )}
          </section>
        </div>
      )}
    </div>
  );
}
