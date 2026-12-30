"""
ComicInfo.xml 读写与序列化（兼容 Komga / Kavita / LocalViewer 标准 2.0/2.1）。
"""

from __future__ import annotations

import json
import os
import tempfile
import zipfile
from pathlib import Path
from typing import Any, Optional
from xml.etree import ElementTree as ET

COMICINFO_FILENAME = "ComicInfo.xml"
_NOTES_PREFIX = "MangaPilotMeta:"

# 标准 ComicInfo 字段映射
_SCALAR_FIELDS = (
    "Title",
    "Series",
    "Number",
    "Count",
    "Volume",
    "AlternateSeries",
    "AlternateNumber",
    "AlternateCount",
    "LocalizedSeries",
    "Summary",
    "Notes",
    "Year",
    "Month",
    "Day",
    "Writer",
    "Penciller",
    "Inker",
    "Colorist",
    "Letterer",
    "CoverArtist",
    "Editor",
    "Translator",
    "Publisher",
    "Imprint",
    "Genre",
    "Tags",
    "Web",
    "PageCount",
    "LanguageISO",
    "Format",
    "Manga",
    "SeriesGroup",
    "AgeRating",
    "CommunityRating",
)


def parse_comicinfo_xml(xml_bytes: bytes | str) -> dict[str, Any]:
    """解析 ComicInfo.xml 字节内容为结构化字典。"""
    if isinstance(xml_bytes, str):
        xml_bytes = xml_bytes.encode("utf-8")
    root = ET.fromstring(xml_bytes)
    data: dict[str, Any] = {}
    for field in _SCALAR_FIELDS:
        elem = root.find(field)
        if elem is None or elem.text is None:
            continue
        text = elem.text.strip()
        if not text:
            continue
        if field in {"Count", "Volume", "Year", "Month", "Day", "PageCount"}:
            try:
                data[field] = int(float(text))
            except ValueError:
                data[field] = text
        elif field == "CommunityRating":
            try:
                data[field] = float(text)
            except ValueError:
                data[field] = text
        else:
            data[field] = text

    # 尝试从 Notes 提取 MangaPilot 扩展别名/状态（保留普通 Notes）
    notes = str(data.get("Notes") or "")
    for line in notes.splitlines():
        if line.startswith(_NOTES_PREFIX):
            try:
                extra = json.loads(line[len(_NOTES_PREFIX):].strip())
                if isinstance(extra, dict):
                    data["_mangapilot"] = extra
            except json.JSONDecodeError:
                pass
            break
    return data


