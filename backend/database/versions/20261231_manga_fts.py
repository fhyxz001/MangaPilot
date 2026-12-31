"""回填主书库中文子串索引，使用触发器覆盖扫描、刮削、手改和批量 SQL。"""

from alembic import op
from sqlalchemy import inspect
from sqlalchemy.exc import OperationalError

revision = "20261231_manga_fts"
down_revision = "20261231_manga_reading_status"
branch_labels = None
depends_on = None

_TEXT = ("title", "title_zh", "title_ja", "title_en", "summary")
_ARRAYS = ("aliases", "authors", "circles", "tags")
_FIELDS = ", ".join((*_TEXT, *_ARRAYS))


def _projection(prefix: str) -> str:
    """
    将 JSON 数组还原为 UTF-8 文本，分隔各值，防止跨元素误匹配。

    :param prefix: 固定的原表别名或触发器 NEW 行。
    :return: 与 FTS 列顺序一致的 SQL 表达式。
    """
    fields = [f"{prefix}.{key}" for key in ("id", *_TEXT)]
    fields.extend(
        f"(SELECT group_concat(value, char(31)) FROM json_each("
        f"CASE WHEN json_valid({prefix}.{key}) THEN {prefix}.{key} ELSE '[]' END))"
        for key in _ARRAYS
    )
    return ", ".join(fields)


def upgrade() -> None:
    """
    仅在支持 FTS5 trigram 的 SQLite 安装索引，其他环境保留兼容查询。
    """
    db = op.get_bind()
    if db.dialect.name != "sqlite" or not inspect(db).has_table("mangaseries"):
        return
    try:
        db.exec_driver_sql(
            f"CREATE VIRTUAL TABLE IF NOT EXISTS mangaseries_fts USING fts5({_FIELDS}, tokenize='trigram')"
        )
    except OperationalError as error:
        if "no such module: fts5" in str(error) or "no such tokenizer: trigram" in str(error):
            return
        raise
    remove = "DELETE FROM mangaseries_fts WHERE rowid = old.id;"
    insert = f"INSERT INTO mangaseries_fts(rowid, {_FIELDS})"
    add = f"{insert} VALUES ({_projection('new')});"
    for suffix, event, statements in (
        ("insert", "INSERT", add),
        ("delete", "DELETE", remove),
        ("update", f"UPDATE OF {_FIELDS}", f"{remove} {add}"),
    ):
        db.exec_driver_sql(
            f"CREATE TRIGGER IF NOT EXISTS mangaseries_fts_{suffix} AFTER {event} ON mangaseries "
            f"BEGIN {statements} END"
        )
    db.exec_driver_sql("DELETE FROM mangaseries_fts")
    db.exec_driver_sql(f"{insert} SELECT {_projection('s')} FROM mangaseries AS s")


def downgrade() -> None:
    """
    回退只删除派生索引和同步触发器，不修改系列数据。
    """
    db = op.get_bind()
    if db.dialect.name == "sqlite":
        for suffix in ("insert", "delete", "update"):
            db.exec_driver_sql(f"DROP TRIGGER IF EXISTS mangaseries_fts_{suffix}")
        db.exec_driver_sql("DROP TABLE IF EXISTS mangaseries_fts")
