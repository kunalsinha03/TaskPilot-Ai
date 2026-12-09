import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Search } from 'lucide-react';
import PageHeader from '../components/PageHeader';
import StatusBadge from '../components/StatusBadge';
import { fetchTasks } from '../services/api';

export default function HistoryPage() {
  const [tasks, setTasks] = useState([]);
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [error, setError] = useState(null);

  useEffect(() => {
    let active = true;
    setLoading(true);
    fetchTasks({ status: statusFilter, search })
      .then((data) => {
        if (active) {
          setTasks(data);
          setError(null);
        }
      })
      .catch((err) => {
        if (active) setError(err.message);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [statusFilter, search]);

  return (
    <div>
      <PageHeader
        eyebrow="Audit Log"
        title="Task History"
        description="Review past autonomous executions, durations, tools invoked, and verification outcomes."
      />

      {error && (
        <p role="alert" className="mb-4 text-sm text-[#FF805C]">
          Could not load task history: {error}
        </p>
      )}

      <div className="mb-6 flex flex-col sm:flex-row gap-3">
        <div className="relative flex-1">
          <Search
            size={15}
            aria-hidden="true"
            className="absolute left-3.5 top-1/2 -translate-y-1/2 text-[#A6A29D]"
          />
          <input
            type="text"
            aria-label="Search task history"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search objectives or intent..."
            className="w-full pl-10 pr-4 py-2.5 rounded-md bg-[#202020] border border-[#343434] text-sm text-[#F5F3EF] placeholder-[#A6A29D] focus:outline-none focus:border-[#FF805C]"
          />
        </div>
        <select
          aria-label="Filter tasks by status"
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="px-3.5 py-2.5 rounded-md bg-[#202020] border border-[#343434] text-sm text-[#F5F3EF] focus:outline-none focus:border-[#FF805C]"
        >
          <option value="">All Statuses</option>
          <option value="completed">Completed</option>
          <option value="awaiting_approval">Awaiting Approval</option>
          <option value="executing">Executing</option>
          <option value="failed">Failed</option>
          <option value="cancelled">Cancelled</option>
        </select>
      </div>

      <section
        aria-label="Task History List"
        aria-busy={loading}
        className="bg-[#202020] border border-[#343434] rounded-lg divide-y divide-[#343434]"
      >
        {loading ? (
          <p className="p-6 text-sm text-[#A6A29D]">Loading task history...</p>
        ) : tasks.length === 0 ? (
          <p className="p-6 text-sm text-[#A6A29D]">
            No matching task executions found.
          </p>
        ) : (
          tasks.map((item) => (
            <Link
              key={item.id}
              to={`/workspace?task=${item.id}`}
              className="p-5 flex flex-col sm:flex-row sm:items-center justify-between gap-4 hover:bg-[#191919]/60 transition-colors"
            >
              <div className="min-w-0">
                <p className="text-sm font-medium text-[#F5F3EF] truncate">
                  {item.objective}
                </p>
                <div className="mt-1.5 flex flex-wrap items-center gap-3 text-xs text-[#A6A29D] font-mono">
                  <span>id: {item.id}</span>
                  <span>
                    duration:{' '}
                    {item.duration_ms ? `${(item.duration_ms / 1000).toFixed(1)}s` : '—'}
                  </span>
                  {item.plan?.selected_tools?.length > 0 && (
                    <span>tools: {item.plan.selected_tools.join(', ')}</span>
                  )}
                </div>
              </div>
              <StatusBadge status={item.status} />
            </Link>
          ))
        )}
      </section>
    </div>
  );
}
