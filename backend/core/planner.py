"""
Planner 层 - 任务规划与动态修正
依赖 executors_config.yaml 获取可用执行器列表，无需数据库

计划输出使用 OpenAI 兼容的 JSON Mode（with_structured_output + method=json_mode），
不走 function calling，便于代理 / 第三方网关。
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from langchain_openai import ChatOpenAI
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from core.state import AgentState, Task, TaskStatus

# 与 LLM 约定的强规范 JSON Schema（顶层对象 + tasks 数组）
PLAN_JSON_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "tasks": {
            "type": "array",
            "description": "有序的任务步骤列表",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "string", "description": '步骤 id，如 step_1'},
                    "role": {"type": "string", "description": "执行角色 role_key"},
                    "description": {"type": "string", "description": "任务描述；避免在字符串内使用英文双引号"},
                    "dependencies": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "依赖的步骤 id 列表，无依赖则为空数组",
                    },
                    "output_key": {"type": "string", "description": "该步骤产出在 artifacts 中的键名"},
                },
                "required": ["id", "role", "description", "dependencies", "output_key"],
            },
        }
    },
    "required": ["tasks"],
}


PLANNER_SYSTEM_PROMPT_TEMPLATE = """你是一个任务规划专家。你的职责是将用户的复杂需求分解为清晰、可执行的步骤。

## 历史对话上下文

如果提供了历史对话，请仔细阅读并理解之前的内容，充分利用上下文信息。

## 严格的工具调用规则

1. 默认原则：如果用户没有明确提出需要特殊工具，应交由通用执行器处理。
2. 高匹配度原则：仅当任务性质与某角色高度匹配时，才分配对应角色。

## 可用的执行角色

{executor_list}

## 输出格式（必须严格遵守）

你必须只输出一个 JSON 对象（系统已启用 JSON 模式），结构为：
{{ "tasks": [ ... ] }}

每个任务对象包含字段：id, role, description, dependencies, output_key。
- id: 如 "step_1"
- role: 必须是上述 role_key 之一
- description: 任务描述（描述中不要用英文双引号 `"`，改用「」）
- dependencies: 依赖的步骤 id 数组，无依赖则为 []
- output_key: 字符串，用于存储该步骤产出

不要输出 JSON 以外的任何文字、Markdown 或代码块标记。"""


REPLAN_SYSTEM_PROMPT_TEMPLATE = """你是一个任务规划专家。当前任务执行遇到了问题，请根据情况调整剩余计划。

## 可用的执行角色

{executor_list}

## 当前状态

原始需求：{user_query}

已完成的步骤：
{completed_steps}

失败的步骤：{failed_step}
失败原因：{error_message}

## 你的任务

请重新规划**剩余的步骤**（不要重复已完成的步骤）。

