"""
Executor 注册表 - 从 executors_config.yaml 加载执行器配置

工具约定（对齐 agent_platform）：
  - 在 tools_lib 中用 GENERAL_TOOLS、XXX_TOOLS 等「代码」规定工具集；
  - Python 执行器在 get_tools() 内 return GENERAL_TOOLS（或自定义组合）；
  - 仅 YAML 的执行器使用 tool_preset: general | empty | analyst | …（见 tools_lib.TOOL_PRESETS）；
  - 可选 tools: [名称, …] 显式按名覆盖（调试用或特例），优先级高于 tool_preset。
"""
import importlib
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml

from core.base_executor import BaseExecutor

_CONFIG_FILE = Path(__file__).resolve().parent.parent / "executors_config.yaml"

_registry: Optional[Dict[str, Any]] = None


def _load_config() -> list:
    if not _CONFIG_FILE.exists():
        return []
    with open(_CONFIG_FILE, encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    return data.get("executors") or []


def _tool_names_from_cfg(cfg: dict) -> Optional[List[str]]:
    """若存在 tools 键则返回名称列表（含 []），否则 None 表示走 tool_preset / 类默认。"""
    if "tools" not in cfg:
        return None
    raw = cfg.get("tools")
    if raw is None:
        return []
    if not isinstance(raw, list):
        return []
    out: List[str] = []
    for x in raw:
        if x is None:
            continue
        s = str(x).strip()
        if s:
            out.append(s)
    return out


def _tool_preset_from_cfg(cfg: dict) -> str:
    raw = cfg.get("tool_preset")
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        return "general"
    return str(raw).strip().lower()


def _make_text_executor_with_preset(role_key: str, name: str, prompt: str, preset: str) -> type:
    _preset = preset

    class _TextExecutor(BaseExecutor):
        @property
        def role_name(self) -> str:
            return name

        @property
        def system_prompt(self) -> str:
            return prompt

        def get_tools(self):
            from tools_lib import get_preset_tools

            return get_preset_tools(_preset)

    _TextExecutor.__name__ = f"{role_key.capitalize()}Executor"
    _TextExecutor.__qualname__ = _TextExecutor.__name__
    return _TextExecutor


def _make_text_executor_with_tool_names(role_key: str, name: str, prompt: str, tool_names: List[str]) -> type:
    _names = list(tool_names)

    class _TextExecutor(BaseExecutor):
        @property
        def role_name(self) -> str:
            return name

        @property
        def system_prompt(self) -> str:
            return prompt

        def get_tools(self):
            from tools_lib import get_tools_by_names

            return get_tools_by_names(_names)

    _TextExecutor.__name__ = f"{role_key.capitalize()}Executor"
    _TextExecutor.__qualname__ = _TextExecutor.__name__
    return _TextExecutor


def _wrap_class_with_yaml_tools(base_cls: type, tool_names: List[str]) -> type:
    _names = list(tool_names)

    class _YamlToolsExecutor(base_cls):
        def get_tools(self):
            from tools_lib import get_tools_by_names

            return get_tools_by_names(_names)

    _YamlToolsExecutor.__name__ = base_cls.__name__
    _YamlToolsExecutor.__qualname__ = base_cls.__qualname__
    return _YamlToolsExecutor


def _load_python_class(class_path: str) -> type:
    module_path, class_name = class_path.rsplit(".", 1)
    module = importlib.import_module(module_path)
    cls = getattr(module, class_name)
    if not issubclass(cls, BaseExecutor):
        raise TypeError(f"{class_path} 必须继承 core.base_executor.BaseExecutor")
    return cls


def _build_executor_class(role_key: str, cfg: dict) -> Optional[type]:
    name = cfg.get("name") or role_key
    tool_decl = _tool_names_from_cfg(cfg)
    python_class_path = (cfg.get("python_class") or "").strip()

    if python_class_path:
        try:
            cls = _load_python_class(python_class_path)
        except Exception as e:
            print(f"[engram] 加载执行器 {role_key} 的 Python 类失败: {e}，跳过", flush=True)
            return None
        if tool_decl is not None:
            cls = _wrap_class_with_yaml_tools(cls, tool_decl)
        return cls

    system_prompt = cfg.get("system_prompt") or f"你是一个专业的{name}，请完成当前分配的任务。"
    preset = _tool_preset_from_cfg(cfg)
    if tool_decl is not None:
        return _make_text_executor_with_tool_names(role_key, name, system_prompt, tool_decl)
    return _make_text_executor_with_preset(role_key, name, system_prompt, preset)


def get_executor_registry() -> Dict[str, Any]:
    global _registry
    if _registry is not None:
        return _registry

    _registry = {}
    configs = _load_config()

    if not configs:
        cls = _make_text_executor_with_preset(
            "general",
            "通用助手",
            "你是一个专业的AI助手，请根据当前任务提供清晰准确的回答。",
            "general",
        )
        _registry["general"] = {"name": "通用助手", "desc": "一般问答与分析", "executor_class": cls}
        return _registry

    for cfg in configs:
        role_key = (cfg.get("role_key") or "").strip().lower()
        if not role_key:
            continue
        name = cfg.get("name") or role_key
        desc = cfg.get("desc") or name

        cls = _build_executor_class(role_key, cfg)
        if cls is None:
            continue
        _registry[role_key] = {"name": name, "desc": desc, "executor_class": cls}

    if "general" not in _registry:
        cls = _make_text_executor_with_preset(
            "general",
            "通用助手",
            "你是一个专业的AI助手，请根据当前任务提供清晰准确的回答。",
            "general",
        )
        _registry["general"] = {"name": "通用助手", "desc": "一般问答与分析", "executor_class": cls}

    return _registry


def create_executor_by_role_key(role_key: str) -> BaseExecutor:
    registry = get_executor_registry()
    meta = registry.get(role_key.lower()) or registry.get("general")
    if meta is None:
        raise ValueError(f"找不到执行器 {role_key}，且 general 也未配置")
    return meta["executor_class"]()


def reload_registry():
    global _registry
    _registry = None
