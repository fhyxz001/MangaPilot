"""
Dashboard 统计查询用例骨架。

媒体服务器与整理历史统计已随影视/媒体整理去除，统计恒返回零值；
下载器与存储统计由 chain.dashboard 提供，不在此处汇总。
"""

from typing import Any, Optional

from app.schemas.dashboard import Statistic


class DashboardQueryService:
    """
    Dashboard 统计骨架：媒体/整理计数恒为零。
    """

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        """
        兼容原装配入参，全部忽略。

        :param args: 原位置入参，忽略
        :param kwargs: 原关键字入参，忽略
        """

    def statistic(self, name: Optional[str] = None, *, require_source: bool = False) -> Statistic:
        """
        返回零值媒体统计。

        :param name: 指定媒体服务，忽略
        :param require_source: 严格读取标记，忽略
        :return: 零值统计
        """
        return Statistic()

    async def transfer(self, days: int = 7) -> list[int]:
        """
        整理趋势已去除，恒返回空序列。

        :param days: 查询天数，忽略
        :return: 空列表
        """
        return []
