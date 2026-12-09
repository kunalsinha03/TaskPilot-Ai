import StatusBadge from './StatusBadge';

export default function StepBreakdownCard({ plan, taskStatus }) {
  if (!plan) return null;

  return (
    <section
      aria-label="Task Breakdown"
      className="bg-[#202020] border border-[#343434] rounded-lg p-6"
    >
      <div className="flex flex-wrap items-center justify-between gap-2 pb-4 border-b border-[#343434]">
        <div>
          <p className="text-xs uppercase tracking-[0.15em] text-[#A6A29D]">
            Task Breakdown
          </p>
          <h3 className="mt-1 text-base font-medium text-[#F5F3EF]">
            {plan.objective_summary}
          </h3>
        </div>
        <div className="flex items-center gap-2">
          <span className="px-2.5 py-0.5 rounded text-[11px] font-mono bg-[#191919] border border-[#343434] text-[#A6A29D]">
            {plan.complexity}
          </span>
          <StatusBadge status={taskStatus} />
        </div>
      </div>

      <div className="mt-4 space-y-3">
        {plan.steps.map((step, index) => (
          <div
            key={step.id}
            className="p-4 rounded-md bg-[#191919] border border-[#343434]"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2.5">
                <span className="text-xs font-mono text-[#FF805C]">
                  {String(index + 1).padStart(2, '0')}
                </span>
                <span className="text-sm font-medium text-[#F5F3EF]">
                  {step.title}
                </span>
              </div>
              <div className="flex items-center gap-2">
                {step.attempts > 1 && (
                  <span className="px-2 py-0.5 rounded text-[11px] font-mono bg-[#FFAA80]/15 border border-[#FFAA80]/40 text-[#FFAA80]">
                    Attempt {step.attempts}/3
                  </span>
                )}
                <span className="px-2 py-0.5 rounded text-[11px] font-mono bg-[#202020] border border-[#343434] text-[#FFAA80]">
                  {step.tool_name}
                </span>
                <StatusBadge status={step.status} />
              </div>
            </div>
            <p className="mt-1.5 text-xs text-[#A6A29D]">{step.description}</p>
            {step.error && (
              <p className="mt-2 text-xs text-red-400 font-mono">{step.error}</p>
            )}
            {step.output && (
              <pre className="mt-3 p-3 rounded bg-[#111111] border border-[#343434] text-xs text-[#F5F3EF]/90 font-mono overflow-x-auto max-h-40">
                {typeof step.output === 'string'
                  ? step.output
                  : JSON.stringify(step.output, null, 2)}
              </pre>
            )}
          </div>
        ))}
      </div>
    </section>
  );
}
