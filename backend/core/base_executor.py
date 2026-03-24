"""
Executor 基类 - 文本任务执行器（无多模态、无计费）

工具集约定（与 agent_platform 一致）：
  在子类中实现 get_tools()，返回 tools_lib 里代码定义的常量，例如：
    def get_tools(self):
        from tools_lib import GENERAL_TOOLS
        return GENERAL_TOOLS
  具名工具集在 tools_lib 中用 get_tools_by_names([...]) 组装；仅 YAML 的执行器用 tool_preset 引用预设。
"""
import asyncio
from abc import ABC, abstractmethod
from typing import Dict, Any, List, Optional
from langchain_openai import ChatOpenAI
from langchain_core.messages import BaseMessage, HumanMessage, AIMessage, ToolMessage, SystemMessage
from langchain_core.tools import BaseTool

from core.state import AgentState


class StreamIncompleteError(Exception):
    """流式响应被第三方 API 代理提前关闭"""
    pass


def _maybe_append_length_limit_notice(text: str, response) -> str:
    rm = getattr(response, "response_metadata", None) or {}
    fr = rm.get("finish_reason") or rm.get("stop_reason")
    if fr in ("max_tokens", "length"):
        return text + "\n\n---\n*（本次输出已达长度上限，未完成处可回复「继续」）*"
    return text


class BaseExecutor(ABC):
    """执行器基类"""

    def __init__(self, llm: Optional[ChatOpenAI] = None, max_iterations: int = 10):
        self.max_iterations = max_iterations
        if llm is None:
            from config import get_executor_llm
            self.llm = get_executor_llm()
        else:
            self.llm = llm

        self.tools = self.get_tools()
        self.tools_map = {tool.name: tool for tool in self.tools}
        self.llm_with_tools = self.llm.bind_tools(self.tools, tool_choice="auto") if self.tools else self.llm

    @property
    @abstractmethod
    def role_name(self) -> str:
        pass

    @property
    @abstractmethod
    def system_prompt(self) -> str:
        pass

    @abstractmethod
    def get_tools(self) -> List[BaseTool]:
        pass

    async def execute(self, state: AgentState) -> Dict[str, Any]:
        current_task = state.get("_current_task", {})
        task_context = state.get("_task_context", "")
        task_id = current_task.get("id", "unknown")
        output_key = current_task.get("output_key", "result")
        executed_step_index = state.get("current_step_index", 0)

        from utils.time_context import get_current_time_context
        messages: List[BaseMessage] = [SystemMessage(content=get_current_time_context() + self.system_prompt)]

        # 展开历史对话
        for user_q, answer in (state.get("_history") or []):
            messages.append(HumanMessage(content=user_q))
            messages.append(AIMessage(content=answer))

        messages.append(HumanMessage(content=task_context))

        # 只要 SSE 注入了队列，每一步 Executor 的文本生成都走流式（多步计划也会在同一个前端气泡里连续出字）
        stream_queue = (state.get("artifacts") or {}).get("_answer_stream_queue")

        iteration = 0
        final_output = None

        while iteration < self.max_iterations:
            iteration += 1
            try:
                if stream_queue:
                    response, _, _ = await self._invoke_llm_stream(messages, stream_queue)
                else:
                    response = await self.llm_with_tools.ainvoke(messages)
                messages.append(response)

                if response.tool_calls:
                    tool_results = await self._execute_tools(response.tool_calls)
                    messages.extend(tool_results)
                    if tool_results:
                        final_output = "\n\n".join(r.content for r in tool_results)
                else:
                    if response.content:
                        final_output = _maybe_append_length_limit_notice(response.content, response)
                    break
            except StreamIncompleteError:
                raise
            except Exception as e:
                return self._create_failure_result(state, task_id, f"执行出错: {str(e)}")

        if final_output is None:
            final_output = "任务执行完成，但没有明确的输出结果。"

        return self._create_success_result(state, task_id, output_key, final_output, messages, executed_step_index)

    async def _execute_tools(self, tool_calls: List[Dict]) -> List[ToolMessage]:
        results = []
        for tc in tool_calls:
            tool_name = tc["name"]
            tool_args = dict(tc.get("args") or {})
            tool_id = tc["id"]
            if tool_name in self.tools_map:
                try:
                    result = await asyncio.wait_for(self.tools_map[tool_name].ainvoke(tool_args), timeout=300)
                except asyncio.TimeoutError:
                    result = "工具执行超时（超过 5 分钟）。"
                except Exception as e:
                    result = f"工具执行出错: {str(e)}"
            else:
                result = f"工具 {tool_name} 不可用"
            results.append(ToolMessage(content=str(result), tool_call_id=tool_id))
        return results

    async def _invoke_llm_stream(self, messages: List[BaseMessage], stream_queue: asyncio.Queue) -> tuple:
        from langchain_core.messages import AIMessageChunk

        def _chunk_to_text(content) -> str:
            if isinstance(content, str):
                return content
            if isinstance(content, list):
                return "".join(str(item.get("text") or "") for item in content if isinstance(item, dict) and item.get("type") == "text")
            return ""

        merged = None
        async for chunk in self.llm_with_tools.astream(messages):
            if isinstance(chunk, AIMessageChunk):
                text = _chunk_to_text(chunk.content)
                if text:
                    stream_queue.put_nowait(("delta", text))
                merged = chunk if merged is None else merged + chunk

        if merged is None:
            response = await self.llm_with_tools.ainvoke(messages)
            return response, 0, 0

        rm = getattr(merged, "response_metadata", None) or {}
        finish_reason = rm.get("finish_reason") or rm.get("stop_reason")
        NORMAL_FINISH = {"stop", "end_turn", "tool_use", "tool_calls", "function_call", "max_tokens", "length"}
        if finish_reason not in NORMAL_FINISH:
            fr_str = (finish_reason if isinstance(finish_reason, str) else "") or ""
            if not ("content_filter" in fr_str or fr_str.strip().endswith("stop")):
                has_content = bool(merged.content) if isinstance(merged.content, str) else bool(merged.content)
                if has_content and not bool(getattr(merged, "tool_calls", None)):
                    raise StreamIncompleteError(f"流式响应被提前截断 (finish_reason={finish_reason!r})")

        return merged, 0, 0

    def _create_success_result(self, state: AgentState, task_id: str, output_key: str,
                                output: str, messages: List[BaseMessage], executed_step_index: int) -> Dict[str, Any]:
        from core.manager import Manager
        result = Manager().handle_task_success(state, task_id, output, output_key)
        result["messages"] = messages
        result["_executed_step_index"] = executed_step_index
        return result

    def _create_failure_result(self, state: AgentState, task_id: str, error: str) -> Dict[str, Any]:
        from core.manager import Manager
        return Manager().handle_task_failure(state, task_id, error)
