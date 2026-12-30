"""
调度器静态任务目录与 APScheduler 投影。
"""

from datetime import datetime, timedelta

import pytz
from apscheduler.executors.pool import BasePoolExecutor
from apscheduler.schedulers.background import BackgroundScheduler

from app.adapters.external.server import MangaPilotServerHelper
from app.adapters.system.update import system_update_manager
from app.application.configuration import (
    SchedulerRuntimeConfig,
)
from app.application.outbox import dispatch_pending_outbox
from app.application.scheduling import (  # noqa: E402
    JobCatalog,
    JobRecoveryPolicy,
    JobSpec,
)
from app.runtime.execution import IdleCacheReleasingThreadPoolExecutor
from app.runtime.scheduling import TimerUtils
from app.scheduler.contract import _SchedulerOwnerBase
from app.scheduler.services import SchedulerServices


def _wallpaper_job_specs(
    services: SchedulerServices,
    wallpaper: str,
) -> tuple[JobSpec, ...]:
    """
    仅在启用壁纸时返回壁纸缓存任务声明。
    """
    if not wallpaper:
        return ()
    return (JobSpec("random_wallpager", "壁纸缓存", services.get_wallpapers, "image"),)


# APScheduler 未提供类型注解，基类在 mypy 中是 Any
# 自主 Agent 任务只需独立的有限触发容量；协程执行仍由原主循环和句柄 owner 托管。
_AGENT_SCHEDULER_WORKERS = 2


class _SchedulerThreadPoolExecutor(BasePoolExecutor):  # type: ignore[misc]
    """
    APScheduler 线程池执行器：定时任务线程按需增长、不收缩，空闲时交还各自的分配器线程缓存。
    """

    def __init__(self, max_workers: int, thread_name_prefix: str) -> None:
        """
        以空闲时刷新线程缓存的线程池作为 APScheduler 的底层池。

        :param max_workers: 最大 worker 数
        :param thread_name_prefix: worker 线程名前缀
        """
        super().__init__(IdleCacheReleasingThreadPoolExecutor(max_workers, thread_name_prefix=thread_name_prefix))