def build_comicinfo_xml(info: dict[str, Any], *, original: bytes | None = None) -> bytes:
    """将字典序列化为 UTF-8 格式化 ComicInfo.xml 字节流。"""
    root = ET.Element(
        "ComicInfo",
        {
            "xmlns:xsi": "http://www.w3.org/2001/XMLSchema-instance",
            "xmlns:xsd": "http://www.w3.org/2001/XMLSchema",
        },
    )

    notes_lines: list[str] = []
    existing_notes = str(info.get("Notes") or "")
    for line in existing_notes.splitlines():
        if line.strip() and not line.startswith(_NOTES_PREFIX):
            notes_lines.append(line)
    if isinstance(info.get("_mangapilot"), dict) and info["_mangapilot"]:
        notes_lines.append(f"{_NOTES_PREFIX} {json.dumps(info['_mangapilot'], ensure_ascii=False)}")

    payload = dict(info)
    if notes_lines:
        payload["Notes"] = "\n".join(notes_lines)

    for field in _SCALAR_FIELDS:
        val = payload.get(field)
        if val is None or val == "":
            continue
        elem = ET.SubElement(root, field)
        elem.text = str(val)

    if original:
        # 保留 Pages、自定义扩展及未编辑的字段；不能解析的旧 XML 不允许静默丢弃。
        old = ET.fromstring(original)
        root.attrib.update(old.attrib)
        for child in old:
            if child.tag not in payload:
                root.append(child)
    ET.indent(root, space="  ")
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def comicinfo_from_series_and_item(
    series: Any,
    item: Any,
    *,
    extra_fields: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """根据 MangaSeries 与 MangaItem 生成兼容 Komga/Kavita 的 ComicInfo 字典。"""
    authors = [a for a in (getattr(series, "authors", None) or []) if a]
    circles = [c for c in (getattr(series, "circles", None) or []) if c]
    tags = [t for t in (getattr(series, "tags", None) or []) if t]
    aliases = [a for a in (getattr(series, "aliases", None) or []) if a]
    status = str(getattr(series, "status", "unknown") or "unknown")

    writers = list(dict.fromkeys([*authors, *circles]))
    # 兼容 Kavita/Komga 常见标签识别
    merged_tags = list(dict.fromkeys(tags))
    if status and status != "unknown":
        status_tag = f"status:{status}"
        if status_tag not in merged_tags:
            merged_tags.append(status_tag)

    info: dict[str, Any] = {
        "Title": getattr(item, "title", None) or getattr(series, "title", ""),
        "Series": getattr(series, "title", ""),
        "LocalizedSeries": getattr(series, "title_zh", None) or getattr(series, "title_en", None) or "",
        "AlternateSeries": getattr(series, "title_ja", None) or (aliases[0] if aliases else ""),
        "Summary": getattr(series, "summary", None) or "",
        "Writer": ", ".join(writers),
        "Penciller": ", ".join(authors),
        "Publisher": getattr(series, "publisher", None) or "",
        "Imprint": ", ".join(circles),
        "Genre": ", ".join(tags[:6]),
        "Tags": ", ".join(merged_tags),
        "LanguageISO": getattr(series, "language", None) or "zh",
        "Manga": "YesAndRightToLeft" if (getattr(series, "language", None) or "ja") in {"ja", "zh"} else "Yes",
        "PageCount": int(getattr(item, "page_count", 0) or 0) or None,
        "_mangapilot": {
            "title_zh": getattr(series, "title_zh", None),
            "title_ja": getattr(series, "title_ja", None),
            "title_en": getattr(series, "title_en", None),
            "aliases": aliases,
            "authors": authors,
            "circles": circles,
            "status": status,
            "metadata_source": getattr(series, "metadata_source", None),
            "metadata_id": getattr(series, "metadata_id", None),
        },
    }

    vol = getattr(item, "volume_no", None)
    ch = getattr(item, "chapter_no", None)
    if vol is not None:
        info["Volume"] = int(vol) if float(vol).is_integer() else vol
    if ch is not None:
        info["Number"] = int(ch) if float(ch).is_integer() else ch
    elif vol is not None:
        info["Number"] = int(vol) if float(vol).is_integer() else vol

    year = getattr(series, "year", None)
    if year:
        info["Year"] = int(year)

    rating = getattr(series, "rating", None)
    if rating is not None:
        # CommunityRating 标准范围为 0~5，若为 0~10 分制则折算
        normalized = float(rating) / 2.0 if float(rating) > 5.0 else float(rating)
        info["CommunityRating"] = round(max(0.0, min(5.0, normalized)), 2)

    if extra_fields:
        for k, v in extra_fields.items():
            if v is not None and v != "":
                info[k] = v

    return {k: v for k, v in info.items() if v is not None and v != ""}


def sidecar_path_for(path: Path) -> Path:
    """返回非 zip 格式的 sidecar ComicInfo.xml 路径。"""
    if path.is_dir():
        return path / COMICINFO_FILENAME
    return path.with_name(f"{path.stem}.{COMICINFO_FILENAME}")


def read_comicinfo_from_zip(zip_path: Path) -> Optional[dict[str, Any]]:
    """从 zip/cbz 内部读取 ComicInfo.xml，不存在或损坏返回 None。"""
    try:
        with zipfile.ZipFile(zip_path, "r") as zf:
            for name in zf.namelist():
                if Path(name).name.lower() == COMICINFO_FILENAME.lower():
                    return parse_comicinfo_xml(zf.read(name))
    except Exception:
        return None
    return None


def write_comicinfo_to_zip(zip_path: Path, info: dict[str, Any]) -> bool:
    """
    原子化写入/替换 zip/cbz 内的 ComicInfo.xml。
    保留原有全部图片与条目顺序、压缩方式。
    """
    original = None
    fd, tmp_name = tempfile.mkstemp(prefix=".comicinfo_", suffix=zip_path.suffix, dir=str(zip_path.parent))
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        with zipfile.ZipFile(zip_path, "r") as src, zipfile.ZipFile(tmp_path, "w") as dst:
            dst.comment = src.comment
            for entry in src.infolist():
                if Path(entry.filename).name.lower() == COMICINFO_FILENAME.lower():
                    if original is not None:
                        return False
                    original = src.read(entry)
                    continue
                data = src.read(entry)
                dst.writestr(entry, data)
            zi = zipfile.ZipInfo(COMICINFO_FILENAME)
            zi.compress_type = zipfile.ZIP_DEFLATED
            dst.writestr(zi, build_comicinfo_xml(info, original=original))
        with zipfile.ZipFile(tmp_path) as verified:
            if verified.testzip():
                return False
        os.replace(tmp_path, zip_path)
        return True
    except Exception:
        return False
    finally:
        tmp_path.unlink(missing_ok=True)


def read_comicinfo(path: Path) -> Optional[dict[str, Any]]:
    """统一读取任意格式（cbz/zip/rar/pdf/folder）的 ComicInfo.xml。"""
    if not path.exists():
        return None
    independent = path.with_name(f"{path.name}.{COMICINFO_FILENAME}")
    if independent.is_file():
        return parse_comicinfo_xml(independent.read_bytes())
    if path.is_file() and path.suffix.lower() in {".cbz", ".zip"}:
        inside = read_comicinfo_from_zip(path)
        if inside is not None:
            return inside
    sidecar = sidecar_path_for(path)
    if sidecar.is_file():
        try:
            return parse_comicinfo_xml(sidecar.read_bytes())
        except Exception:
            return None
    if path.is_file():
        dir_sidecar = path.parent / COMICINFO_FILENAME
        if dir_sidecar.is_file():
            try:
                shared = parse_comicinfo_xml(dir_sidecar.read_bytes())
                # 公用根目录中的 XML 不能替所有漫画指定同一个系列。
                if str(shared.get("Series") or "").strip().casefold() == path.parent.name.casefold():
                    return shared
            except Exception:
                return None
    return None


def write_comicinfo(path: Path, info: dict[str, Any], *, policy: str = "standard") -> tuple[bool, str]:
    """
    统一写入 ComicInfo.xml：
    - cbz/zip：直接内嵌写入归档根部（Komga/Kavita 原生支持）
    - 图片文件夹：写入文件夹内 `ComicInfo.xml`
    - rar/cbr/pdf：写入同名 sidecar `{stem}.ComicInfo.xml`
    """
    if policy == "original":
        return False, "原始收藏模式仅维护索引，不写入磁盘"
    if not path.exists():
        return False, "目标文件不存在"
    independent = path.with_name(f"{path.name}.{COMICINFO_FILENAME}")
    if policy == "seed" or independent.is_file():
        return _write_sidecar(independent, info)
    if path.is_file() and path.suffix.lower() in {".cbz", ".zip"}:
        ok = write_comicinfo_to_zip(path, info)
        return ok, "已写入归档内 ComicInfo.xml" if ok else "写入 ComicInfo.xml 失败"
    return _write_sidecar(sidecar_path_for(path), info)


def _write_sidecar(target: Path, info: dict[str, Any]) -> tuple[bool, str]:
    """
    先在目标目录完整落盘再替换独立元数据，避免中断留下半个 XML。
    """
    temp = None
    try:
        original = target.read_bytes() if target.is_file() else None
        with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as stream:
            temp = Path(stream.name)
            stream.write(build_comicinfo_xml(info, original=original))
        os.replace(temp, target)
        return True, f"已写入 sidecar：{target.name}"
    except Exception as error:
        return False, f"写入 sidecar 失败：{error}"
    finally:
        if temp:
            temp.unlink(missing_ok=True)
