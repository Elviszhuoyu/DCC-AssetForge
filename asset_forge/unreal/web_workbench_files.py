"""Native source selection for the Unreal workbench."""

import ctypes
import os
from ctypes import wintypes
from pathlib import Path
from uuid import UUID


_SOURCE_EXTENSIONS = {".fbx", ".png", ".tga"}
_CANCELLED = 0x800704C7
_FILESYSTEM_PATH = 0x80058000  # SIGDN_FILESYSPATH
_DIALOG_OPTIONS = {
    "no_change_dir": 0x00000008,
    "pick_folders": 0x00000020,
    "force_filesystem": 0x00000040,
    "allow_multiselect": 0x00000200,
    "path_must_exist": 0x00000800,
    "file_must_exist": 0x00001000,
    "dont_add_to_recent": 0x02000000,
}
_HRESULT = ctypes.c_int32
_VOID_POINTER = ctypes.c_void_p
_OUT_POINTER = ctypes.POINTER(_VOID_POINTER)


class _Guid(ctypes.Structure):
    _fields_ = [("a", ctypes.c_uint32), ("b", ctypes.c_uint16), ("c", ctypes.c_uint16),
                ("d", ctypes.c_ubyte * 8)]


class _FilterSpec(ctypes.Structure):
    _fields_ = [("label", wintypes.LPCWSTR), ("pattern", wintypes.LPCWSTR)]


_FILE_OPEN_DIALOG = _Guid.from_buffer_copy(UUID("DC1C5A9C-E88A-4DDE-A5A1-60F82A20AEF7").bytes_le)
_I_FILE_OPEN_DIALOG = _Guid.from_buffer_copy(UUID("D57C7288-D4AD-4768-BE02-9D969532D960").bytes_le)
_I_SHELL_ITEM = _Guid.from_buffer_copy(UUID("43826D1E-E718-42EE-BC55-A1E261C37BFE").bytes_le)


def _local_path(value):
    if (not isinstance(value, str) or "\0" in value or value.startswith(("\\\\", "//"))
            or not Path(value).is_absolute()):
        raise ValueError("请选择本地磁盘上的文件或目录。")
    return value


def scan_folder(directory):
    """List supported source files in this directory, in stable filename order."""
    path = _local_path(os.fspath(directory))
    try:
        with os.scandir(path) as entries:
            names = [entry.name for entry in entries
                     if Path(entry.name).suffix.lower() in _SOURCE_EXTENSIONS
                     and entry.is_file(follow_symlinks=False)]
    except OSError as error:
        raise ValueError("无法读取所选目录。请确认目录仍在本地且有读取权限。") from error
    return [os.path.join(path, name) for name in sorted(names, key=lambda name: (name.casefold(), name))]


def select_files(initial_directory=""):
    """Return the original paths from the Shell's multi-file selection."""
    return [_local_path(path) for path in _choose_paths(False, initial_directory)]


def select_texture_files(initial_directory="", title=""):
    """Return texture file paths from the Shell's multi-file selection (PNG/TGA first)."""
    return [
        _local_path(path)
        for path in _choose_paths(
            False,
            initial_directory,
            title=title or "选择贴图文件（可多选，支持 PNG / TGA）",
            textures_only=True,
        )
    ]


def select_folder(initial_directory="", title=""):
    """Return the original directory path, or an empty string on cancellation."""
    if title:
        paths = _choose_paths(True, initial_directory, title=title)
    else:
        paths = _choose_paths(True, initial_directory)
    return _local_path(paths[0]) if paths else ""


def _check(result):
    if result < 0:
        raise OSError("Windows Shell HRESULT 0x{:08X}".format(result & 0xFFFFFFFF))


def _com_call(interface, slot, returns, parameters, *args):
    vtable = ctypes.cast(interface, ctypes.POINTER(ctypes.POINTER(_VOID_POINTER))).contents
    method = ctypes.WINFUNCTYPE(returns, _VOID_POINTER, *parameters)(vtable[slot])
    return method(interface, *args)


def _release(interface):
    if interface:
        _com_call(interface, 2, wintypes.ULONG, ())  # IUnknown::Release


def _shell_path(shell_item, free_memory):
    buffer = _VOID_POINTER()
    try:
        # IShellItem::GetDisplayName returns a string allocated by the Shell.
        _check(_com_call(shell_item, 5, _HRESULT, (ctypes.c_uint32, _OUT_POINTER),
                         _FILESYSTEM_PATH, ctypes.byref(buffer)))
        return ctypes.wstring_at(buffer)
    finally:
        if buffer:
            free_memory(buffer)


def _dialog_results(dialog, folders, free_memory):
    result = _VOID_POINTER()
    try:
        if folders:
            _check(_com_call(dialog, 20, _HRESULT, (_OUT_POINTER,), ctypes.byref(result)))  # IFileDialog::GetResult
            return [_shell_path(result, free_memory)]
        _check(_com_call(dialog, 27, _HRESULT, (_OUT_POINTER,), ctypes.byref(result)))  # IFileOpenDialog::GetResults
        count = wintypes.DWORD()
        _check(_com_call(result, 7, _HRESULT, (ctypes.POINTER(wintypes.DWORD),), ctypes.byref(count)))
        paths = []
        for index in range(count.value):
            item = _VOID_POINTER()
            try:
                _check(_com_call(result, 8, _HRESULT, (wintypes.DWORD, _OUT_POINTER), index, ctypes.byref(item)))
                paths.append(_shell_path(item, free_memory))
            finally:
                _release(item)
        return paths
    finally:
        _release(result)


