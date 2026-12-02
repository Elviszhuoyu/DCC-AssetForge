# -*- coding: utf-8 -*-
"""Source texture checks shared by disk preflight and Unreal readback."""

import os
import re

from asset_forge.shared.material_profile_schema import (
    DEFAULT_MATERIAL_PROFILE_NAME,
    get_default_material_profile,
)


USAGE_LABELS = {
    "base_color": "底色",
    "emissive": "自发光",
    "normal": "法线",
    "packed_arm": "ORM 打包",
    "roughness": "粗糙度",
    "metallic": "金属度",
    "ao": "环境遮蔽",
    "height": "高度 / 置换",
    "opacity": "透明度",
    "opacity_mask": "裁切遮罩",
    "imperfection_mask": "表面细节遮罩",
}

_EXTRA_SUFFIXES = {
    "roughness": ("_Roughness", "_Rough"),
    "metallic": ("_Metallic", "_Metalness", "_Metal"),
    "ao": ("_AO", "_Occlusion", "_AmbientOcclusion"),
    "opacity": ("_Opacity", "_Alpha"),
    "opacity_mask": ("_OpacityMask", "_Opacity Mask", "_Mask"),
}
_COLOR_USAGES = ("base_color", "emissive")
_FORMAT_LABELS = {"png": "PNG", "tga": "TGA"}
_STATUS_RANK = {"pass": 0, "warning": 1, "unknown": 2, "error": 3}
_PACKED_CHANNELS = {"r": "ao", "g": "roughness", "b": "metallic"}
_CHANNEL_LABELS = {"gray": "灰度", "r": "R", "g": "G", "b": "B", "a": "Alpha"}
_COMPRESSION_LABELS = {
    "default": "常规颜色压缩",
    "normalmap": "法线压缩",
    "masks": "遮罩压缩",
    "grayscale": "灰度压缩",
}


def default_texture_policy(profile=None):
    """Build an editable preset from the project's material naming rules."""
    if profile is None:
        profile = get_default_material_profile(DEFAULT_MATERIAL_PROFILE_NAME)
    profile_rules = {rule["usage"]: rule for rule in profile.get("texture_rules", [])}
    rules = {}
    for usage in USAGE_LABELS:
        profile_rule = profile_rules.get(usage, {})
        bit_depths = (8, 16) if usage == "normal" else (16,) if usage == "height" else (8,)
        compression = profile_rule.get("compression", "masks")
        if usage in _COLOR_USAGES:
            compression = "default"
        elif usage == "normal":
            compression = "normalmap"
        elif usage == "height":
            compression = "grayscale"
        rules[usage] = {
            "label": USAGE_LABELS[usage],
            "formats": ("png",) if usage == "height" else ("png", "tga"),
            "bit_depths": bit_depths,
            "suffixes": tuple(profile_rule.get("suffixes") or _EXTRA_SUFFIXES.get(usage, ())),
            "srgb": usage in _COLOR_USAGES,
            "compression": compression,
        }
    return {
        "color_16": "warning",
        "packed_channels": dict(profile_rules.get("packed_arm", {}).get("channels") or _PACKED_CHANNELS),
        "require_power_of_two": True,
        "max_texture_size": None,
        "rules": rules,
    }


def texture_usage_candidates(name, profile=None):
    """Return suffix-based suggestions, keeping equally specific matches ambiguous."""
    rules = default_texture_policy(profile)["rules"]
    return _name_candidates(name, rules)


def evaluate_texture(metadata, usage, policy=None, planned_name="", actual=None,
                     source_encoding="", declared_channels=None):
    """Evaluate source facts and optional readback without opening a file or calling Unreal."""
    if policy is None or "rules" not in policy:
        policy = dict(default_texture_policy(), **(policy or {}))
    rules = policy["rules"]
    checks = []
    _check_header(metadata, policy, checks)
    rule = rules.get(usage)
    if rule is None:
        checks.append(_check(
            "texture.usage", "unknown", "用途未确认", "从预设选择用途",
            "还不能确定这张图是底色、法线还是数据贴图。", "选择贴图用途。", blocking=True,
        ))
        return _result(checks, {})
    packed = policy["packed_channels"] if usage == "packed_arm" else {}
    resolved_encoding = source_encoding or metadata.get("encoding_hint", "")
    planned = {
        "srgb": rule["srgb"],
        "compression": rule["compression"],
        "source_encoding": resolved_encoding if usage in _COLOR_USAGES else "",
        "channels": dict(packed),
    }
    if planned_name:
        checks.append(_check_name(planned_name, usage, rules, policy.get("texture_name_prefix", "T_")))
    if metadata.get("header_status") == "valid":
        _check_source(metadata, usage, rule, policy, checks)
        _check_channels(metadata, usage, packed, declared_channels, checks)
    _check_encoding(source_encoding, metadata.get("encoding_hint", ""), rule["srgb"], checks)
    if actual is not None:
        _check_unreal_settings(actual, rule, checks)
    return _result(checks, planned)


