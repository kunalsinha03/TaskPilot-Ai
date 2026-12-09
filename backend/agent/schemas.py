"""Pydantic data models for TaskPilot AI autonomous execution."""

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Optional
from uuid import uuid4

from pydantic import BaseModel, Field, field_validator


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).isoformat()


class TaskPriority(str, Enum):
    LOW = "low"
    NORMAL = "normal"
    HIGH = "high"


class TaskStatus(str, Enum):
    PENDING = "pending"
    PLANNING = "planning"
    AWAITING_CLARIFICATION = "awaiting_clarification"
    AWAITING_APPROVAL = "awaiting_approval"
    EXECUTING = "executing"
    VERIFYING = "verifying"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class StepStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    AWAITING_APPROVAL = "awaiting_approval"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"


class PipelineStage(str, Enum):
    USER_INPUT = "User Input"
    UNDERSTANDING = "AI Task Understanding"
    DECOMPOSITION = "Task Decomposition"
    PLANNING = "Execution Planning"
    DECISION = "Decision Engine"
    TOOL_SELECTION = "Tool Selection"
    TOOL_EXECUTION = "Tool Execution"
    VERIFICATION = "Result Verification"
    FINAL_RESULT = "Final Result"


class ExecutionStep(BaseModel):
    id: str = Field(default_factory=lambda: f"step-{uuid4().hex[:8]}")
    title: str
    description: str
    tool_name: str
    tool_input: Dict[str, Any] = Field(default_factory=dict)
    requires_approval: bool = False
    depends_on: List[str] = Field(default_factory=list)
    status: StepStatus = StepStatus.PENDING
    approved: bool = False
    attempts: int = 0
    max_retries: int = 2
    output: Optional[Any] = None
    error: Optional[str] = None


class TaskPlan(BaseModel):
    intent: str
    objective_summary: str
    complexity: str = "moderate"
    selected_tools: List[str] = Field(default_factory=list)
    steps: List[ExecutionStep] = Field(default_factory=list)


class LogEntry(BaseModel):
    timestamp: str = Field(default_factory=utc_now_iso)
    stage: str
    level: str = "info"
    message: str


class VerificationResult(BaseModel):
    passed: bool
    confidence: float = Field(ge=0.0, le=1.0)
    summary: str
    issues: List[str] = Field(default_factory=list)
    evidence: List[str] = Field(default_factory=list)


class TaskRecord(BaseModel):
    id: str = Field(default_factory=lambda: uuid4().hex[:12])
    objective: str
    priority: TaskPriority = TaskPriority.NORMAL
    status: TaskStatus = TaskStatus.PENDING
    current_stage: PipelineStage = PipelineStage.USER_INPUT
    plan: Optional[TaskPlan] = None
    logs: List[LogEntry] = Field(default_factory=list)
    verification: Optional[VerificationResult] = None
    final_output: Optional[str] = None
    clarification_question: Optional[str] = None
    clarification_answer: Optional[str] = None
    pending_approval_step_id: Optional[str] = None
    error: Optional[str] = None
    created_at: str = Field(default_factory=utc_now_iso)
    updated_at: str = Field(default_factory=utc_now_iso)
    duration_ms: Optional[int] = None


class CreateTaskRequest(BaseModel):
    objective: str = Field(..., min_length=3, max_length=4000)
    priority: TaskPriority = TaskPriority.NORMAL

    @field_validator("objective")
    @classmethod
    def validate_objective(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 3:
            raise ValueError("Objective must contain at least 3 non-whitespace characters.")
        return cleaned


class ApprovalDecisionRequest(BaseModel):
    approved: bool
    note: Optional[str] = Field(default=None, max_length=500)


class ClarificationRequest(BaseModel):
    answer: str = Field(..., min_length=2, max_length=2000)

    @field_validator("answer")
    @classmethod
    def validate_answer(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Clarification answer must contain at least 2 characters.")
        return cleaned


class ConnectionStatus(str, Enum):
    CONNECTED = "Connected"
    MISSING_CREDENTIALS = "Missing Credentials"
    CONNECTION_FAILED = "Connection Failed"
    PERMISSION_REQUIRED = "Permission Required"


class ToolDescriptor(BaseModel):
    name: str
    display_name: str
    category: str
    description: str
    requires_approval: bool
    enabled: bool = True
    available: bool = True
    configured: bool
    connection_status: ConnectionStatus = ConnectionStatus.MISSING_CREDENTIALS
    status_message: str = ""
    last_checked_at: Optional[str] = None
    env_vars: List[str] = Field(default_factory=list)


class ToolTestResult(BaseModel):
    tool_name: str
    connection_status: ConnectionStatus
    ok: bool
    message: str
    checked_at: str = Field(default_factory=utc_now_iso)
    details: Dict[str, Any] = Field(default_factory=dict)
