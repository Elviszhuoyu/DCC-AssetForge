"""State and confirmation for the UE workbench's local-file import."""
import hashlib
import json
import logging
import os
import re
import stat
import time
import uuid
from pathlib import Path

from asset_forge.shared.disk_material_matching import (
    FBX_BINARY_MAGIC, asset_name_parts, match_slot_groups, read_fbx_slot_hints,
    required_texture_usages, texture_set_names,
)
from asset_forge.shared.material_profile_schema import (
    DEFAULT_MATERIAL_PROFILE_NAME, get_default_material_profile, get_material_profile,
    material_profile_names, resolve_material_profile,
)
from asset_forge.shared.texture_metadata import read_texture_metadata
from asset_forge.shared.texture_quality_rules import (
    USAGE_LABELS, default_texture_policy, evaluate_texture, texture_usage_candidates,
)
from asset_forge.unreal.fbx_importer import UnrealStaticMeshFbxImporter
from asset_forge.unreal.material_texture_binding_validator import texture_parameter_names
from asset_forge.unreal.texture_importer import UnrealTextureImporter
from asset_forge.unreal.unreal_bridge import get_unreal


_LOG = logging.getLogger(__name__)
_STEM = re.compile(r"[A-Za-z0-9_]{1,64}\Z")
_SEGMENT = re.compile(r"[A-Za-z0-9_]+\Z")
_TEXTURES = {".png", ".tga"}
_PREFIX = re.compile(r"[A-Za-z0-9_]{0,15}\Z")
_PREFIXES = {"mesh_prefix": "SM_", "material_prefix": "MI_", "texture_prefix": "T_"}
_MODES = {"with_materials", "without_materials", "textures_only"}
_PBR_PRESET = "Props_Opaque_PBR"
_BUILTIN_DISK_PRESETS = (_PBR_PRESET, DEFAULT_MATERIAL_PROFILE_NAME)
_ROLE_SUFFIX = {"base_color": "BC", "normal": "Normal", "packed_arm": "ORM"}
_CAPTIONS = {"base_color": "BC", "normal": "NRM", "packed_arm": "ORM"}
_MESSAGES = {
    "occupied": "目标位置已有资产。请选择其他目录或更改导入名称。",
    "invalid": "选择项目内容中的有效目标目录。",
    "cannot_stage": "无法准备导入文件。请检查项目磁盘空间与目录权限。",
    "unexpected_assets": "UE 生成的资产与预览不一致，本批已撤回。",
    "save_failed": "无法保存本批资产。请检查项目磁盘空间与目录权限。",
    "publish_failed": "无法整批写入目标。确认目标为空、项目保存目录与内容目录位于同一磁盘后重试。",
    "unsupported": "当前编辑器不支持整批落盘。",
    "cancelled": "已取消导入。可以修改本批文件后重试。",
}

_DISK_MESH_OPTION_GROUPS = (
    ("网格", (
        ("combine_meshes", "合并网格", True), ("import_mesh_lods", "导入 LOD", True),
        ("auto_generate_collision", "自动生成碰撞", True), ("one_convex_hull_per_ucx", "每个 UCX 使用单凸包", True),
        ("remove_degenerates", "去除退化面", True), ("compute_weighted_normals", "计算加权法线", False),
        ("generate_lightmap_uvs", "生成光照 UV", True), ("build_nanite", "启用 Nanite", False),
        ("build_reversed_index_buffer", "构建反向索引缓冲", False),
    )),
    ("变换与单位", (
        ("convert_scene", "转换场景坐标", True), ("force_front_x_axis", "以 X 轴为正前方", False),
        ("convert_scene_unit", "转换场景单位", True), ("transform_vertex_to_absolute", "应用顶点绝对变换", True),
        ("bake_pivot_in_vertex", "将轴心烘焙到顶点", False),
        ("import_translation", "位置偏移 X / Y / Z", (0.0, 0.0, 0.0), -100000.0, 100000.0),
        ("import_rotation", "旋转偏移 Pitch / Yaw / Roll", (0.0, 0.0, 0.0), -3600.0, 3600.0),
        ("import_uniform_scale", "统一缩放", 1.0, 0.001, 1000.0),
    )),
    ("法线与顶点数据", (
        ("normal_import_method", "法线与切线", "import_normals_and_tangents", {
            "import_normals_and_tangents": "导入法线和切线", "import_normals": "仅导入法线",
            "compute_normals": "由 UE 重新计算",
        }),
        ("normal_generation_method", "法线生成方式", "mikk_t_space", {"mikk_t_space": "MikkTSpace", "built_in": "UE 内置"}),
        ("static_mesh_lod_group", "LOD 组", "project_default", {
            "project_default": "项目默认", "None": "无", "SmallProp": "小道具", "LargeProp": "大道具",
            "LevelArchitecture": "关卡建筑", "Foliage": "植被",
        }),
        ("vertex_color_import_option", "顶点色", "replace", {
            "replace": "使用 FBX 顶点色", "ignore": "保留现有顶点色", "override": "用指定颜色覆盖",
        }),
        ("vertex_override_color", "覆盖色 R / G / B", (1.0, 1.0, 1.0), 0.0, 1.0),
    )),
)


def _bounded_num(value, minimum, maximum):
    if type(value) not in (int, float) or not minimum <= value <= maximum:
        raise ValueError("导入数值超出范围，请检查静态网格导入选项。")
    return float(value)


def _default_mesh_options():
    result = {}
    for _, fields in _DISK_MESH_OPTION_GROUPS:
        for key, _label, default, *_rest in fields:
            result[key] = list(default) if isinstance(default, tuple) else default
    return result


def _validate_mesh_options(values, base=None):
    if not isinstance(values, dict):
        raise ValueError("未能读取静态网格导入选项。")
    merged = dict(base or _default_mesh_options())
    merged.update(values)
    result = {}
    for _, fields in _DISK_MESH_OPTION_GROUPS:
        for key, label, default, *constraint in fields:
            value = merged.get(key, default)
            if type(default) is bool:
                if type(value) is not bool:
                    raise ValueError(f"请重新设置「{label}」。")
            elif isinstance(default, str):
                if not isinstance(value, str) or value not in constraint[0]:
                    raise ValueError(f"请重新选择「{label}」。")
            elif isinstance(default, tuple):
                if not isinstance(value, (list, tuple)) or len(value) != len(default):
                    raise ValueError(f"请填写「{label}」的各个分量。")
                value = [_bounded_num(num, *constraint) for num in value]
            else:
                value = _bounded_num(value, *constraint)
            result[key] = value
    return result


def _safe_name(stem, prefix):
    clean = re.sub("[^A-Za-z0-9_]+", "_", stem).strip("_")
    if prefix and clean.lower().startswith(prefix.lower()):
        clean = clean[len(prefix):]
    return prefix + (clean.strip("_") or "Asset")[:64 - len(prefix)]


def _local_path(value):
    if not isinstance(value, str) or not value or "\0" in value:
        raise ValueError("选中的文件路径无效。")
    if not Path(value).is_absolute() or value.startswith(("\\\\", "//")):
        raise ValueError("请选择本地磁盘上的文件。")
    path = Path(value).resolve()
    if str(path).startswith(("\\\\", "//")):
        raise ValueError("请选择本地磁盘上的文件。")
    return path


