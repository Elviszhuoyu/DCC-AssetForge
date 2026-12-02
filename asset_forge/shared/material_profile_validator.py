# -*- coding: utf-8 -*-
"""Validation helpers for Material Profile texture coverage."""

from __future__ import absolute_import, unicode_literals

import os

from asset_forge.shared.constants import CHECK_STATUS_INFO, CHECK_STATUS_PASS, CHECK_STATUS_WARNING
from asset_forge.shared.material_profile_schema import resolve_material_profile
from asset_forge.shared.texture_metadata import read_texture_metadata
from asset_forge.shared.texture_quality_rules import default_texture_policy, evaluate_texture


SUPPORTED_TEXTURE_EXTENSIONS = set([".png", ".tga", ".tif", ".tiff", ".exr"])
ALLOWED_CHANNEL_MEANINGS = set(
    [
        "ao",
        "ambient_occlusion",
        "roughness",
        "metallic",
        "opacity",
        "opacity_mask",
        "mask",
        "emissive",
        "dust_or_grime",
        "edge_wear",
        "scratches",
        "stain",
    ]
)
PACKED_ARM_EXPECTED = {"r": "ao", "g": "roughness", "b": "metallic"}


def validate_material_texture_coverage(material_profile, textures):
    """Return warnings when required profile texture usages are not present."""
    profile = resolve_material_profile(material_profile)
    usages = set(texture.get("usage", "") for texture in (textures or []))
    checks = []
    for rule in profile.get("texture_rules", []):
        if not rule.get("required", False):
            continue
        usage = rule.get("usage", "")
        passed = usage in usages
        checks.append(
            {
                "id": "required_texture",
                "label": "必需贴图",
                "status": CHECK_STATUS_PASS if passed else CHECK_STATUS_WARNING,
                "usage": usage,
                "parameter": rule.get("parameter", ""),
                "message": "已找到必需贴图：{0}".format(usage) if passed else "缺少必需贴图：{0}".format(usage),
            }
        )
    warnings = [item for item in checks if item.get("status") == CHECK_STATUS_WARNING]
    return {
        "status": CHECK_STATUS_WARNING if warnings else CHECK_STATUS_PASS,
        "profile": profile.get("name", ""),
        "checks": checks,
        "missing_usages": [item["usage"] for item in warnings],
    }


def validate_packed_texture_channel_rules(material_profile):
    """Validate packed texture channel mapping rules such as ARM or ORM."""
    profile = resolve_material_profile(material_profile)
    checks = []
    for rule in profile.get("texture_rules", []):
        channels = rule.get("channels")
        if not channels:
            continue
        checks.extend(_channel_checks(rule, channels))
    if not checks:
        checks.append(
            {
                "id": "packed_channel_rules",
                "label": "通道规则",
                "status": CHECK_STATUS_PASS,
                "message": "未配置打包贴图通道规则，跳过校验",
            }
        )
    warnings = [item for item in checks if item.get("status") == CHECK_STATUS_WARNING]
    return {
        "status": CHECK_STATUS_WARNING if warnings else CHECK_STATUS_PASS,
        "profile": profile.get("name", ""),
        "checks": checks,
        "warning_usages": [item.get("usage", "") for item in warnings],
    }


def validate_material_texture_quality(material_profile, textures, package_dir=None):
    """Check copied textures when available and retain manifest checks for legacy packages."""
    profile = resolve_material_profile(material_profile)
    textures = list(textures or [])
    rule_lookup = dict((rule.get("usage", ""), rule) for rule in profile.get("texture_rules", []))
    package_root = os.path.realpath(package_dir) if package_dir else None
    policy = default_texture_policy(profile) if package_root else None
    checks = _texture_count_checks(profile, textures)
    for texture in textures:
        rule = rule_lookup.get(texture.get("usage", ""))
        checks.extend(_texture_file_checks(texture, rule))
        checks.extend(_source_texture_checks(texture, policy, package_root))
        checks.extend(_texture_profile_expectation_checks(texture, rule))

    if not checks:
        checks.append(
            {
                "id": "texture_quality",
                "label": "贴图质量",
                "status": CHECK_STATUS_INFO,
                "message": "manifest 中没有可检查的贴图条目",
            }
        )

    warnings = [item for item in checks if item.get("status") == CHECK_STATUS_WARNING]
    return {
        "status": CHECK_STATUS_WARNING if warnings else CHECK_STATUS_PASS,
        "profile": profile.get("name", ""),
        "check_count": len(checks),
        "checks": checks,
        "warning_count": len(warnings),
        "warning_usages": [item.get("usage", "") for item in warnings if item.get("usage")],
    }