你必须只输出一个 JSON 对象，结构为 {{ "tasks": [ ... ] }}，字段含义与初次规划相同。
description 内不要使用英文双引号 `"`，改用「」。
不要输出 JSON 以外的任何文字。"""


def _build_executor_list_for_planner() -> str:
    """从 executor_registry 获取执行器列表，格式化为 Planner 可读文本"""
    from executors.registry import get_executor_registry

    registry = get_executor_registry()
    if not registry:
        return "1. **general** (通用助手)\n   - 适用: 一般问答、分析、写作等文本任务"
    lines = []
    for i, (role_key, meta) in enumerate(registry.items(), 1):
        desc = meta.get("desc") or meta.get("name") or role_key
        lines.append(f"{i}. **{role_key}** ({meta.get('name', role_key)})\n   - 适用: {desc}")
    return "\n\n".join(lines)


def _get_valid_role_keys() -> set:
    """从 executor_registry 获取合法的 role_key 集合"""
    from executors.registry import get_executor_registry

    keys = set(get_executor_registry().keys())
    return keys if keys else {"general"}


def _fallback_single_task() -> List[Task]:
    return [Task(id="step_1", role="general", description="直接处理用户请求", output_key="result")]


class Planner:
    """任务规划器（JSON Mode 强规范输出）"""

    def __init__(self, llm: Optional[ChatOpenAI] = None):
        if llm is None:
            from config import get_planner_llm

            base_llm = get_planner_llm()
        else:
            base_llm = llm
        self.llm = base_llm.with_structured_output(
            schema=PLAN_JSON_SCHEMA,
            method="json_mode",
        )

    async def create_plan(
        self,
        user_query: str,
        history: list[tuple[str, str]] | None = None,
    ) -> List[Task]:
        from utils.time_context import get_current_time_context

        query_with_time = get_current_time_context() + user_query

        formatted_history: List = []
        if history:
            for user_q, answer in history:
                formatted_history.append(HumanMessage(content=user_q))
                formatted_history.append(AIMessage(content=answer))

        formatted_history.append(HumanMessage(content=query_with_time))

        executor_list = _build_executor_list_for_planner()
        system_prompt = PLANNER_SYSTEM_PROMPT_TEMPLATE.format(executor_list=executor_list)

        messages = [SystemMessage(content=system_prompt)] + formatted_history
        try:
            parsed = await self.llm.ainvoke(messages)
            return self._parsed_to_tasks(parsed)
        except Exception as e:
            print(f"Planner create_plan 结构化输出失败，使用默认单步计划: {e}", flush=True)
            return _fallback_single_task()

    async def replan(self, state: AgentState) -> List[Task]:
        completed_steps = [
            f"✅ {t['description']}"
            for t in state["plan"]
            if t["status"] == TaskStatus.DONE.value
        ]
        failed_step = next(
            (t for t in state["plan"] if t["status"] == TaskStatus.FAILED.value),
            None,
        )
        from utils.time_context import get_current_time_context

        executor_list = _build_executor_list_for_planner()
        prompt = get_current_time_context() + REPLAN_SYSTEM_PROMPT_TEMPLATE.format(
            executor_list=executor_list,
            user_query=state["user_query"],
            completed_steps="\n".join(completed_steps) if completed_steps else "无",
            failed_step=failed_step["description"] if failed_step else "无",
            error_message=state["last_error"] or "未知错误",
        )
        messages = [
            SystemMessage(content=prompt),
            HumanMessage(content="请重新规划剩余步骤。"),
        ]
        try:
            parsed = await self.llm.ainvoke(messages)
            new_tasks = self._parsed_to_tasks(parsed)
        except Exception as e:
            print(f"Planner replan 结构化输出失败: {e}", flush=True)
            return _fallback_single_task()

        start_index = len([t for t in state["plan"] if t["status"] == TaskStatus.DONE.value])
        id_mapping: Dict[str, str] = {}
        for i, task in enumerate(new_tasks):
            old_id = task.id
            new_id = f"step_{start_index + i + 1}"
            id_mapping[str(old_id)] = new_id
            task.id = new_id
        for task in new_tasks:
            task.dependencies = [id_mapping.get(str(d), d) for d in task.dependencies]
        return new_tasks

    def _parsed_to_tasks(self, parsed: Any) -> List[Task]:
        """将 JSON Mode 返回的字典转为 Task 列表"""
        if not isinstance(parsed, dict):
            return _fallback_single_task()
        plan_data = parsed.get("tasks")
        if not isinstance(plan_data, list) or len(plan_data) == 0:
            return _fallback_single_task()
        return self._items_to_tasks(plan_data)

    def _items_to_tasks(self, plan_data: List[Any]) -> List[Task]:
        valid_role_keys = _get_valid_role_keys()
        tasks: List[Task] = []
        for item in plan_data:
            if not isinstance(item, dict):
                continue
            role_str = str(item.get("role", "general")).lower()
            role = role_str if role_str in valid_role_keys else "general"

            raw_id = item.get("id", f"step_{len(tasks) + 1}")
            task_id = str(raw_id) if isinstance(raw_id, str) else f"step_{raw_id}"
            if not task_id.startswith("step_"):
                task_id = f"step_{len(tasks) + 1}"

            deps = item.get("dependencies", [])
            if not isinstance(deps, list):
                deps = []

            tasks.append(
                Task(
                    id=task_id,
                    role=role,
                    description=str(item.get("description", "")),
                    dependencies=[str(d) for d in deps],
                    output_key=str(item.get("output_key", f"output_{len(tasks) + 1}")),
                )
            )

        if not tasks:
            return _fallback_single_task()

        task_ids = {t.id for t in tasks}
        for task in tasks:
            fixed_deps: List[str] = []
            for dep in task.dependencies:
                dep_str = str(dep).strip()
                if dep_str in task_ids:
                    fixed_deps.append(dep_str)
                elif "step_" in dep_str:
                    m = re.search(r"step_\d+", dep_str)
                    fixed_deps.append(m.group() if m and m.group() in task_ids else dep_str)
                else:
                    cand = f"step_{dep_str}"
                    fixed_deps.append(cand if cand in task_ids else dep_str)
            task.dependencies = fixed_deps

        return tasks

    def validate_plan(self, tasks: List[Task]) -> List[str]:
        errors = []
        task_ids = {t.id for t in tasks}
        for task in tasks:
            for dep_id in task.dependencies:
                if dep_id not in task_ids:
                    errors.append(f"任务 {task.id} 依赖的 {dep_id} 不存在")
            if task.id in task.dependencies:
                errors.append(f"任务 {task.id} 不能依赖自己")
        return errors


async def planner_node(state: AgentState) -> Dict[str, Any]:
    """LangGraph 节点函数 - 创建或更新计划"""
    planner = Planner()

    if state["needs_replan"]:
        new_tasks = await planner.replan(state)
        completed_tasks = [t for t in state["plan"] if t["status"] == TaskStatus.DONE.value]
        new_plan = completed_tasks + [t.to_dict() for t in new_tasks]
        return {
            "plan": new_plan,
            "current_step_index": len(completed_tasks),
            "needs_replan": False,
            "replan_reason": "",
            "replan_count": state.get("replan_count", 0) + 1,
            "retry_count": 0,
        }

    history = state.get("_history") or None
    tasks = await planner.create_plan(state["user_query"], history=history)
    planner.validate_plan(tasks)
    return {"plan": [t.to_dict() for t in tasks], "current_step_index": 0}
