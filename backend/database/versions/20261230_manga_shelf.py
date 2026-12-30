"""
为无版本号的旧漫画书库补齐可靠性字段；新安装由启动层先建表。
"""

import sqlalchemy as sa
from alembic import op

revision = "20261230_manga_shelf"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    """
    兼容已由 create_all 初始化的全新数据库及旧版 SQLite、PostgreSQL 数据库。
    """
    inspector = sa.inspect(op.get_bind())
    tables = set(inspector.get_table_names())
    columns = {
        "mangaseries": [
            sa.Column("last_scrape_at", sa.Float),
            sa.Column("scrape_attempts", sa.Integer, nullable=False, server_default="0"),
            sa.Column("scrape_status", sa.String(32), nullable=False, server_default="pending"),
            sa.Column("next_retry_at", sa.Float), sa.Column("scrape_error", sa.Text),
        ],
        "mangaitem": [
            sa.Column("availability", sa.String(24), nullable=False, server_default="available"),
            sa.Column("missing_scans", sa.Integer, nullable=False, server_default="0"),
            sa.Column("removed_at", sa.Float),
            sa.Column("manual_binding", sa.Boolean, nullable=False, server_default=sa.false()),
            sa.Column("review_reason", sa.String(512)), sa.Column("full_hash", sa.String(64)),
            sa.Column("resolution", sa.String(32)), sa.Column("translator", sa.String(256)),
        ],
        "mangaingestrecord": [sa.Column("fingerprints", sa.JSON), sa.Column("stage", sa.String(32))],
    }
    for table, additions in columns.items():
        if table not in tables:
            continue
        existing = {c["name"] for c in inspector.get_columns(table)}
        for col in additions:
            if col.name not in existing:
                op.add_column(table, col)
        # PostgreSQL 的 INTEGER 不足以存储纳秒时间戳或超过 2 GiB 的文件大小。
        if table == "mangaitem" and op.get_bind().dialect.name == "postgresql":
            for column in inspector.get_columns(table):
                if column["name"] in {"file_size", "mtime_ns"} and not isinstance(column["type"], sa.BigInteger):
                    op.alter_column(table, column["name"], type_=sa.BigInteger(), existing_type=column["type"])
        if table == "mangaitem" and "availability" not in existing:
            # 旧扫描器仅凭一次未发现就标记缺失，必须重新核实，不能直接清理。
            op.execute("UPDATE mangaitem SET availability='corrupt' WHERE is_corrupt")
            op.execute("UPDATE mangaitem SET availability='pending_verify', missing=false WHERE missing")
        if table != "mangaingestrecord":
            name = f"ix_{table}_updated"
            if name not in {index["name"] for index in inspector.get_indexes(table)}:
                keys = ["missing"] if table == "mangaitem" else []
                op.create_index(name, table, [*keys, "updated_at", "id"])
    if "mangahistory" not in tables:
        op.create_table("mangahistory", sa.Column("id", sa.Integer, primary_key=True),
                        sa.Column("series_id", sa.Integer, nullable=False, index=True),
                        sa.Column("action", sa.String(64), nullable=False),
                        sa.Column("snapshot", sa.JSON, nullable=False), sa.Column("created_at", sa.Float, nullable=False))
    if "mangatask" not in tables:
        op.create_table("mangatask", sa.Column("id", sa.Integer, primary_key=True),
                        sa.Column("kind", sa.String(32), nullable=False),
                        sa.Column("status", sa.String(32), nullable=False, index=True),
                        sa.Column("payload", sa.JSON, nullable=False), sa.Column("progress", sa.JSON),
                        sa.Column("error", sa.Text), sa.Column("created_at", sa.Float, nullable=False),
                        sa.Column("updated_at", sa.Float, nullable=False))


def downgrade() -> None:
    """
    拒绝丢弃人工绑定、任务和历史；回退应从升级前备份恢复。
    """
    raise RuntimeError("请恢复升级前数据库备份，禁止自动删除漫画历史")
