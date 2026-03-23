"""
对话路由 - SSE 流式对话接口
"""
import asyncio
from fastapi import APIRouter
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from services.agent_service import AgentService
from services.session_store import (
    clear_session,
    list_sessions,
    list_conversations_meta,
    get_session_messages,
)

router = APIRouter(prefix="/api", tags=["chat"])

_agent_service = AgentService()


class ChatRequest(BaseModel):
    query: str
    session_id: str


@router.post("/chat")
async def chat(req: ChatRequest):
    """
    SSE 流式对话接口
    前端使用 EventSource 或 fetch + ReadableStream 消费事件流

    事件类型：
      user_message   - 回显用户消息
      todo_list      - Planner 输出的执行计划
      summary        - Manager 步骤状态（正在执行/完成）
      tool_call      - Executor 工具调用（若有工具）
      tool_result    - 工具执行结果
      answer_delta   - 最终答案流式 token（最后一步 LLM 逐字输出）
      answer         - 最终完整答案
      error          - 错误事件
      end            - 流结束标记
    """
    return StreamingResponse(
        _agent_service.run_sse(query=req.query, session_id=req.session_id),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@router.delete("/sessions/{session_id}")
async def delete_session(session_id: str):
    """清除指定会话的历史记录"""
    await asyncio.to_thread(clear_session, session_id)
    return {"status": "ok", "session_id": session_id}


@router.get("/sessions")
async def get_sessions():
    """列出所有会话（含标题、时间）；sessions 字段保留为 id 列表便于兼容"""
    conversations = await asyncio.to_thread(list_conversations_meta)
    sessions = [c["session_id"] for c in conversations]
    return {"sessions": sessions, "conversations": conversations}


@router.get("/sessions/{session_id}/messages")
async def get_messages(session_id: str):
    """获取某会话的全部消息，用于前端刷新后还原聊天记录"""
    messages = await asyncio.to_thread(get_session_messages, session_id)
    return {"session_id": session_id, "messages": messages}
