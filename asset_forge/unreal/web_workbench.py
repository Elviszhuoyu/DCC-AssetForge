"""Actions shared by the docked AssetForge page and Unreal Editor."""
import json
import os
from pathlib import Path
import re
import subprocess

from asset_forge import __version__
from asset_forge.unreal.disk_import_workbench import web_dispatch
from asset_forge.unreal.unreal_bridge import get_unreal
from asset_forge.unreal.web_workbench_files import (
    scan_folder, select_files, select_folder, select_texture_files,
)


_VIEWS = {"gate", "disk", "review"}
_active_view = "gate"
_last_browse_dir = ""
_DISK_ACTIONS = {
    "confirm_channels", "create_ue_subdir", "import", "remove_empty_target",
    "remove_file", "reset_mesh_options", "set_encoding", "set_import_mode",
    "set_material_name", "set_mesh_options", "set_name", "set_naming",
    "set_preset", "set_role", "set_slot_texture_set", "set_target",
    "sync_content_browser_dir",
}
_ALLOWED_URLS = {
    "releases": "https://github.com/Elviszhuoyu/DCC-AssetForge/releases",
    "project": "https://github.com/Elviszhuoyu/DCC-AssetForge",
    "author": "https://work.zhuoyulabs.com",
}


def _engine_version(ue):
    if ue is None:
        return ""
    sys_lib = getattr(ue, "SystemLibrary", None)
    getter = getattr(sys_lib, "get_engine_version", None) if sys_lib is not None else None
    if not callable(getter):
        return ""
    try:
        raw = str(getter() or "")
    except Exception:
        return ""
    match = re.search(r"(\d+\.\d+\.\d+)", raw)
    return match.group(1) if match else raw.split("-", 1)[0].strip()


def _workbench_folders(ue):
    paths = getattr(ue, "Paths", None)
    if paths is None:
        return {}
    try:
        saved = Path(paths.convert_relative_path_to_full(paths.project_saved_dir())).resolve()
    except Exception:
        return {}
    return {
        "logs": saved / "Logs",
        "reports": saved / "AssetForge",
    }


def _prefs_file(ue):
    folders = _workbench_folders(ue)
    reports = folders.get("reports")
    return (reports / "ui_prefs.json") if reports is not None else None


def _load_prefs(ue):
    defaults = {"lookdev_auto_minimize": True}
    path = _prefs_file(ue)
    if path is None or not path.is_file():
        return defaults
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("lookdev_auto_minimize"), bool):
            defaults["lookdev_auto_minimize"] = data["lookdev_auto_minimize"]
    except (OSError, ValueError):
        pass
    return defaults


def _save_prefs(ue, updates):
    prefs = _load_prefs(ue)
    if isinstance(updates, dict) and isinstance(updates.get("lookdev_auto_minimize"), bool):
        prefs["lookdev_auto_minimize"] = updates["lookdev_auto_minimize"]
    path = _prefs_file(ue)
    if path is not None:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(prefs, ensure_ascii=False, indent=2), encoding="utf-8")
        except OSError:
            pass
    return prefs


def should_auto_minimize_on_lookdev(ue):
    return bool(_load_prefs(ue).get("lookdev_auto_minimize", True))


def _meta(ue):
    folders = _workbench_folders(ue)
    return {
        "version": __version__,
        "engine_version": _engine_version(ue),
        "developer": "卓雨 (Elviszhuoyu)",
        "license": "MIT License · 品牌图标另行授权",
        "prefs": _load_prefs(ue),
        "folders": {
            key: {"path": str(folder), "exists": folder.is_dir()}
            for key, folder in folders.items()
        },
    }


def _open_folder(ue, key):
    folders = _workbench_folders(ue)
    target = folders.get(key)
    if target is None:
        return {"ok": False, "message": "当前环境无法定位工程目录。"}
    target.mkdir(parents=True, exist_ok=True)
    explorer = Path(os.environ.get("WINDIR", "C:/Windows")) / "explorer.exe"
    if os.name == "nt" and explorer.is_file():
        subprocess.Popen([str(explorer), str(target)], close_fds=True)
        return {"ok": True, "message": "已在文件资源管理器中打开目录。", "meta": _meta(ue)}
    return {"ok": False, "message": "当前系统无法自动打开文件管理器。"}


def _open_url(ue, key):
    url = _ALLOWED_URLS.get(key)
    if not url:
        return {"ok": False, "message": "不支持的外部链接。"}
    sys_lib = getattr(ue, "SystemLibrary", None)
    launcher = getattr(sys_lib, "launch_url", None) if sys_lib is not None else None
    if callable(launcher):
        launcher(url)
        return {"ok": True, "message": "已在浏览器中打开链接。"}
    return {"ok": False, "message": "请在 Unreal Editor 中打开外部链接。"}


def _smart_initial_dir(prefer_textures=False):
    if not _last_browse_dir:
        return ""
    base = Path(_last_browse_dir)
    if not base.is_dir():
        return ""
    if prefer_textures:
        parent = base.parent if base.name.casefold() in {"fbx", "mesh", "meshes", "model", "models"} else base
        for sibling in ("TEX", "Textures", "textures", "Tex", "Maps", "maps"):
            cand = parent / sibling
            if cand.is_dir():
                return str(cand)
    return str(base)


def _remember_browse_dir(paths, folder=""):
    global _last_browse_dir
    if folder and Path(folder).is_dir():
        _last_browse_dir = str(Path(folder))
    elif paths:
        parent = Path(paths[0]).parent
        if parent.is_dir():
            _last_browse_dir = str(parent)


