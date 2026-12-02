"""Source picker boundaries for the embedded Unreal workbench."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from asset_forge.unreal import web_workbench_files as files


class SourceSelectionTests(unittest.TestCase):
    def test_selection_returns_original_paths(self):
        path = str(Path.cwd() / "原始 模型数据" / "MeetMat.fbx")
        folder = str(Path(path).parent)
        with mock.patch.object(files, "_choose_paths", side_effect=[[path], [folder]]) as choose:
            self.assertEqual(files.select_files(folder), [path])
            self.assertEqual(files.select_folder(folder), folder)
        self.assertEqual(choose.call_args_list, [mock.call(False, folder), mock.call(True, folder)])

    def test_cancel_does_not_create_a_selection(self):
        with mock.patch.object(files, "_choose_paths", return_value=[]):
            self.assertEqual(files.select_files(), [])
            self.assertEqual(files.select_folder(), "")

    def test_scan_uses_only_supported_files_at_the_selected_level(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            directory = Path(temp_dir)
            source_names = ["a_头部.PNG", "B_body.TGA", "MeetMat.fbx"]
            source_data = b"original data"
            for filename in reversed(source_names):
                (directory / filename).write_bytes(source_data)
            (directory / "reference.jpg").touch()
            (directory / "nested.png").mkdir()
            (directory / "nested.png" / "hidden.fbx").touch()

            self.assertEqual(files.scan_folder(directory), [str(directory / name) for name in source_names])
            self.assertEqual([(directory / name).read_bytes() for name in source_names], [source_data] * 3)

    def test_scan_reports_a_missing_or_nonlocal_directory(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with self.assertRaisesRegex(ValueError, "无法读取所选目录"):
                files.scan_folder(Path(temp_dir) / "missing")
        for source in ("relative", "//server/share", r"\\server\share"):
            with self.subTest(source=source), self.assertRaisesRegex(ValueError, "请选择本地磁盘"):
                files.scan_folder(source)

    @unittest.skipUnless(os.name == "nt", "requires Windows COM")
    def test_native_dialog_configuration_reaches_show_and_handles_cancel(self):
        actual_call = files._com_call
        shown = []

        def cancel_on_show(interface, slot, returns, parameters, *args):
            if slot == 3:
                shown.append(True)
                return files._HRESULT(files._CANCELLED).value
            return actual_call(interface, slot, returns, parameters, *args)

        with mock.patch.object(files, "_com_call", side_effect=cancel_on_show):
            self.assertEqual(files.select_files(str(Path.cwd())), [])
            self.assertEqual(files.select_folder(str(Path.cwd())), "")
        self.assertEqual(len(shown), 2)


if __name__ == "__main__":
    unittest.main()
