"""
数据库引擎与 Session 工厂

优先级：
  1. 环境变量 DATABASE_URL（PostgreSQL / MySQL 等）
  2. 本地 SQLite（./data/engram.db，自动创建）

所有 ORM 操作均为同步，通过 asyncio.to_thread 在线程池执行，避免阻塞事件循环。
"""
from pathlib import Path
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, DeclarativeBase

from config import DATABASE_URL


def _resolve_url() -> str:
    if DATABASE_URL:
        return DATABASE_URL
    # 默认本地 SQLite
    data_dir = Path(__file__).resolve().parent / "data"
    data_dir.mkdir(exist_ok=True)
    return f"sqlite:///{data_dir / 'engram.db'}"


_DB_URL = _resolve_url()

# SQLite 需要 check_same_thread=False（多线程访问）
_connect_args = {"check_same_thread": False} if _DB_URL.startswith("sqlite") else {}

engine = create_engine(
    _DB_URL,
    connect_args=_connect_args,
    pool_pre_ping=True,
    echo=False,
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db():
    """同步上下文管理器，供 asyncio.to_thread 内使用"""
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def init_db() -> None:
    """创建所有表（已存在则跳过），应用启动时调用"""
    from models import conversation  # noqa: F401 — 触发模型注册
    Base.metadata.create_all(bind=engine)
    url_safe = _DB_URL.split("@")[-1] if "@" in _DB_URL else _DB_URL
    print(f"✅ 数据库已就绪: {url_safe}", flush=True)
