"""
漫画任务的协作式检查点。只有已提交的批次才能响应暂停或取消。
"""

from collections.abc import Callable
from contextvars import ContextVar
from typing import Any

progress_hook: ContextVar[Callable[[dict[str, Any]], None] | None] = ContextVar("manga_progress", default=None)


class TaskInterrupted(Exception):
    """
    用户请求在安全边界停止当前任务。
    """


def checkpoint(**progress: Any) -> None:
    """
    发布可序列化的进度；单独调用业务函数时不依赖任务执行器。
    """
    hook = progress_hook.get()
    if hook:
        hook(progress)