def _source_texture_checks(texture, policy, package_root):
    path = _texture_path(texture)
    usage = texture.get("usage", "")
    header = _read_package_texture_header(texture, package_root)
    if not header or header.get("header_status") != "valid":
        explanation = header.get("header_message") if header else "包内没有可读取的 PNG 或 TGA 文件。"
        return _texture_dimension_checks(texture) + [
            _texture_check(
                "texture_source_unverified", CHECK_STATUS_INFO, usage, path,
                "源位深与通道待核实。" + explanation,
            )
        ]

    checks = []
    declared = _texture_dimensions(texture)
    measured = (header["width"], header["height"])
    if all(declared) and declared != measured:
        note = " 请重新导出包体。"
        if any(dimension > 0 and not _is_power_of_two(dimension) for dimension in declared):
            note = " 包体记录的尺寸也不符合 2 的幂规范，请重新导出包体。"
        checks.append(_texture_check(
            "texture_dimensions_declaration", CHECK_STATUS_WARNING, usage, path,
            "包体记录为 {0} × {1}，文件实测为 {2} × {3}。".format(*declared, *measured) + note,
            actual=list(measured), expected=list(declared),
        ))
    result = evaluate_texture(header, usage, policy)
    common_ids = {
        "texture.dimensions": "texture_dimensions",
        "texture.bit_depth": "texture_bit_depth",
        "texture.channels": "texture_channels",
        "texture.channel_mapping": "texture_channel_mapping",
        "texture.source_encoding": "texture_source_encoding",
    }
    for check in result["checks"]:
        check_id = common_ids.get(check["rule_id"])
        if check["rule_id"] == "texture.format" and check["status"] != "pass":
            check_id = "texture_source_format"
        if not check_id:
            continue
        # Package quality follows its existing warning policy. The strict gate can block warnings.
        status = {
            "pass": CHECK_STATUS_PASS,
            "unknown": CHECK_STATUS_INFO,
            "warning": CHECK_STATUS_WARNING,
            "error": CHECK_STATUS_WARNING,
        }[check["status"]]
        message = check["message"]
        name = os.path.basename(path)
        if status == CHECK_STATUS_WARNING:
            message = "{0}　{1} 实际为 {2}，预期为 {3}。{4}".format(
                name, message, check["actual"], check["expected"], check["next_action"],
            )
        elif status == CHECK_STATUS_INFO:
            message = name + "　" + message
        checks.append(_texture_check(
            check_id, status, usage, path, message, actual=check["actual"], expected=check["expected"],
        ))
    return checks


def _read_package_texture_header(texture, package_root):
    path = texture.get("package_path")
    if not package_root or not texture.get("copied") or not isinstance(path, str) or not path:
        return None
    if "\0" in path or os.path.splitext(path)[1].lower() not in (".png", ".tga"):
        return None
    candidate = os.path.abspath(os.path.join(package_root, path))
    if not _inside_package(candidate, package_root):
        return None
    candidate = os.path.realpath(candidate)
    if _inside_package(candidate, package_root) and os.path.isfile(candidate):
        return read_texture_metadata(candidate)
    return None


def _inside_package(path, root):
    try:
        return os.path.normcase(os.path.commonpath((root, path))) == os.path.normcase(root)
    except ValueError:
        return False


