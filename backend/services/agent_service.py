"""
Agent SSE 服务 - 简化版（无计费、无 Zep，历史对话持久化到数据库）
"""
import asyncio
import logging
import time
import traceback
from typing import AsyncGenerator, List, Optional

logger = logging.getLogger(__name__)

from langchain_core.messages import AIMessage, ToolMessage

from graph.workflow import PlannerManagerAgent
from services.session_store import get_history, append_turn
from config import MAX_HISTORY_TURNS, USER_ID

SSE_KEEPALIVE_INTERVAL = 20  # 秒


def _sse(event: str, data: dict) -> str:
    import json
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def _sse_comment() -> str:
    return ": keepalive\n\n"


def _sse_ping(ts: int) -> str:
    return f"event: ping\ndata: {ts}\n\n"


class AgentService:
    def __init__(self):
        self.agent = PlannerManagerAgent()

    async def run_sse(
        self,
        query: str,
        session_id: str,
    ) -> AsyncGenerator[str, None]:
        """以 SSE 形式运行 Agent，逐步推送事件给前端"""
        history = await asyncio.to_thread(get_history, session_id, MAX_HISTORY_TURNS)

        yield _sse("user_message", {"role": "user", "content": query, "session_id": session_id})

        answer_stream_queue: asyncio.Queue = asyncio.Queue()
        last_state = None
        streamed_answer_parts: List[str] = []
        latest_complete_state: Optional[dict] = None

        def _record_delta(text: str) -> None:
            if text:
                streamed_answer_parts.append(text)

        async def _graph_consumer(out_q: asyncio.Queue):
            try:
                async for event in self.agent.run_stream(
                    query,
                    history=history,
                    answer_stream_queue=answer_stream_queue,
                ):
                    await out_q.put(("graph", event))
            except Exception as e:
                await out_q.put(("graph_error", e))
            finally:
                await out_q.put(("graph_done", None))

        graph_events_queue: asyncio.Queue = asyncio.Queue()
        graph_task = asyncio.create_task(_graph_consumer(graph_events_queue))

        try:
            while True:
                # 先把已到队的 token 全部推出去（避免与 graph 等待时积压）
                while True:
                    try:
                        q_item = answer_stream_queue.get_nowait()
                    except asyncio.QueueEmpty:
                        break
                    if q_item[0] == "delta":
                        yield _sse("answer_delta", {"content": q_item[1]})
                        _record_delta(q_item[1])

                # 必须同时等待 graph 与下一个 delta：否则会在 graph_events_queue 上阻塞到整段 Executor 跑完才吐字
                get_graph_t = asyncio.create_task(graph_events_queue.get())
                get_delta_t = asyncio.create_task(answer_stream_queue.get())
                keepalive_t = asyncio.create_task(asyncio.sleep(SSE_KEEPALIVE_INTERVAL))

                done, pending = await asyncio.wait(
                    {get_graph_t, get_delta_t, keepalive_t},
                    return_when=asyncio.FIRST_COMPLETED,
                )
                for t in pending:
                    t.cancel()
                    try:
                        await t
                    except asyncio.CancelledError:
                        pass

                if keepalive_t in done:
                    yield _sse_comment()
                    yield _sse_ping(int(time.time()))
                    continue

                if get_delta_t in done:
                    try:
                        d_item = get_delta_t.result()
                        if d_item[0] == "delta":
                            yield _sse("answer_delta", {"content": d_item[1]})
                            _record_delta(d_item[1])
                    except asyncio.CancelledError:
                        pass
                    continue

                # graph 事件
                try:
                    g_item = get_graph_t.result()
                except asyncio.CancelledError:
                    continue

                if g_item[0] == "graph_error":
                    raise g_item[1]
                if g_item[0] == "graph_done":
                    while True:
                        try:
                            tail = answer_stream_queue.get_nowait()
                        except asyncio.QueueEmpty:
                            break
                        if tail[0] == "delta":
                            yield _sse("answer_delta", {"content": tail[1]})
                            _record_delta(tail[1])
                    break
                if g_item[0] != "graph":
                    continue

                event = g_item[1]
                for node_name, node_state in event.items():
                    last_state = node_state
                    if isinstance(node_state, dict) and node_state.get("is_complete"):
                        latest_complete_state = node_state
                    if node_name == "planner":
                        async for data in self._handle_planner(node_state):
                            yield data
                    elif node_name == "manager":
                        async for data in self._handle_manager(node_state):
                            yield data
                    elif node_name not in ("planner", "manager"):
                        async for data in self._handle_executor(node_state):
                            yield data

            # 合并落库文本：流式 token 与图终态 final_output 至少应有一个
            streamed = "".join(streamed_answer_parts).strip()
            final_from_state = ""
            ref = latest_complete_state
            if ref is None and last_state and isinstance(last_state, dict) and last_state.get("is_complete"):
                ref = last_state
            if ref and isinstance(ref, dict):
                final_from_state = (ref.get("final_output") or "").strip()
            text_to_save = (streamed or final_from_state).strip()

            if text_to_save:
                yield _sse("answer", {"content": text_to_save})
                try:
                    await asyncio.to_thread(append_turn, session_id, query, text_to_save)
                except Exception:
                    logger.exception("写入对话历史失败 session_id=%s", session_id)
                try:
                    await self._save_memory(session_id, query, text_to_save)
                except Exception:
                    logger.exception("写入记忆图谱失败 session_id=%s", session_id)

        except Exception as e:
            yield _sse("error", {"content": f"执行出错: {str(e)}", "type": type(e).__name__})
            traceback.print_exc()
        finally:
            if not graph_task.done():
                graph_task.cancel()
                try:
                    await graph_task
                except asyncio.CancelledError:
                    pass

        yield _sse("end", {"status": "done", "session_id": session_id})

    async def _handle_planner(self, state: dict) -> AsyncGenerator[str, None]:
        plan = state.get("plan", [])
        if plan:
            yield _sse("todo_list", {
                "title": "执行计划",
                "items": [f"{i+1}. {t.get('description', '')}" for i, t in enumerate(plan)],
            })

    async def _handle_manager(self, state: dict) -> AsyncGenerator[str, None]:
        plan = state.get("plan", [])
        step = state.get("current_step_index", 0)
        if plan and step < len(plan):
            task = plan[step]
            status = task.get("status", "")
            desc = task.get("description", "")
            if status == "running":
                yield _sse("summary", {"content": f"正在执行: {desc}", "step": step})
            elif status == "done":
                yield _sse("summary", {"content": f"完成: {desc}", "step": step})

    async def _handle_executor(self, state: dict) -> AsyncGenerator[str, None]:
        messages = state.get("messages", [])
        step = state.get("_executed_step_index", state.get("current_step_index", 0))
        sent_ids: set = set()

        for msg in messages:
            if isinstance(msg, AIMessage) and msg.tool_calls:
                msg_id = id(msg)
                if msg_id in sent_ids:
                    continue
                sent_ids.add(msg_id)
                for tc in msg.tool_calls:
                    yield _sse("tool_call", {
                        "tool_name": tc.get("name"),
                        "tool_args": tc.get("args", {}),
                        "tool_id": tc.get("id", ""),
                        "step": step,
                    })

        for msg in messages:
            if isinstance(msg, ToolMessage):
                msg_id = getattr(msg, "tool_call_id", id(msg))
                if msg_id in sent_ids:
                    continue
                sent_ids.add(msg_id)
                yield _sse("tool_result", {
                    "content": msg.content or "",
                    "tool_id": getattr(msg, "tool_call_id", ""),
                    "step": step,
                })

    async def _save_memory(self, session_id: str, user_message: str, ai_response: str) -> None:
        """后台写入 Graphiti 记忆图谱，失败不影响用户"""
        try:
            from services.graphiti_service import add_episode_async
            group_id = USER_ID
            await add_episode_async(group_id=group_id, user_message=user_message, ai_response=ai_response)
        except Exception as e:
            pass