def _set_initial_directory(dialog, initial_directory):
    if not initial_directory:
        return
    try:
        initial_directory = os.path.normpath(_local_path(os.fspath(initial_directory)))
    except ValueError:
        return
    if not os.path.isdir(initial_directory):
        return
    create_item = ctypes.windll.shell32.SHCreateItemFromParsingName
    create_item.argtypes = [wintypes.LPCWSTR, _VOID_POINTER, ctypes.POINTER(_Guid), _OUT_POINTER]
    create_item.restype = _HRESULT
    item = _VOID_POINTER()
    try:
        _check(create_item(initial_directory, None, ctypes.byref(_I_SHELL_ITEM), ctypes.byref(item)))
        _check(_com_call(dialog, 11, _HRESULT, (_VOID_POINTER,), item))  # IFileDialog::SetDefaultFolder
    finally:
        _release(item)


def _show_dialog(dialog, folders, initial_directory, title="", textures_only=False):
    common = ("no_change_dir", "force_filesystem", "path_must_exist", "dont_add_to_recent")
    specific = ("pick_folders",) if folders else ("allow_multiselect", "file_must_exist")
    flags = sum(_DIALOG_OPTIONS[flag] for flag in common + specific)
    options = wintypes.DWORD()
    # IFileDialog::GetOptions, SetOptions, SetTitle, and SetFileTypes.
    _check(_com_call(dialog, 10, _HRESULT, (ctypes.POINTER(wintypes.DWORD),), ctypes.byref(options)))
    _check(_com_call(dialog, 9, _HRESULT, (wintypes.DWORD,), options.value | flags))
    dialog_title = title or ("选择装有模型或贴图的目录（系统目录框不显示文件）" if folders else "选择模型或贴图（可多选）")
    _check(_com_call(dialog, 17, _HRESULT, (wintypes.LPCWSTR,), dialog_title))
    if not folders:
        if textures_only:
            filters = (_FilterSpec * 2)(
                _FilterSpec("贴图文件 (*.png;*.tga)", "*.png;*.tga"),
                _FilterSpec("模型与贴图 (*.fbx;*.png;*.tga)", "*.fbx;*.png;*.tga"),
            )
        else:
            filters = (_FilterSpec * 3)(
                _FilterSpec("模型与贴图 (*.fbx;*.png;*.tga)", "*.fbx;*.png;*.tga"),
                _FilterSpec("静态网格 (*.fbx)", "*.fbx"),
                _FilterSpec("贴图文件 (*.png;*.tga)", "*.png;*.tga"),
            )
        _check(_com_call(dialog, 4, _HRESULT, (wintypes.UINT, ctypes.POINTER(_FilterSpec)), len(filters), filters))
    _set_initial_directory(dialog, initial_directory)
    active_window = ctypes.windll.user32.GetActiveWindow
    active_window.argtypes = []
    active_window.restype = wintypes.HWND
    return _com_call(dialog, 3, _HRESULT, (wintypes.HWND,), active_window())  # IModalWindow::Show


def _choose_paths(folders, initial_directory, *, title="", textures_only=False):
    if os.name != "nt":
        raise RuntimeError("当前系统无法打开 Windows 文件选择器。")
    ole = ctypes.windll.ole32
    ole.CoInitializeEx.argtypes = [_VOID_POINTER, wintypes.DWORD]
    ole.CoInitializeEx.restype = _HRESULT
    ole.CoUninitialize.argtypes = []
    ole.CoUninitialize.restype = None
    ole.CoCreateInstance.argtypes = [ctypes.POINTER(_Guid), _VOID_POINTER, wintypes.DWORD,
                                    ctypes.POINTER(_Guid), _OUT_POINTER]
    ole.CoCreateInstance.restype = _HRESULT
    ole.CoTaskMemFree.argtypes = [_VOID_POINTER]
    ole.CoTaskMemFree.restype = None
    dialog = _VOID_POINTER()
    try:
        _check(ole.CoInitializeEx(None, 0x6))  # COINIT_APARTMENTTHREADED | COINIT_DISABLE_OLE1DDE
        try:
            _check(ole.CoCreateInstance(ctypes.byref(_FILE_OPEN_DIALOG), None, 1,
                                        ctypes.byref(_I_FILE_OPEN_DIALOG), ctypes.byref(dialog)))
            shown = _show_dialog(dialog, folders, initial_directory, title=title, textures_only=textures_only)
            if (shown & 0xFFFFFFFF) == _CANCELLED:
                return []
            _check(shown)
            return _dialog_results(dialog, folders, ole.CoTaskMemFree)
        finally:
            _release(dialog)
            ole.CoUninitialize()
    except OSError as error:
        raise RuntimeError("无法打开 Windows 文件选择器，请重试。") from error
