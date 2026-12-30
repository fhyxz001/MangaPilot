"""
为 mangaseries 增加系列级阅读状态字段（reading / completed / dropped，默认 reading）。
"""

import sqlalchemy as sa
from alembic import op

revision = "20261231_manga_reading_status"
down_revision = "20261230_manga_shelf"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """
    幂等添加 reading_status 列与索引，兼容新建数据库和旧版 SQLite / PostgreSQL。
    """
    inspector = sa.inspect(op.get_bind())
    if "mangaseries" not in inspector.get_table_names():
        return
    existing = {c["name"] for c in inspector.get_columns("mangaseries")}
    if "reading_status" not in existing:
        op.add_column(
            "mangaseries",
            sa.Column("reading_status", sa.String(32), nullable=False, server_default="reading"),
        )
    indexes = {index["name"] for index in inspector.get_indexes("mangaseries")}
    if "ix_mangaseries_reading_status" not in indexes:
        op.create_index("ix_mangaseries_reading_status", "mangaseries", ["reading_status"])


def downgrade() -> None:
    """
    安全回退：仅移除 reading_status 索引与列。
    """
    inspector = sa.inspect(op.get_bind())
    if "mangaseries" not in inspector.get_table_names():
        return
    indexes = {index["name"] for index in inspector.get_indexes("mangaseries")}
    if "ix_mangaseries_reading_status" in indexes:
        op.drop_index("ix_mangaseries_reading_status", table_name="mangaseries")
    existing = {c["name"] for c in inspector.get_columns("mangaseries")}
    if "reading_status" in existing:
        op.drop_column("mangaseries", "reading_status")
