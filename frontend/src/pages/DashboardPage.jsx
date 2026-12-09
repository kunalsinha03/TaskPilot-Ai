import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { ArrowUpRight } from 'lucide-react';
import PageHeader from '../components/PageHeader';
import MetricCard from '../components/MetricCard';
import StatusBadge from '../components/StatusBadge';
import { fetchAnalytics, fetchTasks } from '../services/api';

export default function DashboardPage() {
  const [analytics, setAnalytics] = useState(null);
  const [tasks, setTasks] = useState([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let active = true;

    async function load() {
      try {
        const [stats, taskList] = await Promise.all([fetchAnalytics(), fetchTasks()]);
        if (active) {
          setAnalytics(stats);
          setTasks(taskList.slice(0, 5));
        }
      } catch {
        // Leave empty fallback state if backend is offline
      } finally {
        if (active) setLoading(false);
      }
    }

    load();
    return () => {
      active = false;
    };
  }, []);

  const successRate =
    analytics?.success_rate !== null && analytics?.success_rate !== undefined
      ? `${analytics.success_rate}%`
      : '—';

  return (
    <div>
      <PageHeader
        eyebrow="Overview"
        title="Command Center"
        description="Monitor autonomous task execution, verification outcomes, and system readiness across your workspace."
        action={
          <Link
            to="/workspace"
            className="inline-flex items-center gap-2 px-4 py-2.5 rounded-md bg-[#FF805C] text-[#111111] text-sm font-medium hover:bg-[#FFAA80] transition-colors"
          >
            New Autonomous Task
            <ArrowUpRight size={16} aria-hidden="true" />
          </Link>
        }
      />

      <section aria-label="Key Execution Metrics" aria-busy={loading} className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4 mb-8">
        <MetricCard
          label="Total Tasks"
          value={analytics ? String(analytics.total_tasks) : '0'}
          hint="All submitted objectives"
        />
        <MetricCard
          label="Completed"
          value={analytics ? String(analytics.completed_tasks) : '0'}
          hint="Verified outcomes"
        />
        <MetricCard
          label="Active Tasks"
          value={analytics ? String(analytics.active_tasks) : '0'}
          hint="In agent pipeline"
          accent
        />
        <MetricCard
          label="Success Rate"
          value={successRate}
          hint={
            analytics?.avg_duration_ms
              ? `Avg ${Math.round(analytics.avg_duration_ms / 1000)}s duration`
              : 'Measured on finished runs'
          }
        />
      </section>

      <section aria-label="Recent Tasks and Quick Actions" className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <div className="lg:col-span-2 bg-[#202020] border border-[#343434] rounded-lg p-6">
          <div className="flex items-center justify-between mb-4">
            <h3 className="text-sm font-medium text-[#F5F3EF]">Recent Tasks</h3>
            <Link to="/history" className="text-xs text-[#FF805C] hover:underline">
              View All
            </Link>
          </div>
          {tasks.length === 0 ? (
            <p className="text-sm text-[#A6A29D]">
              Launch an objective from the AI Workspace to populate execution timelines, tool calls, and verification summaries.
            </p>
          ) : (
            <div className="space-y-2.5">
              {tasks.map((item) => (
                <Link
                  key={item.id}
                  to={`/workspace?task=${item.id}`}
                  className="flex items-center justify-between gap-4 p-3.5 rounded-md bg-[#191919] border border-[#343434] hover:border-[#FF805C] transition-colors"
                >
                  <div className="min-w-0">
                    <p className="text-sm text-[#F5F3EF] truncate">{item.objective}</p>
                    <p className="mt-1 text-xs text-[#A6A29D] font-mono">
                      {item.current_stage}
                    </p>
                  </div>
                  <StatusBadge status={item.status} />
                </Link>
              ))}
            </div>
          )}
        </div>

        <div className="bg-[#202020] border border-[#343434] rounded-lg p-6">
          <h3 className="text-sm font-medium text-[#F5F3EF]">Quick Actions</h3>
          <nav aria-label="Quick actions" className="mt-4 space-y-2">
            <Link
              to="/workspace"
              className="block px-3.5 py-2.5 rounded-md bg-[#191919] border border-[#343434] text-sm text-[#F5F3EF] hover:border-[#FF805C] transition-colors"
            >
              Open AI Workspace
            </Link>
            <Link
              to="/workflow"
              className="block px-3.5 py-2.5 rounded-md bg-[#191919] border border-[#343434] text-sm text-[#F5F3EF] hover:border-[#FF805C] transition-colors"
            >
              Inspect Execution Pipeline
            </Link>
            <Link
              to="/tools"
              className="block px-3.5 py-2.5 rounded-md bg-[#191919] border border-[#343434] text-sm text-[#F5F3EF] hover:border-[#FF805C] transition-colors"
            >
              Inspect Tool Registry
            </Link>
            <Link
              to="/settings"
              className="block px-3.5 py-2.5 rounded-md bg-[#191919] border border-[#343434] text-sm text-[#F5F3EF] hover:border-[#FF805C] transition-colors"
            >
              Configure API & Approvals
            </Link>
          </nav>
        </div>
      </section>
    </div>
  );
}
