"""
书架搜索和文件统计的隔离回归测试。
"""

from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker


def test_series_filters_and_totals(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """
    验证标题和数组字段同时命中，状态、问题筛选和分页仍生效。

    :param monkeypatch: 替换端点会话工厂并在用例结束后还原
    :param tmp_path: 临时运行配置目录
    """
    monkeypatch.setenv("CONFIG_DIR", str(tmp_path))
    from app.api.endpoints import manga

    engine = create_engine("sqlite://")
    factory = sessionmaker(bind=engine)
    monkeypatch.setattr(manga, "SessionFactory", factory)
    try:
        manga.MangaSeries.__table__.create(engine)
        manga.MangaItem.__table__.create(engine)
        with factory.begin() as session:
            session.add_all([
                manga.MangaSeries(id=1, title="海边", status="ongoing"),
                manga.MangaSeries(id=2, title="小路", authors=["海边"], tags=["冒险"], status="ongoing"),
                manga.MangaSeries(id=3, title="山谷", aliases=["海边"], tags=["冒险"], status="completed"),
            ])
            session.flush()
            for index, missing in enumerate((False, True)):
                session.add(manga.MangaItem(
                    series_id=2, title="小路", file_path=f"/books/{index}.zip", file_name=f"{index}.zip",
                    file_format="zip", file_size=2048, missing=missing, is_corrupt=True, is_duplicate=missing,
                ))

        result = manga.list_series(
            q="海边", status="ongoing", tag=None, author=None, only_issues=False, sort="title", page=1, count=1,
        ).data
        assert result and result["total"] == 2
        assert len(result["items"]) == 1
        issues = manga.list_series(
            q="海边", status="all", tag="冒险", author="海", only_issues=True, sort="title", page=1, count=10,
        ).data
        assert issues and issues["total"] == 1
        book = issues["items"][0]
        assert book["id"] == 2
        assert book["item_count"] == book["corrupt_count"] == 1
        assert book["duplicate_count"] == 0
        assert book["total_size"] == 2048

        empty = manga.list_series(
            q="冒险", status="completed", tag=None, author=None, only_issues=True, sort="year", page=1, count=10,
        ).data
        assert empty and empty["total"] == 0
    finally:
        engine.dispose()
