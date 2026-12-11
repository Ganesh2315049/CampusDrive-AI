import { useState } from 'react';
import { NavLink } from 'react-router-dom';
import {
  Activity,
  Briefcase,
  Calendar,
  CheckSquare,
  GraduationCap,
  LayoutDashboard,
  Menu,
  RefreshCw,
  User,
  X,
} from 'lucide-react';
import StatusBadge from './StatusBadge';

const NAV_ITEMS = [
  { to: '/', label: 'Dashboard', icon: LayoutDashboard, end: true },
  { to: '/profile', label: 'Student Profile', icon: User },
  { to: '/opportunities', label: 'Recruitment Opportunities', icon: Briefcase },
  { to: '/preparation', label: 'Preparation Tasks', icon: CheckSquare },
  { to: '/calendar', label: 'Calendar Sync', icon: Calendar },
  { to: '/agent-activity', label: 'Agent Activity', icon: Activity },
];

export default function AppLayout({ children, healthState, onRefreshHealth }) {
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  const badgeStatus = healthState.loading
    ? 'checking'
    : healthState.connected
      ? 'connected'
      : 'disconnected';

  const badgeLabel = healthState.loading
    ? 'Checking API...'
    : healthState.connected
      ? 'API Connected'
      : 'API Disconnected';

  const renderNavLinks = (onNavigate) => (
    <nav className="flex-1 space-y-1 px-3 py-4">
      {NAV_ITEMS.map(({ to, label, icon: Icon, end }) => (
        <NavLink
          key={to}
          to={to}
          end={end}
          onClick={onNavigate}
          className={({ isActive }) =>
            `flex items-center gap-3 rounded-lg px-3 py-2.5 text-sm font-medium transition-colors ${
              isActive
                ? 'bg-indigo-50 text-indigo-700'
                : 'text-slate-600 hover:bg-slate-100 hover:text-slate-900'
            }`
          }
        >
          <Icon className="h-4 w-4 shrink-0" />
          <span>{label}</span>
        </NavLink>
      ))}
    </nav>
  );

  return (
    <div className="flex min-h-screen bg-slate-50">
      {/* Desktop Sidebar */}
      <aside className="hidden w-64 shrink-0 flex-col border-r border-slate-200 bg-white lg:flex">
        <div className="flex h-16 items-center gap-2.5 border-b border-slate-200 px-5">
          <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-indigo-600 text-white">
            <GraduationCap className="h-5 w-5" />
          </div>
          <div>
            <p className="text-sm font-bold tracking-tight text-slate-900">CampusDrive AI</p>
            <p className="text-xs text-slate-500">Recruitment Agent</p>
          </div>
        </div>

        {renderNavLinks(undefined)}

        <div className="border-t border-slate-200 p-4">
          <div className="rounded-lg bg-slate-50 p-3 text-xs text-slate-600">
            <p className="font-medium text-slate-800">Milestone 1 Foundation</p>
            <p className="mt-1 text-slate-500">
              {healthState.data?.database === 'connected'
                ? 'SQLite database ready'
                : 'Waiting for backend'}
            </p>
          </div>
        </div>
      </aside>

      {/* Mobile Sidebar Overlay */}
      {mobileMenuOpen && (
        <div className="fixed inset-0 z-40 flex lg:hidden">
          <div
            className="fixed inset-0 bg-slate-900/40"
            onClick={() => setMobileMenuOpen(false)}
            aria-hidden="true"
          />
          <aside className="relative z-50 flex w-64 flex-col bg-white shadow-xl">
            <div className="flex h-16 items-center justify-between border-b border-slate-200 px-5">
              <div className="flex items-center gap-2.5">
                <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-indigo-600 text-white">
                  <GraduationCap className="h-4 w-4" />
                </div>
                <span className="text-sm font-bold text-slate-900">CampusDrive AI</span>
              </div>
              <button
                type="button"
                onClick={() => setMobileMenuOpen(false)}
                className="rounded-md p-1.5 text-slate-500 hover:bg-slate-100"
                aria-label="Close navigation menu"
              >
                <X className="h-5 w-5" />
              </button>
            </div>
            {renderNavLinks(() => setMobileMenuOpen(false))}
          </aside>
        </div>
      )}

      {/* Main Content Area */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-20 flex h-16 items-center justify-between border-b border-slate-200 bg-white/90 px-4 backdrop-blur-xs sm:px-6">
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => setMobileMenuOpen(true)}
              className="rounded-md p-2 text-slate-600 hover:bg-slate-100 lg:hidden"
              aria-label="Open navigation menu"
            >
              <Menu className="h-5 w-5" />
            </button>
            <span className="text-sm font-medium text-slate-600 lg:hidden">CampusDrive AI</span>
          </div>

          <div className="flex items-center gap-3">
            <StatusBadge status={badgeStatus} label={badgeLabel} />
            <button
              type="button"
              onClick={onRefreshHealth}
              disabled={healthState.loading}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
              title="Re-check backend health"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${healthState.loading ? 'animate-spin' : ''}`} />
              <span className="hidden sm:inline">Refresh</span>
            </button>
          </div>
        </header>

        <main className="mx-auto w-full max-w-6xl flex-1 p-4 sm:p-6 lg:p-8">{children}</main>
      </div>
    </div>
  );
}
