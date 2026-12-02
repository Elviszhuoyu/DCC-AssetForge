"""Optional handoff from a reviewed Static Mesh to LookDevSuite."""
import importlib
import importlib.util
import logging
from pathlib import Path
from secrets import token_hex
from time import monotonic


_PLUGIN = "LookDevSuite"
_PANEL_ASSET = "/LookDevSuite/UI/EUW_LookDevSuite.EUW_LookDevSuite"
_BROWSER_NAME = "LookDevWebBrowser"
_PREVIEW_TAG = "LookDev_TargetAsset"
_LOG = logging.getLogger(__name__)
_active = None
_latest = None
_MESSAGES = {
    "unavailable": "当前无法检查 LookDevSuite。可以继续批审。",
    "missing": "安装 LookDevSuite 后可送入标准棚。",
    "disabled": "在 UE 插件窗口启用 LookDevSuite 后可进棚。",
    "incompatible": "请更新 LookDevSuite，启用带母版保护的标准棚。",
    "ready": "在 LookDevSuite 18% 标准棚中打开该模型进行实时质检与棚拍。",
    "idle": "",
    "cancelled": "已取消切换。可以继续批审。",
    "busy": "标准棚正在切换，稍后可重试。",
    "protected_master": "请先离开标准棚母版，再打开会话棚。",
    "asset_not_found": "模型已移动或不可用。刷新批次后重试。",
    "studio_map_missing": "找不到 LookDevSuite 标准棚关卡。请检查插件安装。",
    "load_failed": "临时标准棚没有打开。请检查 LookDevSuite 安装后重试。",
    "spawn_failed": "标准棚无法摆放此模型。请在内容浏览器确认模型可打开。",
    "preview_changed": "当前标准棚预览已变化。请重新送入所选模型。",
    "material_mismatch": "棚内模型的材质与入库模型不一致。请回到批审核对材质槽。",
    "opening": "模型已摆位，正在连接 LookDevSuite 面板…",
    "panel_failed": "模型已进棚，LookDevSuite 面板还没打开。可以重试打开。",
    "panel_timeout": "模型已进棚，LookDevSuite 面板还未连上。可以重试打开。",
    "framing_failed": "模型已进棚，但视口没有完成取景。可重试，或在视口中按 F 居中。",
    "failed": "标准棚未能打开。可以继续批审。",
    "sent": "LookDevSuite 18% 标准棚已就绪，棚内模型与材质已核对。",
}


def _result(status, asset_path=""):
    result = {"status": status, "message": _MESSAGES[status]}
    if asset_path:
        result["asset_path"] = asset_path
    return result


def _remember(status, asset_path):
    global _latest
    _latest = _result(status, asset_path)
    return dict(_latest)


def _owned_module(package_root, leaf):
    name = "lookdev_suite." + leaf
    spec = importlib.util.find_spec(name)
    if spec and spec.origin and Path(spec.origin).resolve() == (package_root / (leaf + ".py")).resolve():
        return importlib.import_module(name)
    return None


def _safe_api(ue):
    plugins = ue.PluginBlueprintLibrary
    content_dir = plugins.get_plugin_content_dir(_PLUGIN)
    if not content_dir:
        return "missing", None
    if not plugins.is_plugin_mounted(_PLUGIN):
        return "disabled", None

    python_root = Path(ue.Paths.convert_relative_path_to_full(content_dir)) / "Python"
    package_root = python_root / "lookdev_suite"
    package_spec = importlib.util.find_spec("lookdev_suite")
    if not package_spec or not package_spec.origin:
        return "incompatible", None
    if Path(package_spec.origin).resolve() != (package_root / "__init__.py").resolve():
        return "incompatible", None
    api = _owned_module(package_root, "api")
    if api is None:
        return "incompatible", None

    about = api.get_about_info() if callable(getattr(api, "get_about_info", None)) else None
    capability = about.get("studio_preview_contract") if isinstance(about, dict) else None
    descriptor_version = plugins.get_plugin_version_name(_PLUGIN)
    if (
        type(capability) is not int
        or capability != 1
        or not descriptor_version
        or about.get("version") != descriptor_version
        or not callable(getattr(api, "send_asset_to_studio", None))
    ):
        return "incompatible", None
    console = _owned_module(package_root, "console_bridge")
    if console is None or not all(callable(getattr(console, name, None)) for name in (
        "ensure_docked_euw_loaded", "get_console_url",
    )):
        return "incompatible", None
    return "ready", (api, console)