def _disk(ue, action="open", params=None, message=""):
    from asset_forge.unreal import lookdev_bridge

    disk = json.loads(web_dispatch(action, json.dumps(params or {}), unreal_module=ue))
    receipt = disk.get("receipt") or {}
    path = receipt.get("lookdev_asset_path")
    if path and ue is not None:
        outcome = lookdev_bridge.get_status(ue, path)
        disk["lookdev"] = lookdev_bridge.probe(ue) if outcome["status"] == "idle" else outcome
    payload = {"disk": disk}
    if message:
        payload["message"] = message
    return payload


def dispatch(action, params, unreal_module=None):
    global _active_view
    ue = unreal_module or get_unreal()
    params = params or {}
    active_view = params.get("workbench_mode")
    if isinstance(active_view, str) and active_view in _VIEWS:
        _active_view = active_view
    if action == "ui.mode":
        return {"mode": _active_view, "meta": _meta(ue)}
    if action == "ui.meta":
        return {"meta": _meta(ue)}
    if action == "ui.set_prefs":
        _save_prefs(ue, params)
        return {"ok": True, "meta": _meta(ue), "message": "已保存工作台偏好设置。"}
    if action == "ui.minimize":
        from asset_forge.unreal.web_workbench_host import minimize_floating_workbench

        minimized = minimize_floating_workbench()
        return {
            "ok": True,
            "minimized": minimized,
            "message": "已最小化工作台，可直接查看 UE 视口。" if minimized else "当前工作台为停靠窗口，可直接点击 UE 视口查看标准棚。",
        }
    if action == "ui.open_folder":
        return _open_folder(ue, str(params.get("target", "")))
    if action == "ui.open_url":
        return _open_url(ue, str(params.get("target", "")))
    if action.startswith(("gate.", "review.")):
        from asset_forge.unreal.web_workbench_library import dispatch as library_action

        result = library_action(action, params, ue)
        if result.get("mode") in _VIEWS:
            _active_view = result["mode"]
        return result
    if action == "state":
        return dict(_disk(ue), mode=_active_view, meta=_meta(ue))
    if not action.startswith("disk."):
        raise ValueError("当前操作不可用，请重新打开工作台。")
    action = action.split(".", 1)[1]
    if action in _DISK_ACTIONS:
        return _disk(ue, action, params)
    if action == "clear":
        return _disk(ue, "reset")
    if action in ("review", "lookdev", "lookdev_status", "lookdev_retry"):
        state = _disk(ue)
        receipt = state["disk"].get("receipt")
        if not receipt:
            return dict(state, message="先完成导入，再继续检查。")
        if action == "review":
            from asset_forge.unreal.web_workbench_library import open_review_from_receipt

            result = open_review_from_receipt(receipt, ue)
            _active_view = "review"
            return result
        from asset_forge.unreal import lookdev_bridge

        path = receipt.get("lookdev_asset_path")
        if not receipt.get("material_instances"):
            return dict(state, message="先为模型绑定交付材质，再送入标准棚。")
        if path:
            operations = {
                "lookdev": lookdev_bridge.send,
                "lookdev_status": lookdev_bridge.get_status,
                "lookdev_retry": lookdev_bridge.retry_panel,
            }
            state["disk"]["lookdev"] = operations[action](ue, path)
        return state
    if action == "drop":
        paths = params.get("paths")
        if not isinstance(paths, list) or not paths or not all(isinstance(path, str) for path in paths):
            return _disk(ue, message="未取得文件路径，请用系统文件窗口选择。")
        _remember_browse_dir(paths)
        return _disk(ue, "add_files", {"paths": paths})
    if action in ("select_files", "select_folder", "select_textures", "select_slot_files", "select_slot_folder"):
        slot = str(params.get("slot") or "").strip()
        try:
            if action == "select_files":
                initial_dir = _smart_initial_dir(prefer_textures=False)
                paths = select_files(initial_dir) if initial_dir else select_files()
                _remember_browse_dir(paths)
            elif action == "select_textures":
                paths = select_texture_files(
                    _smart_initial_dir(prefer_textures=True),
                    title="选择贴图文件（可多选，支持自动按槽匹配）",
                )
                _remember_browse_dir(paths)
            elif action == "select_slot_files":
                title = f"为材质槽「{slot}」选择贴图组（可多选底色 / 法线 / ORM）" if slot else "选择贴图文件（可多选）"
                paths = select_texture_files(_smart_initial_dir(prefer_textures=True), title=title)
                _remember_browse_dir(paths)
            elif action in ("select_folder", "select_slot_folder"):
                initial_dir = _smart_initial_dir(prefer_textures=(action == "select_slot_folder"))
                title = f"选择包含「{slot}」贴图的目录（系统目录框不显示文件）" if slot else ""
                if initial_dir or title:
                    folder = select_folder(initial_dir, title=title)
                else:
                    folder = select_folder()
                if folder:
                    _remember_browse_dir([], folder=folder)
                paths = scan_folder(folder) if folder else []
                if folder and not paths:
                    return _disk(ue, message="所选文件夹没有 FBX、PNG 或 TGA 文件。")
        except (RuntimeError, ValueError) as error:
            return _disk(ue, message=str(error))
        if not paths:
            return _disk(ue)
        add_params = {"paths": paths}
        if slot:
            add_params["slot"] = slot
        return _disk(ue, "add_files", add_params)
    raise ValueError("当前操作不可用，请重新打开工作台。")
