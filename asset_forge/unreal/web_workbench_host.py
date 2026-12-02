"""Host the AssetForge workbench in Unreal's native editor utility tab."""

import atexit
from concurrent.futures import Future, TimeoutError as DispatchTimeout
import ctypes
from ctypes import wintypes
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
import os
from pathlib import Path
from queue import Empty, Full, Queue
import secrets
from threading import Thread

from asset_forge.unreal.unreal_bridge import get_unreal


WIDGET_ASSET = "/AssetForge/UI/EUW_AssetForge"
WIDGET_OBJECT = WIDGET_ASSET + ".EUW_AssetForge"
WIDGET_FILE = "Content/UI/EUW_AssetForge.uasset"
BROWSER_NAME = "AssetForgeWebBrowser"
WORKBENCH_DIRECTORY = "Resources/UnrealWorkbench"
MENU_COMMAND = (
    "from asset_forge.unreal.web_workbench_host import open_workbench; open_workbench()"
)
_MENUS = (
    ("LevelEditor.MainMenu.Tools", "Tools"),
    ("LevelEditor.MainMenu.Window", "Window"),
    ("LevelEditor.LevelEditorToolBar.User", "Toolbar"),
)
_FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/workbench.css": ("workbench.css", "text/css; charset=utf-8"),
    "/workbench.js": ("workbench.js", "application/javascript; charset=utf-8"),
    "/library.js": ("library.js", "application/javascript; charset=utf-8"),
    "/library.css": ("library.css", "text/css; charset=utf-8"),
    "/lookdevsuite.png": ("lookdevsuite.png", "image/png"),
    "/assetforge.png": ("assetforge_icon.png", "image/png"),
}
WORKBENCH_RUNTIME_FILES = tuple(
    WORKBENCH_DIRECTORY + "/" + filename
    for filename, _content_type in _FILES.values()
) + (WORKBENCH_DIRECTORY + "/assetforge_toolbar.png",)
_MAX_BODY = 256 * 1024
_LOG = logging.getLogger(__name__)
_host = None


def _error(code, message):
    return {"ok": False, "code": code, "message": message}


def _dispatch(action, params, unreal_module):
    from asset_forge.unreal.web_workbench import dispatch

    return dispatch(action, params, unreal_module=unreal_module)


class _WorkbenchHost:
    def __init__(self, unreal_module, resource_dir, blueprint, subsystem):
        self.ue = unreal_module
        self.resource_dir = resource_dir
        self.blueprint = blueprint
        self.subsystem = subsystem
        self.token = secrets.token_urlsafe(32)
        self.requests = Queue(maxsize=16)
        self.browser = None
        self.widget = None
        self.tick = None
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), _WorkbenchRequest)
        self.server.workbench = self
        self.authority = "127.0.0.1:{}".format(self.server.server_port)
        self.origin = "http://" + self.authority
        self.url = self.origin + "/#token=" + self.token
        self.thread = Thread(target=self.server.serve_forever, name="AssetForgeWorkbench", daemon=True)
        self.thread.start()
        try:
            self.tick = self.ue.register_slate_post_tick_callback(self.on_tick)
        except Exception:
            self.close_socket()
            raise
        self.bind_elapsed = 0
        atexit.register(self.close_socket)

    def close_socket(self):
        self.server.shutdown()
        self.server.server_close()

    def close(self):
        self.ue.unregister_slate_post_tick_callback(self.tick)
        atexit.unregister(self.close_socket)
        self.close_socket()

    def submit(self, action, params):
        future = Future()
        try:
            self.requests.put_nowait((future, action, params))
        except Full:
            return 503, _error("busy", "工作台正在处理其他操作，请稍后再试。")
        try:
            return 200, future.result(timeout=15 if action == "state" else 180)
        except DispatchTimeout:
            if future.cancel():
                return 503, _error("busy", "编辑器暂时无响应。操作尚未开始，请稍后再试。")
            return 503, _error("processing", "编辑器还在处理本次操作。请等待结果，避免重复提交。")

    def on_tick(self, delta_time):
        self.bind_elapsed += delta_time
        if self.bind_elapsed >= 0.5:
            self.bind_elapsed = 0
            widget = self.subsystem.find_utility_widget_from_blueprint(self.blueprint)
            if widget is None:
                self.browser = self.widget = None
            else:
                self.bind(widget)

        try:
            future, action, params = self.requests.get_nowait()
        except Empty:
            return
        if future.set_running_or_notify_cancel():
            try:
                result = _dispatch(action, params, self.ue)
            except Exception:
                _LOG.exception("AssetForge workbench action failed")
                result = _error("action_failed", "工作台没有完成本次操作，可在 UE 输出日志中查看原因。")
            future.set_result(result)

    def bind(self, widget):
        browser = _find_browser(self.ue, widget)
        if browser is None:
            return False
        browser_key = str(browser.get_path_name()) if hasattr(browser, "get_path_name") else str(id(browser))
        if widget == self.widget and self.browser is not None and getattr(self, "browser_key", None) == browser_key:
            return True
        browser.load_url(self.url)
        self.widget = widget
        self.browser = browser
        self.browser_key = browser_key
        return True


