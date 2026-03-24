"""
内置示例工具：用 @tool 声明函数即可被 TOOL_REGISTRY 收录。

开发者可在此文件追加函数，或新建 tools/xxx.py 并在 tools/__init__.py 中 import。
"""
import ast
import operator
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from langchain_core.tools import tool


def _resolve_tz(iana_timezone: str):
    """优先使用请求时区；失败则依次回退上海、UTC；仍失败用 UTC（兼容无 tzdata 的环境）。"""
    name = (iana_timezone or "").strip() or "Asia/Shanghai"
    for key in (name, "Asia/Shanghai", "UTC"):
        try:
            return ZoneInfo(key)
        except Exception:
            continue
    return timezone.utc


@tool
def get_current_time(iana_timezone: str = "Asia/Shanghai") -> str:
    """返回指定 IANA 时区的当前日期与时间（ISO 8601）。默认东八区 Asia/Shanghai。常用：UTC、Asia/Tokyo、Europe/London。答「现在几点」时优先调用本工具。"""
    tz = _resolve_tz(iana_timezone)
    return datetime.now(tz).replace(microsecond=0).isoformat()


def _safe_calc(node: ast.AST) -> float:
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return float(node.value)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        v = _safe_calc(node.operand)
        return v if isinstance(node.op, ast.UAdd) else -v
    if isinstance(node, ast.BinOp):
        left, right = _safe_calc(node.left), _safe_calc(node.right)
        if isinstance(node.op, ast.Add):
            return left + right
        if isinstance(node.op, ast.Sub):
            return left - right
        if isinstance(node.op, ast.Mult):
            return left * right
        if isinstance(node.op, ast.Div):
            return left / right
        if isinstance(node.op, ast.FloorDiv):
            return operator.floordiv(left, right)
        if isinstance(node.op, ast.Mod):
            return left % right
        if isinstance(node.op, ast.Pow):
            return left ** right
    raise ValueError("不支持的表达式")


@tool
def calculate(expression: str) -> str:
    """计算仅含数字与 + - * / // % ** 和括号的算术表达式。例如：(1+2)*3、2**10。"""
    expr = (expression or "").strip()
    if not expr:
        return "错误：表达式为空"
    try:
        tree = ast.parse(expr, mode="eval")
        val = _safe_calc(tree.body)
        if val == int(val):
            return str(int(val))
        return str(val)
    except Exception as e:
        return f"计算错误: {e}"
