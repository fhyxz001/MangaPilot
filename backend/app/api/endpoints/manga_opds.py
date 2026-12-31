"""OPDS-PSE 1.0 目录扩展和单页 JPEG 输出，复用主库阅读器。"""

import io
import threading
from pathlib import Path
from xml.etree import ElementTree as ET

from fastapi import HTTPException
from PIL import Image, ImageOps

from app.application.manga.reader import ReaderError, read_book

PSE_NAMESPACE = "http://vaemendis.net/opds-pse/ns"
_RENDER = threading.BoundedSemaphore(2)


def add_stream(entry: ET.Element, root: str, item_id: int, pages: int) -> None:
    """
    生成同源的 PSE 模板；不能确定页数的卷保留原文件下载。

    :param entry: 卷册的 Atom 条目。
    :param root: OPDS 入口路径。
    :param item_id: 已索引主库卷号。
    :param pages: 扫描时记录的页数。
    """
    if pages > 0:
        ET.SubElement(
            entry,
            "link",
            {"pse:count": str(pages)},
            rel="http://vaemendis.net/opds-pse/stream",
            type="image/jpeg",
            href=f"{root}/stream/{item_id}?page={{pageNumber}}",
        )


def render_page(path: Path, page: int) -> bytes:
    """
    将零基页号映射到阅读器；保证实际响应与目录声明相同，透明底按白色处理。

    :param path: 经 OPDS 授权和书库范围校验的本地文件。
    :param page: 从零开始的页面序号。
    :return: 首帧 JPEG 字节。
    :raises HTTPException: 文件已变更、损坏或缺少解码工具。
    """
    try:
        with _RENDER:
            _, raw, mime, _ = read_book(str(path), page + 1)
            if mime == "image/jpeg":
                return raw
            with Image.open(io.BytesIO(raw)) as image:
                ImageOps.exif_transpose(image, in_place=True)
                if image.has_transparency_data:
                    rgba = image.convert("RGBA")
                    rgb = Image.new("RGB", image.size, "white")
                    rgb.paste(rgba, mask=rgba.getchannel("A"))
                else:
                    rgb = image.convert("RGB")
                result = io.BytesIO()
                rgb.save(result, "JPEG", quality=92)
                return result.getvalue()
    except (ReaderError, OSError, ValueError, Image.DecompressionBombError) as exc:
        raise HTTPException(422, "漫画页面无法读取，请检查书库并重新扫描") from exc