class _WorkbenchRequest(BaseHTTPRequestHandler):
    def setup(self):
        self.request.settimeout(8)
        super().setup()

    def log_message(self, *_args):
        pass

    def _reply(self, status, data, content_type="application/json; charset=utf-8"):
        if not isinstance(data, bytes):
            data = json.dumps(data, ensure_ascii=False, allow_nan=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy",
                         "default-src 'none'; script-src 'self'; style-src 'self'; "
                         "img-src 'self' data:; connect-src 'self'; base-uri 'none'; "
                         "form-action 'none'; frame-ancestors 'none'")
        try:
            self.end_headers()
            self.wfile.write(data)
        except OSError:
            return

    @property
    def workbench(self):
        return self.server.workbench

    def _same_host(self):
        return self.headers.get("Host") == self.workbench.authority

    def _authorized(self):
        token = self.headers.get("X-AssetForge-Token", "").encode("utf-8")
        return secrets.compare_digest(token, self.workbench.token.encode("ascii"))

    def do_GET(self):
        if not self._same_host():
            return self._reply(403, _error("local_only", "请从 UE 工具栏打开工作台。"))
        path = self.path
        if path == "/api/state":
            if not self._authorized():
                return self._reply(403, _error("session", "会话已失效，请从 UE 工具栏重新打开。"))
            return self._reply(*self.workbench.submit("state", {}))
        if path in _FILES:
            filename, content_type = _FILES[path]
            try:
                data = (self.workbench.resource_dir / filename).read_bytes()
            except OSError:
                _LOG.exception("AssetForge workbench resource unavailable: %s", filename)
                return self._reply(404, _error("resource_missing", "工作台文件缺失，请检查插件安装。"))
            return self._reply(200, data, content_type)
        return self._reply(404, _error("route_missing", "找不到工作台页面。"))

    def do_POST(self):
        if not (self._same_host() and self._authorized()
                and self.headers.get("Origin", self.workbench.origin) == self.workbench.origin):
            return self._reply(403, _error("session", "会话已失效，请从 UE 工具栏重新打开。"))
        if self.path != "/api/action":
            return self._reply(404, _error("route_missing", "找不到工作台操作。"))
        if self.headers.get_content_type() != "application/json":
            return self._reply(415, _error("request", "工作台无法读取本次操作。"))
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= _MAX_BODY:
                raise ValueError("Invalid body length")
            data = json.loads(self.rfile.read(length).decode("utf-8"))
            action = data["action"]
            params = data.get("params", {})
            if not isinstance(action, str) or not isinstance(params, dict):
                raise ValueError("Invalid action")
        except (AttributeError, KeyError, OSError, TypeError, ValueError):
            return self._reply(400, _error("request", "工作台无法读取本次操作。"))
        return self._reply(*self.workbench.submit(action, params))


def _read_workbench(ue):
    descriptor = ue.PluginBlueprintLibrary.get_plugin_descriptor_file_path("AssetForge")
    if not descriptor:
        return None, None
    root = Path(ue.Paths.convert_relative_path_to_full(descriptor)).parent
    resources = root / WORKBENCH_DIRECTORY
    if any(not (root / name).is_file() for name in (WIDGET_FILE, *WORKBENCH_RUNTIME_FILES)):
        return None, None
    return resources, ue.load_object(None, WIDGET_OBJECT)


def _find_browser(ue, widget):
    browser = ue.find_object(widget, "WidgetTree." + BROWSER_NAME)
    if browser is not None:
        return browser
    for browser in ue.ObjectIterator(ue.WebBrowser):
        if str(browser.get_name()) == BROWSER_NAME:
            tree = browser.get_outer()
            if tree is not None and tree.get_outer() == widget:
                return browser
    return None


_FLOATING_TITLES = ("AssetForge 工作台", "DCC AssetForge")


def _find_floating_workbench_hwnds():
    """Find top-level floating AssetForge workbench windows owned by this process only."""
    if os.name != "nt":
        return []
    try:
        user32 = ctypes.windll.user32
        pid = os.getpid()
        matched = []
        enum_proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        def callback(hwnd, _lparam):
            if not user32.IsWindowVisible(hwnd):
                return True
            win_pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(win_pid))
            if win_pid.value != pid:
                return True
            length = user32.GetWindowTextLengthW(hwnd)
            if length <= 0 or length > 128:
                return True
            buf = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buf, length + 1)
            title = buf.value.strip()
            if title in _FLOATING_TITLES:
                matched.append(hwnd)
            return True

        user32.EnumWindows(enum_proc(callback), 0)
        return matched
    except Exception:
        _LOG.debug("Could not enumerate floating AssetForge windows", exc_info=True)
        return []


