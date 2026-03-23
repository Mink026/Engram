"""
配置模块 - 从 .env 加载所有配置项
"""
import os
from pathlib import Path
from dotenv import load_dotenv
from langchain_openai import ChatOpenAI

load_dotenv(Path(__file__).parent / ".env")


def _env_int(name: str, default: int) -> int:
    try:
        v = int((os.getenv(name) or "").strip())
        return v if v > 0 else default
    except ValueError:
        return default


# ============ LLM ============
MODEL = os.getenv("LLM_MODEL", "")
BASE_URL = os.getenv("LLM_BASE_URL", "")
API_KEY = os.getenv("LLM_API_KEY", "")

EXECUTOR_MAX_TOKENS = _env_int("EXECUTOR_MAX_TOKENS", 16384)
PLANNER_MAX_TOKENS = _env_int("PLANNER_MAX_TOKENS", 8192)

# ============ Neo4j / Graphiti ============
NEO4J_URI = os.getenv("NEO4J_URI", "bolt://localhost:7687")
NEO4J_USER = os.getenv("NEO4J_USER", "neo4j")
NEO4J_PASSWORD = os.getenv("NEO4J_PASSWORD", "")
EMBEDDING_KEYS = frozenset({"name_embedding", "fact_embedding"})
GRAPHITI_EMBEDDING_MODEL = os.getenv("GRAPHITI_EMBEDDING_MODEL", "")
GRAPHITI_LLM_MODEL = os.getenv("GRAPHITI_LLM_MODEL", "gpt-4o")

# ============ 数据库 ============
# 留空时自动使用本地 SQLite（./data/engram.db）
DATABASE_URL = os.getenv("DATABASE_URL", "").strip()

# ============ 用户标识 ============
USER_ID = os.getenv("USER_ID", "1")

# ============ Agent 配置 ============
MAX_HISTORY_TURNS = _env_int("MAX_HISTORY_TURNS", 10)
MAX_REPLAN_COUNT = _env_int("MAX_REPLAN_COUNT", 1)


def get_planner_llm() -> ChatOpenAI:
    return ChatOpenAI(
        model=MODEL,
        api_key=API_KEY,
        base_url=BASE_URL or None,
        temperature=0.3,
        timeout=600,
        max_retries=1,
        max_tokens=PLANNER_MAX_TOKENS,
    )


def get_executor_llm() -> ChatOpenAI:
    return ChatOpenAI(
        model=MODEL,
        api_key=API_KEY,
        base_url=BASE_URL or None,
        temperature=0.3,
        timeout=600,
        max_retries=1,
        max_tokens=EXECUTOR_MAX_TOKENS,
        streaming=True,
    )
