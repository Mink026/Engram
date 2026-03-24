"""
工具库（对齐 agent_platform：在代码里规定「某类执行器可用哪些工具」）

约定：
  1. 所有 @tool 在 tools 包内注册，经 TOOL_REGISTRY 按名解析。
  2. 在本文件用 get_tools_by_names([...]) 组装具名工具集，例如 GENERAL_TOOLS。
  3. Python 执行器在 get_tools() 中写：return GENERAL_TOOLS（与 researcher/coder 相同）。
  4. 仅 YAML 的执行器用 executors_config.yaml 的 tool_preset 指向下列预设键（默认 general）。

新增角色工具集：在此文件增加 XXX_TOOLS 与 TOOL_PRESETS 条目即可。
"""
from __future__ import annotations

from typing import Dict, List

from langchain_core.tools import BaseTool

import tools as _tools_pkg

ALL_TOOLS: List[BaseTool] = list(getattr(_tools_pkg, "ALL_TOOLS", []) or [])

TOOL_REGISTRY: dict = dict(getattr(_tools_pkg, "TOOL_REGISTRY", {}) or {})


def get_tools_by_names(tool_names: List[str]) -> List[BaseTool]:
    """按名称从注册表取工具实例；未知名称静默跳过（与 agent_platform 一致）。"""
    result: List[BaseTool] = []
    for name in tool_names or []:
        if not isinstance(name, str):
            continue
        key = name.strip()
        if not key:
            continue
        t = TOOL_REGISTRY.get(key)
        if t is not None:
            result.append(t)
    return result


# ── 与 agent_platform 的 GENERAL_TOOLS / RESEARCHER_TOOLS 相同思路：代码规定工具集 ──

GENERAL_TOOLS: List[BaseTool] = get_tools_by_names(["get_current_time", "calculate"])

EMPTY_TOOLS: List[BaseTool] = []

# 示例：数据分析角色可只用计算（在 TOOL_PRESETS 注册后供 YAML tool_preset: analyst 使用）
ANALYST_TOOLS: List[BaseTool] = get_tools_by_names(["calculate"])

TOOL_PRESETS: Dict[str, List[BaseTool]] = {
    "general": GENERAL_TOOLS,
    "empty": EMPTY_TOOLS,
    "analyst": ANALYST_TOOLS,
}


def get_preset_tools(preset: str) -> List[BaseTool]:
    """
    按预设名返回工具列表副本（供 YAML tool_preset 与动态文本执行器使用）。
    未知预设回退为 general。
    """
    key = (preset or "general").strip().lower()
    src = TOOL_PRESETS.get(key)
    if src is None:
        src = GENERAL_TOOLS
    return list(src)


def list_registered_tool_names() -> List[str]:
    return sorted(TOOL_REGISTRY.keys())


def list_tool_presets() -> List[str]:
    """当前可用的 tool_preset 键名。"""
    return sorted(TOOL_PRESETS.keys())
