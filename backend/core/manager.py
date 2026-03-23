"""
Manager 层 - 任务调度与依赖管理（无数据库依赖）
"""
from typing import Dict, Any, Optional
from datetime import datetime

from core.state import (
    AgentState, Task, TaskStatus,
    get_task_dependencies_output, is_plan_complete, get_plan_summary,
)


class Manager:
    """任务调度管理器"""

    def __init__(self, max_retries: int = 3):
        self.max_retries = max_retries

    def get_next_task(self, state: AgentState) -> Optional[Task]:
        for task_dict in state["plan"]:
            if task_dict["status"] == TaskStatus.PENDING.value:
                task = Task.from_dict(task_dict)
                deps_satisfied = all(self._is_task_done(state, d) for d in task.dependencies)
                if deps_satisfied:
                    return task
        return None

    def _is_task_done(self, state: AgentState, task_id: str) -> bool:
        for t in state["plan"]:
            if t["id"] == task_id:
                return t["status"] == TaskStatus.DONE.value
        return False

    def _is_task_failed(self, state: AgentState, task_id: str) -> bool:
        for t in state["plan"]:
            if t["id"] == task_id:
                return t["status"] in [TaskStatus.FAILED.value, TaskStatus.SKIPPED.value]
        return False

    def prepare_task_context(self, state: AgentState, task: Task) -> str:
        parts = [
            "## ⚠️ 重要：只执行当前任务",
            "",
            f"**你的任务是：{task.description}**",
            "",
            "⚠️ 请只完成这个任务，不要执行用户原始需求中的其他部分！",
            "",
        ]
        dep_outputs = get_task_dependencies_output(state, task)
        if dep_outputs:
            parts.append("## 前置步骤的产出物（仅供参考）\n")
            for key, value in dep_outputs.items():
                parts.append(f"### {key}\n```\n{str(value)}\n```\n")
        parts.append(f"\n## 用户原始需求（仅供参考，不要执行）\n{state['user_query']}\n\n⚠️ 这只是参考信息，你只需完成上面的「当前任务」。")
        return "\n".join(parts)

    def handle_task_success(self, state: AgentState, task_id: str, output: Any, output_key: str) -> Dict[str, Any]:
        new_plan = []
        for t in state["plan"]:
            if t["id"] == task_id:
                t = dict(t)
                t["status"] = TaskStatus.DONE.value
                t["finished_at"] = datetime.now().isoformat()
            new_plan.append(t)
        new_artifacts = dict(state["artifacts"])
        # output_key 为空时仍须写入 artifacts，否则 generate_final_output 拿不到最终答复、历史无法落库
        key = (output_key or "").strip() or "result"
        new_artifacts[key] = output
        return {
            "plan": new_plan,
            "artifacts": new_artifacts,
            "current_step_index": state["current_step_index"] + 1,
            "retry_count": 0,
            "last_error": "",
        }

    def handle_task_failure(self, state: AgentState, task_id: str, error: str) -> Dict[str, Any]:
        retry_count = state["retry_count"] + 1
        if retry_count < state["max_retries"]:
            return {"retry_count": retry_count, "last_error": error}

        new_plan = []
        for t in state["plan"]:
            if t["id"] == task_id:
                t = dict(t)
                t["status"] = TaskStatus.FAILED.value
                t["error_message"] = error
                t["finished_at"] = datetime.now().isoformat()
            new_plan.append(t)

        replan_count = state.get("replan_count", 0)
        max_replan = state.get("max_replan_count", 1)

        if replan_count < max_replan:
            return {"plan": new_plan, "needs_replan": True, "replan_reason": f"任务 {task_id} 失败: {error}", "last_error": error}
        else:
            return {
                "plan": new_plan, "needs_replan": False, "replan_reason": "",
                "last_error": error, "is_complete": True,
                "final_output": f"任务执行失败：{error}（已达最大 replan 次数）",
            }

    def should_complete(self, state: AgentState) -> bool:
        return is_plan_complete(state) or state["is_complete"]

    def generate_final_output(self, state: AgentState) -> str:
        artifacts = state.get("artifacts") or {}
        plan = state.get("plan") or []
        for t in reversed(plan):
            if t.get("status") == TaskStatus.DONE.value:
                k = t.get("output_key") or ""
                if k and k in artifacts:
                    v = str(artifacts[k]).strip()
                    if v:
                        return v
        return ""


async def manager_node(state: AgentState) -> Dict[str, Any]:
    """LangGraph 节点函数 - 任务调度"""
    manager = Manager()

    if manager.should_complete(state):
        return {"final_output": manager.generate_final_output(state), "is_complete": True, "artifacts": state.get("artifacts") or {}}

    task = manager.get_next_task(state)
    if task is None:
        if is_plan_complete(state):
            return {"final_output": manager.generate_final_output(state), "is_complete": True, "artifacts": state.get("artifacts") or {}}
        replan_count = state.get("replan_count", 0)
        max_replan = state.get("max_replan_count", 1)
        if replan_count < max_replan:
            return {"needs_replan": True, "replan_reason": "所有待执行任务的依赖都未满足"}
        return {"needs_replan": False, "replan_reason": "", "is_complete": True, "final_output": "所有待执行任务的依赖都未满足，且已达最大 replan 次数。"}

    context = manager.prepare_task_context(state, task)
    current_index = next((i for i, t in enumerate(state["plan"]) if t["id"] == task.id), 0)

    new_plan = []
    for t in state["plan"]:
        if t["id"] == task.id:
            t = dict(t)
            t["status"] = TaskStatus.RUNNING.value
            t["started_at"] = datetime.now().isoformat()
        new_plan.append(t)

    return {
        "plan": new_plan,
        "current_step_index": current_index,
        "_current_task": task.to_dict(),
        "_task_context": context,
        "_history": state.get("_history") or [],
        "artifacts": state.get("artifacts") or {},
    }


def route_to_executor(state: AgentState) -> str:
    """LangGraph 路由函数 - 根据任务角色路由到对应 Executor"""
    if state.get("needs_replan"):
        return "planner"
    if state.get("is_complete"):
        return "end"
    current_task = state.get("_current_task")
    if not current_task:
        return "end"
    role = (current_task.get("role") or "general").lower()
    from executors.registry import get_executor_registry
    registry = get_executor_registry()
    if role in registry:
        return f"{role}_executor"
    return "general_executor"