def minimize_floating_workbench():
    """Minimize the floating AssetForge workbench window without touching the UE main window."""
    hwnds = _find_floating_workbench_hwnds()
    if not hwnds or os.name != "nt":
        return False
    user32 = ctypes.windll.user32
    minimized = False
    for hwnd in hwnds:
        try:
            user32.ShowWindow(hwnd, 6)  # SW_MINIMIZE
            minimized = True
        except Exception:
            continue
    return minimized


def restore_floating_workbench():
    """Restore a previously minimized floating AssetForge workbench window."""
    hwnds = _find_floating_workbench_hwnds()
    if not hwnds or os.name != "nt":
        return False
    user32 = ctypes.windll.user32
    for hwnd in hwnds:
        try:
            if user32.IsIconic(hwnd):
                user32.ShowWindow(hwnd, 9)  # SW_RESTORE
            user32.SetForegroundWindow(hwnd)
            return True
        except Exception:
            continue
    return False


def open_workbench():
    """Invoke the tab through the original AF entry points."""
    global _host
    ue = get_unreal()
    if ue is None:
        return _error("unreal", "请在 Unreal Editor 中打开工作台。")
    tab_id = None
    try:
        if _host is None:
            resource_dir, blueprint = _read_workbench(ue)
            if blueprint is None:
                raise RuntimeError("The packaged workbench or its editor utility widget is missing")
            _host = _start_host(ue, resource_dir, blueprint)
        widget, tab_id = _host.subsystem.spawn_and_register_tab_and_get_id(_host.blueprint)
        if widget is None or not _host.bind(widget):
            raise RuntimeError("The native tab has no AssetForge Web Browser widget")
        restore_floating_workbench()
        return {"ok": True, "code": "opened"}
    except Exception:
        _LOG.exception("Could not open AssetForge workbench")
        if _host is not None:
            if tab_id is not None:
                _host.subsystem.close_tab_by_id(tab_id)
            _host.close()
            _host = None
        message = "新版工作台暂时无法打开，已尝试打开现有工作台。详情可在 UE 输出日志中查看。"
        ue.log_error(message)
        ue.SystemLibrary.execute_console_command(None, "AssetForge.OpenGate")
        return _error("workbench_unavailable", message)


def _start_host(ue, resources, blueprint, subsystem=None):
    subsystem = subsystem or ue.get_editor_subsystem(ue.EditorUtilitySubsystem)
    if subsystem is None:
        raise RuntimeError("Unreal Editor Utility Subsystem is unavailable")
    return _WorkbenchHost(ue, resources, blueprint, subsystem)


def _remap_entries(ue):
    """Replace the handlers behind the native AF menu entry IDs."""
    menus = ue.ToolMenus.get()
    if any(menus.find_menu(name) is None for name, _suffix in _MENUS):
        return []
    registered = []
    for name, suffix in _MENUS:
        entry_id = "AssetForge.OpenGateWorkbench." + suffix
        block = ue.MultiBlockType.TOOL_BAR_BUTTON if suffix == "Toolbar" else ue.MultiBlockType.MENU_ENTRY
        entry = ue.ToolMenuEntry(name=entry_id, type=block)
        entry.set_label("AssetForge 工作台")
        entry.set_tool_tip("打开 DCC 导入、本地导入与资产质检。")
        entry.set_icon("AssetForgeEditorStyle", "AssetForge.ReviewTabIcon")
        entry.set_string_command(ue.ToolMenuStringCommandType.PYTHON, "", MENU_COMMAND)
        menus.remove_entry(name, "AssetForge", entry_id)
        menus.find_menu(name).add_menu_entry("AssetForge", entry)
        registered.append(name)
    menus.refresh_all_widgets()
    return registered


def schedule_workbench_entries(ue):
    """Wait for the native ToolMenus startup callback and reconnect a restored tab."""
    if ue.SystemLibrary.is_unattended():
        return False
    resources, blueprint = _read_workbench(ue)
    if resources is None or blueprint is None:
        return False
    elapsed = 0

    def register(delta_time):
        nonlocal elapsed
        global _host
        elapsed += delta_time
        try:
            registered = _remap_entries(ue)
            if not registered and elapsed < 5:
                return
            if registered:
                subsystem = ue.get_editor_subsystem(ue.EditorUtilitySubsystem)
                widget = subsystem.find_utility_widget_from_blueprint(blueprint) if subsystem else None
                if widget is not None and _host is None:
                    _host = _start_host(ue, resources, blueprint, subsystem)
                    _host.bind(widget)
            else:
                _LOG.error("AssetForge could not find the native AF menu after editor startup")
        except Exception:
            _LOG.exception("AssetForge could not attach the web workbench to the editor")
        ue.unregister_slate_post_tick_callback(handle)

    handle = ue.register_slate_post_tick_callback(register)
    return True
