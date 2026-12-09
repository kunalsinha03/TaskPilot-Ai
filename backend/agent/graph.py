"""LangGraph autonomous execution pipeline for TaskPilot AI."""

import json
import logging
import time
from typing import Any, Dict, List, Optional, TypedDict

from langgraph.graph import END, StateGraph

from agent.planner import GeminiPlanner, PlannerError
from agent.schemas import (
    ExecutionStep,
    PipelineStage,
    StepStatus,
    TaskRecord,
    TaskStatus,
)
from memory.memory_store import MemoryCategory, MemoryRecord, MemoryStore
from memory.settings_store import SettingsStore
from memory.store import TaskStore
from security import detect_prompt_injection, redact_secrets
from tools.registry import ToolExecutionError, ToolRegistry

logger = logging.getLogger("taskpilot.graph")


class AgentGraphState(TypedDict, total=False):
    task_id: str
    next_step_id: Optional[str]
    awaiting_approval: bool
    done: bool


class AutonomousAgentRunner:
    """Orchestrates task understanding, planning, tool execution, recovery, and verification."""

    def __init__(
        self,
        store: TaskStore,
        registry: ToolRegistry,
        planner: GeminiPlanner,
        memory_store: Optional[MemoryStore] = None,
        settings_store: Optional[SettingsStore] = None,
    ):
        self._store = store
        self._registry = registry
        self._planner = planner
        self._memory_store = memory_store
        self._settings_store = settings_store
        self._graph = self._build_graph()

    def _build_graph(self):
        workflow = StateGraph(AgentGraphState)

        workflow.add_node("understand_and_plan", self._understand_and_plan_node)
        workflow.add_node("decision_engine", self._decision_engine_node)
        workflow.add_node("execute_step", self._execute_step_node)
        workflow.add_node("verify_results", self._verify_results_node)

        workflow.set_entry_point("understand_and_plan")
        workflow.add_conditional_edges(
            "understand_and_plan",
            self._route_after_plan,
            {
                "decision_engine": "decision_engine",
                "end": END,
            },
        )
        workflow.add_conditional_edges(
            "decision_engine",
            self._route_after_decision,
            {
                "execute_step": "execute_step",
                "verify_results": "verify_results",
                "end": END,
            },
        )
        workflow.add_edge("execute_step", "decision_engine")
        workflow.add_edge("verify_results", END)

        return workflow.compile()

    def run_task(self, task_id: str) -> TaskRecord:
        """Start or resume autonomous execution for the given task ID."""
        self._graph.invoke(
            {
                "task_id": task_id,
                "next_step_id": None,
                "awaiting_approval": False,
                "done": False,
            }
        )
        task = self._store.get(task_id)
        if not task:
            raise ValueError(f"Task '{task_id}' not found.")
        return task

    def _understand_and_plan_node(self, state: AgentGraphState) -> AgentGraphState:
        task_id = state["task_id"]
        task = self._store.get(task_id)
        if not task:
            return {"done": True}

        if task.status == TaskStatus.CANCELLED:
            return {"done": True}

        # When resuming after human approval, skip re-planning
        if task.plan is not None:
            self._store.append_log(
                task_id,
                PipelineStage.DECISION.value,
                "Resuming approved execution plan.",
            )
            return {"done": False}

        task.status = TaskStatus.PLANNING
        task.current_stage = PipelineStage.UNDERSTANDING
        self._store.update(task)

        effective_objective = task.objective
        if task.clarification_answer:
            effective_objective = f"{task.objective}\n\nUser clarification: {task.clarification_answer}"

        injection_reason = detect_prompt_injection(effective_objective)
        if injection_reason:
            task.status = TaskStatus.FAILED
            task.error = injection_reason
            task.final_output = injection_reason
            self._store.update(task)
            self._store.append_log(task_id, PipelineStage.UNDERSTANDING.value, injection_reason, level="error")
            return {"done": True}

        if not task.clarification_answer:
            clarification = self._planner.check_ambiguity(task.objective)
            if clarification:
                task.status = TaskStatus.AWAITING_CLARIFICATION
                task.clarification_question = clarification
                self._store.update(task)
                self._store.append_log(
                    task_id,
                    PipelineStage.UNDERSTANDING.value,
                    f"Clarification requested: {clarification}",
                    level="warning",
                )
                return {"done": True}

        self._store.append_log(
            task_id,
            PipelineStage.UNDERSTANDING.value,
            f"Analyzing objective ({task.priority.value} priority).",
        )

        try:
            descriptors = self._registry.list_descriptors()
            memory_context = []
            if self._memory_store:
                memories = self._memory_store.search_relevant(effective_objective, limit=5)
                if memories:
                    memory_context = [
                        {"title": m.title, "category": m.category.value, "content": m.content}
                        for m in memories
                    ]
                    self._store.append_log(
                        task_id,
                        PipelineStage.UNDERSTANDING.value,
                        f"Retrieved {len(memories)} relevant memory item(s) for planning context.",
                    )

            runtime_settings = self._settings_store.get() if self._settings_store else None
            task.current_stage = PipelineStage.DECOMPOSITION
            self._store.update(task)

            plan = self._planner.create_plan(
                objective=effective_objective,
                priority=task.priority.value,
                available_tools=descriptors,
                memory_context=memory_context or None,
                model_name=runtime_settings.gemini_model if runtime_settings else None,
                temperature=runtime_settings.temperature if runtime_settings else 0.2,
                ai_provider=runtime_settings.ai_provider if runtime_settings else None,
                ollama_model=runtime_settings.ollama_model if runtime_settings else None,
            )

            if runtime_settings:
                for step in plan.steps:
                    step.max_retries = runtime_settings.max_retries

            task.plan = plan
            task.current_stage = PipelineStage.PLANNING
            self._store.update(task)
            self._store.append_log(
                task_id,
                PipelineStage.PLANNING.value,
                f"Created {len(plan.steps)}-step plan (intent: {plan.intent}, tools: {', '.join(plan.selected_tools)}).",
            )
            return {"done": False}
        except PlannerError as exc:
            safe_err = redact_secrets(str(exc))
            task.status = TaskStatus.FAILED
            task.error = safe_err
            task.final_output = f"Execution halted during planning: {safe_err}"
            self._store.update(task)
            self._store.append_log(task_id, PipelineStage.PLANNING.value, safe_err, level="error")
            return {"done": True}
        except Exception as exc:
            safe_err = redact_secrets(f"Unexpected planning error: {exc}")
            task.status = TaskStatus.FAILED
            task.error = safe_err
            task.final_output = safe_err
            self._store.update(task)
            self._store.append_log(task_id, PipelineStage.PLANNING.value, safe_err, level="error")
            return {"done": True}

    def _route_after_plan(self, state: AgentGraphState) -> str:
        return "end" if state.get("done") else "decision_engine"

    def _decision_engine_node(self, state: AgentGraphState) -> AgentGraphState:
        task_id = state["task_id"]
        task = self._store.get(task_id)
        if not task or not task.plan or task.status == TaskStatus.CANCELLED:
            return {"next_step_id": None, "awaiting_approval": False, "done": True}

        task.current_stage = PipelineStage.DECISION
        self._store.update(task)

        completed_ids = {s.id for s in task.plan.steps if s.status == StepStatus.COMPLETED}
        has_failed = any(s.status == StepStatus.FAILED for s in task.plan.steps)
        if has_failed:
            return {"next_step_id": None, "awaiting_approval": False, "done": False}

        next_step: Optional[ExecutionStep] = None
        for step in task.plan.steps:
            if step.status == StepStatus.PENDING and all(dep in completed_ids for dep in step.depends_on):
                next_step = step
                break

        if next_step is None:
            pending_steps = [s for s in task.plan.steps if s.status == StepStatus.PENDING]
            if pending_steps:
                for blocked in pending_steps:
                    blocked.status = StepStatus.FAILED
                    blocked.error = "Unsatisfied or circular step dependency."
                self._store.update(task)
                self._store.append_log(
                    task_id,
                    PipelineStage.DECISION.value,
                    "Detected unsatisfied or circular step dependencies; halting execution.",
                    level="error",
                )
            return {"next_step_id": None, "awaiting_approval": False, "done": False}

        task.current_stage = PipelineStage.TOOL_SELECTION
        self._store.update(task)

        requires_approval = next_step.requires_approval
        if self._settings_store is not None:
            tool_def = self._registry.get(next_step.tool_name)
            default_req = tool_def.requires_approval if tool_def else next_step.requires_approval
            requires_approval = self._settings_store.requires_approval(
                next_step.tool_name, default_req
            )

        if requires_approval and not next_step.approved:
            next_step.status = StepStatus.AWAITING_APPROVAL
            task.status = TaskStatus.AWAITING_APPROVAL
            task.pending_approval_step_id = next_step.id
            self._store.update(task)
            self._store.append_log(
                task_id,
                PipelineStage.DECISION.value,
                f"Paused for human approval before running '{next_step.title}' ({next_step.tool_name}).",
                level="warning",
            )
            return {"next_step_id": None, "awaiting_approval": True, "done": True}

        self._store.append_log(
            task_id,
            PipelineStage.TOOL_SELECTION.value,
            f"Selected tool '{next_step.tool_name}' for step '{next_step.title}'.",
        )
        return {"next_step_id": next_step.id, "awaiting_approval": False, "done": False}

    def _route_after_decision(self, state: AgentGraphState) -> str:
        if state.get("awaiting_approval") or state.get("done"):
            return "end"
        if state.get("next_step_id"):
            return "execute_step"
        return "verify_results"

    def _execute_step_node(self, state: AgentGraphState) -> AgentGraphState:
        task_id = state["task_id"]
        step_id = state.get("next_step_id")
        task = self._store.get(task_id)
        if not task or not task.plan or not step_id or task.status == TaskStatus.CANCELLED:
            return {"done": True}

        step = next((s for s in task.plan.steps if s.id == step_id), None)
        if not step:
            return {"done": True}

        task.status = TaskStatus.EXECUTING
        task.current_stage = PipelineStage.TOOL_EXECUTION
        step.status = StepStatus.RUNNING
        self._store.update(task)

        cancelled = self._run_step_with_recovery(task, step)
        return {"done": True} if cancelled else {"next_step_id": None}

    def _run_step_with_recovery(self, task: TaskRecord, step: ExecutionStep) -> bool:
        """Execute step up to 3 attempts with transient retry and corrective recovery. Returns True if cancelled."""
        resolved_input = self._build_step_input(step, task.plan.steps)
        seen_errors: set[str] = set()
        max_attempts = min(3, step.max_retries + 1)

        while True:
            latest = self._store.get(task.id)
            if latest and latest.status == TaskStatus.CANCELLED:
                step.status = StepStatus.SKIPPED
                self._store.update(latest)
                return True

            step.attempts += 1
            self._store.append_log(
                task.id,
                PipelineStage.TOOL_EXECUTION.value,
                f"Running '{step.title}' with '{step.tool_name}' (attempt {step.attempts}/{max_attempts}).",
            )
            try:
                result = self._registry.execute(step.tool_name, resolved_input)
                step.status = StepStatus.COMPLETED
                step.output = result
                step.error = None
                self._store.update(task)
                self._store.append_log(
                    task.id,
                    PipelineStage.TOOL_EXECUTION.value,
                    f"Completed step '{step.title}'.",
                    level="success",
                )
                return False
            except ToolExecutionError as exc:
                recovered_input = self._try_recover_step(
                    task, step, exc, resolved_input, seen_errors, max_attempts
                )
                if recovered_input is not None:
                    resolved_input = recovered_input
                    continue
                return False
            except Exception as exc:
                step.status = StepStatus.FAILED
                step.error = redact_secrets(f"Unexpected tool failure: {exc}")
                self._store.update(task)
                self._store.append_log(
                    task.id,
                    PipelineStage.TOOL_EXECUTION.value,
                    step.error,
                    level="error",
                )
                return False

    def _try_recover_step(
        self,
        task: TaskRecord,
        step: ExecutionStep,
        exc: ToolExecutionError,
        resolved_input: Dict[str, Any],
        seen_errors: set[str],
        max_attempts: int,
    ) -> Optional[Dict[str, Any]]:
        """Attempt transient retry or corrective input recovery; return new input or None if terminal."""
        err_msg = redact_secrets(str(exc))
        step.error = err_msg
        can_attempt_more = step.attempts < max_attempts

        if can_attempt_more and exc.retryable:
            self._store.append_log(
                task.id,
                PipelineStage.TOOL_EXECUTION.value,
                f"Retryable error on '{step.title}': {err_msg}. Retrying...",
                level="warning",
            )
            time.sleep(0.2)
            return resolved_input

        if can_attempt_more and err_msg not in seen_errors:
            seen_errors.add(err_msg)
            recovered = self._planner.suggest_recovery(step, err_msg, task.objective)
            if recovered is not None and recovered != resolved_input:
                step.tool_input = recovered
                self._store.update(task)
                self._store.append_log(
                    task.id,
                    PipelineStage.TOOL_EXECUTION.value,
                    f"Applying corrective recovery for '{step.title}' after error: {err_msg}",
                    level="warning",
                )
                return recovered

        step.status = StepStatus.FAILED
        self._store.update(task)
        self._store.append_log(
            task.id,
            PipelineStage.TOOL_EXECUTION.value,
            f"Step '{step.title}' failed: {err_msg}",
            level="error",
        )
        return None

    def _build_step_input(
        self,
        step: ExecutionStep,
        all_steps: List[ExecutionStep],
    ) -> Dict[str, Any]:
        payload = dict(step.tool_input)
        prior_outputs = [
            {"id": s.id, "title": s.title, "tool": s.tool_name, "output": s.output}
            for s in all_steps
            if s.status == StepStatus.COMPLETED and s.output is not None
        ]
        if step.tool_name == "gemini_reasoning" and prior_outputs:
            base_prompt = str(payload.get("prompt") or step.description)
            payload["prompt"] = (
                f"{base_prompt}\n\n"
                f"Context from completed prior steps:\n{json.dumps(prior_outputs, indent=2, default=str)}"
            )
        return payload

    def _verify_results_node(self, state: AgentGraphState) -> AgentGraphState:
        task_id = state["task_id"]
        task = self._store.get(task_id)
        if not task or not task.plan or task.status == TaskStatus.CANCELLED:
            return {"done": True}

        task.status = TaskStatus.VERIFYING
        task.current_stage = PipelineStage.VERIFICATION
        self._store.update(task)
        self._store.append_log(
            task_id,
            PipelineStage.VERIFICATION.value,
            "Verifying tool outputs against objective.",
        )

        verification, final_output = self._planner.verify_and_summarize(
            objective=task.objective,
            plan=task.plan,
        )

        task.verification = verification
        task.final_output = final_output
        task.current_stage = PipelineStage.FINAL_RESULT
        task.status = TaskStatus.COMPLETED if verification.passed else TaskStatus.FAILED
        if not verification.passed and verification.issues:
            task.error = "; ".join(verification.issues)

        # Compute elapsed wall-clock milliseconds from created_at
        try:
            from datetime import datetime, timezone

            created_dt = datetime.fromisoformat(task.created_at)
            elapsed_ms = int((datetime.now(timezone.utc) - created_dt).total_seconds() * 1000)
            task.duration_ms = max(1, elapsed_ms)
        except ValueError as exc:
            logger.warning("Could not calculate task duration: %s", exc)
            task.duration_ms = None

        self._store.update(task)
        self._store.append_log(
            task_id,
            PipelineStage.FINAL_RESULT.value,
            verification.summary,
            level="success" if verification.passed else "error",
        )
        if verification.passed and self._memory_store:
            self._memory_store.create(
                MemoryRecord(
                    title=task.plan.objective_summary[:180],
                    content=final_output[:3500],
                    category=MemoryCategory.EXECUTION_SUMMARY,
                    tags=list(task.plan.selected_tools),
                    source_task_id=task.id,
                )
            )
            self._store.append_log(
                task_id,
                PipelineStage.FINAL_RESULT.value,
                "Saved verified outcome to AI Memory.",
            )
        return {"done": True}
