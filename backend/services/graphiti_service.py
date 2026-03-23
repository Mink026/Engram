"""
Graphiti 记忆图谱服务 - 将用户与 AI 的对话存储到 Neo4j 知识图谱
配置缺失时静默跳过，不影响主流程
"""
import asyncio
import logging
from datetime import datetime, timezone
from typing import Optional

from config import (
    NEO4J_URI, NEO4J_USER, NEO4J_PASSWORD,
    BASE_URL, API_KEY,
    GRAPHITI_EMBEDDING_MODEL, GRAPHITI_LLM_MODEL,
)

logger = logging.getLogger(__name__)

_graphiti_instance: Optional[object] = None


def _get_graphiti():
    """懒加载 Graphiti 实例，配置缺失时返回 None"""
    global _graphiti_instance
    if _graphiti_instance is not None:
        return _graphiti_instance
    if not NEO4J_URI or not NEO4J_PASSWORD:
        logger.info("Graphiti 未配置（NEO4J_URI/NEO4J_PASSWORD 缺失），记忆图谱存储已禁用")
        return None
    try:
        from graphiti_core import Graphiti
        from graphiti_core.llm_client.openai_client import OpenAIClient
        from graphiti_core.llm_client.config import LLMConfig
        from graphiti_core.embedder.openai import OpenAIEmbedder, OpenAIEmbedderConfig
        from graphiti_core.cross_encoder.openai_reranker_client import OpenAIRerankerClient

        llm_config = LLMConfig(
            api_key=API_KEY,
            model=GRAPHITI_LLM_MODEL,
            small_model=GRAPHITI_LLM_MODEL,
            base_url=BASE_URL or None,
        )
        _graphiti_instance = Graphiti(
            NEO4J_URI, NEO4J_USER, NEO4J_PASSWORD,
            llm_client=OpenAIClient(config=llm_config),
            embedder=OpenAIEmbedder(config=OpenAIEmbedderConfig(
                api_key=API_KEY,
                embedding_model=GRAPHITI_EMBEDDING_MODEL,
                base_url=BASE_URL or None,
            )),
            cross_encoder=OpenAIRerankerClient(config=LLMConfig(
                api_key=API_KEY,
                model=GRAPHITI_LLM_MODEL,
                base_url=BASE_URL or None,
            )),
        )
        logger.info("Graphiti 记忆图谱服务已初始化")
        return _graphiti_instance
    except Exception as e:
        logger.warning("Graphiti 初始化失败，记忆图谱存储已禁用: %s", e)
        return None


async def add_episode_async(group_id: str, user_message: str, ai_response: str) -> None:
    """
    后台异步将 1 轮对话写入 Graphiti 记忆图谱
    episode_body 格式：用户：{msg}\n\n助手：{msg}
    """
    graphiti = _get_graphiti()
    if not graphiti:
        return
    episode_body = f"用户：{user_message}\n\n助手：{ai_response}"
    if not episode_body.strip():
        return
    try:
        from graphiti_core.nodes import EpisodeType
        await graphiti.add_episode(
            name=f"Chat_{group_id}_{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}",
            episode_body=episode_body,
            source=EpisodeType.message,
            source_description="用户与AI对话",
            reference_time=datetime.now(timezone.utc),
            group_id=group_id,
        )
        logger.debug("Graphiti add_episode 成功 group_id=%s", group_id)
    except Exception as e:
        logger.warning("Graphiti add_episode 失败: %s", e, exc_info=True)
