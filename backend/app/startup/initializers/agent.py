"""
Agent 启动初始化空桩。

漫画版已移除 `app.agent` 子系统，此处保留原有公开函数名与签名，
所有操作均为 no-op。
"""

from typing import Any


def configure_agent_data_context(context: Any) -> None:
    """no-op."""
    return None


def reset_agent_data_context() -> None:
    """no-op."""
    return None


def configure_agent_ports() -> None:
    """no-op."""
    return None


def reset_agent_ports() -> None:
    """no-op."""
    return None


async def init_agent() -> bool:
    """no-op."""
    return False


async def stop_agent() -> bool:
    """no-op."""
    return True
