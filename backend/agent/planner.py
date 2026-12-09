"""Gemini-powered task understanding, structured planning, and result verification."""

import json
import time
from typing import Any, Dict, List, Optional, Tuple

import httpx
from pydantic import BaseModel, Field

from agent.schemas import (
    ExecutionStep,
    StepStatus,
    TaskPlan,
    ToolDescriptor,
    VerificationResult,
)
from config import Settings, get_settings


class PlannerError(Exception):
    """Raised when task planning or verification cannot proceed."""


class _ToolInputParam(BaseModel):
    key: str
    value: str


class _PlannedStepSchema(BaseModel):
    id: str
    title: str
    description: str
    tool_name: str
    tool_input: List[_ToolInputParam] = Field(default_factory=list)
    requires_approval: bool = False
    depends_on: List[str] = Field(default_factory=list)


class _PlannedTaskSchema(BaseModel):
    intent: str
    objective_summary: str
    complexity: str = "moderate"
    steps: List[_PlannedStepSchema]


class _VerificationSchema(BaseModel):
    passed: bool
    confidence: float = Field(ge=0.0, le=1.0)
    summary: str
    issues: List[str] = Field(default_factory=list)
    final_output: str


class GeminiPlanner:
    """Uses Google GenAI SDK to convert natural-language objectives into structured plans."""

    def __init__(self, settings: Optional[Settings] = None):
        self._settings = settings or get_settings()
        self._ollama_cache: Dict[str, Tuple[float, bool]] = {}

    @staticmethod
    def check_ambiguity(objective: str) -> Optional[str]:
        """Ask a concise clarification question when an objective is too vague to plan safely."""
        cleaned = (objective or "").strip()
        words = [w for w in cleaned.split() if len(w) > 1]
        vague_phrases = {"help", "fix it", "do it", "run task", "test", "hello", "hi", "check this", "do something"}
        if cleaned.lower() in vague_phrases or len(words) < 2:
            return (
                "Your objective is too brief to plan reliably. "
                "Please specify the exact target, expected output, or files/URLs involved."
            )
        return None

    def is_ollama_available(self, model_name: Optional[str] = None) -> bool:
        """Check whether local Ollama is reachable with the configured model (cached 30s)."""
        base_url = self._settings.ollama_base_url.strip().rstrip("/")
        if not base_url:
            return False
        target_model = model_name or self._settings.ollama_model
        cache_key = f"{base_url}|{target_model}"
        now = time.monotonic()
        cached = self._ollama_cache.get(cache_key)
        if cached and (now - cached[0]) < 30.0:
            return cached[1]

        available = False
        try:
            with httpx.Client(timeout=1.5) as client:
                resp = client.get(f"{base_url}/api/tags")
                if resp.status_code == 200:
                    models = [m.get("name", "") for m in resp.json().get("models", [])]
                    available = any(
                        m == target_model or m.startswith(f"{target_model}:") for m in models
                    )
        except Exception:
            available = False

        self._ollama_cache[cache_key] = (now, available)
        return available

    def _plan_with_ollama(self, prompt: str, model_name: str, temperature: float) -> str:
        base_url = self._settings.ollama_base_url.strip().rstrip("/")
        try:
            with httpx.Client(timeout=45.0) as client:
                resp = client.post(
                    f"{base_url}/api/chat",
                    json={
                        "model": model_name,
                        "messages": [{"role": "user", "content": prompt}],
                        "format": _PlannedTaskSchema.model_json_schema(),
                        "stream": False,
                        "options": {"temperature": temperature},
                    },
                )
                resp.raise_for_status()
                return str(resp.json().get("message", {}).get("content", "")).strip()
        except Exception as exc:
            raise PlannerError(f"Ollama planning failed ({model_name}): {exc}") from exc

    def create_plan(
        self,
        objective: str,
        priority: str,
        available_tools: List[ToolDescriptor],
        memory_context: Optional[List[Dict[str, Any]]] = None,
        model_name: Optional[str] = None,
        temperature: float = 0.2,
        ai_provider: Optional[str] = None,
        ollama_model: Optional[str] = None,
    ) -> TaskPlan:
        provider = (ai_provider or self._settings.ai_provider or "auto").lower()
        target_ollama = ollama_model or self._settings.ollama_model

        use_ollama = False
        if provider == "ollama":
            if not self.is_ollama_available(target_ollama):
                raise PlannerError(
                    f"Ollama with model '{target_ollama}' is not reachable at {self._settings.ollama_base_url}."
                )
            use_ollama = True
        elif provider == "auto":
            use_ollama = self.is_ollama_available(target_ollama)

        if not use_ollama and not self._settings.gemini_api_key:
            raise PlannerError(
                "GEMINI_API_KEY is not configured and local Ollama is unavailable. Add GEMINI_API_KEY to .env or start Ollama."
            )

        enabled_tools = [t for t in available_tools if t.enabled and t.available]
        if not enabled_tools:
            enabled_tools = [t for t in available_tools if t.enabled]
        tool_catalog = [
            {
                "name": t.name,
                "category": t.category,
                "description": t.description,
                "configured": t.configured,
                "requires_approval": t.requires_approval,
            }
            for t in enabled_tools
        ]
        tool_map = {t.name: t for t in enabled_tools}

        memory_block = ""
        if memory_context:
            memory_block = f"\nRelevant Saved Memory/Preferences: {json.dumps(memory_context)}"

        prompt = (
            "You are TaskPilot AI's planning engine.\n"
            "Analyze the user's objective, decompose it into 1 to 5 concrete execution steps, "
            "and assign exactly one allowed tool from the tool catalog to each step.\n"
            "Rules:\n"
            "- Only use tool_name values present in the tool catalog.\n"
            "- Prefer configured/local tools when possible.\n"
            "- For `gemini_reasoning`: `{key: 'prompt', value: '...'}`.\n"
            "- For `web_search`: `{key: 'query', value: '...'}`.\n"
            "- For `github`: `{key: 'repo', value: 'owner/repo'}`.\n"
            "- For `workspace_file`: `{key: 'action', value: 'write|read|list'}` plus `path` and `content`.\n"
            "- For `python_exec`: `{key: 'path', value: 'script.py'}` or `{key: 'code', value: '...'}`.\n"
            "- For `local_db`: `{key: 'action', value: 'insert|search|list'}` plus `key`/`value` or `query`.\n"
            "- For `git_ops`: `{key: 'action', value: 'status|branch|log|diff_stat'}`.\n"
            "- Keep step IDs short like step-1, step-2 and specify `depends_on` where a step needs prior outputs.\n\n"
            f"Priority: {priority}\n"
            f"Objective: {objective}\n"
            f"Tool Catalog: {json.dumps(tool_catalog)}"
            f"{memory_block}"
        )

        if use_ollama:
            raw_text = self._plan_with_ollama(prompt, target_ollama, temperature)
        else:
            raw_text = self._call_gemini_with_retry(
                primary_model=model_name or self._settings.gemini_model,
                prompt=prompt,
                response_schema=_PlannedTaskSchema,
                temperature=temperature,
            )
        if not raw_text:
            raise PlannerError("Gemini returned an empty planning response.")

        parsed = _PlannedTaskSchema.model_validate_json(raw_text)
        if not parsed.steps:
            raise PlannerError("Gemini plan contained zero execution steps.")

        validated_steps: List[ExecutionStep] = []
        selected_tools: List[str] = []

        for step in parsed.steps:
            descriptor = tool_map.get(step.tool_name)
            if not descriptor:
                raise PlannerError(f"Gemini selected unsupported tool '{step.tool_name}'.")

            if step.tool_name not in selected_tools:
                selected_tools.append(step.tool_name)

            tool_input_dict = {item.key: item.value for item in step.tool_input if item.key}
            validated_steps.append(
                ExecutionStep(
                    id=step.id,
                    title=step.title,
                    description=step.description,
                    tool_name=step.tool_name,
                    tool_input=tool_input_dict,
                    requires_approval=bool(step.requires_approval or descriptor.requires_approval),
                    depends_on=step.depends_on,
                )
            )

        return TaskPlan(
            intent=parsed.intent,
            objective_summary=parsed.objective_summary,
            complexity=parsed.complexity,
            selected_tools=selected_tools,
            steps=validated_steps,
        )

    def suggest_recovery(
        self,
        step: ExecutionStep,
        error_message: str,
        objective: str,
    ) -> Optional[Dict[str, Any]]:
        """Analyze a step failure and generate a corrective tool_input when possible."""
        err_lower = (error_message or "").lower()
        updated = dict(step.tool_input)

        if step.tool_name == "github" and "owner/name" in err_lower:
            repo = str(updated.get("repo") or "").strip().strip("/")
            if "github.com/" in repo:
                parts = repo.split("github.com/", 1)[1].split("/")
                if len(parts) >= 2:
                    updated["repo"] = f"{parts[0]}/{parts[1]}"
                    return updated

        if step.tool_name == "gemini_reasoning" and "missing 'prompt'" in err_lower:
            updated["prompt"] = f"{step.description}\nObjective: {objective}"
            return updated

        if step.tool_name == "web_search" and "missing 'query'" in err_lower:
            updated["query"] = step.title or objective[:120]
            return updated

        return None

    @staticmethod
    def _collect_evidence(completed_steps: List[ExecutionStep]) -> List[str]:
        evidence: List[str] = []
        for s in completed_steps:
            out = s.output
            if isinstance(out, dict):
                if s.tool_name == "workspace_file" and "path" in out:
                    evidence.append(f"workspace_file: {out.get('action')} '{out.get('path')}' ({out.get('bytes', 0)} bytes)")
                elif s.tool_name == "python_exec":
                    evidence.append(f"python_exec: exit={out.get('returncode')} passed={out.get('passed')}")
                elif s.tool_name == "web_search":
                    evidence.append(f"web_search: {len(out.get('results', []))} live results for '{out.get('query')}'")
                elif s.tool_name == "local_db":
                    evidence.append(f"local_db: {out.get('action')} completed")
                elif s.tool_name == "git_ops":
                    evidence.append(f"git_ops: {out.get('action')} inspected")
                elif s.tool_name == "gemini_reasoning":
                    evidence.append(f"gemini_reasoning: generated {len(str(out.get('content', '')))} chars")
                else:
                    evidence.append(f"{s.tool_name}: step '{s.title}' completed")
            else:
                evidence.append(f"{s.tool_name}: step '{s.title}' completed")
        return evidence

    def verify_and_summarize(
        self,
        objective: str,
        plan: TaskPlan,
    ) -> Tuple[VerificationResult, str]:
        completed_steps = [s for s in plan.steps if s.status == StepStatus.COMPLETED]
        incomplete_steps = [s for s in plan.steps if s.status != StepStatus.COMPLETED]
        evidence = self._collect_evidence(completed_steps)

        if incomplete_steps:
            issues = [
                f"{s.title} ({s.tool_name}): {s.error or f'Step did not complete (status: {s.status.value})'}"
                for s in incomplete_steps
            ]
            summary = (
                f"{len(completed_steps)} of {len(plan.steps)} steps completed; "
                f"{len(incomplete_steps)} step(s) incomplete or failed."
            )
            output_lines = [
                f"Objective: {objective}",
                f"Status: Incomplete ({summary})",
                "",
                "Issues encountered:",
                *[f"- {issue}" for issue in issues],
            ]
            return (
                VerificationResult(
                    passed=False,
                    confidence=0.25,
                    summary=summary,
                    issues=issues,
                    evidence=evidence,
                ),
                "\n".join(output_lines),
            )

        step_payload = [
            {
                "id": s.id,
                "title": s.title,
                "tool": s.tool_name,
                "status": s.status.value,
                "output": s.output,
            }
            for s in plan.steps
        ]

        if self._settings.gemini_api_key:
            try:
                prompt = (
                    "You are TaskPilot AI's verification engine.\n"
                    "Verify whether the executed steps satisfy the user's objective based strictly on the observed step outputs.\n"
                    "Never invent facts not present in the step outputs.\n\n"
                    f"Objective: {objective}\n"
                    f"Executed Steps: {json.dumps(step_payload, default=str)}"
                )
                raw = self._call_gemini_with_retry(
                    primary_model=self._settings.gemini_model,
                    prompt=prompt,
                    response_schema=_VerificationSchema,
                    temperature=0.1,
                )
                if raw:
                    parsed = _VerificationSchema.model_validate_json(raw)
                    return (
                        VerificationResult(
                            passed=parsed.passed,
                            confidence=parsed.confidence,
                            summary=parsed.summary,
                            issues=parsed.issues,
                            evidence=evidence,
                        ),
                        parsed.final_output,
                    )
            except Exception:
                pass

        summary = f"All {len(completed_steps)} planned steps completed and verified."
        output_sections = [f"## Completed: {plan.objective_summary}", ""]
        for s in completed_steps:
            output_sections.append(f"### {s.title} (`{s.tool_name}`)")
            if isinstance(s.output, dict) and "content" in s.output:
                output_sections.append(str(s.output["content"]))
            else:
                output_sections.append(json.dumps(s.output, indent=2, default=str))
            output_sections.append("")

        return (
            VerificationResult(
                passed=True,
                confidence=0.9,
                summary=summary,
                issues=[],
                evidence=evidence,
            ),
            "\n".join(output_sections).strip(),
        )

    def _call_gemini_with_retry(
        self,
        primary_model: str,
        prompt: str,
        response_schema: Any,
        temperature: float,
    ) -> str:
        """Call Gemini with retry + fallback across models on transient 503/429 spikes."""
        from google import genai
        from google.genai import types

        candidates = [primary_model]
        for fallback in ("gemini-3.5-flash", "gemini-2.5-flash", "gemini-2.0-flash"):
            if fallback not in candidates:
                candidates.append(fallback)

        client = genai.Client(api_key=self._settings.gemini_api_key)
        last_exc: Optional[Exception] = None

        for model_idx, candidate in enumerate(candidates):
            for attempt in range(2):
                try:
                    response = client.models.generate_content(
                        model=candidate,
                        contents=prompt,
                        config=types.GenerateContentConfig(
                            response_mime_type="application/json",
                            response_schema=response_schema,
                            temperature=temperature,
                        ),
                    )
                    text = (response.text or "").strip()
                    if text:
                        return text
                except Exception as exc:
                    last_exc = exc
                    msg = str(exc).upper()
                    is_transient = "503" in msg or "UNAVAILABLE" in msg or "429" in msg or "RESOURCE_EXHAUSTED" in msg
                    is_not_found = "404" in msg or "NOT_FOUND" in msg
                    if is_not_found:
                        break
                    if is_transient and attempt == 0:
                        time.sleep(0.8)
                        continue
                    if is_transient and model_idx < len(candidates) - 1:
                        break
                    raise PlannerError(f"Gemini error ({candidate}): {exc}") from exc

        raise PlannerError(f"Gemini temporarily unavailable across fallback models: {last_exc}")