class SchedulerCatalogOwner(_SchedulerOwnerBase):
    """
    调度器静态任务目录与 APScheduler 投影。
    """


    def _register_database_backup_job(
        self,
        config: SchedulerRuntimeConfig,
    ) -> None:
        """
        在共享调度器中按当前配置维护唯一的数据库备份作业。
        """
        if not config.db_backup_enable or not config.db_backup_cron.strip():
            return

        job_id = "database_backup"
        job = JobSpec(
            job_id,
            "数据库备份",
            self.database_backup,
            "database",
            recovery=JobRecoveryPolicy.DURABLE_QUEUE,
        ).to_runtime_state()
        self._assign_job_generation(job_id, job)
        self._jobs[job_id] = job
        self._scheduler.add_job(
            self.start,
            trigger=TimerUtils.build_schedule_trigger(
                trigger_type="cron",
                trigger_value=config.db_backup_cron,
                timezone_name=config.timezone,
            ),
            id=job_id,
            name="数据库备份",
            kwargs={"job_id": job_id},
            replace_existing=True,
        )


    def _initialize_catalog(self, config: SchedulerRuntimeConfig) -> None:
        """
        构建完整任务目录并投影到尚未启动的 APScheduler。
        """
        services = self._scheduler_services()
        # 各服务的运行状态
        self._jobs = JobCatalog(
            [
                JobSpec("cookiecloud", "同步CookieCloud站点", services.sync_cookies, "site"),
                JobSpec(
                    "clear_cache",
                    "缓存清理",
                    self.clear_cache,
                    "runtime",
                    manual=True,
                    recovery=JobRecoveryPolicy.MANUAL_ONLY,
                ),
                JobSpec("data_cleanup", "数据表清理", services.cleanup_data, "database"),
                JobSpec("scheduler_job", "公共定时服务", services.run_modules, "module"),
                *_wallpaper_job_specs(services, config.wallpaper),
                JobSpec("sitedata_refresh", "站点数据刷新", services.refresh_site_data, "site"),
                JobSpec("full_gc", "主动内存回收", self.full_gc, "runtime"),
                JobSpec("agent_heartbeat", "智能体定时任务", self.agent_heartbeat, "agent"),
                JobSpec("usage_report", "安装版本统计上报", MangaPilotServerHelper.report_usage, "server"),
                *(
                    [JobSpec("system_update_check", "检查系统更新", system_update_manager.check_scheduled, "system")]
                    if config.update_check_enabled
                    else []
                ),
            ]
        ).runtime_states()
        for job_id, job in self._jobs.items():
            self._assign_job_generation(job_id, job)

        self._scheduler = BackgroundScheduler(
            timezone=config.timezone,
            executors={
                "default": _SchedulerThreadPoolExecutor(config.scheduler_workers, "mangapilot-scheduler"),
                "agent": _SchedulerThreadPoolExecutor(_AGENT_SCHEDULER_WORKERS, "mangapilot-scheduler-agent"),
            },
            job_defaults={"coalesce": True, "max_instances": 1, "misfire_grace_time": None},
        )

        self._register_database_backup_job(config)
        outbox_job = JobSpec(
            "outbox_dispatch",
            "重试未完成的后台处理",
            dispatch_pending_outbox,
            "outbox",
            recovery=JobRecoveryPolicy.DURABLE_QUEUE,
        ).to_runtime_state()
        self._assign_job_generation("outbox_dispatch", outbox_job)
        self._jobs["outbox_dispatch"] = outbox_job
        self._scheduler.add_job(
            self.start,
            "interval",
            id="outbox_dispatch",
            name="重试未完成的后台处理",
            seconds=30,
            next_run_time=datetime.now(pytz.timezone(config.timezone)),
            kwargs={"job_id": "outbox_dispatch"},
            replace_existing=True,
        )
        # CookieCloud定时同步
        if (
            config.cookiecloud_configured
            and config.cookiecloud_interval
            and str(config.cookiecloud_interval).isdigit()
        ):
            self._scheduler.add_job(
                self.start,
                "interval",
                id="cookiecloud",
                name="同步CookieCloud站点",
                minutes=int(config.cookiecloud_interval),
                next_run_time=datetime.now(pytz.timezone(config.timezone)) + timedelta(minutes=5),
                kwargs={"job_id": "cookiecloud"},
            )


        # 仅在启用壁纸时后台刷新壁纸缓存。
        if config.wallpaper:
            self._scheduler.add_job(
                self.start,
                "interval",
                id="random_wallpager",
                name="壁纸缓存",
                minutes=30,
                next_run_time=datetime.now(pytz.timezone(config.timezone)) + timedelta(seconds=1),
                kwargs={"job_id": "random_wallpager"},
            )

        # 公共定时服务
        self._scheduler.add_job(
            self.start,
            "interval",
            id="scheduler_job",
            name="公共定时服务",
            minutes=10,
            kwargs={"job_id": "scheduler_job"},
        )

        # 数据表清理服务，每天凌晨执行一次
        if config.data_cleanup_enable:
            self._scheduler.add_job(
                self.start,
                "cron",
                id="data_cleanup",
                name="数据表清理",
                hour=3,
                minute=30,
                kwargs={"job_id": "data_cleanup"},
            )


        # 站点数据刷新
        if config.sitedata_refresh_interval:
            self._scheduler.add_job(
                self.start,
                "interval",
                id="sitedata_refresh",
                name="站点数据刷新",
                minutes=config.sitedata_refresh_interval * 60,
                kwargs={"job_id": "sitedata_refresh"},
            )


        if config.update_check_enabled:
            # 任一更新开关开启即注册，执行时分别检查已启用的主程序或资源。
            self._scheduler.add_job(
                self.start,
                "interval",
                id="system_update_check",
                name="检查系统更新",
                hours=6,
                next_run_time=datetime.now(pytz.timezone(config.timezone)) + timedelta(minutes=1),
                kwargs={"job_id": "system_update_check"},
            )


        # 主动内存回收
        if config.memory_gc_interval:
            self._scheduler.add_job(
                self.start,
                "interval",
                id="full_gc",
                name="主动内存回收",
                minutes=config.memory_gc_interval,
                kwargs={"job_id": "full_gc"},
            )

        # 智能体定时任务检查
        if config.ai_agent_enable and config.ai_agent_job_interval:
            self._scheduler.add_job(
                self.start,
                "interval",
                id="agent_heartbeat",
                executor="agent",
                name="智能体定时任务",
                hours=config.ai_agent_job_interval,
                kwargs={"job_id": "agent_heartbeat"},
            )

        # 安装版本统计上报
        if config.usage_statistic_share:
            self._scheduler.add_job(
                self.start,
                "interval",
                id="usage_report",
                name="安装版本统计上报",
                hours=12,
                kwargs={"job_id": "usage_report"},
            )


        # 恢复 Agent 自主定时任务
        if config.ai_agent_enable:
            self.init_agent_task_jobs()

        # 漫画定时增量扫描与下载自动入库
        def _manga_maintenance() -> None:
            import time as _time
            from app.startup.composition.manga import submit
            from app.application.manga.metadata import has_due_retries
            from app.application.manga.scanner import get_scan_status
            from app.application.manga.settings import load_manga_settings

            cfg = load_manga_settings()
            if cfg.auto_ingest_enabled and any(tag.strip() for tag in cfg.ingest_target_tags):
                submit("ingest", {"download_hash": None, "force": False})
            if has_due_retries():
                submit("scrape", {"retry_only": True})
            if cfg.auto_scan_interval_minutes > 0 and cfg.library_dirs:
                st = get_scan_status()
                last_done = float(st.get("finished_at") or 0.0)
                if not st.get("running") and (_time.time() - last_done) >= cfg.auto_scan_interval_minutes * 60:
                    submit("scan", {"roots": None, "force": False})

            from app.startup.composition.manga_follow import enqueue

            enqueue()

            # 115 云书架每日定时索引（每天最多自动触发一次，防风控）
            from app.application.manga.u115_index import is_daily_sync_due

            if is_daily_sync_due(cfg, tz_name=config.timezone):
                submit("index115", {"manual": False, "tz_name": config.timezone})

        manga_job = JobSpec(
            "manga_maintenance",
            "漫画扫描、追更与下载入库",
            _manga_maintenance,
            "manga",
        ).to_runtime_state()
        self._assign_job_generation("manga_maintenance", manga_job)
        self._jobs["manga_maintenance"] = manga_job
        self._scheduler.add_job(
            self.start,
            "interval",
            id="manga_maintenance",
            name="漫画扫描、追更与下载入库",
            minutes=5,
            kwargs={"job_id": "manga_maintenance"},
        )
