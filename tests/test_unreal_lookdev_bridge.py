"""Offline compatibility and failure tests for the optional LookDevSuite handoff."""

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from asset_forge.unreal import lookdev_bridge


class StaticMesh:
    def get_path_name(self):
        return "/Game/QA/SM_Chair.SM_Chair"

    def get_editor_property(self, name):
        if name != "static_materials":
            raise AttributeError(name)
        return []


def object_named(path):
    return SimpleNamespace(get_path_name=lambda: path)


class LookDevBridgeTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        content = Path(directory.name) / "Content"
        package = content / "Python" / "lookdev_suite"
        self.specs = {
            "lookdev_suite": SimpleNamespace(origin=str(package / "__init__.py")),
            "lookdev_suite.api": SimpleNamespace(origin=str(package / "api.py")),
            "lookdev_suite.console_bridge": SimpleNamespace(origin=str(package / "console_bridge.py")),
        }
        self.plugins = Mock()
        self.plugins.get_plugin_content_dir.return_value = str(content)
        self.plugins.is_plugin_mounted.return_value = True
        self.plugins.get_plugin_version_name.return_value = "0.2.0"
        self.subsystem = Mock()
        self.subsystem.load_asset.return_value = StaticMesh()
        self.subsystem.get_editor_world.return_value = object_named("/Temp/Studio.Studio")
        self.preview_actor = object()
        self.subsystem.get_selected_level_actors.return_value = [self.preview_actor]
        self.subsystem.get_level_viewport_camera_info.return_value = (object(), object())
        self.ue = SimpleNamespace(
            PluginBlueprintLibrary=self.plugins,
            Paths=SimpleNamespace(convert_relative_path_to_full=lambda value: value),
            EditorAssetSubsystem=object(),
            EditorUtilitySubsystem=object(),
            EditorActorSubsystem=object(),
            UnrealEditorSubsystem=object(),
            SystemLibrary=SimpleNamespace(get_engine_version=lambda: "5.6.1", execute_console_command=Mock()),
            StaticMesh=StaticMesh,
            get_editor_subsystem=Mock(return_value=self.subsystem),
            load_object=Mock(return_value=object()),
            register_slate_post_tick_callback=Mock(return_value=77),
            unregister_slate_post_tick_callback=Mock(),
        )
        self.api = Mock()
        self.api.get_about_info.return_value = {"version": "0.2.0", "studio_preview_contract": 1}
        self.api.send_asset_to_studio.return_value = {"ok": True, "code": "ok"}
        self.console = Mock()
        self.console.get_console_url.return_value = "http://127.0.0.1:1234/console?token=test"
        modules = {"lookdev_suite.api": self.api, "lookdev_suite.console_bridge": self.console}
        finder = patch.object(lookdev_bridge.importlib.util, "find_spec", side_effect=self.specs.get)
        loader = patch.object(lookdev_bridge.importlib, "import_module", side_effect=modules.get)
        self.find_spec = finder.start()
        self.import_module = loader.start()
        self.addCleanup(loader.stop)
        self.addCleanup(finder.stop)
        for name in ("_latest", "_active"):
            reset = patch.object(lookdev_bridge, name, None)
            reset.start()
            self.addCleanup(reset.stop)

    def test_missing_or_disabled_plugin_does_not_import_the_package(self):
        self.plugins.get_plugin_content_dir.return_value = ""
        self.assertEqual(lookdev_bridge.probe(self.ue)["status"], "missing")
        self.plugins.get_plugin_content_dir.return_value = str(Path(self.specs["lookdev_suite"].origin).parents[2])
        self.plugins.is_plugin_mounted.return_value = False
        self.assertEqual(lookdev_bridge.probe(self.ue)["status"], "disabled")
        self.find_spec.assert_not_called()
        self.import_module.assert_not_called()

    def test_installed_public_version_without_protection_is_incompatible(self):
        for metadata in (
            {"version": "0.2.0"},
            {"version": "0.2.0", "studio_preview_contract": True},
            {"version": "0.2.1", "studio_preview_contract": 1},
        ):
            with self.subTest(metadata=metadata):
                self.api.get_about_info.return_value = metadata
                self.assertEqual(lookdev_bridge.probe(self.ue)["status"], "incompatible")
                self.assertEqual(lookdev_bridge.send(self.ue, "/Game/QA/SM_Chair")["status"], "incompatible")
        self.ue.get_editor_subsystem.assert_not_called()
        self.api.send_asset_to_studio.assert_not_called()

    def test_shadowed_module_is_never_imported(self):
        self.specs["lookdev_suite.api"] = SimpleNamespace(origin="shadow/copy/api.py")
        self.assertEqual(lookdev_bridge.probe(self.ue)["status"], "incompatible")
        self.import_module.assert_not_called()

    def test_send_uses_the_loaded_mesh_object_path(self):
        self.assertEqual(lookdev_bridge.probe(self.ue)["status"], "ready")
        with patch.object(lookdev_bridge, "_verified_preview", return_value=("verified", self.preview_actor)):
            result = lookdev_bridge.send(self.ue, "/Game/QA/SM_Chair")
        self.assertEqual(result["status"], "opening")
        self.subsystem.load_asset.assert_called_once_with("/Game/QA/SM_Chair")
        self.api.send_asset_to_studio.assert_called_once_with("/Game/QA/SM_Chair.SM_Chair")
        self.ue.register_slate_post_tick_callback.assert_called_once()

    def test_panel_acknowledges_the_same_world_and_mesh_before_reporting_success(self):
        path = "/Game/QA/SM_Chair"
        browser = Mock()
        browser.get_url.return_value = self.console.get_console_url.return_value
        with patch.object(lookdev_bridge, "_verified_preview", return_value=("verified", self.preview_actor)) as preview, \
                patch.object(lookdev_bridge, "_browser", return_value=browser):
            lookdev_bridge.send(self.ue, path)
            handoff = lookdev_bridge._active
            handoff.check_panel(handoff.deadline - 1)
            self.assertEqual(lookdev_bridge.get_status(self.ue, path)["status"], "opening")
            self.ue.SystemLibrary.execute_console_command.assert_not_called()
            self.assertIn("#connDot.online", browser.execute_javascript.call_args.args[0])
            browser.get_url.return_value += "#" + handoff.marker
            handoff.check_panel(handoff.deadline - 1)
            self.ue.SystemLibrary.execute_console_command.assert_called_once_with(
                self.subsystem.get_editor_world.return_value, "CAMERA ALIGN"
            )
            self.assertEqual(lookdev_bridge.get_status(self.ue, path)["status"], "opening")
            handoff.check_panel(handoff.deadline - 0.7)
        self.assertEqual(preview.call_count, 3)
        self.assertEqual(lookdev_bridge.get_status(self.ue, path)["status"], "sent")
        self.ue.unregister_slate_post_tick_callback.assert_called_once_with(77)
        self.assertIsNone(lookdev_bridge._active)

    def test_dock_retry_does_not_reenter_studio_or_respawn_asset(self):
        path = "/Game/QA/SM_Chair"
        with patch.object(lookdev_bridge, "_verified_preview", return_value=("verified", self.preview_actor)):
            lookdev_bridge.send(self.ue, path)
            handoff = lookdev_bridge._active
            handoff.check_panel(handoff.deadline)
            self.assertEqual(lookdev_bridge.get_status(self.ue, path)["status"], "panel_timeout")
            self.assertEqual(lookdev_bridge.retry_panel(self.ue, path)["status"], "opening")
        self.api.send_asset_to_studio.assert_called_once()

    def test_changed_material_binding_is_reported_before_the_panel_opens(self):
        path = "/Game/QA/SM_Chair"
        with patch.object(lookdev_bridge, "_verified_preview", return_value=("material_mismatch", None)):
            self.assertEqual(lookdev_bridge.send(self.ue, path)["status"], "material_mismatch")
        self.subsystem.spawn_and_register_tab.assert_not_called()

    def test_preview_comparison_checks_slot_order_and_exact_material_paths(self):
        world = object_named("/Temp/Studio.Studio")
        mesh = StaticMesh()
        component = Mock()
        component.get_editor_property.return_value = mesh
        component.get_num_materials.return_value = 2
        actual_materials = ["/Game/QA/MI_A.MI_A", "/Game/QA/MI_B.MI_B"]
        component.get_material.side_effect = lambda index: object_named(actual_materials[index])
        actor = SimpleNamespace(get_component_by_class=lambda _: component)
        self.ue.GameplayStatics = SimpleNamespace(get_all_actors_with_tag=lambda *args: [actor])
        self.ue.StaticMeshComponent = object()
        check = lookdev_bridge._verified_preview
        self.assertEqual(check(self.ue, world, mesh.get_path_name(), tuple(actual_materials)), ("verified", actor))
        self.assertEqual(check(self.ue, world, mesh.get_path_name(), tuple(reversed(actual_materials))),
                         ("material_mismatch", None))

    def test_viewport_focus_reselects_only_the_verified_preview(self):
        self.subsystem.get_selected_level_actors.side_effect = [[object()], [self.preview_actor]]
        world = self.subsystem.get_editor_world.return_value
        self.assertTrue(lookdev_bridge._frame_preview(self.ue, world, self.preview_actor))
        self.subsystem.set_selected_level_actors.assert_called_once_with([self.preview_actor])
        self.ue.SystemLibrary.execute_console_command.assert_called_once_with(world, "CAMERA ALIGN")

    def test_authoring_master_is_never_passed_to_the_plugin(self):
        world = object_named("/LookDevSuite/Maps/L_LookDevStudio_18Gray.L_LookDevStudio_18Gray")
        self.subsystem.get_editor_world.return_value = world
        result = lookdev_bridge.send(self.ue, "/Game/QA/SM_Chair")
        self.assertEqual(result["status"], "protected_master")
        self.api.send_asset_to_studio.assert_not_called()
        self.subsystem.spawn_and_register_tab.assert_not_called()

    def test_non_mesh_does_not_call_the_lookdev_handoff(self):
        self.subsystem.load_asset.return_value = object()
        result = lookdev_bridge.send(self.ue, "/Game/QA/T_Chair")
        self.assertEqual(result["status"], "asset_not_found")
        self.api.send_asset_to_studio.assert_not_called()

    def test_safety_outcomes_return_localized_inline_messages(self):
        for status in ("cancelled", "protected_master", "busy"):
            with self.subTest(status=status):
                self.api.send_asset_to_studio.return_value = {
                    "ok": False, "code": status, "message_zh": "internal diagnostic",
                }
                result = lookdev_bridge.send(self.ue, "/Game/QA/SM_Chair")
                self.assertEqual(result["status"], status)
                self.assertTrue(result["message"])
                self.assertNotIn("internal", result["message"])

    def test_lookdev_exception_stays_inside_the_bridge(self):
        self.api.send_asset_to_studio.side_effect = RuntimeError("internal diagnostic")
        with self.assertLogs(lookdev_bridge.__name__, "ERROR"):
            result = lookdev_bridge.send(self.ue, "/Game/QA/SM_Chair")
        self.assertEqual(result["status"], "failed")
        self.assertNotIn("internal", result["message"])
