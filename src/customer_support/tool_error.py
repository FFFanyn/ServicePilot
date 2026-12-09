"""工具执行异常的保守分类；不暴露原始异常内容。"""

import socket
from typing import Literal

import httpx
import pymysql
from pydantic import ValidationError

ToolErrorOutcome = Literal["timeout", "invalid_input", "unavailable", "internal_error"]


def classify_tool_error(error: Exception) -> ToolErrorOutcome:
    if isinstance(error, (TimeoutError, socket.timeout, httpx.TimeoutException)):
        return "timeout"
    if isinstance(error, ValidationError):
        return "invalid_input"
    if isinstance(error, (ConnectionError, httpx.NetworkError)):
        return "unavailable"
    if isinstance(error, pymysql.err.OperationalError) and error.args:
        # 连接失败、断开或服务器不可达；不把所有数据库错误都当成网络错误。
        if error.args[0] in {2002, 2003, 2006, 2013, 2055}:
            return "unavailable"
    return "internal_error"
