"""
Chain durable 事件写入端口的 SQLAlchemy 适配器（仅下载事件）。
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from sqlalchemy.orm import Session

from app.application.chain.events import (
    ChainDurableEventWriter,
    download_added_event_key,
    download_effect_event_key,
    snapshot_download_added,
)
from app.application.history import DownloadFileWrite, DownloadHistoryWrite
from app.application.outbox import (
    DOWNLOAD_ADDED_TOPIC,
    DOWNLOAD_MODULE_TOPIC,
    DOWNLOAD_NOTIFICATION_TOPIC,
    DurableEventCommand,
    DurableOutboxEffect,
    OutboxIntent,
)
from app.db.adapters.history.download import stage_download_history
from app.db.adapters.outbox import SqlAlchemyOutboxDispatchStore, SqlAlchemyOutboxStager
from app.db.oper.downloadhistory import DownloadHistoryOper
from app.db.uow import SqlAlchemyUnitOfWork


class TransactionalChainDurableEventWriter(ChainDurableEventWriter):
    """
    为每次下载结果事件创建独占同步 Session 和 UoW。
    """

    def __init__(self, session_factory: Callable[[], Session]) -> None:
        """
        注入惰性同步 Session 工厂。
        """
        self._session_factory = session_factory

    def download_added(
        self,
        *,
        history: DownloadHistoryWrite,
        files: tuple[DownloadFileWrite, ...],
        event_payload: dict[str, Any],
        notification_payload: dict[str, Any] | None,
        processing_payload: dict[str, Any],
        publish: Callable[[dict[str, Any]], None],
    ) -> None:
        """
        原子写历史、文件及可恢复的下载事件和具名后处理 intent。
        """
        session = self._session_factory()
        try:
            repository = DownloadHistoryOper(session)
            outbox = SqlAlchemyOutboxStager(session)
            command = DurableEventCommand(
                unit_of_work=SqlAlchemyUnitOfWork(session),
                stager=outbox,
                store=SqlAlchemyOutboxDispatchStore(self._session_factory),
            )

            def stage_business() -> int:
                """
                在同一事务暂存下载历史和可选文件清单。
                """
                history_id = stage_download_history(session, history)
                if files:
                    repository.stage_add_files([
                        file_item.to_payload() for file_item in files
                    ])
                return history_id

            def build_effects(history_id: int) -> tuple[DurableOutboxEffect, ...]:
                """
                按同一 occurrence 构造事件、通知和模块效果。
                """
                event_key = download_added_event_key(history_id)
                event_payload["idempotency_key"] = event_key
                effects = [
                    DurableOutboxEffect(
                        intent=OutboxIntent(
                            event_key=event_key,
                            topic=DOWNLOAD_ADDED_TOPIC,
                            payload=snapshot_download_added(event_payload),
                        ),
                        deliver=lambda: publish(event_payload),
                    ),
                    DurableOutboxEffect(
                        intent=OutboxIntent(
                            event_key=download_effect_event_key(
                                event_key, DOWNLOAD_MODULE_TOPIC
                            ),
                            topic=DOWNLOAD_MODULE_TOPIC,
                            payload=processing_payload,
                        )
                    ),
                ]
                if notification_payload is not None:
                    effects.insert(1, DurableOutboxEffect(
                        intent=OutboxIntent(
                            event_key=download_effect_event_key(
                                event_key, DOWNLOAD_NOTIFICATION_TOPIC
                            ),
                            topic=DOWNLOAD_NOTIFICATION_TOPIC,
                            payload=notification_payload,
                        )
                    ))
                return tuple(effects)

            command.execute(
                effects=build_effects,
                stage_business=stage_business,
            )
        finally:
            session.close()
