"""
FastAPI 应用入口
"""
import logging
import sys
from contextlib import asynccontextmanager
from pathlib import Path

# 确保当前目录在 Python 路径中（uv run 时需要）
sys.path.insert(0, str(Path(__file__).resolve().parent))

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s - %(message)s",
)
logging.getLogger("neo4j").setLevel(logging.WARNING)
logging.getLogger("httpx").setLevel(logging.WARNING)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # 应用启动
    print("🚀 engram 后端启动", flush=True)
    from database import init_db
    init_db()
    yield
    # 应用关闭
    try:
        from routes.kg_routes import close_neo4j_driver
        close_neo4j_driver()
    except Exception:
        pass
    print("👋 engram 后端已关闭", flush=True)


app = FastAPI(
    title="engram",
    description="Conversational AI Agent with persistent memory graph",
    version="0.1.0",
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url=None,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

from routes.chat_routes import router as chat_router
from routes.kg_routes import router as kg_router

app.include_router(chat_router)
app.include_router(kg_router)


@app.get("/api/health")
async def health():
    return {"status": "ok"}


if __name__ == "__main__":
    import os
    import uvicorn

    # 默认生产行为：不因文件变更重载。开发时设置 UVICORN_RELOAD=1
    _reload = os.getenv("UVICORN_RELOAD", "").strip().lower() in ("1", "true", "yes", "on")

    uvicorn.run(
        "main:app",
        host=os.getenv("HOST", "0.0.0.0"),
        port=int(os.getenv("PORT", "5000")),
        reload=_reload,
        log_config=None,
    )