def _name_candidates(name, rules):
    stem = os.path.splitext(os.path.basename(name.replace("\\", "/")))[0]
    normalized = _normalize_name(stem)
    matches = {}
    for usage, rule in rules.items():
        for suffix in rule["suffixes"]:
            ending = _normalize_name(suffix)
            if ending and (normalized == ending or normalized.endswith("_" + ending)):
                matches[usage] = max(len(ending), matches.get(usage, 0))
    longest = max(matches.values(), default=0)
    return [usage for usage, length in matches.items() if length == longest]


def _normalize_name(name):
    return re.sub(r"[ _.-]+", "_", name.casefold()).strip("_")


def _check_name(name, usage, rules, prefix):
    label = rules[usage]["label"]
    if name.casefold().startswith(prefix.casefold()) and (not rules[usage]["suffixes"] or usage in _name_candidates(name, rules)):
        return _check("texture.name", "pass", name, label, "UE 贴图命名符合预设。")
    expected = (prefix + " 前缀与" if prefix else "") + label + "后缀"
    return _check(
        "texture.name", "warning", name, expected,
        "目标名与贴图用途的命名规范不一致。", "修改 UE 目标名称。",
    )


def _check_header(metadata, policy, checks):
    if metadata.get("header_status") != "valid":
        checks.append(_check(
            "texture.header", "error", metadata.get("header_message", "未取得文件头"),
            "可读取的 PNG 或 TGA 文件头",
            metadata.get("header_message") or "无法确认贴图的实际格式。",
            "检查源文件，或重新导出 PNG / TGA。",
        ))
        return
    width, height = metadata["width"], metadata["height"]
    size = "{} × {}".format(width, height)
    limit = policy["max_texture_size"]
    if limit and max(width, height) > limit:
        checks.append(_check(
            "texture.dimensions", "error", size, "最长边不超过 {}".format(limit),
            "贴图尺寸超出项目预算。", "降低分辨率后重新导出。",
        ))
    elif policy["require_power_of_two"] and (width & (width - 1) or height & (height - 1)):
        checks.append(_check(
            "texture.dimensions", "warning", size, "两边都为 2 的幂",
            "分辨率可能影响 mip 或流送。", "按目标材质需要确认分辨率。",
        ))
    else:
        checks.append(_check("texture.dimensions", "pass", size, "项目尺寸预设", "贴图尺寸符合预设。"))


def _check_source(metadata, usage, rule, policy, checks):
    source_format = metadata["format"]
    expected_formats = " / ".join(_FORMAT_LABELS[fmt] for fmt in rule["formats"])
    valid_format = source_format in rule["formats"]
    checks.append(_check(
        "texture.format", "pass" if valid_format else "error",
        _FORMAT_LABELS[source_format], expected_formats,
        "文件格式符合预设。" if valid_format else "文件格式与贴图用途不匹配。",
        "" if valid_format else "按当前用途重新导出 " + expected_formats + "。",
    ))
    bit_depth = metadata["bit_depth"]
    expected_depths = " / ".join(str(depth) for depth in rule["bit_depths"]) + " 位 / 通道"
    actual_depth = "{} 位 / 通道".format(bit_depth)
    if bit_depth in rule["bit_depths"]:
        checks.append(_check("texture.bit_depth", "pass", actual_depth, expected_depths, "每通道位深符合预设。"))
    elif usage in _COLOR_USAGES and bit_depth == 16:
        checks.append(_check(
            "texture.bit_depth", policy["color_16"], actual_depth, expected_depths,
            "16 位颜色图的源编码解释不一致时，进 UE 可能偏亮。",
            "确认源编码，或重新导出每通道 8 位颜色图。",
        ))
    else:
        checks.append(_check(
            "texture.bit_depth", "error", actual_depth, expected_depths,
            "每通道位深与贴图用途不匹配。", "按预设位深重新导出。",
        ))


