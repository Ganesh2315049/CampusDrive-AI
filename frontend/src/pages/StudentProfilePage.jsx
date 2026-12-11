import { useCallback, useEffect, useState } from 'react';
import {
  AlertCircle,
  CheckCircle2,
  Edit3,
  GraduationCap,
  Loader2,
  Shield,
  Sparkles,
  User,
} from 'lucide-react';
import { Link } from 'react-router-dom';
import PageHeader from '../components/PageHeader';
import { useAuth } from '../context/AuthContext';
import {
  createMyStudentProfile,
  fetchMyStudentProfile,
  updateMyStudentProfile,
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

function buildInitialForm(user, profile = null) {
  if (profile) {
    return {
      name: profile.name || '',
      email: profile.email || '',
      college: profile.college || '',
      batch: profile.batch || '',
      cgpa: profile.cgpa !== undefined && profile.cgpa !== null ? String(profile.cgpa) : '',
      skills: profile.skills || '',
      timezone: profile.timezone || 'UTC',
    };
  }
  return {
    name: user?.full_name || '',
    email: user?.email || '',
    college: '',
    batch: '',
    cgpa: '',
    skills: '',
    timezone: 'UTC',
  };
}

export default function StudentProfilePage() {
  const auth = useAuth();
  const user = auth?.user || null;
  const isAdmin = user?.role === 'ADMIN';

  const [profile, setProfile] = useState(null);
  const [isEditing, setIsEditing] = useState(false);
  const [form, setForm] = useState(() => buildInitialForm(user, null));
  const [loading, setLoading] = useState(!isAdmin);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState(null);
  const [success, setSuccess] = useState(null);

  const loadMyProfile = useCallback(
    async (signal) => {
      if (isAdmin) {
        setLoading(false);
        return;
      }
      setLoading(true);
      setError(null);
      try {
        const data = await fetchMyStudentProfile(signal);
        setProfile(data);
        setForm(buildInitialForm(user, data));
      } catch (err) {
        if (err.name === 'AbortError') return;
        if (err.status === 404) {
          setProfile(null);
          setForm(buildInitialForm(user, null));
        } else {
          setError(err.message || 'Failed to load your student profile.');
        }
      } finally {
        setLoading(false);
      }
    },
    [isAdmin, user]
  );

  useEffect(() => {
    const controller = new AbortController();
    loadMyProfile(controller.signal);
    return () => controller.abort();
  }, [loadMyProfile]);

  const handleStartEdit = () => {
    if (!profile) return;
    setForm(buildInitialForm(user, profile));
    setIsEditing(true);
    setError(null);
    setSuccess(null);
  };

  const handleCancelEdit = () => {
    setForm(buildInitialForm(user, profile));
    setIsEditing(false);
    setError(null);
  };

  const handleSubmit = async (event) => {
    event.preventDefault();
    setError(null);
    setSuccess(null);

    const parsedCgpa = Number(form.cgpa);
    if (form.cgpa === '' || Number.isNaN(parsedCgpa) || parsedCgpa < 0 || parsedCgpa > 10) {
      setError('CGPA must be a number between 0.0 and 10.0.');
      return;
    }

    if (!form.name.trim() || !form.email.trim() || !form.college.trim() || !form.batch.trim()) {
      setError('Name, email, college, and batch are required.');
      return;
    }

    setSaving(true);
    try {
      const payload = {
        name: form.name.trim(),
        email: form.email.trim(),
        college: form.college.trim(),
        batch: form.batch.trim(),
        cgpa: parsedCgpa,
        skills: form.skills.trim(),
        timezone: form.timezone.trim() || 'UTC',
      };

      const saved = profile
        ? await updateMyStudentProfile(payload)
        : await createMyStudentProfile(payload);

      setProfile(saved);
      setForm(buildInitialForm(user, saved));
      setIsEditing(false);
      setSuccess(
        profile
          ? 'Your student profile has been updated.'
          : 'Your student profile is now created and linked to your account.'
      );

      if (auth?.refreshUser) {
        await auth.refreshUser();
      }
    } catch (err) {
      setError(err.message || 'Unable to save student profile.');
    } finally {
      setSaving(false);
    }
  };

  if (isAdmin) {
    return (
      <div>
        <PageHeader
          title="Student Profile"
          subtitle="Private student profiles are managed individually by each student."
        />
        <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-xs">
          <div className="flex items-start gap-3">
            <div className="rounded-lg bg-indigo-50 p-2.5 text-indigo-600">
              <Shield className="h-5 w-5" />
            </div>
            <div>
              <h2 className="text-base font-semibold text-slate-900">
                Admin Access Restricted for Private Student Profiles
              </h2>
              <p className="mt-1 text-sm text-slate-600">
                To protect student privacy, individual student academic details and credentials can
                only be viewed or edited by the owning student. Use the Admin Dashboard to view
                campus-wide aggregate statistics and user linkage status.
              </p>
              <Link
                to="/admin"
                className="mt-4 inline-flex items-center rounded-lg bg-indigo-600 px-4 py-2 text-xs font-medium text-white hover:bg-indigo-700"
              >
                Go to Admin Dashboard
              </Link>
            </div>
          </div>
        </div>
      </div>
    );
  }

  const showForm = !profile || isEditing;

  return (
    <div>
      <PageHeader
        title="My Student Profile"
        subtitle="Manage your academic details and skills used for eligibility checks, priority ranking, and scheduling."
        rightContent={
          profile &&
          !isEditing && (
            <button
              type="button"
              onClick={handleStartEdit}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50"
            >
              <Edit3 className="h-3.5 w-3.5" />
              Edit Profile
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
        <div className="mb-6 flex items-start gap-3 rounded-xl border border-emerald-200 bg-emerald-50 p-4 text-sm text-emerald-800">
          <CheckCircle2 className="mt-0.5 h-5 w-5 shrink-0 text-emerald-600" />
          <p>{success}</p>
        </div>
      )}

      {loading ? (
        <div className="flex items-center justify-center rounded-xl border border-slate-200 bg-white py-12 text-sm text-slate-500">
          <Loader2 className="mr-2 h-4 w-4 animate-spin" />
          Loading your student profile...
        </div>
      ) : (
        <div className="space-y-6">
          {!profile && (
            <div className="flex items-start gap-3 rounded-xl border border-indigo-200 bg-indigo-50/70 p-5 text-sm text-indigo-900">
              <Sparkles className="mt-0.5 h-5 w-5 shrink-0 text-indigo-600" />
              <div>
                <p className="font-semibold">
                  Welcome{user?.full_name ? `, ${user.full_name}` : ''}! Complete your student
                  profile
                </p>
                <p className="mt-1 text-xs text-indigo-800">
                  Link your academic details once to unlock personalized recruitment priority
                  scores, eligibility checks, preparation plans, and Google Calendar sync.
                </p>
              </div>
            </div>
          )}

          {profile && !isEditing && (
            <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-xs">
              <div className="flex flex-col gap-4 border-b border-slate-100 pb-5 sm:flex-row sm:items-center sm:justify-between">
                <div className="flex items-center gap-3">
                  <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-indigo-50 text-indigo-600">
                    <GraduationCap className="h-6 w-6" />
                  </div>
                  <div>
                    <h2 className="text-lg font-semibold text-slate-900">{profile.name}</h2>
                    <p className="text-xs text-slate-500">{profile.email}</p>
                  </div>
                </div>
                <span className="inline-flex w-fit items-center gap-1.5 rounded-full bg-emerald-50 px-3 py-1 text-xs font-medium text-emerald-700">
                  <CheckCircle2 className="h-3.5 w-3.5" />
                  Profile Linked
                </span>
              </div>

              <dl className="mt-5 grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
                <div className="rounded-lg bg-slate-50 p-3.5">
                  <dt className="text-xs font-medium text-slate-500">College</dt>
                  <dd className="mt-1 text-sm font-semibold text-slate-900">{profile.college}</dd>
                </div>
                <div className="rounded-lg bg-slate-50 p-3.5">
                  <dt className="text-xs font-medium text-slate-500">Graduation Batch</dt>
                  <dd className="mt-1 text-sm font-semibold text-slate-900">{profile.batch}</dd>
                </div>
                <div className="rounded-lg bg-slate-50 p-3.5">
                  <dt className="text-xs font-medium text-slate-500">CGPA</dt>
                  <dd className="mt-1 text-sm font-semibold text-slate-900">{profile.cgpa}</dd>
                </div>
                <div className="rounded-lg bg-slate-50 p-3.5">
                  <dt className="text-xs font-medium text-slate-500">Timezone</dt>
                  <dd className="mt-1 text-sm font-semibold text-slate-900">
                    {profile.timezone || 'UTC'}
                  </dd>
                </div>
              </dl>

              <div className="mt-4 rounded-lg bg-slate-50 p-3.5">
                <p className="text-xs font-medium text-slate-500">Skills</p>
                <p className="mt-1 text-sm text-slate-800">
                  {profile.skills || 'No skills specified yet'}
                </p>
              </div>
            </div>
          )}

          {showForm && (
            <form
              onSubmit={handleSubmit}
              className="rounded-xl border border-slate-200 bg-white p-6 shadow-xs"
            >
              <div className="flex items-center justify-between gap-3">
                <div className="flex items-center gap-2">
                  <User className="h-4 w-4 text-indigo-600" />
                  <h2 className="text-base font-semibold text-slate-900">
                    {profile ? 'Edit Your Profile' : 'Create Your Student Profile'}
                  </h2>
                </div>
                {profile && (
                  <button
                    type="button"
                    onClick={handleCancelEdit}
                    className="rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-600 hover:bg-slate-50"
                  >
                    Cancel
                  </button>
                )}
              </div>

              <div className="mt-5 grid grid-cols-1 gap-4 sm:grid-cols-2">
                <div>
                  <label htmlFor="sp-name" className="block text-xs font-medium text-slate-700">
                    Full Name
                  </label>
                  <input
                    id="sp-name"
                    type="text"
                    required
                    value={form.name}
                    onChange={(e) => setForm({ ...form, name: e.target.value })}
                    placeholder="e.g., Aarav Sharma"
                    className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none"
                  />
                </div>

                <div>
                  <label htmlFor="sp-email" className="block text-xs font-medium text-slate-700">
                    Email Address
                  </label>
                  <input
                    id="sp-email"
                    type="email"
                    required
                    value={form.email}
                    onChange={(e) => setForm({ ...form, email: e.target.value })}
                    placeholder="e.g., aarav@college.edu"
                    className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none"
                  />
                </div>

                <div>
                  <label htmlFor="sp-college" className="block text-xs font-medium text-slate-700">
                    College
                  </label>
                  <input
                    id="sp-college"
                    type="text"
                    required
                    value={form.college}
                    onChange={(e) => setForm({ ...form, college: e.target.value })}
                    placeholder="e.g., NIT Trichy"
                    className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none"
                  />
                </div>

                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label htmlFor="sp-batch" className="block text-xs font-medium text-slate-700">
                      Batch
                    </label>
                    <input
                      id="sp-batch"
                      type="text"
                      required
                      value={form.batch}
                      onChange={(e) => setForm({ ...form, batch: e.target.value })}
                      placeholder="e.g., 2026"
                      className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none"
                    />
                  </div>

                  <div>
                    <label htmlFor="sp-cgpa" className="block text-xs font-medium text-slate-700">
                      CGPA (0–10)
                    </label>
                    <input
                      id="sp-cgpa"
                      type="number"
                      step="0.01"
                      min="0"
                      max="10"
                      required
                      value={form.cgpa}
                      onChange={(e) => setForm({ ...form, cgpa: e.target.value })}
                      placeholder="e.g., 8.6"
                      className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none"
                    />
                  </div>
                </div>

                <div>
                  <label htmlFor="sp-skills" className="block text-xs font-medium text-slate-700">
                    Skills (comma-separated)
                  </label>
                  <input
                    id="sp-skills"
                    type="text"
                    value={form.skills}
                    onChange={(e) => setForm({ ...form, skills: e.target.value })}
                    placeholder="e.g., Python, FastAPI, SQL, React"
                    className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none"
                  />
                </div>

                <div>
                  <label
                    htmlFor="sp-timezone"
                    className="block text-xs font-medium text-slate-700"
                  >
                    Preferred IANA Timezone
                  </label>
                  <select
                    id="sp-timezone"
                    value={form.timezone}
                    onChange={(e) => setForm({ ...form, timezone: e.target.value })}
                    className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none"
                  >
                    {COMMON_TIMEZONES.map((tz) => (
                      <option key={tz} value={tz}>
                        {tz}
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              <div className="mt-5 flex justify-end">
                <button
                  type="submit"
                  disabled={saving}
                  className="inline-flex items-center justify-center gap-2 rounded-lg bg-indigo-600 px-5 py-2.5 text-sm font-medium text-white hover:bg-indigo-700 disabled:opacity-60"
                >
                  {saving && <Loader2 className="h-4 w-4 animate-spin" />}
                  {profile ? 'Save Changes' : 'Create Profile'}
                </button>
              </div>
            </form>
          )}
        </div>
      )}
    </div>
  );
}