def probe(ue):
    try:
        status, _ = _safe_api(ue)
    except Exception:
        _LOG.exception("LookDevSuite capability check failed")
        return _result("unavailable")
    return _result(status)


def get_status(ue, asset_path):
    """Read the outcome for the selected mesh without changing the LookDevSuite API state."""
    if _latest and _latest.get("asset_path") == asset_path:
        return dict(_latest)
    return _result("idle", asset_path)


def _editor_world(ue):
    return ue.get_editor_subsystem(ue.UnrealEditorSubsystem).get_editor_world()


def _material_paths(mesh):
    return tuple(
        _object_path(slot.get_editor_property("material_interface"))
        for slot in mesh.get_editor_property("static_materials")
    )


def _object_path(asset):
    return str(asset.get_path_name()) if asset else ""


def _verified_preview(ue, world, mesh_path, material_paths):
    if not _object_path(world).startswith("/Temp/"):
        return "preview_changed", None
    actors = ue.GameplayStatics.get_all_actors_with_tag(world, _PREVIEW_TAG)
    if len(actors) != 1:
        return "preview_changed", None
    actor = actors[0]
    component = actor.get_component_by_class(ue.StaticMeshComponent)
    if component is None or _object_path(component.get_editor_property("static_mesh")) != mesh_path:
        return "preview_changed", None
    actual_materials = tuple(
        _object_path(component.get_material(index)) for index in range(component.get_num_materials())
    )
    if actual_materials != material_paths:
        return "material_mismatch", None
    return "verified", actor


def _frame_preview(ue, world, actor):
    editor = ue.get_editor_subsystem(ue.UnrealEditorSubsystem)
    if editor.get_level_viewport_camera_info() is None:
        return False
    selection = ue.get_editor_subsystem(ue.EditorActorSubsystem)
    if list(selection.get_selected_level_actors()) != [actor]:
        selection.set_selected_level_actors([actor])
        if list(selection.get_selected_level_actors()) != [actor]:
            return False
    # UE's native Frame Selected uses the current viewport's actual aspect ratio.
    ue.SystemLibrary.execute_console_command(world, "CAMERA ALIGN")
    return True


def _browser(ue, panel):
    found = ue.find_object(panel, "WidgetTree." + _BROWSER_NAME)
    if isinstance(found, ue.WebBrowser):
        return found
    for browser in ue.ObjectIterator(ue.WebBrowser):
        if str(browser.get_name()) == _BROWSER_NAME:
            tree = browser.get_outer()
            if tree is not None and tree.get_outer() == panel:
                return browser
    return None


