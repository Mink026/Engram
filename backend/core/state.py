"""State 定义 - 核心状态管理"""
from typing import TypedDict, Annotated, Sequence, List, Dict, Any, Optional
from enum import Enum
from dataclasses import dataclass, field
from datetime import datetime

from langchain_core.messages import BaseMessage
from langgraph.graph.message import add_messages


def _get_default_max_replan_count() -> int:
    try:
        from config import MAX_REPLAN_COUNT
        return MAX_REPLAN_COUNT
    except ImportError:
        return 1


class TaskStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"
    SKIPPED = "skipped"


@dataclass
class Task:
    """单个任务步骤"""
    id: str
    role: str
    description: str
    status: TaskStatus = TaskStatus.PENDING
    dependencies: List[str] = field(default_factory=list)
    output_key: str = ""
    retry_count: int = 0
    error_message: str = ""
    started_at: Optional[str] = None
    finished_at: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "role": self.role,
            "description": self.description,
            "status": self.status.value,
            "dependencies": self.dependencies,
            "output_key": self.output_key,
            "retry_count": self.retry_count,
            "error_message": self.error_message,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Task":
        role_str = data.get("role", "general")
        role = role_str.lower() if isinstance(role_str, str) else "general"
        return cls(
            id=data["id"],
            role=role,
            description=data.get("description", ""),
            status=TaskStatus(data.get("status", "pending")),
            dependencies=data.get("dependencies", []),
            output_key=data.get("output_key", ""),
            retry_count=data.get("retry_count", 0),
            error_message=data.get("error_message", ""),
            started_at=data.get("started_at"),
            finished_at=data.get("finished_at"),
        )


class AgentState(TypedDict):
    user_query: str
    plan: List[Dict[str, Any]]
    current_step_index: int
    artifacts: Dict[str, Any]
    messages: Annotated[Sequence[BaseMessage], add_messages]
    retry_count: int
    max_retries: int
    last_error: str
    needs_replan: bool
    replan_reason: str
    replan_count: int
    max_replan_count: int
    _current_task: Dict[str, Any]
    _task_context: str
    _history: List
    _executed_step_index: int
    final_output: str
    is_complete: bool


def create_initial_state(
    user_query: str,
    max_retries: int = 3,
    history: list[tuple[str, str]] | None = None,
    max_replan_count: int | None = None,
) -> AgentState:
    state = AgentState(
        user_query=user_query,
        plan=[],
        current_step_index=0,
        artifacts={},
        messages=[],
        retry_count=0,
        max_retries=max_retries,
        last_error="",
        needs_replan=False,
        replan_reason="",
        replan_count=0,
        max_replan_count=max_replan_count if max_replan_count is not None else _get_default_max_replan_count(),
        _current_task={},
        _task_context="",
        _history=[],
        _executed_step_index=0,
        final_output="",
        is_complete=False,
    )
    if history:
        state["_history"] = list(history)
    return state


def get_current_task(state: AgentState) -> Optional[Task]:
    if state["current_step_index"] >= len(state["plan"]):
        return None
    return Task.from_dict(state["plan"][state["current_step_index"]])


def get_task_dependencies_output(state: AgentState, task: Task) -> Dict[str, Any]:
    outputs = {}
    for dep_id in task.dependencies:
        for task_dict in state["plan"]:
            if task_dict["id"] == dep_id:
                output_key = task_dict.get("output_key", "")
                if output_key and output_key in state["artifacts"]:
                    outputs[output_key] = state["artifacts"][output_key]
                break
    return outputs


def is_plan_complete(state: AgentState) -> bool:
    if not state["plan"]:
        return False
    return all(
        t["status"] in [TaskStatus.DONE.value, TaskStatus.SKIPPED.value]
        for t in state["plan"]
    )


def get_plan_summary(state: AgentState) -> str:
    if not state["plan"]:
        return "暂无计划"
    lines = []
    for i, t in enumerate(state["plan"]):
        icon = {"pending": "⏳", "running": "🔄", "done": "✅", "failed": "❌", "skipped": "⏭️"}.get(t["status"], "❓")
        lines.append(f"{icon} Step {i+1}: {t['description'][:50]}")
    return "\n".join(lines)
