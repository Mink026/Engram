"""
会话存储 - 数据库持久化版本

优先使用 DATABASE_URL 指定的数据库（PostgreSQL / MySQL）；
未配置时自动使用本地 SQLite（./data/engram.db）。

所有函数均为同步，通过 asyncio.to_thread 调用，避免阻塞事件循环。
"""
from typing import List, Tuple, Optional

from database import SessionLocal
from models.conversation import Conversation, Message
from config import MAX_HISTORY_TURNS


# ── 内部同步函数 ────────────────────────────────────────────

def _get_or_create_conversation(db, session_id: str, title: str = "") -> Conversation:
    conv = db.query(Conversation).filter_by(session_id=session_id).first()
    if conv is None:
        conv = Conversation(session_id=session_id, title=title)
        db.add(conv)
        db.flush()  # 获取 id，但不提交
    return conv


def _get_history_sync(session_id: str, max_turns: int) -> Optional[List[Tuple[str, str]]]:
    db = SessionLocal()
    try:
        conv = db.query(Conversation).filter_by(session_id=session_id).first()
        if conv is None:
            return None
        messages = (
            db.query(Message)
            .filter_by(conversation_id=conv.id)
            .order_by(Message.id)
            .all()
        )
        # 将 user/ai 消息两两配对为 (user_msg, ai_response) 元组
        pairs: List[Tuple[str, str]] = []
        i = 0
        while i < len(messages) - 1:
            if messages[i].role == "user" and messages[i + 1].role == "ai":
                pairs.append((messages[i].content, messages[i + 1].content))
                i += 2
            else:
                i += 1
        if not pairs:
            return None
        return pairs[-max_turns:] if len(pairs) > max_turns else pairs
    finally:
        db.close()


def _append_turn_sync(session_id: str, user_message: str, ai_response: str, title: str = "") -> None:
    db = SessionLocal()
    try:
        conv = _get_or_create_conversation(db, session_id, title=title or user_message[:50])
        db.add(Message(conversation_id=conv.id, role="user", content=user_message))
        db.add(Message(conversation_id=conv.id, role="ai", content=ai_response))
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def _clear_session_sync(session_id: str) -> None:
    db = SessionLocal()
    try:
        conv = db.query(Conversation).filter_by(session_id=session_id).first()
        if conv:
            db.delete(conv)
            db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def _list_sessions_sync() -> List[str]:
    db = SessionLocal()
    try:
        rows = db.query(Conversation.session_id).order_by(Conversation.updated_at.desc()).all()
        return [r.session_id for r in rows]
    finally:
        db.close()


def _list_conversations_meta_sync() -> List[dict]:
    """会话列表（含标题、时间），供前端侧栏展示"""
    db = SessionLocal()
    try:
        rows = (
            db.query(Conversation)
            .order_by(Conversation.updated_at.desc())
            .all()
        )
        return [
            {
                "session_id": c.session_id,
                "title": c.title or "新对话",
                "updated_at": c.updated_at.isoformat() if c.updated_at else "",
                "created_at": c.created_at.isoformat() if c.created_at else "",
            }
            for c in rows
        ]
    finally:
        db.close()


def _get_messages_flat_sync(session_id: str) -> List[dict]:
    """按时间顺序返回消息列表，供前端还原界面"""
    db = SessionLocal()
    try:
        conv = db.query(Conversation).filter_by(session_id=session_id).first()
        if conv is None:
            return []
        messages = (
            db.query(Message)
            .filter_by(conversation_id=conv.id)
            .order_by(Message.id)
            .all()
        )
        return [
            {
                "id": m.id,
                "role": m.role,
                "content": m.content or "",
                "created_at": m.created_at.isoformat() if m.created_at else "",
            }
            for m in messages
        ]
    finally:
        db.close()


# ── 公开接口（同步，供 asyncio.to_thread 包裹使用）────────────

def get_history(session_id: str, max_turns: int = MAX_HISTORY_TURNS) -> Optional[List[Tuple[str, str]]]:
    """获取 session 历史，返回最近 max_turns 轮 [(user_msg, ai_response), ...]"""
    return _get_history_sync(session_id, max_turns)


def append_turn(session_id: str, user_message: str, ai_response: str) -> None:
    """持久化一轮对话"""
    _append_turn_sync(session_id, user_message, ai_response)


def clear_session(session_id: str) -> None:
    """删除指定 session 的所有记录"""
    _clear_session_sync(session_id)


def list_sessions() -> List[str]:
    """列出所有会话 session_id（按最近更新排序）"""
    return _list_sessions_sync()


def list_conversations_meta() -> List[dict]:
    return _list_conversations_meta_sync()


def get_session_messages(session_id: str) -> List[dict]:
    return _get_messages_flat_sync(session_id)
