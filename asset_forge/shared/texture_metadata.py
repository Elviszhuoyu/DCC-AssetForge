# -*- coding: utf-8 -*-
"""Lightweight texture metadata readers for offline validation."""

from __future__ import absolute_import, unicode_literals

import os
import struct
import zlib


PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
PNG_LAYOUTS = {
    0: ("gray", ("gray",), (1, 2, 4, 8, 16)),
    2: ("rgb", ("r", "g", "b"), (8, 16)),
    3: ("indexed", (), (1, 2, 4, 8)),
    4: ("gray_alpha", ("gray", "a"), (8, 16)),
    6: ("rgba", ("r", "g", "b", "a"), (8, 16)),
}


def read_texture_metadata(path):
    """Read source dimensions and channel facts without decoding image pixels."""
    path = os.fspath(path) if path else ""
    extension = os.path.splitext(path or "")[1].lower()
    try:
        if extension == ".png":
            return _read_png(path)
        if extension == ".tga":
            return _read_tga(path)
        return _metadata("info", path, "暂不读取此贴图格式的尺寸元数据",
                         header_status="unsupported")
    except (OSError, ValueError):
        return _metadata("warning", path, "无法读取贴图文件头", source_format=extension[1:])


def apply_texture_metadata(texture, path=None):
    """Attach readable metadata fields to a manifest texture entry."""
    source_path = path or texture.get("package_path") or texture.get("source_path") or texture.get("path", "")
    metadata = read_texture_metadata(source_path)
    texture["texture_metadata_status"] = metadata.get("status", "")
    texture["texture_metadata_message"] = metadata.get("message", "")
    if metadata.get("width") and metadata.get("height"):
        texture["width"] = metadata["width"]
        texture["height"] = metadata["height"]
    return texture


def _read_png(path):
    with open(path, "rb") as stream:
        header = stream.read(33)
        if len(header) < 24 or not header.startswith(PNG_SIGNATURE) or header[12:16] != b"IHDR":
            return _metadata("warning", path, "无法识别 PNG 文件头", source_format="png")
        width, height = struct.unpack(">II", header[16:24])
        if not (0 < width < 2 ** 31 and 0 < height < 2 ** 31):
            return _metadata("warning", path, "PNG 尺寸无效", source_format="png")
        # Older manifests use the dimensions even when the rest of the header is unavailable.
        result = _metadata("pass", path, "PNG 尺寸读取成功", width, height, source_format="png")
        if len(header) != 33 or header[8:12] != b"\x00\x00\x00\x0d":
            return dict(result, header_message="PNG 的图像信息不完整。")
        if zlib.crc32(header[12:29]) != struct.unpack(">I", header[29:33])[0]:
            return dict(result, header_message="PNG 的图像信息校验失败。")
        bit_depth, color_type, compression, filtering, interlace = header[24:29]
        layout = PNG_LAYOUTS.get(color_type)
        if not layout or bit_depth not in layout[2] or compression or filtering or interlace not in (0, 1):
            return dict(result, header_message="PNG 的位深、通道结构或编码无效。")
        if color_type == 3:
            return dict(result, color_type="indexed", header_status="unsupported",
                        header_message="这是索引色 PNG。请重新导出为 RGB、RGBA 或灰度 PNG。")
        return dict(result, header_status="valid", header_message="", bit_depth=bit_depth,
                    color_type=layout[0], channels=layout[1], encoding_hint=_png_srgb_hint(stream))


def _png_srgb_hint(stream):
    # Scan only the small metadata area, stopping before the first palette or pixel data.
    while stream.tell() < 4096:
        chunk = stream.read(8)
        if len(chunk) != 8:
            break
        size, kind = struct.unpack(">I4s", chunk)
        if kind in (b"PLTE", b"IDAT", b"IEND", b"iCCP", b"cICP") or size + stream.tell() + 4 > 4096:
            break
        if kind == b"sRGB":
            value = stream.read(5) if size == 1 else b""
            if len(value) == 5 and value[0] <= 3:
                checksum = struct.unpack(">I", value[1:])[0]
                if zlib.crc32(kind + value[:1]) == checksum:
                    return "srgb"
            break
        stream.seek(size + 4, os.SEEK_CUR)
    return ""


def _read_tga(path):
    with open(path, "rb") as stream:
        header = stream.read(18)
    if len(header) < 18:
        return _metadata("warning", path, "TGA 文件头不完整", source_format="tga")
    width, height, pixel_depth, descriptor = struct.unpack("<HHBB", header[12:18])
    if not width or not height:
        return _metadata("warning", path, "TGA 尺寸为 0", source_format="tga")
    result = _metadata("pass", path, "TGA 尺寸读取成功", width, height, source_format="tga",
                       pixel_depth=pixel_depth)
    color_map, image_type = header[1:3]
    if color_map == 0 and image_type in (2, 10) and pixel_depth in (24, 32):
        has_alpha = pixel_depth == 32 and (descriptor & 15) == 8
        return dict(result, header_status="valid", header_message="", bit_depth=8,
                    color_type="rgba" if has_alpha else "rgb",
                    channels=("r", "g", "b", "a") if has_alpha else ("r", "g", "b"))
    if color_map == 0 and image_type == 3 and pixel_depth == 8:
        return dict(result, header_status="valid", header_message="", bit_depth=8,
                    color_type="gray", channels=("gray",))
    return dict(result, header_status="unsupported",
                header_message="请使用每通道 8 位的 RGB、RGBA 或灰度 TGA。")


def _metadata(status, path, message, width=0, height=0, source_format="", header_status="invalid", pixel_depth=None):
    return {
        "status": status,
        "path": (path or "").replace("\\", "/"),
        "width": width,
        "height": height,
        "message": message,
        "format": source_format,
        "header_status": header_status,
        "header_message": message,
        "bit_depth": None,
        "channels": (),
        "color_type": "",
        "pixel_depth": pixel_depth,
        "encoding_hint": "",
    }