def _source_identity(path):
    info = path.stat()
    if not stat.S_ISREG(info.st_mode):
        raise ValueError("请选择磁盘上的普通文件。")
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def _is_fbx(path):
    with path.open("rb") as stream:
        header = stream.read(256)
    return header.startswith(FBX_BINARY_MAGIC) or (
        header.lstrip(b"\xef\xbb\xbf \r\n\t").startswith(b"; FBX") and b"project file" in header
    )


def _channel_action(channels):
    return "确认 " + _channel_summary(channels)


def _channel_summary(channels):
    return " · ".join("{}：{}".format(key.upper(), USAGE_LABELS.get(role, role))
                      for key, role in channels.items())


def _asset_edit(value):
    if not isinstance(value, str):
        raise ValueError("输入有效的资产名称。")
    name = value.strip()
    if name and not _STEM.fullmatch(name):
        raise ValueError("资产名限 64 个英文字母、数字或下划线。")
    return name


def _slot_names(mesh):
    names = []
    for material in mesh.get_editor_property("static_materials"):
        name = str(material.get_editor_property("imported_material_slot_name"))
        if not name or name == "None":
            name = str(material.get_editor_property("material_slot_name"))
        names.append("" if name == "None" else name)
    return names


class _RecoverableImport(RuntimeError):
    pass


