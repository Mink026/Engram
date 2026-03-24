"""
工具目录：所有 @tool 声明集中在此包内，由 ALL_TOOLS 自动汇总。

开发者：
  1. 在 tools/builtins.py 或新建 tools/my_tools.py 中用 @tool 定义函数；
  2. 若是新文件，在本文件下方增加一行：`from . import my_tools  # noqa: F401`
  3. 在 executors_config.yaml 里为对应 role_key 配置 `tools: [tool_name, ...]`
"""
from __future__ import annotations

from typing import Dict, List

from langchain_core.tools import BaseTool

# 子模块 import 后，其中的 BaseTool 实例会进入模块命名空间
from . import builtins  # noqa: F401

# 参与扫描的模块（新增 tools 文件时请追加）
_TOOL_MODULES = [builtins]


def _collect_tools() -> List[BaseTool]:
    out: List[BaseTool] = []
    for mod in _TOOL_MODULES:
        for _n, obj in vars(mod).items():
            if isinstance(obj, BaseTool):
                out.append(obj)
    return out


ALL_TOOLS: List[BaseTool] = _collect_tools()

TOOL_REGISTRY: Dict[str, BaseTool] = {
    (t.name if hasattr(t, "name") else str(t)): t for t in ALL_TOOLS if isinstance(t, BaseTool)
}