class _PanelHandoff:
    def __init__(self, ue, asset_path, mesh_path, material_paths, world, console, subsystem, blueprint):
        self.ue = ue
        self.asset_path = asset_path
        self.mesh_path = mesh_path
        self.materials = material_paths
        self.world_path = _object_path(world)
        self.console = console
        self.subsystem = subsystem
        self.blueprint = blueprint
        self.browser = None
        self.url = ""
        self.framed_at = None
        self.marker = "af-peer-ready-" + token_hex(8)
        self.deadline = monotonic() + 12
        self.next_probe = 0
        self.tick = ue.register_slate_post_tick_callback(self.on_tick)

    def finish(self, status):
        global _active
        _active = None
        self.ue.unregister_slate_post_tick_callback(self.tick)
        outcome = _remember(status, self.asset_path)
        if status == "sent":
            try:
                from asset_forge.unreal.web_workbench import should_auto_minimize_on_lookdev
                from asset_forge.unreal.web_workbench_host import minimize_floating_workbench

                if should_auto_minimize_on_lookdev(self.ue):
                    if minimize_floating_workbench():
                        outcome["auto_minimized"] = True
                        if _latest is not None:
                            _latest["auto_minimized"] = True
            except Exception:
                _LOG.debug("Could not auto-minimize floating workbench after LookDev handoff", exc_info=True)

    def on_tick(self, _delta_time):
        now = monotonic()
        if now < self.next_probe:
            return
        self.next_probe = now + 0.25
        try:
            self.check_panel(now)
        except Exception:
            _LOG.exception("LookDevSuite dock could not be checked")
            self.finish("panel_failed")

    def check_panel(self, now):
        world = _editor_world(self.ue)
        if _object_path(world) != self.world_path:
            return self.finish("preview_changed")
        if now >= max(self.deadline, (self.framed_at or 0) + 0.5):
            return self.finish("panel_timeout")

        panel = self.subsystem.find_utility_widget_from_blueprint(self.blueprint)
        if panel is None:
            return
        browser = _browser(self.ue, panel)
        if browser is None:
            return
        if browser != self.browser:
            if not self.console.ensure_docked_euw_loaded(auto_start_if_open=True):
                return
            self.url = self.console.get_console_url()
            self.browser = browser
            self.framed_at = None
        current_url = str(browser.get_url())
        if current_url == self.url + "#" + self.marker:
            status, actor = _verified_preview(self.ue, world, self.mesh_path, self.materials)
            if status != "verified":
                return self.finish(status)
            if self.framed_at is None:
                if not _frame_preview(self.ue, world, actor):
                    return self.finish("framing_failed")
                # UE 5.6 and 5.8 both animate Frame Selected over 250 ms.
                self.framed_at = now
            elif now >= self.framed_at + 0.25:
                return self.finish("sent")
            return
        if current_url.split("#", 1)[0] == self.url:
            # The local page acknowledges after receiving the UE state for the 18% studio.
            browser.execute_javascript(
                'if (document.readyState === "complete" && '
                'document.querySelector("#connDot.online") && '
                'document.querySelector("#levelGuardDot.online")) '
                'location.hash = "' + self.marker + '";'
            )


def _open_panel(ue, asset_path, mesh_path, material_paths, world, console):
    global _active
    blueprint = ue.load_object(None, _PANEL_ASSET)
    subsystem = ue.get_editor_subsystem(ue.EditorUtilitySubsystem)
    if blueprint is None or subsystem is None or subsystem.spawn_and_register_tab(blueprint) is None:
        return _remember("panel_failed", asset_path)
    _active = _PanelHandoff(ue, asset_path, mesh_path, material_paths, world, console, subsystem, blueprint)
    return _remember("opening", asset_path)


def _world_is_protected(ue, world):
    # LookDevSuite 5.3 is the authoring environment and can open the real master level.
    return (str(ue.SystemLibrary.get_engine_version()).startswith("5.3.")
            or _object_path(world).casefold().startswith("/lookdevsuite/"))


def _send(ue, asset_path, retry):
    if _active is not None:
        if _active.asset_path == asset_path:
            return get_status(ue, asset_path)
        return _result("busy", asset_path)
    panel_stage = False
    try:
        status, services = _safe_api(ue)
        if status != "ready":
            return _remember(status, asset_path)
        api, console = services
        world = _editor_world(ue)
        if _world_is_protected(ue, world):
            return _remember("protected_master", asset_path)
        subsystem = ue.get_editor_subsystem(ue.EditorAssetSubsystem)
        mesh = subsystem.load_asset(asset_path)
        if not isinstance(mesh, ue.StaticMesh):
            return _remember("asset_not_found", asset_path)
        mesh_path = _object_path(mesh)
        materials = _material_paths(mesh)
        if not retry:
            result = api.send_asset_to_studio(mesh_path)
            code = result.get("code") if isinstance(result, dict) else None
            if code != "ok" or result.get("ok") is not True:
                if code in ("cancelled", "busy", "protected_master", "asset_not_found",
                            "studio_map_missing", "load_failed", "spawn_failed"):
                    return _remember(code, asset_path)
                _LOG.warning("LookDevSuite did not confirm the asset handoff: %s", code)
                return _remember("failed", asset_path)
            world = _editor_world(ue)
        status, _actor = _verified_preview(ue, world, mesh_path, materials)
        if status != "verified":
            return _remember(status, asset_path)
        panel_stage = True
        return _open_panel(ue, asset_path, mesh_path, materials, world, console)
    except Exception:
        _LOG.exception("LookDevSuite handoff failed")
        return _remember("panel_failed" if panel_stage else "failed", asset_path)


def send(ue, asset_path):
    return _send(ue, asset_path, retry=False)


def retry_panel(ue, asset_path):
    return _send(ue, asset_path, retry=True)
