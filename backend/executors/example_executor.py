"""
示例：带自定义 system_prompt、在代码中规定工具集的执行器（参考 agent_platform researcher/coder）。

在 executors_config.yaml 中注册：
  python_class: executors.example_executor.ExampleExecutor

不要删除本文件时可保留为文档；若不需要可从 YAML 中取消引用。
"""
from typing import List

from langchain_core.tools import BaseTool

from core.base_executor import BaseExecutor


class ExampleExecutor(BaseExecutor):
    """示例：get_tools 直接返回 tools_lib 中的具名工具集。"""

    @property
    def role_name(self) -> str:
        return "示例执行器"

    @property
    def system_prompt(self) -> str:
        return "你是示例执行器。需要当前时间时请调用 get_current_time。"

    def get_tools(self) -> List[BaseTool]:
        from tools_lib import GENERAL_TOOLS

        return GENERAL_TOOLS