def _channel_checks(rule, channels):
    checks = []
    usage = rule.get("usage", "")
    normalized = dict((str(key).lower(), str(value).lower()) for key, value in channels.items())
    for channel, meaning in normalized.items():
        if channel not in ("r", "g", "b", "a"):
            checks.append(_channel_check(rule, CHECK_STATUS_WARNING, "未知通道：{0}".format(channel)))
        elif meaning not in ALLOWED_CHANNEL_MEANINGS:
            checks.append(_channel_check(rule, CHECK_STATUS_WARNING, "未知通道语义：{0}={1}".format(channel.upper(), meaning)))

    if usage == "packed_arm":
        for channel, meaning in PACKED_ARM_EXPECTED.items():
            if normalized.get(channel) != meaning:
                checks.append(_channel_check(rule, CHECK_STATUS_WARNING, "ARM 通道建议为 R=AO、G=Roughness、B=Metallic"))
                break

    if not checks:
        checks.append(_channel_check(rule, CHECK_STATUS_PASS, "打包贴图通道规则有效"))
    return checks


def _channel_check(rule, status, message):
    return {
        "id": "packed_channel_rule",
        "label": "打包贴图通道",
        "status": status,
        "usage": rule.get("usage", ""),
        "parameter": rule.get("parameter", ""),
        "channels": dict(rule.get("channels", {})),
        "message": message,
    }


def _texture_count_checks(profile, textures):
    checks = []
    grouped_textures = _texture_count_groups(textures, profile)

    for group_name, group_textures in grouped_textures:
        usage_counts = {}
        for texture in group_textures:
            usage = texture.get("usage", "unknown")
            usage_counts[usage] = usage_counts.get(usage, 0) + 1

        for rule in profile.get("texture_rules", []):
            usage = rule.get("usage", "")
            count = usage_counts.get(usage, 0)
            if rule.get("required", False) and count == 0:
                checks.append(_texture_check("texture_count", CHECK_STATUS_WARNING, usage, "", "缺少必需贴图数量：{0}".format(usage), count=count, texture_set=group_name))
            elif count > 1:
                checks.append(_texture_check("texture_count", CHECK_STATUS_WARNING, usage, "", "同一 usage 匹配到多张贴图：{0}".format(usage), count=count, texture_set=group_name))
            elif count == 1:
                checks.append(_texture_check("texture_count", CHECK_STATUS_PASS, usage, "", "贴图数量符合 profile：{0}".format(usage), count=count, texture_set=group_name))
    return checks


def _texture_count_groups(textures, profile=None):
    groups = {}
    unnamed = []
    for texture in textures or []:
        group = texture.get("selected_texture_set", "") or texture.get("texture_set", "") or _infer_texture_set_from_path(texture, profile)
        if group:
            groups.setdefault(group, []).append(texture)
        else:
            unnamed.append(texture)
    if groups:
        for texture in unnamed:
            groups.setdefault("__unbound__", []).append(texture)
        return sorted(groups.items(), key=lambda item: item[0])
    return [("", list(textures or []))]


def _infer_texture_set_from_path(texture, profile=None):
    path = _texture_path(texture)
    stem = os.path.splitext(os.path.basename(path))[0]
    if not stem:
        return ""
    suffixes = []
    for rule in (profile or {}).get("texture_rules", []) or []:
        suffixes.extend(rule.get("suffixes", []) or [])
    for suffix in sorted(set(suffixes), key=len, reverse=True):
        suffix = str(suffix or "")
        if suffix and stem.lower().endswith(suffix.lower()):
            return stem[: -len(suffix)].rstrip("_-.")
    return ""


