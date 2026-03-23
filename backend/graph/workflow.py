"""
LangGraph 工作流图 - Planner-Manager-Executor 架构
执行器由 executors_config.yaml 动态配置，无需数据库
"""
import asyncio
from typing import Dict, Any, Literal, Optional
from langgraph.graph import StateGraph, END

from core.state import AgentState, create_initial_state, get_plan_summary
from core.planner import planner_node
from core.manager import manager_node

_GRAPH_EXECUTOR_NODES: set = set()


def _get_role_to_node() -> Dict[str, str]:
    from executors.registry import get_executor_registry
    registry = get_executor_registry()
    return {role_key: f"{role_key}_executor" for role_key in registry}


def _make_executor_node(role_key: str):
    async def _executor_node(state: AgentState) -> Dict[str, Any]:
        from executors.registry import create_executor_by_role_key
        executor = create_executor_by_role_key(role_key)
        return await executor.execute(state)
    return _executor_node


# ── 路由函数 ────────────────────────────────────────────────

def should_continue_after_planner(state: AgentState) -> Literal["manager", "end"]:
    return "manager" if state.get("plan") else "end"


def should_continue_after_manager(state: AgentState) -> str:
    if state.get("is_complete"):
        return "end"
    if state.get("needs_replan"):
        return "planner"
    current_task = state.get("_current_task", {})
    if not current_task:
        return "end"
    role = (current_task.get("role") or "general").lower()
    role_to_node = _get_role_to_node()
    target = role_to_node.get(role, "general_executor")
    if target not in _GRAPH_EXECUTOR_NODES:
        target = "general_executor" if "general_executor" in _GRAPH_EXECUTOR_NODES else (next(iter(_GRAPH_EXECUTOR_NODES)) if _GRAPH_EXECUTOR_NODES else "general_executor")
        print(f"⚠️ 路由回退: {role} -> {target}", flush=True)
    return target


def should_continue_after_executor(state: AgentState) -> Literal["manager", "planner", "end"]:
    if state.get("needs_replan"):
        return "planner"
    if state.get("is_complete"):
        return "end"
    return "manager"


# ── 构建工作流图 ────────────────────────────────────────────

def build_workflow() -> StateGraph:
    global _GRAPH_EXECUTOR_NODES

    from executors.registry import get_executor_registry
    registry = get_executor_registry()

    workflow = StateGraph(AgentState)
    workflow.add_node("planner", planner_node)
    workflow.add_node("manager", manager_node)

    role_to_node = {role_key: f"{role_key}_executor" for role_key in registry}
    executor_node_names = list(role_to_node.values())
    _GRAPH_EXECUTOR_NODES = set(executor_node_names)

    for role_key in registry:
        node_name = f"{role_key}_executor"
        workflow.add_node(node_name, _make_executor_node(role_key))

    workflow.set_entry_point("planner")
    workflow.add_conditional_edges("planner", should_continue_after_planner, {"manager": "manager", "end": END})

    manager_edges = {name: name for name in executor_node_names}
    manager_edges["planner"] = "planner"
    manager_edges["end"] = END
    workflow.add_conditional_edges("manager", should_continue_after_manager, manager_edges)

    executor_edges = {"manager": "manager", "planner": "planner", "end": END}
    for node_name in executor_node_names:
        workflow.add_conditional_edges(node_name, should_continue_after_executor, executor_edges)

    return workflow


# ── Agent 运行器 ────────────────────────────────────────────

class PlannerManagerAgent:
    """Planner-Manager-Executor Agent"""

    def __init__(self, max_retries: int = 3):
        self.max_retries = max_retries
        self.graph = build_workflow().compile()

    async def run_stream(
        self,
        query: str,
        history: list[tuple[str, str]] | None = None,
        answer_stream_queue: Optional[asyncio.Queue] = None,
        tool_call_queue: Optional[asyncio.Queue] = None,
    ):
        """
        流式运行 Agent，逐步 yield LangGraph 事件

        Args:
            query: 用户查询
            history: 历史对话列表 [(user_q, answer), ...]
            answer_stream_queue: 接收 LLM 流式 token 的队列
            tool_call_queue: 接收工具调用事件的队列
        """
        initial_state = create_initial_state(
            user_query=query,
            max_retries=self.max_retries,
            history=history,
        )
        if answer_stream_queue is not None:
            initial_state["artifacts"]["_answer_stream_queue"] = answer_stream_queue
        if tool_call_queue is not None:
            initial_state["artifacts"]["_tool_call_queue"] = tool_call_queue

        async for event in self.graph.astream(initial_state):
            yield event


def create_agent(max_retries: int = 3) -> PlannerManagerAgent:
    return PlannerManagerAgent(max_retries=max_retries)
