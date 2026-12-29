"""
Chain 混入类 对宿主能力的静态契约。
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Protocol

if TYPE_CHECKING:
    from app.schemas.message import Message


class ChainRuntimeMixinHost(Protocol):
    """
    识别与消息混入类共用的 Chain 运行能力。

    :ivar runtime_config: 当前处理链使用的运行配置快照
    :ivar eventmanager: 发送链式事件和业务事实事件的管理器
    :ivar messageoper: 保存通知历史的持久化能力
    :ivar messagequeue: 异步投递通知的消息队列
    """

    runtime_config: Any
    eventmanager: Any
    messageoper: Any
    messagequeue: Any
    classification_service: Any

    def run_module(self, method: str, **kwargs: Any) -> Any:
        """
        调用同步模块能力。

        :param method: 需要分发的模块方法名称
        :param kwargs: 交给模块方法的命名参数，保留调度器支持的控制参数
        :return: 按模块方法契约聚合的调用结果；没有有效结果时可为 None
        """
        ...

    def run_module_strict(self, method: str, **kwargs: Any) -> Any:
        """
        同步调用模块能力，并向调用方传播能力提供方失败。

        :param method: 需要分发的模块方法名称
        :param kwargs: 交给模块方法的命名参数，保留调度器支持的控制参数
        :return: 按模块方法契约聚合的调用结果；没有有效结果时可为 None
        """
        ...

    def prepare_notification_parts(self, message: Message) -> None:
        """
        仅调用宿主通知模块，收集当前路由的投递分段。

        :param message: 预检上下文中已规范化的通知，宿主提供方只准备分段清单
        """
        ...

    def deliver_host_notification(self, message: Message) -> Any:
        """
        只调用宿主通知模块，供后续分段恢复。

        :param message: 已绑定连接和受众范围的规范通知
        :return: 本次宿主派发的聚合结果
        """
        ...

    def prepare_notification_plugins(self, message: Message) -> bool:
        """
        在冻结宿主分段前执行通知插件，保留插件对消息内容的修改。

        :param message: 已完成路由、允许插件修改的本次消息
        :return: 插件没有接管通知、需要继续宿主投递时返回 True
        """
        ...

    async def async_run_module(self, method: str, **kwargs: Any) -> Any:
        """
        调用异步模块能力。

        :param method: 需要分发的模块方法名称
        :param kwargs: 交给模块方法的命名参数，保留调度器支持的控制参数
        :return: 按模块方法契约聚合的调用结果；没有有效结果时可为 None
        """
        ...




class InteractionMixinHost(Protocol):
    """
    交互委托混入类对业务 Chain 的最小要求。

    :ivar _interaction_handler_type: 当前业务使用的交互处理器类型，提供渠道回调解析能力
    """

    _interaction_handler_type: type

    def _interaction_handler(self) -> Any:
        """
        构造业务交互处理器。

        :return: 绑定当前业务能力的交互处理器实例
        """
        ...