def _texture_file_checks(texture, rule):
    path = _texture_path(texture)
    usage = texture.get("usage", "unknown")
    checks = []
    extension = os.path.splitext(path)[1].lower()
    if not path:
        checks.append(_texture_check("texture_format", CHECK_STATUS_WARNING, usage, path, "贴图路径为空，无法检查格式"))
        return checks
    if extension in SUPPORTED_TEXTURE_EXTENSIONS:
        checks.append(_texture_check("texture_format", CHECK_STATUS_PASS, usage, path, "贴图格式可用于 UE 导入：{0}".format(extension)))
    else:
        checks.append(_texture_check("texture_format", CHECK_STATUS_WARNING, usage, path, "贴图格式不在推荐列表：{0}".format(extension or "无扩展名")))

    suffixes = [suffix.lower() for suffix in (rule or {}).get("suffixes", [])]
    stem = os.path.splitext(os.path.basename(path))[0].lower()
    if not suffixes:
        checks.append(_texture_check("texture_naming", CHECK_STATUS_INFO, usage, path, "profile 未配置命名后缀，跳过命名检查"))
    elif any(stem.endswith(suffix.lower()) for suffix in suffixes):
        checks.append(_texture_check("texture_naming", CHECK_STATUS_PASS, usage, path, "贴图命名后缀符合 profile：{0}".format(usage)))
    else:
        checks.append(_texture_check("texture_naming", CHECK_STATUS_WARNING, usage, path, "贴图命名后缀不符合 profile：{0}".format(usage)))
    return checks


def _texture_dimension_checks(texture):
    path = _texture_path(texture)
    usage = texture.get("usage", "unknown")
    width, height = _texture_dimensions(texture)
    if not width or not height:
        return [_texture_check("texture_dimensions", CHECK_STATUS_INFO, usage, path, "manifest 未记录贴图尺寸，跳过尺寸检查")]
    if width <= 0 or height <= 0:
        return [_texture_check("texture_dimensions", CHECK_STATUS_WARNING, usage, path, "贴图尺寸无效：{0}x{1}".format(width, height), width=width, height=height)]
    if not _is_power_of_two(width) or not _is_power_of_two(height):
        return [_texture_check("texture_dimensions", CHECK_STATUS_WARNING, usage, path, "贴图尺寸建议使用 2 的幂：{0}x{1}".format(width, height), width=width, height=height)]
    return [_texture_check("texture_dimensions", CHECK_STATUS_PASS, usage, path, "贴图尺寸为 2 的幂：{0}x{1}".format(width, height), width=width, height=height)]


def _texture_profile_expectation_checks(texture, rule):
    if not rule:
        return [
            _texture_check(
                "texture_profile_rule",
                CHECK_STATUS_WARNING,
                texture.get("usage", "unknown"),
                _texture_path(texture),
                "Material Profile 未定义此贴图 usage：{0}".format(texture.get("usage", "unknown")),
            )
        ]

    checks = []
    path = _texture_path(texture)
    usage = texture.get("usage", "unknown")
    for key, label in [("srgb", "sRGB"), ("compression", "Compression")]:
        expected = rule.get(key)
        actual = texture.get(key)
        if actual is None or actual == "":
            checks.append(_texture_check("texture_" + key, CHECK_STATUS_INFO, usage, path, "manifest 未记录 {0}，导入时将使用 profile 预期值".format(label), expected=expected))
        elif actual == expected:
            checks.append(_texture_check("texture_" + key, CHECK_STATUS_PASS, usage, path, "{0} 与 profile 一致".format(label), expected=expected, actual=actual))
        else:
            checks.append(_texture_check("texture_" + key, CHECK_STATUS_WARNING, usage, path, "{0} 与 profile 不一致：预期 {1}，实际 {2}".format(label, expected, actual), expected=expected, actual=actual))
    return checks


def _texture_path(texture):
    return (texture.get("package_path") or texture.get("source_path") or texture.get("path") or "").replace("\\", "/")


def _texture_dimensions(texture):
    if texture.get("width") and texture.get("height"):
        return int(texture.get("width")), int(texture.get("height"))
    dimensions = texture.get("dimensions") or texture.get("size")
    if isinstance(dimensions, (list, tuple)) and len(dimensions) >= 2:
        return int(dimensions[0]), int(dimensions[1])
    if isinstance(dimensions, dict):
        return int(dimensions.get("width", 0)), int(dimensions.get("height", 0))
    return 0, 0


def _is_power_of_two(value):
    return value > 0 and (value & (value - 1)) == 0


def _texture_check(check_id, status, usage, path, message, **extra):
    data = {
        "id": check_id,
        "label": "贴图质量",
        "status": status,
        "usage": usage,
        "path": path,
        "message": message,
    }
    data.update(extra)
    return data
