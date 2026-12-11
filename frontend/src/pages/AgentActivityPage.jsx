import { useCallback, useEffect, useState } from 'react';
import {
  Activity,
  AlertCircle,
  CheckCircle2,
  Cpu,
  Loader2,
  Play,
  ShieldCheck,
  XCircle,
} from 'lucide-react';
import EmptyState from '../components/EmptyState';
import PageHeader from '../components/PageHeader';
import { useAuth } from '../context/AuthContext';
import {
  decideApproval,
  fetchAgentExecutions,
  fetchApprovals,
  fetchRecruitments,
  fetchStudents,
  runAgentWorkflow,
} from '../services/api';

export default function AgentActivityPage({ healthState }) {
  const auth = useAuth();
  const isAuthManaged = auth !== undefined;
  const linkedStudent = auth?.user?.student || null;

  const geminiConfigured = healthState.data?.gemini_configured;
  const geminiModel = healthState.data?.gemini_model || 'Not reported';

  const [students, setStudents] = useState([]);
  const [recruitments, setRecruitments] = useState([]);
  const [executions, setExecutions] = useState([]);
  const [approvals, setApprovals] = useState([]);

  const [selectedStudentId, setSelectedStudentId] = useState('');
  const [selectedRecruitmentId, setSelectedRecruitmentId] = useState('');
  const [loading, setLoading] = useState(true);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState(null);
  const [latestResult, setLatestResult] = useState(null);

  const loadAll = useCallback(async (signal) => {
    setLoading(true);
    try {
      const [studentList, recruitmentList, executionList, approvalList] = await Promise.all([
        isAuthManaged ? Promise.resolve(linkedStudent ? [linkedStudent] : []) : fetchStudents(signal),
        fetchRecruitments(signal),
        fetchAgentExecutions(signal),
        fetchApprovals(signal),
      ]);
      setStudents(studentList);
      setRecruitments(recruitmentList);
      setExecutions(executionList);
      setApprovals(approvalList);

      if (studentList.length > 0) {
        setSelectedStudentId((prev) => prev || String(studentList[0].id));
      } else {
        setSelectedStudentId('');
      }
      if (recruitmentList.length > 0) {
        setSelectedRecruitmentId((prev) => prev || String(recruitmentList[0].id));
      }
    } catch (err) {
      if (err.name === 'AbortError') return;
      setError(err.message || 'Failed to load agent workspace data.');
    } finally {
      setLoading(false);
    }
  }, [isAuthManaged, linkedStudent]);

  useEffect(() => {
    const controller = new AbortController();
    loadAll(controller.signal);
    return () => controller.abort();
  }, [loadAll]);

  const handleRunAgent = async (event) => {
    event.preventDefault();
    if (!selectedStudentId || !selectedRecruitmentId) {
      setError('Select both a student profile and a recruitment opportunity.');
      return;
    }

    setError(null);
    setRunning(true);
    try {
      const result = await runAgentWorkflow(selectedStudentId, selectedRecruitmentId);
      setLatestResult(result);
      await loadAll();
    } catch (err) {
      setError(err.message || 'Agent execution failed.');
      await loadAll();
    } finally {
      setRunning(false);
    }
  };

  const handleApprovalDecision = async (approvalId, decision) => {
    setError(null);
    try {
      const updated = await decideApproval(approvalId, decision);
      setApprovals((prev) => prev.map((a) => (a.id === approvalId ? updated : a)));
    } catch (err) {
      setError(err.message || 'Failed to record approval decision.');
    }
  };

  return (
    <div>
      <PageHeader
        title="Agent Activity"
        subtitle="Run deterministic eligibility analysis, generate Gemini preparation plans, and review approvals."
      />

      {/* AI Config Card */}
      <div className="mb-6 rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
        <div className="flex items-start gap-3">
          <div className="rounded-lg bg-slate-100 p-2.5 text-slate-600">
            <Cpu className="h-5 w-5" />
          </div>
          <div>
            <h2 className="text-sm font-semibold text-slate-900">AI Configuration Status</h2>
            <p className="mt-1 text-sm text-slate-600">
              {healthState.connected ? (
                <>
                  Gemini API key:{' '}
                  <span className="font-medium text-slate-900">
                    {geminiConfigured ? 'Configured' : 'Not configured (set GEMINI_API_KEY in .env)'}
                  </span>{' '}
                  · Model: <span className="font-mono text-xs text-slate-800">{geminiModel}</span>
                </>
              ) : (
                'Connect to the backend API to inspect Gemini configuration status.'
              )}
            </p>
          </div>
        </div>
      </div>

      {error && (
        <div className="mb-6 flex items-start gap-3 rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-800">
          <AlertCircle className="mt-0.5 h-5 w-5 shrink-0 text-rose-600" />
          <p>{error}</p>
        </div>
      )}

      {/* Run Agent Form */}
      <form
        onSubmit={handleRunAgent}
        className="mb-6 rounded-xl border border-slate-200 bg-white p-6 shadow-xs"
      >
        <h2 className="text-base font-semibold text-slate-900">
          Run Recruitment Eligibility & Preparation Agent
        </h2>
        <p className="mt-1 text-xs text-slate-500">
          Eligibility is evaluated deterministically by backend rules. If eligible, Gemini generates
          a personalized preparation plan and creates trackable tasks. No applications are ever
          auto-submitted.
        </p>

        <div className="mt-4 grid grid-cols-1 gap-4 md:grid-cols-3">
          <div>
            <label className="block text-xs font-medium text-slate-700">Student Profile</label>
            {isAuthManaged ? (
              <div className="mt-1 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-sm text-slate-700">
                {linkedStudent
                  ? `${linkedStudent.name} (Batch ${linkedStudent.batch}, CGPA ${linkedStudent.cgpa})`
                  : 'No student profile linked yet'}
              </div>
            ) : (
              <select
                value={selectedStudentId}
                onChange={(e) => setSelectedStudentId(e.target.value)}
                disabled={loading || students.length === 0}
                className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none disabled:bg-slate-50"
              >
                {students.length === 0 ? (
                  <option value="">No student profiles found</option>
                ) : (
                  students.map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.name} (Batch {s.batch}, CGPA {s.cgpa})
                    </option>
                  ))
                )}
              </select>
            )}
          </div>

          <div>
            <label className="block text-xs font-medium text-slate-700">
              Recruitment Opportunity
            </label>
            <select
              value={selectedRecruitmentId}
              onChange={(e) => setSelectedRecruitmentId(e.target.value)}
              disabled={loading || recruitments.length === 0}
              className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none disabled:bg-slate-50"
            >
              {recruitments.length === 0 ? (
                <option value="">No recruitment opportunities found</option>
              ) : (
                recruitments.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.company_name} — {r.role}
                  </option>
                ))
              )}
            </select>
          </div>

          <div className="flex items-end">
            <button
              type="submit"
              disabled={running || !selectedStudentId || !selectedRecruitmentId}
              className="inline-flex w-full items-center justify-center gap-2 rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-700 disabled:cursor-not-allowed disabled:opacity-60"
            >
              {running ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <Play className="h-4 w-4" />
              )}
              {running ? 'Running Agent...' : 'Run Eligibility & Plan'}
            </button>
          </div>
        </div>
      </form>

      {/* Latest Run Output */}
      {latestResult && (
        <div className="mb-6 rounded-xl border border-slate-200 bg-white p-6 shadow-xs">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-4">
            <div>
              <h3 className="text-base font-semibold text-slate-900">
                Analysis Result: {latestResult.student.name} → {latestResult.recruitment.company_name}
              </h3>
              <p className="text-xs text-slate-500">
                Role: {latestResult.recruitment.role} · Execution #{latestResult.execution_id}
                {latestResult.duplicate_prevented ? ' · Existing tasks reused (duplicate prevented)' : ''}
              </p>
            </div>
            <span
              className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-semibold ${
                latestResult.eligibility.is_eligible
                  ? 'bg-emerald-50 text-emerald-700'
                  : 'bg-rose-50 text-rose-700'
              }`}
            >
              {latestResult.eligibility.is_eligible ? (
                <CheckCircle2 className="h-3.5 w-3.5" />
              ) : (
                <XCircle className="h-3.5 w-3.5" />
              )}
              {latestResult.eligibility.is_eligible ? 'Eligible' : 'Ineligible'}
            </span>
          </div>

          <div className="mt-4 grid grid-cols-1 gap-4 md:grid-cols-2">
            <div>
              <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                Eligibility Reasons
              </h4>
              <ul className="mt-2 list-disc space-y-1 pl-4 text-sm text-slate-700">
                {latestResult.eligibility.reasons.map((reason, idx) => (
                  <li key={idx}>{reason}</li>
                ))}
              </ul>
            </div>

            <div>
              <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                Missing Information
              </h4>
              {latestResult.eligibility.missing_student_info.length === 0 &&
              latestResult.eligibility.missing_recruitment_info.length === 0 ? (
                <p className="mt-2 text-sm text-slate-500">None</p>
              ) : (
                <ul className="mt-2 list-disc space-y-1 pl-4 text-sm text-amber-700">
                  {[
                    ...latestResult.eligibility.missing_student_info,
                    ...latestResult.eligibility.missing_recruitment_info,
                  ].map((item, idx) => (
                    <li key={idx}>{item}</li>
                  ))}
                </ul>
              )}
            </div>
          </div>

          {latestResult.preparation_plan && (
            <div className="mt-5 border-t border-slate-100 pt-4">
              <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                Personalized Preparation Plan
              </h4>
              <p className="mt-1.5 text-sm text-slate-700">
                {latestResult.preparation_plan.summary}
              </p>
            </div>
          )}

          {latestResult.created_tasks.length > 0 && (
            <div className="mt-4">
              <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                Preparation Tasks ({latestResult.created_tasks.length})
              </h4>
              <ul className="mt-2 space-y-2">
                {latestResult.created_tasks.map((task) => (
                  <li
                    key={task.id}
                    className="rounded-lg border border-slate-100 bg-slate-50 px-3 py-2 text-sm"
                  >
                    <span className="font-medium text-slate-900">{task.title}</span>
                    {task.description && (
                      <p className="mt-0.5 text-xs text-slate-600">{task.description}</p>
                    )}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}

      {/* Approvals & Execution History */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <section>
          <h2 className="mb-3 text-base font-semibold text-slate-900">
            Human Approval Queue ({approvals.length})
          </h2>
          {approvals.length === 0 ? (
            <EmptyState
              icon={ShieldCheck}
              title="No approval requests"
              description="Sensitive future actions (such as application submission) require explicit human approval here."
            />
          ) : (
            <div className="space-y-3">
              {approvals.map((item) => (
                <div
                  key={item.id}
                  className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs"
                >
                  <div className="flex items-start justify-between gap-2">
                    <span className="text-xs font-semibold uppercase text-indigo-600">
                      {item.action_type.replaceAll('_', ' ')}
                    </span>
                    <span className="rounded-full bg-slate-100 px-2 py-0.5 text-xs font-medium text-slate-700">
                      {item.status}
                    </span>
                  </div>
                  <p className="mt-1.5 text-sm text-slate-700">{item.action_description}</p>
                  {item.status === 'pending' && (
                    <div className="mt-3 flex gap-2">
                      <button
                        type="button"
                        onClick={() => handleApprovalDecision(item.id, 'approved')}
                        className="rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-emerald-700"
                      >
                        Approve
                      </button>
                      <button
                        type="button"
                        onClick={() => handleApprovalDecision(item.id, 'rejected')}
                        className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
                      >
                        Reject
                      </button>
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </section>

        <section>
          <h2 className="mb-3 text-base font-semibold text-slate-900">
            Agent Execution History ({executions.length})
          </h2>
          {executions.length === 0 ? (
            <EmptyState
              icon={Activity}
              badgeText="0 Executions"
              title="No agent activity yet"
              description="When CampusDrive AI runs eligibility checks or preparation planning, execution logs will appear here."
            />
          ) : (
            <div className="space-y-3">
              {executions.map((exec) => (
                <div
                  key={exec.id}
                  className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-sm font-semibold text-slate-900">{exec.task_name}</span>
                    <span
                      className={`rounded-full px-2 py-0.5 text-xs font-medium ${
                        exec.status === 'completed'
                          ? 'bg-emerald-50 text-emerald-700'
                          : 'bg-rose-50 text-rose-700'
                      }`}
                    >
                      {exec.status}
                    </span>
                  </div>
                  <p className="mt-1.5 break-all font-mono text-xs text-slate-600">
                    {exec.output_summary}
                  </p>
                </div>
              ))}
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
