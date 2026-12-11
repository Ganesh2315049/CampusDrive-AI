import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  Activity,
  AlertCircle,
  Briefcase,
  Calendar,
  CalendarClock,
  CheckCircle2,
  ClipboardList,
  Loader2,
  Server,
  Sparkles,
} from 'lucide-react';
import EmptyState from '../components/EmptyState';
import PageHeader from '../components/PageHeader';
import StatCard from '../components/StatCard';
import TopRecommendationCard from '../components/TopRecommendationCard';
import { useAuth } from '../context/AuthContext';
import {
  fetchCalendarProposals,
  fetchCalendarStatus,
  fetchDashboardSummary,
  fetchPriorityRecommendations,
  fetchStudents,
} from '../services/api';

function formatDate(value) {
  if (!value) return 'Not specified';
  const d = new Date(value);
  return Number.isNaN(d.getTime())
    ? 'Not specified'
    : d.toLocaleDateString(undefined, { year: 'numeric', month: 'short', day: 'numeric' });
}

export default function DashboardPage({ healthState }) {
  const auth = useAuth();
  const isAuthManaged = auth !== undefined;
  const linkedStudent = auth?.user?.student || null;

  const [summary, setSummary] = useState({
    total_opportunities: 0,
    eligible_opportunities: 0,
    upcoming_deadlines_count: 0,
    pending_preparation_tasks: 0,
    upcoming_deadlines: [],
    recent_executions: [],
  });

  const [calendarOverview, setCalendarOverview] = useState({
    hasStudent: false,
    connected: false,
    configured: false,
    pendingApprovals: 0,
    scheduledSessions: 0,
    failedCount: 0,
  });

  const [priorityState, setPriorityState] = useState({
    loading: true,
    hasStudent: false,
    topRecommendation: null,
    totalEvaluated: 0,
    error: null,
  });

  useEffect(() => {
    const controller = new AbortController();
    fetchDashboardSummary(controller.signal)
      .then((data) => setSummary(data))
      .catch(() => {
        // Keep zero defaults when API is unreachable
      });

    const loadStudentScopedData = async (studentId) => {
      const [calResult, priorityResult] = await Promise.allSettled([
        Promise.all([
          fetchCalendarStatus(studentId, controller.signal),
          fetchCalendarProposals(studentId, controller.signal),
        ]),
        fetchPriorityRecommendations(studentId, controller.signal),
      ]);

      if (calResult.status === 'fulfilled') {
        const [calStatus, proposals] = calResult.value;
        setCalendarOverview({
          hasStudent: true,
          connected: Boolean(calStatus.connected),
          configured: Boolean(calStatus.configured),
          pendingApprovals: proposals.filter((p) => p.status === 'pending_approval').length,
          scheduledSessions: proposals.filter((p) => p.status === 'created').length,
          failedCount: proposals.filter((p) => p.status === 'failed').length,
        });
      }

      if (priorityResult.status === 'fulfilled') {
        const overview = priorityResult.value;
        setPriorityState({
          loading: false,
          hasStudent: true,
          topRecommendation: overview.top_recommendation || null,
          totalEvaluated: (overview.items || []).length,
          error: null,
        });
      } else if (priorityResult.reason?.name !== 'AbortError') {
        setPriorityState({
          loading: false,
          hasStudent: true,
          topRecommendation: null,
          totalEvaluated: 0,
          error: priorityResult.reason?.message || 'Failed to load priority recommendations.',
        });
      }
    };

    if (isAuthManaged) {
      if (!linkedStudent) {
        setPriorityState({
          loading: false,
          hasStudent: false,
          topRecommendation: null,
          totalEvaluated: 0,
          error: null,
        });
        return () => controller.abort();
      }
      loadStudentScopedData(linkedStudent.id);
      return () => controller.abort();
    }

    fetchStudents(controller.signal)
      .then(async (students) => {
        if (!students || students.length === 0) {
          setPriorityState({
            loading: false,
            hasStudent: false,
            topRecommendation: null,
            totalEvaluated: 0,
            error: null,
          });
          return;
        }
        await loadStudentScopedData(students[0].id);
      })
      .catch((err) => {
        if (err.name === 'AbortError') return;
        setPriorityState((prev) => ({
          ...prev,
          loading: false,
          error: null,
        }));
      });

    return () => controller.abort();
  }, [isAuthManaged, linkedStudent]);

  return (
    <div>
      <PageHeader
        title="Dashboard"
        subtitle="Overview of campus recruitment drives, eligibility, preparation tasks, and agent runs."
      />

      {!healthState.loading && !healthState.connected && (
        <div className="mb-6 flex items-start gap-3 rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-800">
          <Server className="mt-0.5 h-5 w-5 shrink-0 text-rose-600" />
          <div>
            <p className="font-semibold">Backend API is unreachable</p>
            <p className="mt-0.5 text-rose-700">
              {healthState.error || 'Ensure the FastAPI server is running on port 8000.'}
            </p>
          </div>
        </div>
      )}

      {/* Summary KPI Cards */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard
          title="Total Opportunities"
          value={summary.total_opportunities}
          helperText={
            summary.total_opportunities === 0
              ? 'No recruitment drives added yet'
              : 'Saved recruitment notifications'
          }
          icon={Briefcase}
        />
        <StatCard
          title="Eligible Opportunities"
          value={summary.eligible_opportunities}
          helperText={
            summary.eligible_opportunities === 0
              ? 'Run eligibility checks on Agent Activity'
              : 'Drives marked eligible'
          }
          icon={CheckCircle2}
        />
        <StatCard
          title="Upcoming Deadlines"
          value={summary.upcoming_deadlines_count}
          helperText={
            summary.upcoming_deadlines_count === 0
              ? 'No application deadlines scheduled'
              : 'Open application deadlines'
          }
          icon={CalendarClock}
        />
        <StatCard
          title="Pending Preparation Tasks"
          value={summary.pending_preparation_tasks}
          helperText={
            summary.pending_preparation_tasks === 0
              ? 'No preparation checklist items pending'
              : 'Active study & prep tasks'
          }
          icon={ClipboardList}
        />
      </div>

      {/* Top Recommended Opportunity */}
      <section className="mt-6">
        <div className="mb-3 flex items-center justify-between">
          <h2 className="text-base font-semibold text-slate-900">Top Recommended Opportunity</h2>
          <Link
            to="/opportunities"
            className="text-xs font-medium text-indigo-600 hover:text-indigo-700"
          >
            View All Opportunities
          </Link>
        </div>

        {priorityState.loading ? (
          <div className="flex items-center justify-center rounded-xl border border-slate-200 bg-white py-10 text-sm text-slate-500">
            <Loader2 className="mr-2 h-4 w-4 animate-spin" />
            Calculating recruitment priorities...
          </div>
        ) : priorityState.error ? (
          <div
            role="alert"
            className="flex items-start gap-3 rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-800"
          >
            <AlertCircle className="mt-0.5 h-5 w-5 shrink-0 text-rose-600" />
            <p>{priorityState.error}</p>
          </div>
        ) : priorityState.topRecommendation ? (
          <TopRecommendationCard recommendation={priorityState.topRecommendation} />
        ) : (
          <EmptyState
            icon={Sparkles}
            title={
              !priorityState.hasStudent
                ? 'No student profile configured'
                : priorityState.totalEvaluated === 0
                  ? 'No recruitment opportunities available'
                  : 'No actionable recommendation yet'
            }
            description={
              !priorityState.hasStudent
                ? 'Create a student profile on Student Profile to unlock personalized priority recommendations.'
                : priorityState.totalEvaluated === 0
                  ? 'Upload a recruitment notification PDF on Recruitment Opportunities to get started.'
                  : 'Run Eligibility Analysis on Agent Activity for your pending opportunities to identify your top priority.'
            }
          />
        )}
      </section>

      {/* Google Calendar Integration Summary */}
      <div className="mt-6 rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex items-center gap-3">
            <div className="rounded-lg bg-indigo-50 p-2.5 text-indigo-600">
              <Calendar className="h-5 w-5" />
            </div>
            <div>
              <h2 className="text-sm font-semibold text-slate-900">Google Calendar Sync</h2>
              <p className="text-xs text-slate-500">
                {!calendarOverview.hasStudent
                  ? 'Add a student profile to connect Google Calendar.'
                  : calendarOverview.connected
                    ? 'Connected · Ready to propose and schedule study sessions.'
                    : calendarOverview.configured
                      ? 'Disconnected · Connect your Google Calendar to schedule tasks.'
                      : 'Google OAuth not configured on server.'}
              </p>
            </div>
          </div>
          <Link
            to="/calendar"
            className="inline-flex items-center justify-center rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
          >
            Manage Calendar
          </Link>
        </div>

        <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-3">
          <div className="rounded-lg bg-slate-50 p-3">
            <p className="text-xs font-medium text-slate-500">Pending Calendar Approvals</p>
            <p className="mt-1 text-lg font-semibold text-slate-900">
              {calendarOverview.pendingApprovals}
            </p>
          </div>
          <div className="rounded-lg bg-slate-50 p-3">
            <p className="text-xs font-medium text-slate-500">Scheduled Study Sessions</p>
            <p className="mt-1 text-lg font-semibold text-slate-900">
              {calendarOverview.scheduledSessions}
            </p>
          </div>
          <div className="rounded-lg bg-slate-50 p-3">
            <p className="text-xs font-medium text-slate-500">Failed Calendar Proposals</p>
            <p className="mt-1 text-lg font-semibold text-slate-900">
              {calendarOverview.failedCount}
            </p>
          </div>
        </div>
      </div>

      {/* Upcoming Deadlines & Recent Agent Activity */}
      <div className="mt-6 grid grid-cols-1 gap-6 lg:grid-cols-2">
        <section>
          <h2 className="mb-3 text-base font-semibold text-slate-900">Upcoming Deadlines</h2>
          {summary.upcoming_deadlines.length === 0 ? (
            <EmptyState
              icon={CalendarClock}
              title="No upcoming deadlines"
              description="Once recruitment notifications are added, application and interview deadlines will appear here."
            />
          ) : (
            <div className="space-y-2.5">
              {summary.upcoming_deadlines.map((drive) => (
                <div
                  key={drive.id}
                  className="flex items-center justify-between rounded-xl border border-slate-200 bg-white p-4 shadow-xs"
                >
                  <div>
                    <p className="text-sm font-semibold text-slate-900">{drive.company_name}</p>
                    <p className="text-xs text-slate-500">{drive.role}</p>
                  </div>
                  <span className="rounded-full bg-indigo-50 px-2.5 py-1 text-xs font-medium text-indigo-700">
                    {formatDate(drive.application_deadline)}
                  </span>
                </div>
              ))}
            </div>
          )}
        </section>

        <section>
          <h2 className="mb-3 text-base font-semibold text-slate-900">Recent Agent Activity</h2>
          {summary.recent_executions.length === 0 ? (
            <EmptyState
              icon={Activity}
              title="No agent runs recorded"
              description="Autonomous workflow executions and approval requests will be logged here when agent tasks run."
            />
          ) : (
            <div className="space-y-2.5">
              {summary.recent_executions.map((exec) => (
                <div
                  key={exec.id}
                  className="flex items-center justify-between rounded-xl border border-slate-200 bg-white p-4 shadow-xs"
                >
                  <div className="min-w-0 flex-1 pr-3">
                    <p className="text-sm font-semibold text-slate-900">{exec.task_name}</p>
                    <p className="truncate text-xs text-slate-500">{exec.output_summary}</p>
                  </div>
                  <span
                    className={`shrink-0 rounded-full px-2.5 py-0.5 text-xs font-medium ${
                      exec.status === 'completed'
                        ? 'bg-emerald-50 text-emerald-700'
                        : 'bg-rose-50 text-rose-700'
                    }`}
                  >
                    {exec.status}
                  </span>
                </div>
              ))}
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
