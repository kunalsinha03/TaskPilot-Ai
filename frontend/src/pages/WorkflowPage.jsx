import { useEffect, useState } from 'react';
import PageHeader from '../components/PageHeader';
import StatusBadge from '../components/StatusBadge';
import { fetchTasks } from '../services/api';

const PIPELINE_STAGES = [
  'User Input',
  'AI Task Understanding',
  'Task Decomposition',
  'Execution Planning',
  'Decision Engine',
  'Tool Selection',
  'Tool Execution',
  'Result Verification',
  'Final Result',
];

export default function WorkflowPage() {
  const [latestTask, setLatestTask] = useState(null);

  useEffect(() => {
    let active = true;
    fetchTasks()
      .then((list) => {
        if (active && list.length > 0) setLatestTask(list[0]);
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (!latestTask || !['pending', 'planning', 'executing', 'verifying'].includes(latestTask.status)) {
      return;
    }
    const timer = setInterval(() => {
      fetchTasks()
        .then((list) => {
          if (list.length > 0) setLatestTask(list[0]);
        })
        .catch(() => {});
    }, 1500);
    return () => clearInterval(timer);
  }, [latestTask?.id, latestTask?.status]);

  const currentIdx = latestTask
    ? PIPELINE_STAGES.indexOf(latestTask.current_stage)
    : -1;

  return (
    <div>
      <PageHeader
        eyebrow="Orchestration"
        title="Execution Pipeline"
        description="Inspect the LangGraph state-machine stages from natural-language intent to verified completion."
      />

      {latestTask && (
        <div className="mb-6 bg-[#202020] border border-[#343434] rounded-lg p-5 flex flex-wrap items-center justify-between gap-4">
          <div>
            <p className="text-xs uppercase tracking-[0.15em] text-[#A6A29D]">
              Latest Tracked Task
            </p>
            <p className="mt-1 text-sm font-medium text-[#F5F3EF]">
              {latestTask.objective}
            </p>
          </div>
          <StatusBadge status={latestTask.status} />
        </div>
      )}

      <section aria-label="Execution Pipeline Stages" className="bg-[#202020] border border-[#343434] rounded-lg p-6">
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
          {PIPELINE_STAGES.map((stage, index) => {
            const isCurrent = index === currentIdx;
            const isPassed = currentIdx > index;
            return (
              <div
                key={stage}
                aria-current={isCurrent ? 'step' : undefined}
                className={`p-4 rounded-md bg-[#191919] border ${
                  isCurrent
                    ? 'border-[#FF805C]'
                    : isPassed
                    ? 'border-[#79C99E]/50'
                    : 'border-[#343434]'
                }`}
              >
                <div className="flex items-center justify-between">
                  <span className="text-xs font-mono text-[#FF805C]">
                    0{index + 1}
                  </span>
                  {isCurrent && (
                    <span className="text-[10px] font-mono uppercase text-[#FF805C]">
                      Active Stage
                    </span>
                  )}
                  {isPassed && (
                    <span className="text-[10px] font-mono uppercase text-[#79C99E]">
                      Passed
                    </span>
                  )}
                </div>
                <p className="mt-1.5 text-sm font-medium text-[#F5F3EF]">{stage}</p>
              </div>
            );
          })}
        </div>
      </section>

      {latestTask?.plan?.steps?.length > 0 && (
        <section aria-label="Tool Connections for Latest Plan" className="mt-6 bg-[#202020] border border-[#343434] rounded-lg p-6">
          <h3 className="text-xs uppercase tracking-[0.15em] text-[#A6A29D] mb-4">
            Tool Connections for Latest Plan
          </h3>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            {latestTask.plan.steps.map((step) => (
              <div
                key={step.id}
                className="p-4 rounded-md bg-[#191919] border border-[#343434] flex items-center justify-between gap-3"
              >
                <div>
                  <p className="text-sm text-[#F5F3EF]">{step.title}</p>
                  <p className="mt-1 text-xs font-mono text-[#FFAA80]">
                    tool: {step.tool_name}
                  </p>
                </div>
                <StatusBadge status={step.status} />
              </div>
            ))}
          </div>
        </section>
      )}
    </div>
  );
}
