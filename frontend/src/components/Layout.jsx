import { NavLink, Outlet } from 'react-router-dom';
import {
  Activity,
  BarChart3,
  Brain,
  Clock,
  GitBranch,
  LayoutDashboard,
  Settings,
  Sparkles,
  Wrench,
} from 'lucide-react';
import { useHealth } from '../hooks/useHealth';

const NAV_ITEMS = [
  { to: '/', label: 'Dashboard', icon: LayoutDashboard, end: true },
  { to: '/workspace', label: 'AI Workspace', icon: Sparkles },
  { to: '/workflow', label: 'Workflow', icon: GitBranch },
  { to: '/tools', label: 'Tools & Integrations', icon: Wrench },
  { to: '/history', label: 'Task History', icon: Clock },
  { to: '/memory', label: 'Memory', icon: Brain },
  { to: '/analytics', label: 'Analytics', icon: BarChart3 },
  { to: '/settings', label: 'Settings', icon: Settings },
];

export default function Layout() {
  const { health, loading, error } = useHealth();

  return (
    <div className="min-h-screen bg-[#111111] text-[#F5F3EF] flex flex-col md:flex-row">
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:absolute focus:top-3 focus:left-3 focus:z-50 focus:px-3 focus:py-2 focus:rounded focus:bg-[#FF805C] focus:text-[#111111] focus:text-xs focus:font-medium"
      >
        Skip to main content
      </a>
      <aside className="w-full md:w-64 shrink-0 bg-[#191919] border-b md:border-b-0 md:border-r border-[#343434] flex flex-col justify-between">
        <div>
          <div className="px-6 py-6 border-b border-[#343434]">
            <div className="flex items-center gap-2.5">
              <span aria-hidden="true" className="inline-flex h-2.5 w-2.5 rounded-full bg-[#FF805C]" />
              <span className="text-xs uppercase tracking-[0.2em] text-[#A6A29D]">
                Autonomous Platform
              </span>
            </div>
            <h1 className="mt-2 font-[var(--font-display)] text-3xl tracking-tight text-[#F5F3EF]">
              TaskPilot AI
            </h1>
            <p className="mt-1 text-xs text-[#A6A29D]">
              You Set the Goal. AI Gets It Done.
            </p>
          </div>

          <nav aria-label="Primary navigation" className="p-3 space-y-1">
            {NAV_ITEMS.map(({ to, label, icon: Icon, end }) => (
              <NavLink
                key={to}
                to={to}
                end={end}
                className={({ isActive }) =>
                  `flex items-center gap-3 px-3 py-2.5 rounded-md text-sm transition-colors border ${
                    isActive
                      ? 'bg-[#202020] text-[#F5F3EF] border-[#343434]'
                      : 'text-[#A6A29D] border-transparent hover:text-[#F5F3EF] hover:bg-[#202020]/50'
                  }`
                }
              >
                {({ isActive }) => (
                  <>
                    <Icon
                      size={16}
                      aria-hidden="true"
                      className={isActive ? 'text-[#FF805C]' : 'text-[#A6A29D]'}
                    />
                    <span>{label}</span>
                  </>
                )}
              </NavLink>
            ))}
          </nav>
        </div>

        <div
          aria-live="polite"
          className="p-4 m-3 rounded-md bg-[#202020] border border-[#343434]"
        >
          <div className="flex items-center justify-between text-xs">
            <span className="text-[#A6A29D] flex items-center gap-1.5">
              <Activity size={13} aria-hidden="true" />
              Engine Status
            </span>
            {loading ? (
              <span className="text-[#A6A29D]">Checking...</span>
            ) : error ? (
              <span className="text-[#FF805C]">Offline</span>
            ) : (
              <span className="text-[#79C99E] flex items-center gap-1.5">
                <span aria-hidden="true" className="h-1.5 w-1.5 rounded-full bg-[#79C99E]" />
                {health?.status === 'ok' ? 'Connected' : 'Ready'}
              </span>
            )}
          </div>
          <p className="mt-1.5 text-[11px] text-[#A6A29D] font-mono truncate">
            {error ? 'Start backend on :8000' : health?.environment || 'development'}
          </p>
        </div>
      </aside>

      <main id="main-content" className="flex-1 min-w-0">
        <div className="max-w-7xl mx-auto px-6 py-8 md:px-10 md:py-10">
          <Outlet />
        </div>
      </main>
    </div>
  );
}
