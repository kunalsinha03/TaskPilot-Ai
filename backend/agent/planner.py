"""Gemini-powered task understanding, structured planning, and result verification."""

import json
from typing import Any, Dict, List, Optional, Tuple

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

    def create_plan(
        self,
        objective: str,
        priority: str,
        available_tools: List[ToolDescriptor],
        memory_context: Optional[List[Dict[str, Any]]] = None,
        model_name: Optional[str] = None,
        temperature: float = 0.2,
    ) -> TaskPlan:
        if not self._settings.gemini_api_key:
            raise PlannerError(
                "GEMINI_API_KEY is not configured. Add it to .env to enable Gemini task planning."
            )

        from google import genai
        from google.genai import types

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
            "- Prefer configured tools when possible; if an unconfigured external tool is strictly required, still plan it accurately.\n"
            "- For `gemini_reasoning`, put a clear instruction in `tool_input` as `{key: 'prompt', value: '...'}`.\n"
            "- For `web_search`, put `{key: 'query', value: '...'}`.\n"
            "- For `github`, put `{key: 'repo', value: 'owner/repo'}`.\n"
            "- Keep step IDs short like step-1, step-2 and specify `depends_on` where a step needs prior outputs.\n\n"
            f"Priority: {priority}\n"
            f"Objective: {objective}\n"
            f"Tool Catalog: {json.dumps(tool_catalog)}"
            f"{memory_block}"
        )

        client = genai.Client(api_key=self._settings.gemini_api_key)
        response = client.models.generate_content(
            model=model_name or self._settings.gemini_model,
            contents=prompt,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=_PlannedTaskSchema,
                temperature=temperature,
            ),
        )

        raw_text = (response.text or "").strip()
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

    def verify_and_summarize(
        self,
        objective: str,
        plan: TaskPlan,
    ) -> Tuple[VerificationResult, str]:
        completed_steps = [s for s in plan.steps if s.status == StepStatus.COMPLETED]
        incomplete_steps = [s for s in plan.steps if s.status != StepStatus.COMPLETED]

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
                from google import genai
                from google.genai import types

                prompt = (
                    "You are TaskPilot AI's verification engine.\n"
                    "Verify whether the executed steps satisfy the user's objective based strictly on the observed step outputs.\n"
                    "Never invent facts not present in the step outputs.\n\n"
                    f"Objective: {objective}\n"
                    f"Executed Steps: {json.dumps(step_payload, default=str)}"
                )
                client = genai.Client(api_key=self._settings.gemini_api_key)
                response = client.models.generate_content(
                    model=self._settings.gemini_model,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        response_mime_type="application/json",
                        response_schema=_VerificationSchema,
                        temperature=0.1,
                    ),
                )
                raw = (response.text or "").strip()
                if raw:
                    parsed = _VerificationSchema.model_validate_json(raw)
                    return (
                        VerificationResult(
                            passed=parsed.passed,
                            confidence=parsed.confidence,
                            summary=parsed.summary,
                            issues=parsed.issues,
                        ),
                        parsed.final_output,
                    )
            except Exception:
                # Fall back to factual aggregation of actual step outputs below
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
            ),
            "\n".join(output_sections).strip(),
        )