def _check_channels(metadata, usage, packed, declared, checks):
    channels = tuple(metadata["channels"])
    actual = " / ".join(_CHANNEL_LABELS[channel] for channel in channels)
    required = set(packed) if packed else {"r", "g", "b"} if usage == "normal" else set()
    if usage == "height":
        correct = channels == ("gray",)
        checks.append(_check(
            "texture.channels", "pass" if correct else "error", actual, "灰度单通道",
            "高度图具有独立灰度通道。" if correct else "高度图需要独立灰度通道以保留精度。",
            "" if correct else "重新导出单通道灰度图。",
        ))
    elif required:
        expected_channels = " / ".join(_CHANNEL_LABELS[channel] for channel in sorted(required, key="rgba".index))
        present = required.issubset(channels)
        checks.append(_check(
            "texture.channels", "pass" if present else "error", actual, expected_channels,
            "文件包含所需通道。" if present else "文件缺少用途要求的通道。",
            "" if present else "检查源贴图的通道后重新导出。",
        ))
        if packed and present:
            _check_packed_mapping(packed, declared, checks)


def _check_packed_mapping(expected, declared, checks):
    expected_text = _channel_map_text(expected)
    if declared is None:
        checks.append(_check(
            "texture.channel_mapping", "unknown", "实际打包顺序未确认", expected_text,
            "请根据导出模板或原始贴图确认各通道内容。", "确认通道顺序。", blocking=True,
        ))
    elif declared == expected:
        checks.append(_check(
            "texture.channel_mapping", "pass", expected_text, expected_text, "已确认打包顺序符合预设。",
        ))
    else:
        checks.append(_check(
            "texture.channel_mapping", "error", _channel_map_text(declared), expected_text,
            "已确认的打包顺序与项目要求不同。", "按项目顺序重新打包，或调整规范预设。",
        ))


def _channel_map_text(channel_map):
    return " · ".join(
        "{}={}".format(channel.upper(), USAGE_LABELS.get(channel_map[channel], "未指定"))
        for channel in "rgba" if channel in channel_map
    )


def _check_encoding(explicit, embedded, color, checks):
    if not color and (explicit == "srgb" or embedded == "srgb"):
        checks.append(_check(
            "texture.source_encoding", "warning", "已声明 sRGB", "线性数据",
            "数据图带有 sRGB 声明，采样前请确认像素值的编码。",
            "核对导出模板，或重新导出为线性数据图。",
        ))
    elif color and explicit and embedded and explicit != embedded:
        checks.append(_check(
            "texture.source_encoding", "warning", "所选编码与文件声明冲突", "一致的源编码",
            "源编码设置与文件内的颜色声明不一致。", "核对源图的导出设置。",
        ))


def _check_unreal_settings(actual, rule, checks):
    for key in ("srgb", "compression"):
        expected = rule[key]
        value = actual.get(key)
        if key == "compression" and isinstance(value, str):
            value = value.casefold().split(".")[-1]
            if value.startswith("tc_"):
                value = value[3:]
        elif key == "srgb" and type(value) is not bool:
            value = None
        expected_text = _setting_label(key, expected)
        actual_text = "无法读取" if value is None else _setting_label(key, value)
        status = "unknown" if value is None else "pass" if value == expected else "error"
        label = "sRGB 采样" if key == "srgb" else "压缩设置"
        message = {
            "unknown": "无法读取 UE 中的" + label + "。",
            "pass": "UE 的" + label + "符合预设。",
            "error": "UE 的" + label + "与贴图用途不匹配。",
        }[status]
        checks.append(_check(
            "texture." + key, status, actual_text, expected_text, message,
            "在贴图编辑器核对设置。" if status != "pass" else "",
        ))


def _setting_label(key, value):
    if key == "srgb":
        return "开启 sRGB" if value else "关闭 sRGB"
    return _COMPRESSION_LABELS.get(value, "其他压缩方式")


def _check(rule_id, status, actual, expected, message, next_action="", blocking=False):
    return {
        "rule_id": rule_id,
        "status": status,
        "actual": actual,
        "expected": expected,
        "message": message,
        "next_action": next_action,
        "blocking": status == "error" or blocking,
    }


def _result(checks, planned):
    return {
        "status": max((check["status"] for check in checks), key=_STATUS_RANK.get, default="pass"),
        "can_import": not any(check["blocking"] for check in checks),
        "planned": planned,
        "checks": checks,
    }
