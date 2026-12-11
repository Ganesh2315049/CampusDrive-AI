import { useCallback, useEffect, useState } from 'react';
import {
  AlertCircle,
  Briefcase,
  CheckCircle2,
  ClipboardList,
  Loader2,
  Shield,
  Users,
} from 'lucide-react';
import EmptyState from '../components/EmptyState';
import PageHeader from '../components/PageHeader';
import StatCard from '../components/StatCard';
import { fetchAdminOverview, fetchAdminUsers } from '../services/api';

const PAGE_SIZE = 20;

export default function AdminDashboardPage() {
  const [overview, setOverview] = useState(null);
  const [usersData, setUsersData] = useState({ total: 0, limit: PAGE_SIZE, offset: 0, items: [] });
  const [offset, setOffset] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const loadAdminData = useCallback(async (currentOffset, signal) => {
    setLoading(true);
    setError(null);
    try {
      const [overviewRes, usersRes] = await Promise.all([
        fetchAdminOverview(signal),
        fetchAdminUsers(PAGE_SIZE, currentOffset, signal),
      ]);
      setOverview(overviewRes);
      setUsersData(usersRes);
    } catch (err) {
      if (err.name === 'AbortError') return;
      setError(err.message || 'Failed to load administrative overview.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    loadAdminData(offset, controller.signal);
    return () => controller.abort();
  }, [offset, loadAdminData]);

  const totalPages = Math.max(1, Math.ceil((usersData.total || 0) / PAGE_SIZE));
  const currentPage = Math.floor(offset / PAGE_SIZE) + 1;

  return (
    <div>
      <PageHeader
        title="Admin Dashboard"
        subtitle="Campus-wide recruitment, student profile, and user account overview."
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

      {loading && !overview ? (
        <div className="flex items-center justify-center rounded-xl border border-slate-200 bg-white py-12 text-sm text-slate-500">
          <Loader2 className="mr-2 h-4 w-4 animate-spin" />
          Loading admin overview...
        </div>
      ) : (
        <>
          {overview && (
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
              <StatCard
                title="Total Users"
                value={overview.total_users}
                helperText={`${overview.active_users} active accounts`}
                icon={Users}
              />
              <StatCard
                title="Student Profiles"
                value={overview.total_students}
                helperText={`${overview.linked_students} linked · ${overview.unlinked_students} unlinked`}
                icon={Shield}
              />
              <StatCard
                title="Recruitments & Applications"
                value={overview.total_recruitments}
                helperText={`${overview.total_applications} applications (${overview.eligible_applications} eligible)`}
                icon={Briefcase}
              />
              <StatCard
                title="Preparation Tasks"
                value={overview.total_preparation_tasks}
                helperText="Total tasks across campus"
                icon={ClipboardList}
              />
            </div>
          )}

          <section className="mt-6 rounded-xl border border-slate-200 bg-white shadow-xs">
            <div className="flex items-center justify-between border-b border-slate-100 px-6 py-4">
              <div>
                <h2 className="text-base font-semibold text-slate-900">Registered Users</h2>
                <p className="text-xs text-slate-500">
                  Showing {usersData.items.length} of {usersData.total} user(s)
                </p>
              </div>
              <div className="flex items-center gap-2 text-xs">
                <button
                  type="button"
                  onClick={() => setOffset((prev) => Math.max(0, prev - PAGE_SIZE))}
                  disabled={offset === 0 || loading}
                  className="rounded-lg border border-slate-200 px-3 py-1.5 font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
                >
                  Previous
                </button>
                <span className="text-slate-500">
                  Page {currentPage} of {totalPages}
                </span>
                <button
                  type="button"
                  onClick={() => setOffset((prev) => prev + PAGE_SIZE)}
                  disabled={offset + PAGE_SIZE >= usersData.total || loading}
                  className="rounded-lg border border-slate-200 px-3 py-1.5 font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
                >
                  Next
                </button>
              </div>
            </div>

            {usersData.items.length === 0 ? (
              <div className="p-6">
                <EmptyState
                  icon={Users}
                  title="No users registered"
                  description="Users will appear here after signing in with Google."
                />
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="min-w-full divide-y divide-slate-200 text-left text-sm">
                  <thead className="bg-slate-50 text-xs font-semibold uppercase tracking-wider text-slate-500">
                    <tr>
                      <th className="px-6 py-3">Name</th>
                      <th className="px-6 py-3">Email</th>
                      <th className="px-6 py-3">Role</th>
                      <th className="px-6 py-3">Status</th>
                      <th className="px-6 py-3">Linked Student</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 bg-white">
                    {usersData.items.map((u) => (
                      <tr key={u.id}>
                        <td className="px-6 py-3.5 font-medium text-slate-900">{u.full_name}</td>
                        <td className="px-6 py-3.5 text-slate-600">{u.email}</td>
                        <td className="px-6 py-3.5">
                          <span
                            className={`inline-flex items-center rounded-full px-2.5 py-0.5 text-xs font-semibold ${
                              u.role === 'ADMIN'
                                ? 'bg-indigo-50 text-indigo-700'
                                : 'bg-slate-100 text-slate-700'
                            }`}
                          >
                            {u.role}
                          </span>
                        </td>
                        <td className="px-6 py-3.5">
                          <span className="inline-flex items-center gap-1 text-xs font-medium text-slate-700">
                            <CheckCircle2
                              className={`h-3.5 w-3.5 ${
                                u.is_active ? 'text-emerald-600' : 'text-slate-400'
                              }`}
                            />
                            {u.is_active ? 'Active' : 'Inactive'}
                          </span>
                        </td>
                        <td className="px-6 py-3.5 text-slate-600">
                          {u.student_id ? `Student #${u.student_id}` : 'Unlinked'}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </>
      )}
    </div>
  );
}
