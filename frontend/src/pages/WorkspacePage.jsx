import { useEffect, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import {
  AlertTriangle,
  CheckCircle2,
  HelpCircle,
  Play,
  ShieldAlert,
  Square,
  Terminal,
  XCircle,
} from 'lucide-react';
import PageHeader from '../components/PageHeader';
import StatusBadge from '../components/StatusBadge';
import { approveTaskStep, cancelTask, clarifyTask, createTask, fetchTask } from '../services/api';

const SUGGESTED_PROMPTS = [
  'Inspect the FastAPI repository fastmcp or fastapi/fastapi on GitHub and summarize its metrics.',
  'Research recent LangGraph multi-agent orchestration patterns and outline key trade-offs.',
  'Analyze how an autonomous agent should verify outputs and design a checklist.',
];

const ACTIVE_STATUSES = new Set(['pending', 'planning', 'executing', 'verifying']);

export default function WorkspacePage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const [objective, setObjective] = useState('');
  const [priority, setPriority] = useState('normal');
  const [task, setTask] = useState(null);
  const [clarificationAnswer, setClarificationAnswer] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [actionBusy, setActionBusy] = useState(false);
  const [error, setError] = useState(null);

  const taskIdFromUrl = searchParams.get('task');

  useEffect(() => {
    if (!taskIdFromUrl) {
      setTask(null);
      return;
    }
    let active = true;

    async function load() {
      try {
        const loaded = await fetchTask(taskIdFromUrl);
        if (active) {
          setTask(loaded);
          setObjective(loaded.objective);
          setPriority(loaded.priority || 'normal');
          setError(null);
        }
      } catch (err) {
        if (active) setError(err.message);
      }
    }

    load();
    return () => {
      active = false;
    };
  }, [taskIdFromUrl]);

  useEffect(() => {
    if (!task?.id || !ACTIVE_STATUSES.has(task.status)) return;

    const timer = setInterval(async () => {
      try {
        const latest = await fetchTask(task.id);
        setTask(latest);
      } catch {
        // Keep current view if transient poll fails
      }
    }, 1000);

    return () => clearInterval(timer);
  }, [task?.id, task?.status]);

  async function handleLaunch(e) {
    e.preventDefault();
    if (!objective.trim() || submitting) return;

    setSubmitting(true);
    setError(null);
    try {
      const created = await createTask({ objective: objective.trim(), priority });
      setTask(created);
      setSearchParams({ task: created.id });
    } catch (err) {
      setError(err.message || 'Failed to launch task');
    } finally {
      setSubmitting(false);
    }
  }

  async function handleApproval(approved) {
    if (!task || actionBusy) return;
    setActionBusy(true);
    setError(null);
    try {
      const updated = await approveTaskStep(task.id, { approved });
      setTask(updated);
    } catch (err) {
      setError(err.message);
    } finally {
      setActionBusy(false);
    }
  }

  async function handleCancel() {
    if (!task || actionBusy) return;
    setActionBusy(true);
    setError(null);
    try {
      const updated = await cancelTask(task.id);
      setTask(updated);
    } catch (err) {
      setError(err.message);
    } finally {
      setActionBusy(false);
    }
  }

  async function handleClarify(e) {
    e.preventDefault();
    if (!task || !clarificationAnswer.trim() || actionBusy) return;
    setActionBusy(true);
    setError(null);
    try {
      const updated = await clarifyTask(task.id, clarificationAnswer.trim());
      setClarificationAnswer('');
      setTask(updated);
    } catch (err) {
      setError(err.message);
    } finally {
      setActionBusy(false);
    }
  }

  const isActive =
    task &&
    (ACTIVE_STATUSES.has(task.status) ||
      task.status === 'awaiting_approval' ||
      task.status === 'awaiting_clarification');
  const pendingStep =
    task?.status === 'awaiting_approval' && task?.plan?.steps
      ? task.plan.steps.find((s) => s.id === task.pending_approval_step_id)
      : null;

  return (
    <div>
      <PageHeader
        eyebrow="AI Workspace"
        title="Autonomous Operator"
        description="Describe an objective in natural language. TaskPilot AI decomposes the goal, selects tools, executes steps, and verifies the result."
        action={
          isActive && (
            <button
              type="button"
              onClick={handleCancel}
              disabled={actionBusy}
              className="inline-flex items-center gap-2 px-4 py-2 rounded-md bg-[#202020] border border-[#343434] text-sm text-[#F5F3EF] hover:border-[#FF805C] disabled:opacity-50 transition-colors"
            >
              <Square size={14} className="text-[#FF805C]" />
              Cancel Task
            </button>
          )
        }
      />

      {error && (
        <div className="mb-6 p-4 rounded-md bg-red-500/10 border border-red-500/40 text-sm text-red-300 flex items-start gap-2.5">
          <AlertTriangle size={16} className="shrink-0 mt-0.5" />
          <span>{error}</span>
        </div>
      )}

      {task?.status === 'awaiting_clarification' && task?.clarification_question && (
        <form
          onSubmit={handleClarify}
          className="mb-6 p-5 rounded-lg bg-[#202020] border border-[#FFAA80] space-y-3"
        >
          <div className="flex items-start gap-3">
            <HelpCircle size={20} className="text-[#FFAA80] shrink-0 mt-0.5" />
            <div>
              <p className="text-xs uppercase tracking-[0.15em] text-[#FFAA80]">
                Clarification Needed
              </p>
              <p className="mt-1 text-sm text-[#F5F3EF]">{task.clarification_question}</p>
            </div>
          </div>
          <div className="flex flex-col sm:flex-row gap-2">
            <input
              type="text"
              aria-label="Clarification answer"
              value={clarificationAnswer}
              onChange={(e) => setClarificationAnswer(e.target.value)}
              placeholder="Provide details so the agent can continue..."
              className="flex-1 rounded-md bg-[#191919] border border-[#343434] px-3.5 py-2 text-sm text-[#F5F3EF] placeholder-[#A6A29D]/60 focus:outline-none focus:border-[#FF805C]"
            />
            <button
              type="submit"
              disabled={!clarificationAnswer.trim() || actionBusy}
              className="px-4 py-2 rounded-md bg-[#FF805C] text-[#111111] text-xs font-medium hover:bg-[#FFAA80] disabled:opacity-40"
            >
              Submit & Resume
            </button>
          </div>
        </form>
      )}

      {pendingStep && (
        <div className="mb-6 p-5 rounded-lg bg-[#202020] border border-[#FF805C] flex flex-col md:flex-row md:items-center md:justify-between gap-4">
          <div className="flex items-start gap-3">
            <ShieldAlert size={20} className="text-[#FF805C] shrink-0 mt-0.5" />
            <div>
              <p className="text-xs uppercase tracking-[0.15em] text-[#FF805C]">
                Human Approval Required
              </p>
              <p className="mt-1 text-sm font-medium text-[#F5F3EF]">
                {pendingStep.title} ({pendingStep.tool_name})
              </p>
              <p className="mt-1 text-xs text-[#A6A29D]">{pendingStep.description}</p>
            </div>
          </div>
          <div className="flex items-center gap-2 shrink-0">
            <button
              type="button"
              disabled={actionBusy}
              onClick={() => handleApproval(false)}
              className="px-3.5 py-2 rounded-md bg-[#191919] border border-[#343434] text-xs font-medium text-[#A6A29D] hover:text-[#F5F3EF] disabled:opacity-50"
            >
              Reject & Cancel
            </button>
            <button
              type="button"
              disabled={actionBusy}
              onClick={() => handleApproval(true)}
              className="px-4 py-2 rounded-md bg-[#FF805C] text-[#111111] text-xs font-medium hover:bg-[#FFAA80] disabled:opacity-50"
            >
              Approve & Continue
            </button>
          </div>
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <div className="lg:col-span-2 space-y-6">
          <form
            onSubmit={handleLaunch}
            className="bg-[#202020] border border-[#343434] rounded-lg p-6"
          >
            <label
              htmlFor="objective-input"
              className="block text-xs uppercase tracking-[0.15em] text-[#A6A29D] mb-3"
            >
              Task Objective
            </label>
            <textarea
              id="objective-input"
              rows={4}
              value={objective}
              onChange={(e) => setObjective(e.target.value)}
              placeholder="Describe what you want accomplished..."
              className="w-full rounded-md bg-[#191919] border border-[#343434] px-4 py-3 text-sm text-[#F5F3EF] placeholder-[#A6A29D]/60 focus:outline-none focus:border-[#FF805C]"
            />

            <div className="mt-4 flex flex-wrap items-center justify-between gap-4">
              <div className="flex items-center gap-2">
                <span className="text-xs text-[#A6A29D]">Priority:</span>
                {['low', 'normal', 'high'].map((level) => (
                  <button
                    key={level}
                    type="button"
                    aria-pressed={priority === level}
                    onClick={() => setPriority(level)}
                    className={`px-3 py-1 rounded text-xs capitalize border transition-colors ${
                      priority === level
                        ? 'bg-[#FF805C]/15 text-[#FF805C] border-[#FF805C]'
                        : 'bg-[#191919] text-[#A6A29D] border-[#343434] hover:text-[#F5F3EF]'
                    }`}
                  >
                    {level}
                  </button>
                ))}
              </div>

              <div className="flex items-center gap-2">
                {task && !isActive && (
                  <button
                    type="button"
                    onClick={() => {
                      setTask(null);
                      setObjective('');
                      setSearchParams({});
                    }}
                    className="px-3.5 py-2 rounded-md bg-[#191919] border border-[#343434] text-sm text-[#A6A29D] hover:text-[#F5F3EF] transition-colors"
                  >
                    New Task
                  </button>
                )}
                <button
                  type="submit"
                  disabled={!objective.trim() || submitting}
                  className="inline-flex items-center gap-2 px-4 py-2 rounded-md bg-[#FF805C] text-[#111111] text-sm font-medium hover:bg-[#FFAA80] disabled:opacity-40 disabled:cursor-not-allowed transition-colors"
                >
                  <Play size={15} />
                  {submitting ? 'Launching...' : 'Plan & Execute'}
                </button>
              </div>
            </div>
          </form>

          {!task && (
            <div className="bg-[#202020] border border-[#343434] rounded-lg p-6">
              <h3 className="text-xs uppercase tracking-[0.15em] text-[#A6A29D] mb-3">
                Suggested Objectives
              </h3>
              <div className="space-y-2">
                {SUGGESTED_PROMPTS.map((prompt) => (
                  <button
                    key={prompt}
                    type="button"
                    onClick={() => setObjective(prompt)}
                    className="w-full text-left px-3.5 py-2.5 rounded-md bg-[#191919] border border-[#343434] text-sm text-[#A6A29D] hover:text-[#F5F3EF] hover:border-[#FF805C] transition-colors"
                  >
                    {prompt}
                  </button>
                ))}
              </div>
            </div>
          )}

          {task?.plan && (
            <div className="bg-[#202020] border border-[#343434] rounded-lg p-6">
              <div className="flex flex-wrap items-center justify-between gap-2 pb-4 border-b border-[#343434]">
                <div>
                  <p className="text-xs uppercase tracking-[0.15em] text-[#A6A29D]">
                    Task Breakdown
                  </p>
                  <h3 className="mt-1 text-base font-medium text-[#F5F3EF]">
                    {task.plan.objective_summary}
                  </h3>
                </div>
                <div className="flex items-center gap-2">
                  <span className="px-2.5 py-0.5 rounded text-[11px] font-mono bg-[#191919] border border-[#343434] text-[#A6A29D]">
                    {task.plan.complexity}
                  </span>
                  <StatusBadge status={task.status} />
                </div>
              </div>

              <div className="mt-4 space-y-3">
                {task.plan.steps.map((step, index) => (
                  <div
                    key={step.id}
                    className="p-4 rounded-md bg-[#191919] border border-[#343434]"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2.5">
                        <span className="text-xs font-mono text-[#FF805C]">
                          0{index + 1}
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
            </div>
          )}

          {task?.final_output && (
            <div className="bg-[#202020] border border-[#343434] rounded-lg p-6">
              <p className="text-xs uppercase tracking-[0.15em] text-[#79C99E] mb-2">
                Final Outcome
              </p>
              <div className="whitespace-pre-wrap text-sm text-[#F5F3EF] leading-relaxed">
                {task.final_output}
              </div>
            </div>
          )}
        </div>

        <div className="space-y-6">
          <div className="bg-[#202020] border border-[#343434] rounded-lg p-6 space-y-4">
            <div className="flex items-center justify-between">
              <h3 className="text-xs uppercase tracking-[0.15em] text-[#A6A29D]">
                Agent Status
              </h3>
              <StatusBadge status={task?.status || 'pending'} />
            </div>

            <div>
              <p className="text-xs text-[#A6A29D]">Current Pipeline Stage</p>
              <p className="mt-1 text-sm font-medium text-[#F5F3EF]">
                {task?.current_stage || 'Awaiting Objective'}
              </p>
              {task?.duration_ms && (
                <p className="mt-1 text-xs font-mono text-[#A6A29D]">
                  Execution time: {(task.duration_ms / 1000).toFixed(2)}s
                </p>
              )}
            </div>

            {task?.plan && (
              <div>
                <p className="text-xs text-[#A6A29D]">Selected Tools</p>
                <div className="mt-2 flex flex-wrap gap-1.5">
                  {task.plan.selected_tools.map((toolName) => (
                    <span
                      key={toolName}
                      className="px-2 py-0.5 rounded text-xs font-mono bg-[#191919] border border-[#343434] text-[#F5F3EF]"
                    >
                      {toolName}
                    </span>
                  ))}
                </div>
              </div>
            )}

            <div className="pt-4 border-t border-[#343434]">
              <p className="text-xs text-[#A6A29D]">Verification Status</p>
              {task?.verification ? (
                <div className="mt-2 space-y-1.5">
                  <div className="flex items-center gap-2 text-sm">
                    {task.verification.passed ? (
                      <CheckCircle2 size={16} className="text-[#79C99E]" />
                    ) : (
                      <XCircle size={16} className="text-red-400" />
                    )}
                    <span className="text-[#F5F3EF]">
                      {task.verification.passed ? 'Verified' : 'Failed Verification'} (
                      {Math.round(task.verification.confidence * 100)}%)
                    </span>
                  </div>
                  <p className="text-xs text-[#A6A29D]">{task.verification.summary}</p>
                  {task.verification.evidence?.length > 0 && (
                    <ul className="mt-2 space-y-1 text-[11px] font-mono text-[#79C99E] list-disc list-inside">
                      {task.verification.evidence.map((item, idx) => (
                        <li key={idx}>{item}</li>
                      ))}
                    </ul>
                  )}
                </div>
              ) : (
                <p className="mt-1 text-sm text-[#F5F3EF] font-mono">
                  {task ? task.status.toUpperCase() : 'IDLE'}
                </p>
              )}
            </div>
          </div>

          <div className="bg-[#202020] border border-[#343434] rounded-lg p-6">
            <div className="flex items-center gap-2 mb-3">
              <Terminal size={14} className="text-[#FF805C]" />
              <h3 className="text-xs uppercase tracking-[0.15em] text-[#A6A29D]">
                Activity Logs
              </h3>
            </div>
            {task?.logs?.length ? (
              <div className="space-y-2.5 max-h-80 overflow-y-auto pr-1">
                {task.logs.map((entry, idx) => (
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
          </div>
        </div>
      </div>
    </div>
  );
}
