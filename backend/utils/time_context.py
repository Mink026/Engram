"""提供当前时间上下文，注入到 Planner / Executor 的 prompt 开头，避免 LLM 臆测日期"""
from datetime import datetime


def get_current_time_context() -> str:
    now = datetime.now()
    weekdays = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]
    weekday = weekdays[now.weekday()]
    return (
        f"<SYSTEM INPUT>\n"
        f"当前真实时间：{now.strftime('%Y年%m月%d日 %H:%M')} {weekday}\n"
        f"</SYSTEM INPUT>\n\n"
    )
