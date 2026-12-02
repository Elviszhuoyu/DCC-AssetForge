"""Workstation actions for the package gate and review pages."""

import json
import os
import shutil
import subprocess
from datetime import datetime
from pathlib import Path

from asset_forge.shared.report_schema import read_report
from asset_forge.unreal import editor_menu, lookdev_bridge, review_annotations
from asset_forge.unreal.editor_widget_model import DCC_PACKAGE_ROOT_NAME, build_package_summary, discover_package_history
from asset_forge.unreal.review_editor import history_directory
from asset_forge.unreal.review_workbench import ReviewWorkbench
from asset_forge.unreal.web_workbench_files import select_folder


_GATE_OPERATIONS = {
    "check": editor_menu.workbench_check_package,
    "dry_run": editor_menu.workbench_dry_run_package,
    "prepare": editor_menu.workbench_prepare_package,
}
_REVIEW_ACTIONS = frozenset((
    "open", "history", "batch", "scan", "folders", "select", "report", "open_report", "recheck", "locate",
    "open_issue", "preview", "apply", "cancel", "rules_platform", "rules_profile", "rules_triangles",
    "rules_material_slots", "rules_batch_budget",
)) | review_annotations.ACTIONS

_GATE_GROUPS = (
    ("材质与贴图", (
        ("import_materials", "导入材质实例", True), ("import_textures", "导入贴图", True),
    )),
    ("网格", (
        ("combine_meshes", "合并网格", False), ("import_mesh_lods", "导入 LOD", True),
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


def _bounded(value, minimum, maximum):
    if type(value) not in (int, float) or not minimum <= value <= maximum:
        raise ValueError("导入数值超出范围，请检查相关选项。")
    return value


def _gate_options(values):
    if not isinstance(values, dict):
        raise ValueError("未能读取导入选项，请重新设置。")
    options = {"import_mesh": True, "fbx_import_materials": False, "fbx_import_textures": False}
    for _, fields in _GATE_GROUPS:
        for key, label, default, *constraint in fields:
            value = values.get(key, default)
            if type(default) is bool:
                if type(value) is not bool:
                    raise ValueError("请重新设置「{}」。".format(label))
            elif isinstance(default, str):
                if not isinstance(value, str) or value not in constraint[0]:
                    raise ValueError("请重新选择「{}」。".format(label))
            elif isinstance(default, tuple):
                if not isinstance(value, (list, tuple)) or len(value) != len(default):
                    raise ValueError("请填写「{}」的各个分量。".format(label))
                value = [_bounded(number, *constraint) for number in value]
            else:
                value = _bounded(value, *constraint)
            options[key] = value
    if options["vertex_color_import_option"] != "override":
        options.pop("vertex_override_color")
    return options


def _export_sources(ue):
    reports = []
    roots = [Path.home() / "Documents" / "AssetForge" / "Exports",
             Path.home() / "AssetForge" / "Exports"]
    if os.environ.get("ASSET_FORGE_EXPORT_ROOT"):
        roots.append(Path(os.environ["ASSET_FORGE_EXPORT_ROOT"]))
    if os.environ.get("ASSET_FORGE_PACKAGE_ROOT"):
        roots.append(Path(os.environ["ASSET_FORGE_PACKAGE_ROOT"]))
    paths = getattr(ue, "Paths", None)
    if paths is not None:
        reports.append(Path(paths.convert_relative_path_to_full(paths.project_dir())) / "AssetForgeReports")
        roots.append(Path(paths.convert_relative_path_to_full(paths.project_saved_dir())) / "AssetForge" / "Exports")
    metadata = editor_menu._read_install_metadata()
    for directory in (os.environ.get("ASSET_FORGE_REPO_ROOT"), os.environ.get("ASSET_FORGE_SOURCE_ROOT"),
                      metadata.get("source_repo_root")):
        if directory:
            reports.append(Path(directory) / "AssetForgeReports")
    roots.extend(report / DCC_PACKAGE_ROOT_NAME for report in reports)
    return [str(root) for root in dict.fromkeys(roots) if root.is_dir()], reports, metadata


def _known_packages(ue, manual, manual_only):
    if manual_only:
        if not manual:
            return []
        report = discover_package_history([manual], "", "", limit=0, latest_blender_log_path="")
        return report["packages"]
    roots, reports, metadata = _export_sources(ue)
    if manual:
        roots.append(manual)
    history = discover_package_history(roots, limit=0)
    packages = {os.path.normcase(row["package_dir"]): row for row in history["packages"]}
    for report in reports:
        logs = report / "logs"
        for row in discover_package_history(
            [], str(logs / "latest_maya.log"), str(logs / "latest_unreal.log"), limit=0,
            latest_blender_log_path=str(logs / "latest_blender.log"),
        )["packages"]:
            packages.setdefault(os.path.normcase(row["package_dir"]), row)
    latest_maya = metadata.get("source_latest_maya_log")
    if latest_maya:
        rows = discover_package_history([], latest_maya, "", limit=0, latest_blender_log_path="")["packages"]
        for row in rows:
            packages.setdefault(os.path.normcase(row["package_dir"]), row)
    return list(packages.values())


def _reveal(path):
    if not path or not Path(path).is_file():
        raise ValueError("这个报告已移动，请刷新包体列表。")
    explorer = Path(os.environ.get("WINDIR", "C:/Windows")) / "explorer.exe"
    subprocess.Popen([str(explorer), "/select," + str(Path(path))], close_fds=True)


def _open_directory(path):
    if not path or not Path(path).is_dir():
        raise ValueError("目录不存在或已移动，请刷新后重试。")
    explorer = Path(os.environ.get("WINDIR", "C:/Windows")) / "explorer.exe"
    subprocess.Popen([str(explorer), str(Path(path))], close_fds=True)


def _package_sort_ts(row):
    for key in ("export_time", "history_timestamp"):
        raw = str(row.get(key) or "").strip()
        if not raw:
            continue
        cleaned = raw.replace("T", " ").replace("Z", "")
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y/%m/%d %H:%M:%S", "%Y/%m/%d %H:%M"):
            try:
                return int(datetime.strptime(cleaned[:19], fmt).timestamp())
            except ValueError:
                pass
    pkg_dir = row.get("package_dir") or ""
    if pkg_dir and Path(pkg_dir).exists():
        try:
            return int(Path(pkg_dir).stat().st_mtime)
        except OSError:
            pass
    return 0


def _package_time_text(row):
    for key in ("export_time", "history_timestamp"):
        raw = str(row.get(key) or "").strip()
        if raw and raw != "使用文件修改时间":
            return raw.replace("T", " ").replace("Z", "")[:16]
    pkg_dir = row.get("package_dir") or ""
    if pkg_dir and Path(pkg_dir).exists():
        try:
            return datetime.fromtimestamp(Path(pkg_dir).stat().st_mtime).strftime("%Y-%m-%d %H:%M")
        except OSError:
            pass
    return ""


class _GatePage:
    def __init__(self, ue):
        self.ue = ue
        self.loaded = False
        self.manual_root = ""
        self.manual_only = False
        self.packages = {}
        self.selected = ""
        self.report = {}
        self.options = _gate_options({})
        self.confirmation = {}
        self.result = {}
        self.receipt = {}
        self.message = ""
        self.refreshed_at = ""
        self.debug_path = ""
        self.hidden = self._load_hidden()

    def _hidden_file(self):
        paths = getattr(self.ue, "Paths", None)
        if paths is None:
            return None
        try:
            saved = Path(paths.convert_relative_path_to_full(paths.project_saved_dir())).resolve()
            return saved / "AssetForge" / "gate_hidden_packages.json"
        except Exception:
            return None

    def _load_hidden(self):
        path = self._hidden_file()
        if path is None or not path.is_file():
            return set()
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, list):
                return {os.path.normcase(str(item)) for item in data if isinstance(item, str) and item}
        except (OSError, ValueError):
            pass
        return set()

    def _save_hidden(self):
        path = self._hidden_file()
        if path is None:
            return
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(sorted(self.hidden), ensure_ascii=False, indent=2), encoding="utf-8")
        except OSError:
            pass

    def _refresh(self):
        packages = _known_packages(self.ue, self.manual_root, self.manual_only)
        self.packages = {
            row["package_dir"]: row for row in packages
            if row.get("manifest_path") and os.path.normcase(row["package_dir"]) not in self.hidden
        }
        if self.selected and self.selected not in self.packages:
            self._select("")
        self.loaded = True
        self.refreshed_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    def _select(self, package):
        self.selected = package
        self.report = {}
        self.confirmation = {}
        self.result = {}
        self.receipt = {}
        if package:
            self._read_report()

    def _read_report(self, path=None):
        result = editor_menu.workbench_read_reports(self.selected, report_path=path, unreal_module=self.ue)
        self.report = result
        self.receipt = result.get("handoff_receipt", {})
        report_path = result.get("report_path")
        if report_path and Path(report_path).is_file():
            historical = read_report(report_path)
            self.packages[self.selected] = build_package_summary(self.selected, historical)

    def _run(self, action, args):
        if not self.selected:
            raise ValueError("请先选择一个 AssetForge 包体。")
        if action == "apply":
            token = self.confirmation.get("token", "")
            if not token:
                raise ValueError("请先重新核对本次写入内容。")
            self.confirmation = {}
            result = editor_menu.workbench_apply_package(self.selected, self.options, confirmation_token=token,
                                                          unreal_module=self.ue)
        else:
            self.confirmation = {}
            self.options = _gate_options(args.get("options", {}))
            result = _GATE_OPERATIONS[action](self.selected, self.options, unreal_module=self.ue)
        self.result = result
        self.report = result
        self.receipt = result.get("handoff_receipt", {})
        self.confirmation = result.get("confirmation", {})
        self.packages[self.selected] = build_package_summary(self.selected, result)
        self.message = result.get("message", "")

    def _export_debug(self):
        paths = self.ue.Paths
        saved = Path(paths.convert_relative_path_to_full(paths.project_saved_dir())).resolve()
        directory = (saved / "AssetForge" / "GateDebug").resolve()
        if not directory.is_relative_to(saved):
            raise ValueError("排查记录目录超出工程保存位置。")
        directory.mkdir(parents=True, exist_ok=True)
        now = datetime.now()
        destination = directory / ("AssetForgeGateDebug_" + now.strftime("%Y%m%d_%H%M%S_%f") + ".txt")
        package = self.packages.get(self.selected, {})
        entries = (
            ("生成时间", now.isoformat(sep=" ", timespec="seconds")), ("最近刷新", self.refreshed_at),
            ("包体数量", len(self.packages)), ("仅查看选中目录", "是" if self.manual_only else "否"),
            ("包体目录", self.selected), ("来源", package.get("source_dcc_label")),
            ("目标目录", package.get("target_path")), ("项目预设", package.get("project_preset_name")),
            ("材质规则", package.get("profile_name")), ("清单文件", package.get("manifest_path")),
            ("报告路径", package.get("report_path")), ("下一步", package.get("next_action")),
            ("提醒", "\n".join(self.report.get("operator_warnings", []))),
            ("阻断", "\n".join(self.report.get("operator_errors", []))),
        )
        with destination.open("x", encoding="utf-8") as stream:
            stream.write("DCC AssetForge · 包体导入排查快照\n\n")
            stream.writelines("{}：{}\n".format(title, value) for title, value in entries if value is not None)
        self.debug_path = str(destination)
        self.message = "已导出排查快照。"

    def act(self, action, args, session):
        self.message = ""
        if action == "open":
            if not self.loaded:
                self._refresh()
        elif action == "refresh":
            self._refresh()
            if self.selected and not self.confirmation:
                self._read_report()
        elif action == "pick":
            directory = select_folder(self.manual_root)
            if directory:
                self.manual_root = directory
                self._refresh()
        elif action == "manual_only":
            self.manual_only = args.get("enabled") is True
            self._refresh()
        elif action == "clear":
            self.packages.clear()
            self._select("")
        elif action == "dismiss_receipt":
            self.receipt = {}
            self.message = "已收起导入完成提示。"
        elif action == "remove_packages":
            targets = args.get("packages") or []
            if not isinstance(targets, list) or not targets:
                raise ValueError("请先选择要从列表移除的包体。")
            removed = 0
            for pkg_dir in targets:
                if isinstance(pkg_dir, str) and pkg_dir in self.packages:
                    self.hidden.add(os.path.normcase(pkg_dir))
                    del self.packages[pkg_dir]
                    removed += 1
            if not removed:
                raise ValueError("所选包体已不在列表中。")
            self._save_hidden()
            if self.selected not in self.packages:
                self._select(next(iter(self.packages), ""))
            self.message = f"已从列表移除 {removed} 个包体（本地磁盘文件已保留，可随时恢复显示）。"
        elif action == "delete_packages":
            targets = args.get("packages") or []
            if not isinstance(targets, list) or not targets:
                raise ValueError("请先选择要彻底删除的本地包体。")
            deleted = 0
            for pkg_dir in targets:
                if not isinstance(pkg_dir, str) or pkg_dir not in self.packages:
                    continue
                folder = Path(pkg_dir).resolve()
                if not folder.is_dir() or not (folder / "manifest.json").is_file():
                    raise ValueError(f"安全拦截：目录 {folder.name} 不含 manifest.json，拒绝删除。")
                shutil.rmtree(folder)
                self.hidden.discard(os.path.normcase(pkg_dir))
                del self.packages[pkg_dir]
                deleted += 1
            if not deleted:
                raise ValueError("未找到可删除的导出包体，请刷新列表。")
            self._save_hidden()
            if self.selected not in self.packages:
                self._select(next(iter(self.packages), ""))
            self.message = f"已彻底删除 {deleted} 个本地导出包体目录。"
        elif action == "restore_hidden":
            count = len(self.hidden)
            self.hidden.clear()
            self._save_hidden()
            self._refresh()
            self.message = f"已恢复 {count} 个此前隐藏的包体。" if count else "当前没有已隐藏的包体。"
        elif action == "select":
            package = args.get("package", "")
            if not isinstance(package, str) or package not in self.packages:
                raise ValueError("包体列表已更新，请刷新后重新选择。")
            self._select(package)
        elif action in _GATE_OPERATIONS or action == "apply":
            self._run(action, args)
        elif action == "cancel":
            self.confirmation = {}
            self.message = "已取消写入。可以继续调整导入选项。"
        elif action == "export_debug":
            self._export_debug()
        elif action == "reveal_debug":
            _reveal(self.debug_path)
        elif action == "open_dir":
            if not self.selected:
                raise ValueError("请先选择一个包体。")
            _open_directory(self.packages[self.selected].get("package_dir", ""))
            self.message = "已在文件资源管理器中打开包体目录。"
        elif action == "report":
            if self.selected:
                package = self.packages[self.selected]
                path = args.get("path") or self.report.get("report_path") or package.get("report_path")
                known = {row.get("report_path") for row in package.get("recent_reports", [])}
                known.update((self.report.get("report_path"), package.get("report_path")))
                if not isinstance(path, str) or path not in known:
                    raise ValueError("请先选择这份包体的检查报告。")
                _reveal(path)
        elif action in ("open_review", "open_mesh"):
            if not self.selected:
                raise ValueError("请先选择已导入的包体。")
            self._read_report()
            if not self.receipt:
                raise ValueError("无法核实这次导入记录，请在入库批审中手动选择资产。")
            if action == "open_review":
                return session.open_review(self.receipt)
            mesh = self.ue.EditorAssetLibrary.load_asset(self.receipt["meshes"][0])
            editor = self.ue.get_editor_subsystem(self.ue.AssetEditorSubsystem)
            if mesh is None or editor is None or not editor.open_editor_for_assets([mesh]):
                raise ValueError("无法打开这次导入的静态网格，请在内容浏览器中核对。")
            self.message = "已打开本次导入的静态网格。"
        else:
            raise ValueError("无法识别的包体操作。")
        return {}

    def view(self):
        package = self.packages.get(self.selected, {})
        receipt = self.receipt
        result = self.result
        items = []
        for row in self.packages.values():
            entry = {
                key: row.get(key)
                for key in (
                    "package_dir", "package_name", "asset_name", "source_dcc", "source_dcc_label",
                    "target_path", "profile_name", "risk_status", "export_time", "export_time_label",
                    "last_import_status", "last_import_status_code", "mesh_count", "material_count",
                    "texture_count", "package_version_label",
                )
            }
            entry["display_time"] = _package_time_text(row)
            entry["sort_ts"] = _package_sort_ts(row)
            items.append(entry)
        items.sort(key=lambda item: (-item["sort_ts"], str(item.get("asset_name") or "").casefold()))
        selected_copy = dict(package)
        if selected_copy:
            selected_copy["display_time"] = _package_time_text(selected_copy)
        return {
            "packages": items,
            "selected": selected_copy, "manual_root": self.manual_root, "manual_only": self.manual_only,
            "message": self.message, "warnings": self.report.get("operator_warnings", []),
            "errors": self.report.get("operator_errors", []), "option_groups": _GATE_GROUPS, "options": self.options,
            "confirmation": {key: value for key, value in self.confirmation.items() if key != "token"},
            "can_prepare": bool(package and (result.get("can_import") if result else package.get("can_accept"))),
            "can_review": bool(receipt), "receipt": {key: receipt[key] for key in ("target_path", "result_counts", "meshes")
                                                     if key in receipt},
            "receipt_time_ms": result.get("timings_ms", {}).get("total"),
            "report_path": self.report.get("report_path", "") if package.get("can_open_report") else "",
            "refreshed_at": self.refreshed_at, "debug_ready": bool(self.debug_path),
            "hidden_count": len(self.hidden),
        }


class _LibrarySession:
    def __init__(self, ue):
        self.ue = ue
        self.gate = _GatePage(ue)
        self.review = None
        self.lookdev_result = {}

    def _review(self):
        if self.review is None:
            self.review = ReviewWorkbench(self.ue, history_directory(self.ue))
            self.review.act("open")
        return self.review

    def open_review(self, receipt):
        review = self._review()
        review.act("imported", json.dumps(receipt))
        return {"review": self._review_view(review), "mode": "review"}

    def _review_view(self, review):
        view = review.view()
        result = self.lookdev_result
        if view.get("lookdev") and result.get("asset_path") == view.get("path"):
            view["lookdev_result"] = result
        # Gently attach known source_dcc from loaded Gate packages (never fabricated)
        known_dcc_by_target = {}
        for pkg in self.gate.packages.values():
            target = str(pkg.get("target_path") or "").rstrip("/").casefold()
            dcc = str(pkg.get("source_dcc") or pkg.get("source_dcc_label") or "").strip().lower()
            if target and dcc:
                known_dcc_by_target.setdefault(target, dcc)
        if known_dcc_by_target:
            for item in view.get("assets") or []:
                asset_path = str(item.get("path") or "").casefold()
                for target, dcc in known_dcc_by_target.items():
                    if asset_path.startswith(target + "/"):
                        item["source_dcc"] = dcc
                        break
            sel_path = str(view.get("path") or "").casefold()
            for target, dcc in known_dcc_by_target.items():
                if sel_path.startswith(target + "/"):
                    view["source_dcc"] = dcc
                    break
        return view

    def review_action(self, action, args):
        review = self._review()
        if action in ("lookdev", "lookdev_status", "lookdev_retry"):
            selected = review.view()
            path = selected.get("path")
            if not path or not selected.get("lookdev"):
                raise ValueError("请先选择要送入标准棚的静态网格。")
            if action == "lookdev":
                self.lookdev_result = dict(lookdev_bridge.send(self.ue, path), asset_path=path)
            elif action == "lookdev_status":
                status = getattr(lookdev_bridge, "get_status", None)
                if status is not None:
                    self.lookdev_result = dict(status(self.ue, path), asset_path=path)
            else:
                retry = getattr(lookdev_bridge, "retry_panel", None)
                if retry is not None:
                    self.lookdev_result = dict(retry(self.ue, path), asset_path=path)
        elif action == "delete_batches":
            batch_ids = args.get("batch_ids") or []
            review.delete_batches(batch_ids)
            self.lookdev_result = {}
        elif action == "open_dir":
            selected = review.view()
            source_dir = selected.get("source_dir") or ""
            if not source_dir:
                raise ValueError("当前资产暂无可打开的本地目录。")
            _open_directory(source_dir)
            review.message = "已在文件资源管理器中打开本地资产目录。"
        elif action == "locate_asset":
            path = review.selected
            if not path:
                raise ValueError("请先选择要定位的资产。")
            name = path.rsplit("/", 1)[-1]
            object_path = path if "." in name else path + "." + name
            if not self.ue.EditorAssetLibrary.does_asset_exist(object_path):
                raise ValueError("找不到此资产，请复验当前批次。")
            self.ue.EditorAssetLibrary.sync_browser_to_objects([object_path])
            review.message = "已在内容浏览器中定位。"
        elif action in _REVIEW_ACTIONS:
            argument = args.get("argument", "")
            if isinstance(argument, dict) and (action in review_annotations.ACTIONS or action == "rules_batch_budget"):
                argument = json.dumps(argument)
            if not isinstance(argument, str):
                raise ValueError("请重新选择要查看的批审内容。")
            if action != "open":
                review.act(action, argument)
        else:
            raise ValueError("无法识别的批审操作。")
        return {"review": self._review_view(review)}


_session = None


def _library(ue):
    global _session
    if _session is None or _session.ue is not ue:
        _session = _LibrarySession(ue)
    return _session


def dispatch(action, params, ue):
    """Dispatch only named workbench actions on Unreal's editor thread."""
    session = _library(ue)
    page, _, operation = action.partition(".")
    args = params or {}
    if not isinstance(args, dict):
        raise ValueError("工作台操作参数无效。")
    if page == "gate":
        try:
            result = session.gate.act(operation, args, session)
        except (OSError, RuntimeError, ValueError) as error:
            result = {"message": str(error)}
        return dict(result, gate=session.gate.view())
    if page == "review":
        try:
            return session.review_action(operation, args)
        except (OSError, RuntimeError, ValueError) as error:
            return {"review": session._review_view(session._review()), "message": str(error)}
    raise ValueError("无法识别的工作台操作。")


def open_review_from_receipt(receipt, ue):
    """Hand off a receipt already validated by an importer on the editor thread."""
    return _library(ue).open_review(receipt)
