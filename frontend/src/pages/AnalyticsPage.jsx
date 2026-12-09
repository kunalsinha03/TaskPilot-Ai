import { useEffect, useState } from 'react';
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import PageHeader from '../components/PageHeader';
import MetricCard from '../components/MetricCard';
import { fetchAnalytics } from '../services/api';

export default function AnalyticsPage() {
  const [analytics, setAnalytics] = useState(null);

  useEffect(() => {
    let active = true;
    fetchAnalytics()
      .then((data) => {
        if (active) setAnalytics(data);
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, []);

  const successRate =
    analytics?.success_rate !== null && analytics?.success_rate !== undefined
      ? `${analytics.success_rate}%`
      : '—';
  const failureRate =
    analytics?.failure_rate !== null && analytics?.failure_rate !== undefined
      ? `${analytics.failure_rate}%`
      : '—';
  const avgDuration = analytics?.avg_duration_ms
    ? `${(analytics.avg_duration_ms / 1000).toFixed(1)}s`
    : '—';

  return (
    <div>
      <PageHeader
        eyebrow="Telemetry"
        title="Execution Analytics"
        description="Success rates, failure recovery metrics, average execution latency, and tool distribution."
      />

      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 mb-6">
        <MetricCard
          label="Success Rate"
          value={successRate}
          hint={`${analytics?.completed_tasks ?? 0} completed runs`}
        />
        <MetricCard
          label="Failure Rate"
          value={failureRate}
          hint={`${analytics?.failed_tasks ?? 0} failed runs`}
        />
        <MetricCard
          label="Avg Duration"
          value={avgDuration}
          hint="Measured per workflow"
          accent
        />
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <section
          aria-label="Tool Invocation Distribution"
          className="bg-[#202020] border border-[#343434] rounded-lg p-6"
        >
          <h3 className="text-xs uppercase tracking-[0.15em] text-[#A6A29D] mb-4">
            Tool Invocation Distribution
          </h3>
          {analytics?.tool_usage?.length > 0 ? (
            <div className="h-64 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={analytics.tool_usage}>
                  <XAxis dataKey="tool" stroke="#A6A29D" fontSize={12} />
                  <YAxis stroke="#A6A29D" fontSize={12} allowDecimals={false} />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: '#191919',
                      borderColor: '#343434',
                      color: '#F5F3EF',
                    }}
                  />
                  <Bar dataKey="count" fill="#FF805C" radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          ) : (
            <p className="text-sm text-[#A6A29D]">
              Tool usage charts will populate automatically once task steps execute.
            </p>
          )}
        </section>

        <section
          aria-label="Daily Activity Trends"
          className="bg-[#202020] border border-[#343434] rounded-lg p-6"
        >
          <h3 className="text-xs uppercase tracking-[0.15em] text-[#A6A29D] mb-4">
            Daily Activity Trends
          </h3>
          {analytics?.activity_trends?.length > 0 ? (
            <div className="h-64 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={analytics.activity_trends}>
                  <XAxis dataKey="date" stroke="#A6A29D" fontSize={12} />
                  <YAxis stroke="#A6A29D" fontSize={12} allowDecimals={false} />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: '#191919',
                      borderColor: '#343434',
                      color: '#F5F3EF',
                    }}
                  />
                  <Area
                    type="monotone"
                    dataKey="completed"
                    stroke="#79C99E"
                    fill="#79C99E"
                    fillOpacity={0.2}
                  />
                  <Area
                    type="monotone"
                    dataKey="total"
                    stroke="#FF805C"
                    fill="#FF805C"
                    fillOpacity={0.15}
                  />
                </AreaChart>
              </ResponsiveContainer>
            </div>
          ) : (
            <p className="text-sm text-[#A6A29D]">
              Daily task volume and completion trends will appear after your first runs.
            </p>
          )}
        </section>
      </div>
    </div>
  );
}