def _write_json(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    scratch = path.with_name(path.name + "." + uuid.uuid4().hex + ".tmp")
    try:
        with scratch.open("x", encoding="utf-8", newline="\n") as stream:
            json.dump(payload, stream, ensure_ascii=False, separators=(",", ":"))
        os.replace(scratch, path)
    finally:
        if scratch.exists():
            scratch.unlink()


class DiskImportWorkbench:
    def __init__(self, ue, default_import_mode="with_materials", state_suffix=""):
        self.ue = ue
        self.default_import_mode = default_import_mode
        self.state_suffix = state_suffix
        self.legacy = default_import_mode == "without_materials"
        self.commit = getattr(ue, "AssetForgeDiskImportCommit", None)
        self.saved = Path(ue.Paths.convert_relative_path_to_full(ue.Paths.project_saved_dir())) / "AssetForge"
        self.profiles = material_profile_names()
        if not self.legacy:
            self.profiles = list(dict.fromkeys([*self.profiles, *_BUILTIN_DISK_PRESETS]))
        preferred = DEFAULT_MATERIAL_PROFILE_NAME if self.legacy else _PBR_PRESET
        default_profile = preferred if preferred in self.profiles else next(iter(self.profiles), None)
        self.profile = self._profile(default_profile)
        self.policy = default_texture_policy(self.profile)
        self.parent = "/Game"
        self.items = {}
        self.facts = {}
        self.observed_slots = {}
        self.slot_overrides = {}
        self.material_names = {}
        self.material_plan = []
        self.naming = dict(_PREFIXES, main_name="")
        self.mesh_options = _default_mesh_options()
        self.import_mode = self.default_import_mode
        self.message = ""
        self.receipt = self._saved_receipt()
        self.busy = False
        self.view = {}
        self.plan = []
        self.token = ""
        try:
            with (self._state_file("preset")).open(encoding="utf-8") as stream:
                preset = json.load(stream)
            self._set_preset(preset, persist=False)
        except FileNotFoundError:
            self._set_preset({})
        except (OSError, ValueError, TypeError, AttributeError):
            _LOG.exception("AssetForge could not read the disk import preset")
            self.message = "无法读取上次的规范预设，已使用默认规范。"
        try:
            with (self._state_file("mesh_options")).open(encoding="utf-8") as stream:
                saved_mesh = json.load(stream)
            self.mesh_options = _validate_mesh_options(saved_mesh)
        except FileNotFoundError:
            pass
        except (OSError, ValueError, TypeError):
            _LOG.exception("AssetForge could not read saved disk mesh options")
            self.mesh_options = _default_mesh_options()
        self.refresh()

    def _state_file(self, kind):
        return self.saved / f"disk_import{self.state_suffix}_{kind}.json"

    def _saved_receipt(self):
        path = self._state_file("receipt")
        try:
            with path.open(encoding="utf-8") as stream:
                receipt = json.load(stream)
        except FileNotFoundError:
            return None
        except (OSError, ValueError):
            _LOG.exception("AssetForge could not read its last disk import receipt")
            return None
        if not isinstance(receipt, dict) or receipt.get("source") != "disk" or not receipt.get("receipt"):
            return None
        paths = [receipt.get(key) for key in ("meshes", "textures")]
        if any(not isinstance(items, list) for items in paths):
            return None
        assets = paths[0] + paths[1]
        if not assets or not all(isinstance(path, str) and path.startswith("/Game/") and "." in path for path in assets):
            return None
        return dict(receipt, target=receipt.get("target") or assets[0].rsplit("/", 1)[0])

    def _profile(self, name):
        profile = get_material_profile(name) if name else None
        if not profile and name in _BUILTIN_DISK_PRESETS:
            profile = get_default_material_profile(name)
        return resolve_material_profile(profile)

    def _set_preset(self, data, persist=True):
        color_16 = data.get("color_16", self.policy["color_16"])
        name = data.get("name", self.profile["name"])
        if color_16 not in ("warning", "error") or (self.profiles and name not in self.profiles):
            raise ValueError("所选规范不可用，请重新选择。")
        if persist and data:
            _write_json(self._state_file("preset"), {"color_16": color_16, "name": name})
        if self.profile["name"] != name:
            for item in self.items.values():
                item.pop("channels", None)
        self.profile = self._profile(name)
        self.policy = default_texture_policy(self.profile)
        self.policy["color_16"] = color_16

    def _update_item(self, action, data):
        item = self.items.get(data.get("id"))
        if not item:
            raise ValueError("这个文件已移出本批，请刷新预检。")
        if action == "remove_file":
            self.facts.pop(item["path"], None)
            self.observed_slots.pop(item["path"], None)
            if item["mesh"]:
                self.slot_overrides.clear()
                self.material_names.clear()
            del self.items[data["id"]]
        elif action == "set_name":
            name = _asset_edit(data.get("name", ""))
            if self.legacy and name:
                name = _safe_name(name, "SM_" if item["mesh"] else "T_")
            item["name"] = name
        elif action == "set_role":
            role = data.get("role")
            if item["mesh"] or role not in self.policy["rules"]:
                raise ValueError("请选择可用的贴图用途。")
            item.update(role=role, encoding="", channels=None)
        elif action == "set_encoding":
            encoding = data.get("encoding")
            if item["mesh"] or encoding not in ("srgb", "linear"):
                raise ValueError("请选择贴图的源色彩编码。")
            item["encoding"] = encoding
        else:
            item["channels"] = dict(self._channels())

    def _channels(self):
        packed = next((rule for rule in self.profile["texture_rules"] if rule["usage"] == "packed_arm"), None)
        return packed.get("channels", self.policy["packed_channels"]) if packed else self.policy["packed_channels"]

    def _set_naming(self, data):
        next_naming = dict(self.naming)
        for key, value in data.items():
            if key == "main_name":
                next_naming[key] = _asset_edit(value)
            elif key in _PREFIXES:
                if not isinstance(value, str) or not _PREFIX.fullmatch(value):
                    raise ValueError("前缀限 15 个英文字母、数字或下划线。")
                next_naming[key] = value
        self.naming = next_naming

    def _set_slot(self, action, data):
        slot = data.get("slot")
        row = next((item for item in self.material_plan if item["slot"] == slot), None)
        if row is None:
            raise ValueError("这个材质槽已变化，请核对最新预检。")
        if action == "set_material_name":
            name = _asset_edit(data.get("name", ""))
            if name:
                self.material_names[slot] = name
            else:
                self.material_names.pop(slot, None)
            return
        group = data.get("group", "")
        if group:
            if not isinstance(group, str) or group not in {option["value"] for option in row["options"]}:
                raise ValueError("这个贴图组已变化，请重新选择。")
            self.slot_overrides[slot] = group
        else:
            self.slot_overrides.pop(slot, None)

    def _content_root(self):
        paths = getattr(self.ue, "Paths", None)
        if paths is None:
            return None
        getter = getattr(paths, "project_content_dir", None)
        converter = getattr(paths, "convert_relative_path_to_full", None)
        if not callable(getter) or not callable(converter):
            return None
        try:
            raw = getter()
            if not isinstance(raw, str) or not raw:
                return None
            full = converter(raw)
            if not isinstance(full, str) or not full:
                return None
            root = Path(full).resolve()
            return root if root.is_dir() else None
        except Exception:
            return None

    def _target_disk_dir(self, target):
        if not isinstance(target, str) or not target.startswith("/Game/") or len(target) <= 6:
            return None
        root = self._content_root()
        if root is None:
            return None
        rel = target[len("/Game/"):].strip("/")
        if not rel:
            return None
        parts = rel.split("/")
        if not all(_SEGMENT.fullmatch(part) for part in parts):
            return None
        candidate = (root.joinpath(*parts)).resolve()
        try:
            candidate.relative_to(root)
        except ValueError:
            return None
        return candidate

    def _is_empty_target_dir(self, target):
        disk_dir = self._target_disk_dir(target)
        if disk_dir is None or not disk_dir.is_dir():
            return False
        try:
            if next(disk_dir.iterdir(), None) is not None:
                return False
        except OSError:
            return False
        helpers = getattr(self.ue, "AssetRegistryHelpers", None)
        if helpers is not None and callable(getattr(helpers, "get_asset_registry", None)):
            try:
                registry = helpers.get_asset_registry()
                existing = registry.get_assets_by_path(target, recursive=True) if registry is not None else []
                if existing:
                    return False
            except Exception:
                return False
        return True

    def _list_ue_dirs(self):
        root = self._content_root()
        found = ["/Game"]
        seen = {"/Game"}
        if root is not None:
            skip = {"developers", "collections", "__externalactors__", "__externalobjects__"}
            stack = [(root, "/Game", 0)]
            while stack and len(found) < 160:
                cur_path, cur_ue, depth = stack.pop(0)
                if depth >= 4:
                    continue
                try:
                    entries = sorted(
                        (e for e in os.scandir(cur_path) if e.is_dir(follow_symlinks=False)),
                        key=lambda e: e.name.casefold(),
                    )
                except OSError:
                    continue
                for entry in entries:
                    name = entry.name
                    if name.startswith(".") or name.casefold() in skip or not _SEGMENT.fullmatch(name):
                        continue
                    ue_path = f"{cur_ue}/{name}"
                    if ue_path not in seen:
                        seen.add(ue_path)
                        found.append(ue_path)
                        stack.append((Path(entry.path), ue_path, depth + 1))
                        if len(found) >= 160:
                            break
        if self.parent and self.parent not in seen:
            found.append(self.parent)
        return found

    def _normalize_ue_folder(self, raw):
        text = str(raw or "").strip().rstrip("/")
        if not text or text == "None":
            return ""
        if text == "/All/Game":
            text = "/Game"
        elif text.startswith("/All/Game/"):
            text = text[4:]
        elif text.startswith("/All/"):
            cb_cls = getattr(self.ue, "ContentBrowserItemPath", None)
            cb_type = getattr(self.ue, "ContentBrowserPathType", None)
            if cb_cls is not None and cb_type is not None:
                try:
                    item = cb_cls()
                    item.set_path(text, cb_type.VIRTUAL)
                    internal = str(item.get_internal_path() or "").strip().rstrip("/")
                    if internal and internal != "None":
                        text = internal
                except Exception:
                    return ""
        if text == "/Game":
            return "/Game"
        parts = text.split("/")
        if parts[:2] == ["", "Game"] and all(_SEGMENT.fullmatch(part) for part in parts[2:]):
            return text
        return ""

    def _current_content_browser_dir(self):
        utility = getattr(self.ue, "EditorUtilityLibrary", None)
        if utility is None:
            return ""
        candidates = []
        for method_name in ("get_selected_folder_paths", "get_selected_path_view_folder_paths"):
            fn = getattr(utility, method_name, None)
            if callable(fn):
                try:
                    values = fn() or []
                    if isinstance(values, (list, tuple)):
                        candidates.extend(values)
                except Exception:
                    continue
        getter = getattr(utility, "get_current_content_browser_path", None)
        if callable(getter):
            try:
                val = getter()
                if val:
                    candidates.append(val)
            except Exception:
                pass
        for raw in candidates:
            normalized = self._normalize_ue_folder(raw)
            if normalized:
                return normalized
        return ""

    def _suggest_available_name(self, main_name):
        base = re.sub(r"_\d{2}$", "", str(main_name or "Asset")).strip("_") or "Asset"
        if self.commit is None:
            return f"{base[:61]}_02"
        for idx in range(2, 100):
            cand = f"{base[:61]}_{idx:02d}"
            try:
                if self.commit.check_target(f"{self.parent}/{cand}") == "available":
                    return cand
            except Exception:
                break
        return f"{base[:61]}_02"

    def act(self, action, data):
        if self.busy or action == "open":
            return
        if action == "add_files":
            paths = data.get("paths")
            slot = str(data.get("slot") or "").strip()
            if not isinstance(paths, list):
                raise ValueError("请从文件选择器重新选择。")
            existing = {os.path.normcase(str(item["path"])): item_id for item_id, item in self.items.items()}
            assigned_any = False
            for value in paths:
                try:
                    path = _local_path(value)
                except (OSError, ValueError):
                    self.message = "有文件无法读取，请从本地磁盘重新选择。"
                    continue
                key = os.path.normcase(str(path))
                is_mesh = path.suffix.lower() == ".fbx"
                if key not in existing:
                    item_id = uuid.uuid4().hex
                    entry = {"path": path, "mesh": is_mesh}
                    if slot and not is_mesh:
                        entry["slot"] = slot
                        assigned_any = True
                    self.items[item_id] = entry
                    existing[key] = item_id
                elif slot and not is_mesh:
                    self.items[existing[key]]["slot"] = slot
                    assigned_any = True
            if slot and assigned_any:
                self.slot_overrides[slot] = f"@slot:{slot}"
                self.message = f"已为材质槽「{slot}」指认所选贴图。"
        elif action == "set_target":
            target = data.get("path")
            if not isinstance(target, str):
                raise ValueError("请选择项目内容下的目录。")
            target = target.rstrip("/")
            parts = target.split("/")
            if parts[:2] != ["", "Game"] or not all(_SEGMENT.fullmatch(part) for part in parts[2:]):
                raise ValueError("请选择项目内容下的目录。")
            self.parent = target
        elif action == "sync_content_browser_dir":
            cb_dir = self._current_content_browser_dir()
            if not cb_dir:
                raise ValueError("请先在 UE 内容浏览器中点选一个 /Game 下的文件夹。")
            self.parent = cb_dir
            self.message = f"已同步内容浏览器目录：{cb_dir}"
        elif action == "create_ue_subdir":
            raw = str(data.get("name") or "").strip().strip("/")
            parts = [part for part in raw.split("/") if part]
            if not parts or not all(_SEGMENT.fullmatch(part) for part in parts):
                raise ValueError("子目录名称仅支持英文字母、数字、下划线或斜杠分级。")
            next_parent = self.parent.rstrip("/") + "/" + "/".join(parts)
            self.parent = next_parent
            self.message = f"已设定导入目录：{next_parent}"
        elif action == "remove_empty_target":
            main_name, _source_main = self._name_context()
            if not main_name:
                raise ValueError("当前没有待清理的目标目录。")
            target = self.parent + "/" + main_name
            if not self._is_empty_target_dir(target):
                raise ValueError("该目录非空或包含资产，不能直接清理；请改选其他目录或更改名称。")
            disk_dir = self._target_disk_dir(target)
            try:
                disk_dir.rmdir()
            except OSError as exc:
                raise ValueError("空目录可能正被编辑器或资源管理器占用，请先关闭后重试或改用新名称。") from exc
            self.message = f"已清理空目录 {target}，可直接导入。"
        elif action in ("remove_file", "set_name", "set_role", "set_encoding", "confirm_channels"):
            self._update_item(action, data)
        elif action == "set_naming":
            self._set_naming(data)
        elif action == "set_import_mode":
            mode = data.get("mode")
            if not isinstance(mode, str) or mode not in _MODES:
                raise ValueError("请选择有效的导入方式。")
            self.import_mode = mode
        elif action in ("set_slot_texture_set", "set_material_name"):
            self._set_slot(action, data)
        elif action == "set_preset":
            self._set_preset(data)
        elif action == "set_mesh_options":
            options = data.get("options", data)
            self.mesh_options = _validate_mesh_options(options, base=self.mesh_options)
            _write_json(self._state_file("mesh_options"), self.mesh_options)
        elif action == "reset_mesh_options":
            self.mesh_options = _default_mesh_options()
            _write_json(self._state_file("mesh_options"), self.mesh_options)
            self.message = "已恢复 UE 静态网格默认导入选项。"
        elif action == "reset":
            self.items.clear()
            self.facts.clear()
            self.observed_slots.clear()
            self.slot_overrides.clear()
            self.material_names.clear()
            self.naming = dict(self.naming, main_name="")
            self.import_mode = self.default_import_mode
            (self._state_file("receipt")).unlink(missing_ok=True)
        elif action == "import":
            self._confirm(data.get("token"))
            return
        else:
            raise ValueError("当前操作不可用。请重新打开工作台。")
        if self.receipt and action != "reset":
            (self._state_file("receipt")).unlink(missing_ok=True)
        self.receipt = None
        self.refresh()

    def _texture_facts(self, path, fingerprint):
        cached = self.facts.get(path)
        if cached and cached[0] == fingerprint:
            return cached[1]
        metadata = read_texture_metadata(path)
        self.facts[path] = (fingerprint, metadata)
        return metadata

    def _fbx_facts(self, path, fingerprint):
        observed = self.observed_slots.get(path)
        if observed and observed[0] == fingerprint:
            return observed[1]
        cached = self.facts.get(path)
        if cached and cached[0] == fingerprint:
            return cached[1]
        names = read_fbx_slot_hints(path, fingerprint[2])
        self.facts[path] = (fingerprint, names)
        return names

    def _name_context(self):
        paths = [item["path"] for item in self.items.values()]
        mesh = next((path for path in paths if path.suffix.lower() == ".fbx"), None)
        anchor = mesh if self.import_mode != "textures_only" and mesh else next(
            (path for path in paths if path.suffix.lower() in _TEXTURES), None
        )
        source_main = asset_name_parts(anchor.stem) if anchor else ""
        default_main = _safe_name(source_main, "") if anchor else ""
        if self.legacy and anchor:
            anchor_item = next(item for item in self.items.values() if item["path"] == anchor)
            if anchor_item.get("name"):
                default_main = asset_name_parts(anchor_item["name"])
        main_name = self.naming["main_name"] or default_main
        if anchor and anchor != mesh:
            candidates = texture_usage_candidates(anchor.name, self.profile)
            if len(candidates) == 1:
                suffixes = self.policy["rules"][candidates[0]]["suffixes"]
                group, stem = texture_set_names(anchor.stem, "", suffixes)
                if group:
                    source_main = stem
        return main_name, source_main

    def _texture_name(self, item, main_name, source_main, role):
        stem = asset_name_parts(item["path"].stem)
        if self.naming["main_name"]:
            raw_tokens = re.split(r"[ _.-]+", stem)
            source_tokens = re.split(r"[ _.-]+", source_main)
            if [token.casefold() for token in raw_tokens[:len(source_tokens)]] == [
                token.casefold() for token in source_tokens
            ]:
                raw_tokens = raw_tokens[len(source_tokens):]
            elif stem.casefold() == main_name.casefold():
                raw_tokens = []
            suffix = _ROLE_SUFFIX.get(role)
            if not raw_tokens and suffix:
                raw_tokens = [suffix]
            stem = "_".join([main_name] + raw_tokens)
        return item.get("name") or _safe_name(stem, self.naming["texture_prefix"])

    def _inspect(self, file_id, item, main_name, source_main):
        path = item["path"]
        mesh = item["mesh"]
        name = item.get("name") or _safe_name(main_name if mesh else path.stem, self.naming["mesh_prefix"] if mesh else self.naming["texture_prefix"])
        entry = {"id": file_id, "path": path, "name": name, "mesh": mesh}
        issues = []
        try:
            fingerprint = _source_identity(path)
            if fingerprint[2] == 0:
                raise ValueError("文件是空的。请重新导出后再选一次。")
            entry["fingerprint"] = fingerprint
            if mesh:
                if not _is_fbx(path):
                    issues.append(("header", "error", "无法识别 FBX 文件。请重新导出模型。", "remove_file", True))
                elif self.import_mode == "with_materials":
                    entry["slots"] = self._fbx_facts(path, fingerprint)
            elif path.suffix.lower() not in _TEXTURES:
                issues.append(("format", "error", "仅支持 FBX、PNG 和 TGA。", "remove_file", True))
            else:
                metadata = self._texture_facts(path, fingerprint)
                candidates = texture_usage_candidates(path.name, self.profile)
                role = item.get("role") or (candidates[0] if len(candidates) == 1 else "")
                name = self._texture_name(item, main_name, source_main, role)
                packed_rule = next((rule for rule in self.profile["texture_rules"] if rule["usage"] == "packed_arm"), {})
                declared = item.get("channels") or packed_rule.get("channels")
                prefix = self.naming["texture_prefix"]
                rule_name = ("T_" + name[len(prefix):]) if name.casefold().startswith(prefix.casefold()) else ""
                result = evaluate_texture(
                    metadata, role, self.policy, planned_name=rule_name or name, source_encoding=item.get("encoding", ""),
                    declared_channels=declared,
                )
                entry.update(result["planned"], name=name, role=role, metadata=metadata)
                for check in result["checks"]:
                    severity = check["status"]
                    if severity == "pass":
                        continue
                    rule_id = check["rule_id"]
                    action = {
                        "texture.usage": "set_role", "texture.name": "set_name",
                        "texture.channel_mapping": "confirm_channels",
                        "texture.source_encoding": "set_encoding",
                    }.get(rule_id, "")
                    if rule_id == "texture.bit_depth" and role in ("base_color", "emissive") and severity == "warning":
                        action = "set_encoding"
                    message = check["message"]
                    if check.get("next_action") and not action:
                        message += " " + check["next_action"]
                    issues.append((rule_id, severity, message, action, check["blocking"]))
        except FileNotFoundError:
            issues.append(("source", "error", "找不到该文件。请移除后重新选择。", "remove_file", True))
        except OSError:
            issues.append(("source", "error", "无法读取该文件。核对权限或重新选择。", "remove_file", True))
        except ValueError as exc:
            issues.append(("source", "error", str(exc), "remove_file", True))
        return entry, issues

    def _material_slots_view(self, slot_names, plan, main_name, source_main):
        groups = {}
        for entry in plan:
            role = entry.get("role")
            if not role:
                continue
            forced_slot = self.items.get(entry["id"], {}).get("slot", "")
            if forced_slot:
                key, label = f"@slot:{forced_slot}", f"{forced_slot}（已指认）"
            else:
                key, label = texture_set_names(
                    entry["path"].stem, source_main, self.policy["rules"][role]["suffixes"]
                )
            group = groups.setdefault(key or "@default", {"label": label, "entries": {}})
            group["entries"].setdefault(role, []).append(entry)

        choices = [{"value": key, "label": group["label"]} for key, group in groups.items()]
        matched = match_slot_groups(slot_names, groups, source_main, self.slot_overrides)
        rows = []
        for slot in slot_names:
            key, status = matched[slot]
            by_role = groups[key]["entries"] if key is not None else {}
            missing_roles = [
                USAGE_LABELS.get(role, role)
                for role in required_texture_usages()
                if len(by_role.get(role, ())) == 0
            ]
            if key is not None and any(len(by_role.get(role, ())) != 1 for role in required_texture_usages()):
                status = "incomplete"
            name = self.material_names.get(slot) or _safe_name(
                main_name + "_" + slot, self.naming["material_prefix"]
            )
            textures = [
                {"id": entry["id"], "name": entry["name"], "label": _CAPTIONS.get(role, USAGE_LABELS[role]),
                 "summary": self._chip(entry)}
                for role, entries in by_role.items() for entry in entries
            ]
            rows.append({
                "slot": slot, "name": name, "status": status, "group": key,
                "options": choices, "textures": textures, "missing_roles": missing_roles,
                "required_ids": {role: by_role[role][0]["id"] for role in required_texture_usages()}
                if status in {"matched", "manual"} else {},
            })
        return rows

    @staticmethod
    def _chip(entry):
        metadata = entry.get("metadata", {})
        bit_depth = metadata.get("bit_depth")
        values = [str(bit_depth) + "b"] if bit_depth else []
        if entry.get("srgb"):
            values.append("sRGB")
        return " · ".join(values)

    def refresh(self):
        plan, problems = [], []
        roles = [{"value": role, "label": label} for role, label in USAGE_LABELS.items() if role in self.policy["rules"]]
        main_name, source_main = self._name_context()

        def add(entry, issue, slot=""):
            key, severity, message, action, blocking = issue
            file_id = entry["id"]
            label = self.items[file_id]["path"].name
            problems.append({"id": file_id + key + slot, "file_id": file_id, "name": label, "slot": slot,
                             "severity": severity, "message": message, "action": action, "blocking": blocking,
                             "suggested_name": entry["name"][:61] + "_02",
                             "action_label": _channel_action(self._channels()) if action == "confirm_channels" else "",
                             "role_options": roles if action == "set_role" else []})

        files = []
        for file_id, item in self.items.items():
            if item["mesh"] and self.import_mode == "textures_only":
                files.append({"id": file_id, "name": item["path"].stem, "source_name": item["path"].name,
                              "included": False, "mesh": True})
                continue
            entry, issues = self._inspect(file_id, item, main_name, source_main)
            plan.append(entry)
            files.append({"id": file_id, "name": entry["name"], "source_name": item["path"].name,
                          "included": True, "mesh": entry["mesh"], "role": entry.get("role", ""),
                          "role_options": roles if not entry["mesh"] else [], "summary": self._chip(entry)})
            for issue in issues:
                add(entry, issue)
        meshes = [entry for entry in plan if entry["mesh"]]
        for entry in meshes[1:]:
            add(entry, ("mesh_count", "error", "一次导入一个静态模型。请移除这份 FBX。", "remove_file", True))

        slots, slot_status = [], "not_requested"
        if meshes and self.import_mode == "with_materials":
            slot_names = meshes[0].get("slots")
            if slot_names is None:
                slot_status = "pending"
                add(meshes[0], ("slot_scan", "info", "需要先读取 UE 的实际材质槽，再确认贴图映射。", "", False))
            elif not slot_names or any(not slot for slot in slot_names) or len({name.casefold() for name in slot_names}) != len(slot_names):
                slot_status = "invalid"
                add(meshes[0], ("slot_scan", "error", "模型没有可区分的材质槽。请修正槽位后重试，或关闭自动创建材质。", "", True))
            else:
                slot_status = "ready"
                slots = self._material_slots_view(slot_names, plan, main_name, source_main)
                for row in slots:
                    status, slot = row["status"], row["slot"]
                    message = {
                        "ambiguous": "多个贴图组可以对应这个槽，请选一组。",
                        "unmatched": "没有找到这个槽的贴图组，请手动指认。",
                        "incomplete": "这个槽需要一张底色、一张法线和一张打包贴图，请补齐缺项或移除重复贴图。",
                    }.get(status)
                    if message:
                        add(meshes[0], ("slot_match", "unknown", message, "set_slot_texture_set", True), slot)

        seen = set()
        for entry in plan:
            name = entry["name"].casefold()
            if name in seen:
                add(entry, ("duplicate", "error", "这批里有同名目标。请更改导入名称。", "set_name", True))
            seen.add(name)
        for row in slots:
            name = row["name"].casefold()
            if name in seen:
                add(meshes[0], ("duplicate", "error", "此材质实例名称与本批其他资产重名。",
                                "set_material_name", True), row["slot"])
            seen.add(name)

        target = ""
        empty_target_dir = False
        suggested_main = ""
        if plan:
            first = meshes[0] if meshes else plan[0]
            target = self.parent + "/" + main_name
            target_result = self.commit.check_target(target) if self.commit is not None else "unsupported"
            if target_result != "available":
                if target_result == "occupied":
                    empty_target_dir = self._is_empty_target_dir(target)
                    suggested_main = self._suggest_available_name(main_name)
                if empty_target_dir:
                    msg = f"目标目录 {target} 在磁盘上已存在空文件夹（安全原子写入要求目标目录尚不存在）。可一键清理空目录，或改选其他目录。"
                else:
                    msg = _MESSAGES.get(target_result, _MESSAGES["invalid"])
                add(first, ("target", "error", msg,
                            ("set_name" if self.legacy else "set_naming") if target_result == "occupied" else "", True))
                if target_result == "occupied":
                    problems[-1]["empty_target_dir"] = empty_target_dir
                    problems[-1]["suggested_main"] = suggested_main
                    problems[-1]["target_path"] = target
        sort_order = {"error": 0, "unknown": 1, "warning": 2, "info": 3}
        problems.sort(key=lambda issue: sort_order.get(issue["severity"], 3))

        self.plan = plan
        self.material_plan = slots
        can_import = bool(plan) and not any(issue["blocking"] for issue in problems)
        self.token = self._confirmation_signature(target) if can_import else ""
        groups = {}
        packed_count = 0
        for entry in plan:
            role, chip = entry.get("role"), self._chip(entry)
            if role and chip:
                groups.setdefault((role, chip), []).append(entry["name"])
            if role == "packed_arm":
                packed_count += 1
        display_groups = [
            {"label": _CAPTIONS.get(role, USAGE_LABELS[role]), "summary": summary,
             "items": [{"label": name} for name in names]} for (role, summary), names in groups.items()
        ]
        caption = "ARM" if "Painter" in self.profile["name"] else "ORM"
        self.view = {
            "status": "imported" if self.receipt else ("attention" if problems else "ready" if plan else "empty"),
            "message": self.message, "target": target, "target_parent": self.parent,
            "mesh_count": len(meshes), "texture_count": len(plan) - len(meshes),
            "mesh_summary": meshes[0]["name"] if meshes else "",
            "can_import": can_import and not self.receipt, "token": self.token,
            "receipt": self.receipt, "issues": problems, "groups": display_groups, "files": files,
            "preset": {"name": self.profile["name"], "color_16": self.policy["color_16"], "options": self.profiles},
            "naming": dict(self.naming, main_name=main_name),
            "import_mode": self.import_mode, "slot_status": slot_status,
            "material_slots": [{key: value for key, value in row.items() if key != "required_ids"} for row in slots],
            "packed_summary": f"{packed_count} 张 {caption} · " + _channel_summary(self._channels()) if packed_count else "",
            "ue_dirs": self._list_ue_dirs(),
            "content_browser_dir": self._current_content_browser_dir(),
            "empty_target_dir": empty_target_dir,
            "suggested_main": suggested_main,
            "mesh_options": dict(self.mesh_options),
            "mesh_option_groups": _DISK_MESH_OPTION_GROUPS,
        }

    def _confirmation_signature(self, target):
        files = [
            (str(entry["path"]), entry["name"], entry["fingerprint"], entry.get("role"),
             entry.get("source_encoding"), entry.get("channels"), entry.get("metadata"), entry.get("slots"))
            for entry in self.plan
        ]
        slots = [(row["slot"], row["name"], row["group"], row["required_ids"]) for row in self.material_plan]
        payload = json.dumps(
            [target, self.profile, self.policy["color_16"], self.naming, self.import_mode,
             self.mesh_options, files, slots],
            sort_keys=True, ensure_ascii=True,
        )
        return hashlib.sha256(payload.encode("ascii")).hexdigest()

    def _confirmed_indices(self, mesh, entry):
        actual = _slot_names(mesh)
        prepared = {row["slot"].casefold() for row in self.material_plan}
        indices = {name.casefold(): index for index, name in enumerate(actual)}
        if not prepared or indices.keys() != prepared or len(actual) != len(indices):
            self.observed_slots[entry["path"]] = (entry["fingerprint"], tuple(actual))
            raise _RecoverableImport("已读取模型的实际材质槽。请核对更新后的映射再导入。")
        return indices

    def _material_parent(self):
        ue = self.ue
        parent_path = self.profile.get("master_material", "")
        parent = ue.load_asset(parent_path) if parent_path else None
        if not isinstance(parent, ue.MaterialInterface):
            raise _RecoverableImport("当前工程无法读取这个预设的母材质。请核对 AssetForge 安装，或关闭自动创建材质。")
        editing = ue.MaterialEditingLibrary
        names = {str(name).casefold(): str(name) for name in editing.get_texture_parameter_names(parent)}
        supported = {rule["usage"]: rule["parameter"] for rule in self.profile["texture_rules"] if rule.get("parameter")}
        params = {}
        for usage in required_texture_usages():
            key = supported.get(usage, "")
            candidates = texture_parameter_names(self.profile, key)
            parameter = next((names[name.casefold()] for name in candidates if name.casefold() in names), "")
            if not parameter:
                raise _RecoverableImport("当前预设的母材质缺少「{}」贴图槽。请选择 PBR ORM 或 Painter ARM。".format(USAGE_LABELS[usage]))
            params[usage] = parameter
        return parent, params

    def _stage_material(self, target, row, context, imported, tracked):
        ue = self.ue
        editing = ue.MaterialEditingLibrary
        tools = ue.AssetToolsHelpers.get_asset_tools()
        parent, params = context
        name = row["name"]
        instance = tools.create_asset(name, target, ue.MaterialInstanceConstant, ue.MaterialInstanceConstantFactoryNew())
        if instance is not None:
            tracked.append(instance)
        if not isinstance(instance, ue.MaterialInstanceConstant) or instance.get_path_name() != f"{target}/{name}.{name}":
            raise _RecoverableImport(f"无法按确认的名称创建 {name}，本批已撤回。")
        editing.set_material_instance_parent(instance, parent)
        for role, file_id in row["required_ids"].items():
            editing.set_material_instance_texture_parameter_value(instance, params[role], imported[file_id])
        editing.update_material_instance(instance)
        if instance.get_editor_property("parent") != parent:
            raise _RecoverableImport(f"{name} 的母材质设置未生效，本批已撤回。")
        for role, file_id in row["required_ids"].items():
            actual = editing.get_material_instance_texture_parameter_value(instance, params[role])
            if actual != imported[file_id]:
                raise _RecoverableImport(f"{name} 的「{USAGE_LABELS[role]}」贴图未成功绑定，本批已撤回。")
        return instance

    def _confirm(self, token):
        if self.receipt:
            return
        self.refresh()
        if not token or token != self.token:
            self.message = "文件、目标或规范已变化。请核对最新预检。"
            return
        target = self.view["target"]
        self.busy = True
        started = time.perf_counter()
        published = False
        imported = {}
        bindings = []
        instances = []
        tracked = []
        attempted = []
        indices = None
        context = None
        try:
            ordered = sorted(self.plan, key=lambda entry: not entry["mesh"])
            count = len(ordered) + len(self.material_plan)
            with self.ue.ScopedSlowTask(count, "正在导入本批文件") as progress:
                progress.make_dialog(True)
                for entry in ordered:
                    if progress.should_cancel():
                        self.message = _MESSAGES["cancelled"]
                        return
                    progress.enter_progress_frame(1, entry["path"].name)
                    attempted.append(target + "/" + entry["name"])
                    asset = self._import_one(target, entry, tracked)
                    imported[entry["id"]] = asset
                    if entry["mesh"] and self.import_mode == "with_materials":
                        mesh = asset
                        indices = self._confirmed_indices(mesh, entry)
                        context = self._material_parent()
                for row in self.material_plan:
                    if progress.should_cancel():
                        self.message = _MESSAGES["cancelled"]
                        return
                    name, slot = row["name"], row["slot"]
                    progress.enter_progress_frame(1, name)
                    attempted.append(target + "/" + name)
                    instance = self._stage_material(target, row, context, imported, tracked)
                    instances.append(instance)
                    index = indices[slot.casefold()]
                    mesh.set_material(index, instance)
                    if mesh.get_material(index) != instance:
                        raise _RecoverableImport(f"「{slot}」的材质赋值未生效，本批已撤回。")
                    bindings.append({
                        "slot": slot, "material": instance.get_path_name(),
                        "textures": {role: imported[file_id].get_path_name() for role, file_id in row["required_ids"].items()},
                    })
                if progress.should_cancel():
                    self.message = _MESSAGES["cancelled"]
                    return
            if any(_source_identity(entry["path"]) != entry["fingerprint"] for entry in self.plan):
                self.message = "导入时源文件发生变化，本批已撤回。请重新检查。"
                return
            assets = [imported[entry["id"]] for entry in self.plan]
            status = self.commit.publish(target, assets + instances)
            published = status in ("published", "published_needs_refresh")
            if not published:
                self.message = _MESSAGES.get(status, "本批未写入项目。请核对目标后重试。")
                return
            assets, instances, bindings = self._organize_published_subfolders(target, assets, instances, bindings)
            self.receipt = self._receipt(assets, instances, bindings, time.perf_counter() - started, target)
            self.message = "本批已导入。打开资产质检核对 UE 中的资产。"
            if status == "published_needs_refresh":
                self.message = "文件已导入。请刷新内容浏览器，再打开资产质检。"
            _write_json(self._state_file("receipt"), self.receipt)
        except _RecoverableImport as exc:
            self.message = str(exc)
        except Exception:
            _LOG.exception("AssetForge local file import failed")
            self.message = ("资产已保存。可以在内容浏览器中选择本批资产并打开批审。" if published
                            else "导入未完成。请检查源文件和目标目录后重试。")
        finally:
            try:
                if not published:
                    if not self.commit.discard(target, tracked, attempted):
                        self.message += " 无法核实本批是否已清理，请在内容浏览器中检查该目标。"
                    self.refresh()
            except Exception:
                _LOG.exception("AssetForge could not verify the local import rollback")
                self.message += " 未能核实本批清理结果。"
            finally:
                self.busy = False

    def _organize_published_subfolders(self, target, assets, instances, bindings):
        """Move published textures to Target/Textures and materials to Target/Materials (matching DCC import)."""
        has_mesh = any(entry["mesh"] for entry in self.plan)
        if not has_mesh:
            return assets, instances, bindings
        lib = getattr(self.ue, "EditorAssetLibrary", None)
        if lib is None or not all(
            callable(getattr(lib, name, None))
            for name in ("make_directory", "rename_asset", "save_asset", "delete_asset")
        ):
            return assets, instances, bindings

        tex_entries = [(idx, entry, asset) for idx, (entry, asset) in enumerate(zip(self.plan, assets)) if not entry["mesh"]]
        mesh_pkgs = [asset.get_path_name().split(".", 1)[0] for entry, asset in zip(self.plan, assets) if entry["mesh"]]
        moved_old_pkgs = []
        moved_new_pkgs = []
        path_remap = {}
        new_assets = list(assets)
        new_instances = list(instances)

        try:
            if tex_entries:
                tex_dir = f"{target}/Textures"
                lib.make_directory(tex_dir)
                for idx, entry, asset in tex_entries:
                    old_obj = asset.get_path_name()
                    old_pkg = old_obj.split(".", 1)[0]
                    name = entry["name"]
                    new_pkg = f"{tex_dir}/{name}"
                    if lib.rename_asset(old_pkg, new_pkg):
                        moved_old_pkgs.append(old_pkg)
                        moved_new_pkgs.append(new_pkg)
                        new_obj = f"{new_pkg}.{name}"
                        path_remap[old_obj] = new_obj
                        reloaded = lib.load_asset(new_pkg) if callable(getattr(lib, "load_asset", None)) else None
                        if reloaded is not None:
                            new_assets[idx] = reloaded

            if instances:
                mat_dir = f"{target}/Materials"
                lib.make_directory(mat_dir)
                for idx, instance in enumerate(instances):
                    old_obj = instance.get_path_name()
                    old_pkg = old_obj.split(".", 1)[0]
                    name = old_pkg.rsplit("/", 1)[-1]
                    new_pkg = f"{mat_dir}/{name}"
                    if lib.rename_asset(old_pkg, new_pkg):
                        moved_old_pkgs.append(old_pkg)
                        moved_new_pkgs.append(new_pkg)
                        new_obj = f"{new_pkg}.{name}"
                        path_remap[old_obj] = new_obj
                        reloaded = lib.load_asset(new_pkg) if callable(getattr(lib, "load_asset", None)) else None
                        if reloaded is not None:
                            new_instances[idx] = reloaded

            # Re-save all referencers (StaticMesh + moved MIs + moved Textures) so references bypass redirectors
            for pkg in mesh_pkgs + moved_new_pkgs:
                lib.save_asset(pkg, only_if_is_dirty=False)

            # Remove zero-reference UObjectRedirectors left at the old flat paths
            find_data = getattr(lib, "find_asset_data", None)
            for old_pkg in moved_old_pkgs:
                should_delete = True
                if callable(find_data):
                    try:
                        data = find_data(old_pkg)
                        if data is None or (callable(getattr(data, "is_valid", None)) and not data.is_valid()):
                            should_delete = False
                        elif callable(getattr(data, "is_redirector", None)) and not data.is_redirector():
                            should_delete = False
                    except Exception:
                        pass
                if should_delete:
                    try:
                        lib.delete_asset(old_pkg)
                    except Exception:
                        _LOG.warning("AssetForge could not remove redirector at %s", old_pkg)

            helpers = getattr(self.ue, "AssetRegistryHelpers", None)
            if helpers is not None and callable(getattr(helpers, "get_asset_registry", None)):
                try:
                    registry = helpers.get_asset_registry()
                    if registry is not None and callable(getattr(registry, "scan_paths_synchronous", None)):
                        registry.scan_paths_synchronous([target], True)
                except Exception:
                    pass
        except Exception:
            _LOG.exception("AssetForge could not organize disk import into Materials/Textures subfolders")
            return assets, instances, bindings

        updated_bindings = []
        for row in bindings:
            updated_bindings.append({
                "slot": row["slot"],
                "material": path_remap.get(row["material"], row["material"]),
                "textures": {
                    role: path_remap.get(obj_path, obj_path)
                    for role, obj_path in (row.get("textures") or {}).items()
                },
            })
        return new_assets, new_instances, updated_bindings

    def _import_one(self, target, entry, tracked):
        ue = self.ue
        name = entry["name"]
        source = str(entry["path"])
        if entry["mesh"]:
            importer = UnrealStaticMeshFbxImporter(ue)
            opts = dict(self.mesh_options)
            mesh_policy = {
                "nanite_policy": "enable" if opts.get("build_nanite") else "disable",
                "import_lod_policy": "import_existing" if opts.get("import_mesh_lods", True) else "ignore_lods",
                "lod_group": opts.get("static_mesh_lod_group", "project_default"),
                "build_reversed_index_buffer": "enable" if opts.get("build_reversed_index_buffer") else "disable",
            }
            preset = dict(opts, import_materials=False, import_textures=False,
                          fbx_import_materials=False, fbx_import_textures=False)
            task = importer.build_task(
                {"fbx_path": source, "asset_name": name, "target_path": target,
                 "static_mesh_import_policy": mesh_policy},
                preset,
                save=False,
            )
            options = task.get_editor_property("options")
            options.set_editor_property("import_materials", False)
            options.set_editor_property("import_textures", False)
            options.set_editor_property("import_as_skeletal", False)
            options.get_editor_property("static_mesh_import_data").set_editor_property(
                "combine_meshes", bool(opts.get("combine_meshes", True))
            )
            task.set_editor_property("factory", ue.FbxFactory())
            expected_type = ue.StaticMesh
        else:
            importer = UnrealTextureImporter(ue)
            task = importer.build_task(
                dict(entry, source_path=source, target_dir=target, asset_name=name),
                replace_existing=False, save=False,
            )
            task.set_editor_property("factory", ue.TextureFactory())
            expected_type = ue.Texture2D
        task.set_editor_property("save", False)
        task.set_editor_property("replace_existing", False)
        task.set_editor_property("automated", True)
        try:
            ue.AssetToolsHelpers.get_asset_tools().import_asset_tasks([task])
        finally:
            objects = task.get_objects()
            tracked.extend(obj for obj in objects if obj is not None)
        expected = "{0}/{1}.{1}".format(target, name)
        if len(objects) != 1 or not isinstance(objects[0], expected_type) or objects[0].get_path_name() != expected:
            raise RuntimeError("The imported object did not match the confirmed asset.")
        asset = objects[0]
        if not entry["mesh"]:
            self._configure_texture(asset, entry, importer)
        return asset

    def _configure_texture(self, asset, entry, importer):
        compression = importer._compression_value(entry["compression"])
        asset.set_editor_property("compression_settings", compression)
        if entry.get("source_encoding"):
            color = asset.get_editor_property("source_color_settings")
            enum = self.ue.TextureSourceEncoding
            value = enum.TSE_S_RGB if entry["source_encoding"] == "srgb" else enum.TSE_LINEAR
            color.set_editor_property("encoding_override", value)
            asset.set_editor_property("source_color_settings", color)
        asset.set_editor_property("srgb", entry["srgb"])
        if (asset.get_editor_property("srgb") != entry["srgb"]
                or asset.get_editor_property("compression_settings") != compression):
            raise RuntimeError("UE changed the confirmed texture import settings.")

    def _receipt(self, assets, instances, bindings, elapsed, target):
        meshes, textures, roles, texture_facts = [], [], {}, {}
        for asset, entry in zip(assets, self.plan):
            object_path = asset.get_path_name()
            package = object_path.split(".", 1)[0]
            if entry["mesh"]:
                meshes.append(object_path)
            else:
                textures.append(object_path)
                roles[package] = entry["role"]
                texture_facts[package] = {
                    "source_encoding": entry.get("source_encoding", ""), "channels": entry.get("channels"),
                }
        material_paths = [instance.get_path_name() for instance in instances]
        return {
            "receipt": str(uuid.uuid4()), "meshes": meshes, "textures": textures, "source": "disk",
            "target": target, "elapsed_seconds": round(elapsed, 2),
            "mesh_count": len(meshes), "texture_count": len(textures), "material_count": len(material_paths),
            "material_instances": material_paths, "slots": bindings,
            "lookdev_asset_path": meshes[0] if meshes else "",
            "policy": {"material_profile": self.profile["name"], "material_profile_snapshot": self.profile,
                       "texture_roles": roles, "texture_source_contracts": texture_facts,
                       "texture_color_16": self.policy["color_16"], "texture_name_prefix": self.naming["texture_prefix"]},
        }

    def _receipt_live_status(self, receipt):
        """Check whether assets referenced by a saved receipt still exist in UE."""
        lib = getattr(self.ue, "EditorAssetLibrary", None)
        checker = getattr(lib, "does_asset_exist", None) if lib is not None else None
        if not callable(checker):
            return None
        meshes = list(receipt.get("meshes") or [])
        mats = list(receipt.get("material_instances") or [])
        texs = list(receipt.get("textures") or [])
        all_paths = meshes + mats + texs
        if not all_paths:
            return None
        existing = 0
        missing_paths = []
        mesh_exists = False
        try:
            for obj_path in all_paths:
                pkg = str(obj_path).split(".", 1)[0]
                if checker(pkg) or checker(str(obj_path)):
                    existing += 1
                    if obj_path in meshes:
                        mesh_exists = True
                else:
                    missing_paths.append(str(obj_path))
        except Exception:
            return None
        return {
            "total": len(all_paths),
            "existing": existing,
            "missing": len(missing_paths),
            "missing_paths": missing_paths,
            "mesh_exists": mesh_exists if meshes else True,
            "stale": existing < len(all_paths),
        }

    def payload(self):
        if self.receipt:
            live = self._receipt_live_status(self.receipt)
            if live is not None and live["total"] > 0 and live["existing"] == 0:
                self.receipt = None
                (self._state_file("receipt")).unlink(missing_ok=True)
                self.items.clear()
                self.facts.clear()
                self.observed_slots.clear()
                self.slot_overrides.clear()
                self.material_names.clear()
                self.naming = dict(self.naming, main_name="")
                self.message = "上次导入的资产已从 UE 工程中移除，已自动重置为新的导入页面。"
                self.refresh()
                return dict(self.view, message=self.message, busy=self.busy)
            result = dict(self.view, message=self.message, busy=self.busy)
            result.update(
                status="imported", can_import=False, receipt=self.receipt, target=self.receipt["target"],
                mesh_count=len(self.receipt["meshes"]), texture_count=len(self.receipt["textures"]),
                material_count=len(self.receipt.get("material_instances", ())),
            )
            if live is not None:
                result["receipt_live"] = live
            return result
        return dict(self.view, message=self.message, busy=self.busy)


_session = None
_web_session = None


def _dispatch_session(session, action, argument):
    if action != "open" and not session.busy:
        session.message = ""
    try:
        data = json.loads(argument or "{}")
        if not isinstance(data, dict):
            raise ValueError("请重新打开工作台。")
        session.act(action, data)
    except (OSError, ValueError) as exc:
        _LOG.warning("AssetForge local-file action could not complete: %s", action)
        session.message = str(exc) if isinstance(exc, ValueError) else "操作未完成。请检查项目写入权限。"
    return json.dumps(session.payload(), ensure_ascii=True, separators=(",", ":"))


def slate_dispatch(action, argument):
    global _session
    if _session is None:
        _session = DiskImportWorkbench(get_unreal(), default_import_mode="without_materials")
    return _dispatch_session(_session, action, argument)


def web_dispatch(action, argument, unreal_module=None):
    global _web_session
    if _web_session is None:
        _web_session = DiskImportWorkbench(unreal_module or get_unreal(), state_suffix="_web")
    return _dispatch_session(_web_session, action, argument)
