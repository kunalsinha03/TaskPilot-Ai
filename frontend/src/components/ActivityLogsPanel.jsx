import { Terminal } from 'lucide-react';

export default function ActivityLogsPanel({ logs }) {
  return (
    <section
      aria-label="Activity Logs"
      aria-live="polite"
      className="bg-[#202020] border border-[#343434] rounded-lg p-6"
    >
      <div className="flex items-center gap-2 mb-3">
        <Terminal size={14} aria-hidden="true" className="text-[#FF805C]" />
        <h3 className="text-xs uppercase tracking-[0.15em] text-[#A6A29D]">
          Activity Logs
        </h3>
      </div>
      {logs?.length ? (
        <div className="space-y-2.5 max-h-80 overflow-y-auto pr-1">
          {logs.map((entry, idx) => (
            <div
              key={`${entry.timestamp}-${idx}`}
              className="text-xs border-l-2 border-[#343434] pl-3 py-0.5"
            >
              <p className="font-mono text-[10px] text-[#A6A29D]">
                {entry.stage}
              </p>
              <p
                className={`mt-0.5 ${
                  entry.level === 'error'
                    ? 'text-red-400'
                    : entry.level === 'warning'
                    ? 'text-[#FFAA80]'
                    : entry.level === 'success'
                    ? 'text-[#79C99E]'
                    : 'text-[#F5F3EF]'
                }`}
              >
                {entry.message}
              </p>
            </div>
          ))}
        </div>
      ) : (
        <p className="text-xs text-[#A6A29D]">
          Execution logs will stream here when a task is started.
        </p>
      )}
    </section>
  );
}
