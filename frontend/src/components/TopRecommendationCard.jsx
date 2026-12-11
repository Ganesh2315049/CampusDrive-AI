import { AlertTriangle, CalendarClock, CheckSquare, Sparkles } from 'lucide-react';
import PriorityBadge from './PriorityBadge';

function formatDeadline(applicationDeadline, daysUntilDeadline) {
  if (!applicationDeadline) {
    return 'Deadline not specified';
  }
  const date = new Date(applicationDeadline);
  const formatted = Number.isNaN(date.getTime())
    ? String(applicationDeadline)
    : date.toLocaleDateString(undefined, { year: 'numeric', month: 'short', day: 'numeric' });

  if (daysUntilDeadline === null || daysUntilDeadline === undefined) {
    return formatted;
  }
  if (daysUntilDeadline === 0) {
    return `${formatted} (Due today)`;
  }
  if (daysUntilDeadline > 0) {
    return `${formatted} (${daysUntilDeadline} day(s) left)`;
  }
  return `${formatted} (Expired)`;
}

export default function TopRecommendationCard({ recommendation }) {
  if (!recommendation) return null;

  const {
    company_name,
    role,
    priority_score,
    priority_category,
    application_deadline,
    days_until_deadline,
    total_tasks = 0,
    completed_tasks = 0,
    remaining_tasks = 0,
    completion_percentage = 0,
    reasons = [],
    missing_info = [],
    recommended_action,
  } = recommendation;

  return (
    <div className="rounded-xl border border-indigo-200 bg-white p-6 shadow-xs">
      <div className="flex flex-col gap-3 border-b border-slate-100 pb-4 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-indigo-600">
            <Sparkles className="h-3.5 w-3.5" />
            <span>Top Recommended Focus</span>
          </div>
          <h3 className="mt-1 text-lg font-semibold text-slate-900">
            {company_name} — {role}
          </h3>
        </div>

        <div className="flex items-center gap-2.5">
          <PriorityBadge category={priority_category} />
          <span className="rounded-lg bg-slate-100 px-2.5 py-1 text-xs font-semibold text-slate-800">
            {priority_score} / 100
          </span>
        </div>
      </div>

      <div className="mt-4 grid grid-cols-1 gap-4 sm:grid-cols-2">
        <div className="rounded-lg bg-slate-50 p-3.5">
          <p className="flex items-center gap-1.5 text-xs font-medium text-slate-500">
            <CalendarClock className="h-3.5 w-3.5" />
            Application Deadline
          </p>
          <p className="mt-1 text-sm font-medium text-slate-900">
            {formatDeadline(application_deadline, days_until_deadline)}
          </p>
        </div>

        <div className="rounded-lg bg-slate-50 p-3.5">
          <p className="flex items-center gap-1.5 text-xs font-medium text-slate-500">
            <CheckSquare className="h-3.5 w-3.5" />
            Preparation Progress
          </p>
          <p className="mt-1 text-sm font-medium text-slate-900">
            {total_tasks === 0
              ? 'No tasks created yet'
              : `${completed_tasks} / ${total_tasks} completed (${remaining_tasks} remaining · ${completion_percentage}%)`}
          </p>
        </div>
      </div>

      {reasons.length > 0 && (
        <div className="mt-4">
          <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
            Why Prioritized
          </h4>
          <ul className="mt-1.5 list-disc space-y-1 pl-4 text-sm text-slate-700">
            {reasons.map((reason, idx) => (
              <li key={idx}>{reason}</li>
            ))}
          </ul>
        </div>
      )}

      {missing_info.length > 0 && (
        <div className="mt-4 rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs text-amber-800">
          <p className="flex items-center gap-1.5 font-semibold">
            <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
            Missing Information
          </p>
          <ul className="mt-1 list-disc space-y-0.5 pl-4">
            {missing_info.map((item, idx) => (
              <li key={idx}>{item}</li>
            ))}
          </ul>
        </div>
      )}

      {recommended_action && (
        <div className="mt-4 rounded-lg border border-indigo-100 bg-indigo-50/60 px-4 py-3 text-sm text-indigo-900">
          <span className="font-semibold">Next Action:</span> {recommended_action}
        </div>
      )}
    </div>
  );
}
