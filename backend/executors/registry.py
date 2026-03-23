"""
Executor 注册表 - 从 executors_config.yaml 加载执行器配置

提供两种自定义方式：
  1. 仅配置 system_prompt（YAML）：自动生成文本执行器，无需写代码
  2. 指定 python_class：加载自定义 Python 类（支持自定义工具）
"""
import importlib
from pathlib import Path
from typing import Dict, Any, Optional

import yaml

from core.base_executor import BaseExecutor

_CONFIG_FILE = Path(__file__).resolve().parent.parent / "executors_config.yaml"

# 缓存：role_key -> {"name": str, "desc": str, "executor_class": type}
_registry: Optional[Dict[str, Any]] = None


def _load_config() -> list:
    if not _CONFIG_FILE.exists():
        return []
    with open(_CONFIG_FILE, encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    return data.get("executors") or []


def _make_text_executor_class(role_key: str, name: str, prompt: str) -> type:
    """动态创建纯文本执行器类（无工具）"""

    class _TextExecutor(BaseExecutor):
        @property
        def role_name(self) -> str:
            return name

        @property
        def system_prompt(self) -> str:
            return prompt

        def get_tools(self):
            return []

    _TextExecutor.__name__ = f"{role_key.capitalize()}Executor"
    _TextExecutor.__qualname__ = _TextExecutor.__name__
    return _TextExecutor


def _load_python_class(class_path: str) -> type:
    """动态加载 Python 执行器类，格式：executors.module.ClassName"""
    module_path, class_name = class_path.rsplit(".", 1)
    module = importlib.import_module(module_path)
    cls = getattr(module, class_name)
    if not issubclass(cls, BaseExecutor):
        raise TypeError(f"{class_path} 必须继承 core.base_executor.BaseExecutor")
    return cls


def get_executor_registry() -> Dict[str, Any]:
    """
    返回执行器注册表，结构：
    {role_key: {"name": str, "desc": str, "executor_class": type}}
    """
    global _registry
    if _registry is not None:
        return _registry

    _registry = {}
    configs = _load_config()

    if not configs:
        # 兜底：内置通用执行器
        cls = _make_text_executor_class("general", "通用助手", "你是一个专业的AI助手，请根据当前任务提供清晰准确的回答。")
        _registry["general"] = {"name": "通用助手", "desc": "一般问答与分析", "executor_class": cls}
        return _registry

    for cfg in configs:
        role_key = cfg.get("role_key", "").strip().lower()
        if not role_key:
            continue
        name = cfg.get("name") or role_key
        desc = cfg.get("desc") or name

        python_class_path = cfg.get("python_class")
        if python_class_path:
            try:
                cls = _load_python_class(python_class_path)
            except Exception as e:
                print(f"⚠️ 加载执行器 {role_key} 的 Python 类失败: {e}，跳过", flush=True)
                continue
        else:
            system_prompt = cfg.get("system_prompt") or f"你是一个专业的{name}，请完成当前分配的任务。"
            cls = _make_text_executor_class(role_key, name, system_prompt)

        _registry[role_key] = {"name": name, "desc": desc, "executor_class": cls}

    if "general" not in _registry:
        cls = _make_text_executor_class("general", "通用助手", "你是一个专业的AI助手，请根据当前任务提供清晰准确的回答。")
        _registry["general"] = {"name": "通用助手", "desc": "一般问答与分析", "executor_class": cls}

    return _registry


def create_executor_by_role_key(role_key: str) -> BaseExecutor:
    """根据 role_key 实例化对应执行器，未找到时回退 general"""
    registry = get_executor_registry()
    meta = registry.get(role_key.lower()) or registry.get("general")
    if meta is None:
        raise ValueError(f"找不到执行器 {role_key}，且 general 也未配置")
    return meta["executor_class"]()


def reload_registry():
    """热重载：清除缓存，下次调用时重新从 YAML 加载"""
    global _registry
    _registry = None
