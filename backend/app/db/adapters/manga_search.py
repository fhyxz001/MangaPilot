"""书架与外部工具共用的系列检索条件。"""

from sqlalchemy import column, func, or_, select, table, text
from sqlalchemy.orm import Session
from sqlalchemy.sql.elements import ColumnElement

from app.db.models.manga import MangaSeries


def array_contains(session: Session, field, value: str) -> ColumnElement[bool]:
    """
    逐项解码 JSON 数组，不让转义或跨项匹配影响结果。

    :param session: 当前数据库会话。
    :param field: 数组列。
    :param value: 要查找的字面子串。
    :return: 相关子查询条件。
    """
    if session.get_bind().dialect.name == "postgresql":
        rows = func.json_array_elements_text(field).table_valued("value").render_derived()
    else:
        rows = func.json_each(field).table_valued("value")
    return select(1).select_from(rows).where(rows.c.value.icontains(value, autoescape=True)).exists()


def series_search_filter(session: Session, query: str) -> ColumnElement[bool]:
    """
    三字以上用 trigram 字面短语；短词直接过滤已解码索引，兼容无索引数据库。

    :param session: 当前数据库会话。
    :param query: 不解析为 FTS 运算符的用户输入。
    :return: 可组合分页、排序和权限条件的系列过滤表达式。
    """
    term = query.strip()
    fields = (MangaSeries.title, MangaSeries.title_zh, MangaSeries.title_ja, MangaSeries.title_en, MangaSeries.summary)
    arrays = (MangaSeries.aliases, MangaSeries.authors, MangaSeries.circles, MangaSeries.tags)
    if (session.get_bind().dialect.name == "sqlite" and "\x1f" not in term and "\0" not in term
            and session.scalar(text("SELECT 1 FROM sqlite_master WHERE type='table' AND name='mangaseries_fts'"))):
        index = table("mangaseries_fts", column("rowid"), *(column(field.key) for field in (*fields, *arrays)))
        if len(term) >= 3:
            condition = column("mangaseries_fts").match('"' + term.replace('"', '""') + '"')
        else:
            condition = or_(*(index.c[field.key].icontains(term, autoescape=True) for field in (*fields, *arrays)))
        return MangaSeries.id.in_(select(index.c.rowid).where(condition))
    return or_(
        *(field.icontains(term, autoescape=True) for field in fields),
        *(array_contains(session, field, term) for field in arrays),
    )
