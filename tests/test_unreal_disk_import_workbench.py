"""Offline regressions for the UE disk import workbench boundary."""

import json
import struct
import tempfile
import unittest
import zlib
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, patch

from asset_forge.shared.disk_material_matching import FBX_BINARY_MAGIC, read_fbx_slot_hints
from asset_forge.shared.texture_metadata import PNG_SIGNATURE
from asset_forge.unreal import disk_import_workbench, review_workbench


def png_header(bit_depth=8):
    chunk = b"IHDR" + struct.pack(">IIBBBBB", 512, 512, bit_depth, 2, 0, 0, 0)
    return PNG_SIGNATURE + struct.pack(">I", 13) + chunk + struct.pack(">I", zlib.crc32(chunk))


def fbx_fixture(slot_names, version=7700):
    layout = struct.Struct("<QQQB" if version >= 7500 else "<IIIB")

    def node(offset, name, properties=(), children=()):
        encoded = b"".join(
            b"L" + struct.pack("<q", value) if isinstance(value, int)
            else b"S" + struct.pack("<I", len(value)) + value for value in properties
        )
        start = offset + layout.size + len(name) + len(encoded)
        nested = bytearray()
        for child in children:
            nested.extend(node(start + len(nested), *child))
        return layout.pack(start + len(nested), len(properties), len(encoded), len(name)) + name + encoded + nested

    header = FBX_BINARY_MAGIC + struct.pack("<I", version)
    connected = [(b"Material", (index, slot.encode() + b"\x00\x01Material", b""))
                 for index, slot in enumerate(slot_names, 1)]
    objects = node(len(header), b"Objects", (), [
        (b"Model", (100, b"Fixture\x00\x01Model", b"Mesh")),
        *connected, (b"Material", (101, b"Unused\x00\x01Material", b"")),
    ])
    links = node(len(header) + len(objects), b"Connections", (), [
        (b"C", (b"OO", index, 100)) for index in range(1, len(slot_names) + 1)
    ])
    return header + objects + links + bytes(layout.size)


class DiskImportWorkbenchTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.commit = Mock()
        self.commit.check_target.return_value = "available"
        self.commit.publish.return_value = "published"
        self.commit.discard.return_value = True
        self.slow_task = MagicMock()
        self.progress = self.slow_task.return_value.__enter__.return_value
        self.progress.should_cancel.return_value = False
        self.ue = SimpleNamespace(
            Paths=SimpleNamespace(
                project_saved_dir=lambda: str(self.root / "Saved"),
                convert_relative_path_to_full=lambda value: value,
            ),
            ScopedSlowTask=self.slow_task,
            AssetForgeDiskImportCommit=self.commit,
        )
        self.workbench = disk_import_workbench.DiskImportWorkbench(self.ue)

    def add(self, *names):
        paths = [self.root / name for name in names]
        for path in paths:
            path.write_bytes(png_header(16 if path.name.startswith("High") else 8))
        self.workbench.act("add_files", {"paths": [str(path) for path in paths]})
        return paths

    def import_current(self):
        self.workbench.act("import", {"token": self.workbench.payload()["token"]})

    def test_empty_preflight_and_warm_refresh_do_not_write_or_import(self):
        self.assertEqual(self.workbench.payload()["status"], "empty")
        self.assertFalse(self.workbench.payload()["issues"])
        self.commit.check_target.assert_not_called()
        with patch.object(
            disk_import_workbench, "read_texture_metadata", wraps=disk_import_workbench.read_texture_metadata,
        ) as header:
            self.add("T_Chair_Normal.png")
            first = self.workbench.payload()
            self.workbench.refresh()
            self.assertEqual(self.workbench.payload()["token"], first["token"])
            header.assert_called_once()
        self.assertEqual((first["status"], first["texture_count"]), ("ready", 1))
        self.assertEqual(first["groups"][0]["summary"], "8b")
        self.assertFalse((self.root / "Saved").exists())
        self.slow_task.assert_not_called()
        self.commit.publish.assert_not_called()

    def test_risks_are_actionable_and_packed_channels_follow_the_preset(self):
        self.add("High_BaseColor.png", "T_Chair_ORM.png", "Unsorted.png")
        state = self.workbench.payload()
        self.assertFalse(state["can_import"])
        by_action = {issue["action"]: issue for issue in state["issues"]}
        for action in ("set_role", "set_encoding"):
            self.assertIn(action, by_action)
        self.assertNotIn("confirm_channels", by_action)
        self.assertIn("1 张 ORM", state["packed_summary"])
        self.workbench.act("set_role", {"id": by_action["set_role"]["file_id"], "role": "roughness"})
        self.workbench.act("set_encoding", {"id": by_action["set_encoding"]["file_id"], "encoding": "srgb"})
        state = self.workbench.payload()
        self.assertTrue(state["can_import"])
        self.assertEqual(state["status"], "attention")
        self.assertEqual(self.workbench.plan[0]["source_encoding"], "srgb")

    def add_mesh(self, binary=True):
        path = self.root / "MeetMat.fbx"
        slots = ("01_Head", "02_Body", "03_Base")
        path.write_bytes(fbx_fixture(slots) if binary else b"; FBX 7.4.0 project file")
        self.workbench.act("add_files", {"paths": [str(path)]})
        return path

    def add_pbr_sets(self):
        self.add(*(f"MeetMat_{slot}_{role}.png" for slot in ("Head", "Body", "Base")
                   for role in ("BaseColor", "Normal", "OcclusionRoughnessMetallic")))

    def test_slot_hints_handle_both_binary_offsets_and_skip_unlinked_materials(self):
        for version in (7400, 7700):
            path = self.root / "Hint.fbx"
            path.write_bytes(fbx_fixture(("01_Head", "02_Body", "03_Base"), version))
            self.assertEqual(read_fbx_slot_hints(path, path.stat().st_size), ("01_Head", "02_Body", "03_Base"))
        path.write_bytes(path.read_bytes()[:100])
        self.assertIsNone(read_fbx_slot_hints(path, path.stat().st_size))

    def test_material_matching_uses_stable_source_names_after_edits(self):
        self.add_mesh()
        self.add_pbr_sets()
        state = self.workbench.payload()
        self.assertTrue(state["can_import"])
        self.assertEqual([row["status"] for row in state["material_slots"]], ["matched"] * 3)
        self.assertEqual([row["name"] for row in state["material_slots"]], [
            "MI_MeetMat_01_Head", "MI_MeetMat_02_Body", "MI_MeetMat_03_Base",
        ])
        self.assertIn("3 张 ORM", state["packed_summary"])
        ids = [[item["id"] for item in row["textures"]] for row in state["material_slots"]]
        self.workbench.act("set_naming", {
            "main_name": "Deliverable", "material_prefix": "MAT_", "texture_prefix": "TX_", "mesh_prefix": "Mesh_",
        })
        state = self.workbench.payload()
        self.assertEqual(state["target"], "/Game/Deliverable")
        self.assertEqual(state["mesh_summary"], "Mesh_Deliverable")
        self.assertEqual(state["issues"], [])
        self.assertEqual([row["name"] for row in state["material_slots"]], [
            "MAT_Deliverable_01_Head", "MAT_Deliverable_02_Body", "MAT_Deliverable_03_Base",
        ])
        self.assertEqual(ids, [[item["id"] for item in row["textures"]] for row in state["material_slots"]])
        self.assertTrue(all(item["name"].startswith("TX_Deliverable_") for item in state["files"] if not item["mesh"]))
        changed = state["material_slots"][0]["textures"][0]
        self.workbench.act("set_name", {"id": changed["id"], "name": state["material_slots"][0]["name"]})
        state = self.workbench.payload()
        self.assertFalse(state["can_import"])
        self.assertEqual(state["material_slots"][0]["group"], "head")
        self.assertTrue(any(issue["action"] == "set_material_name" for issue in state["issues"]))

    def test_unknown_fbx_hints_read_real_slots_and_reconfirm_without_publishing(self):
        self.add_mesh(binary=False)
        self.add_pbr_sets()
        mesh = Mock()
        names = ("01_Head", "02_Body", "03_Base")
        mesh.get_editor_property.return_value = [
            SimpleNamespace(get_editor_property=lambda key, name=name: name) for name in names
        ]
        state = self.workbench.payload()
        self.assertEqual(state["slot_status"], "pending")
        token = state["token"]

        def stage_mesh(_target, entry, tracked):
            self.assertTrue(entry["mesh"])
            tracked.append(mesh)
            return mesh

        with patch.object(self.workbench, "_import_one", side_effect=stage_mesh) as import_mesh:
            self.import_current()
        import_mesh.assert_called_once()
        self.commit.publish.assert_not_called()
        self.commit.discard.assert_called_once_with("/Game/MeetMat", [mesh], ["/Game/MeetMat/SM_MeetMat"])
        state = self.workbench.payload()
        self.assertEqual(state["slot_status"], "ready")
        self.assertNotEqual(state["token"], token)
        self.assertTrue(state["can_import"])

    def test_legacy_and_web_import_keep_separate_defaults(self):
        path = self.root / "MeetMat.fbx"
        path.write_bytes(fbx_fixture(("01_Head",)))
        paths = json.dumps({"paths": [str(path)]})
        with patch.object(disk_import_workbench, "_session", None), \
                patch.object(disk_import_workbench, "_web_session", None), \
                patch.object(disk_import_workbench, "get_unreal", return_value=self.ue):
            legacy = json.loads(disk_import_workbench.slate_dispatch("add_files", paths))
            web_empty = json.loads(disk_import_workbench.web_dispatch("open", "{}", self.ue))
            web = json.loads(disk_import_workbench.web_dispatch("add_files", paths, self.ue))
            cleared = json.loads(disk_import_workbench.slate_dispatch("reset", "{}"))
        self.assertEqual(legacy["import_mode"], "without_materials")
        self.assertTrue(legacy["can_import"])
        self.assertEqual(cleared["import_mode"], "without_materials")
        self.assertEqual(web_empty["status"], "empty")
        self.assertEqual(web["import_mode"], "with_materials")
        self.assertFalse(web["can_import"])

    def test_new_disk_presets_are_available_with_older_project_settings(self):
        names = ["Props_Opaque_PainterUE_ARM"]
        with patch.object(disk_import_workbench, "material_profile_names", return_value=names), \
                patch.object(disk_import_workbench, "get_material_profile", return_value=None):
            legacy = disk_import_workbench.DiskImportWorkbench(self.ue, default_import_mode="without_materials")
            modern = disk_import_workbench.DiskImportWorkbench(self.ue, state_suffix="_web")
        self.assertEqual(legacy.profiles, names)
        self.assertEqual(modern.profile["name"], "Props_Opaque_PBR")
        self.assertIn("Props_Opaque_PBR", modern.profiles)

    def test_changed_source_requires_fresh_confirmation(self):
        path, = self.add("T_Chair_BaseColor.png")
        token = self.workbench.payload()["token"]
        with path.open("ab") as stream:
            stream.write(b"updated")
        with patch.object(self.workbench, "_import_one") as import_one:
            self.workbench.act("import", {"token": token})
            import_one.assert_not_called()
        self.assertNotEqual(self.workbench.payload()["token"], token)
        self.assertIn("预检", self.workbench.payload()["message"])
        self.commit.publish.assert_not_called()
        self.commit.discard.assert_not_called()

    def test_target_collision_disables_stale_confirmation(self):
        self.add("T_Chair_Normal.png")
        self.commit.check_target.return_value = "occupied"
        with patch.object(self.workbench, "_import_one") as import_one:
            self.import_current()
            import_one.assert_not_called()
        state = self.workbench.payload()
        self.assertFalse(state["can_import"])
        self.assertIn("已有资产", state["issues"][0]["message"])
        self.commit.publish.assert_not_called()

    def test_cancellation_releases_the_batch_after_the_first_texture(self):
        self.add("T_Chair_Normal.png", "T_Chair_BaseColor.png")
        target = self.workbench.payload()["target"]
        self.progress.should_cancel.side_effect = [False, True]
        created = object()

        def import_one(_target, _entry, tracked):
            tracked.append(created)
            return created

        with patch.object(self.workbench, "_import_one", side_effect=import_one) as importer:
            self.import_current()
            importer.assert_called_once()
        self.assertIn("已取消", self.workbench.payload()["message"])
        self.assertFalse(self.workbench.busy)
        self.assertIsNone(self.workbench.payload()["receipt"])
        self.commit.publish.assert_not_called()
        self.commit.discard.assert_called_once_with(target, [created], [target + "/T_Chair_Normal"])

    def test_failed_asset_import_discards_the_batch_and_leaves_no_receipt(self):
        self.add("T_Chair_Normal.png", "T_Chair_BaseColor.png")
        target = self.workbench.payload()["target"]
        created = object()

        def import_one(_target, _entry, tracked):
            if tracked:
                raise RuntimeError("test")
            tracked.append(created)
            return created

        with patch.object(self.workbench, "_import_one", side_effect=import_one), \
                self.assertLogs(disk_import_workbench.__name__, "ERROR"):
            self.import_current()
        state = self.workbench.payload()
        self.assertIsNone(state["receipt"])
        self.assertIn("未完成", state["message"])
        self.assertTrue(state["can_import"])
        self.commit.publish.assert_not_called()
        self.commit.discard.assert_called_once_with(
            target, [created], [target + "/T_Chair_Normal", target + "/T_Chair_BaseColor"])
        self.assertFalse((self.root / "Saved" / "AssetForge" / "disk_import_receipt.json").exists())

    def test_cleanup_failure_does_not_lock_the_workbench(self):
        self.add("T_Chair_Normal.png")
        self.progress.should_cancel.return_value = True
        self.commit.discard.side_effect = RuntimeError("test")
        with self.assertLogs(disk_import_workbench.__name__, "ERROR"):
            self.import_current()
        self.assertFalse(self.workbench.busy)
        self.assertIsNone(self.workbench.payload()["receipt"])
        self.workbench.act("reset", {})
        self.assertEqual(self.workbench.payload()["status"], "empty")

    def test_texture_only_receipt_reaches_batch_review_with_the_texture_role(self):
        self.add("T_Chair_BaseColor.png")
        target = self.workbench.payload()["target"]
        path = target + "/T_Chair_BaseColor.T_Chair_BaseColor"
        asset = SimpleNamespace(get_path_name=lambda: path)
        with patch.object(self.workbench, "_import_one", return_value=asset):
            self.import_current()
        result = self.workbench.payload()
        self.assertEqual(result["status"], "imported")
        self.assertFalse(result["can_import"])
        receipt = result["receipt"]
        self.assertEqual(receipt["meshes"], [])
        self.assertEqual(receipt["textures"], [path])
        self.commit.publish.assert_called_once_with(target, [asset])
        self.commit.discard.assert_not_called()
        receipt_path = self.root / "Saved" / "AssetForge" / "disk_import_receipt.json"
        self.assertEqual(json.loads(receipt_path.read_bytes()), receipt)

        batch = review_workbench.ReviewWorkbench(self.ue, self.root / "Review")
        package = path.partition(".")[0]
        row = {"asset_path": package, "status": "passed", "asset_type": "Texture2D", "facts": {}, "issues": []}
        report = {"assets": [row], "review_id": "batch-1", "revision": 1, "policy": receipt["policy"]}
        with patch.object(review_workbench, "scan_assets") as scan, \
                patch.object(review_workbench, "record_review", return_value=report):
            batch.act("imported", json.dumps(receipt))
            scan.assert_called_once_with([package], unreal_module=self.ue, policy=receipt["policy"])
        self.assertEqual(batch.selected, package)
        self.assertEqual(receipt["policy"]["texture_roles"], {package: "base_color"})

    def test_slot_targeted_add_files_assigns_unmatched_textures_to_slot(self):
        workbench = disk_import_workbench.DiskImportWorkbench(self.ue, default_import_mode="with_materials")
        fbx = self.root / "MeetMat.fbx"
        fbx.write_bytes(fbx_fixture(["01_Head", "02_Body"]))
        tex_paths = []
        for name in ("CustomHelm_BaseColor.png", "CustomHelm_Normal.png", "CustomHelm_ORM.png"):
            p = self.root / name
            p.write_bytes(png_header(8))
            tex_paths.append(p)
        workbench.act("add_files", {"paths": [str(fbx)]})
        before = {row["slot"]: row for row in workbench.payload()["material_slots"]}
        self.assertEqual(before["01_Head"]["status"], "unmatched")
        self.assertTrue(before["01_Head"]["missing_roles"])

        workbench.act("add_files", {"paths": [str(p) for p in tex_paths], "slot": "01_Head"})
        after = {row["slot"]: row for row in workbench.payload()["material_slots"]}
        self.assertEqual(after["01_Head"]["status"], "manual")
        self.assertEqual(len(after["01_Head"]["textures"]), 3)
        self.assertEqual(after["02_Body"]["status"], "unmatched")

    def test_empty_target_directory_detection_and_safe_cleanup(self):
        content_root = self.root / "Content"
        empty_target = content_root / "MeetMat"
        empty_target.mkdir(parents=True, exist_ok=True)
        (content_root / "Props" / "Weapons").mkdir(parents=True, exist_ok=True)
        self.ue.Paths.project_content_dir = lambda: str(content_root)
        self.ue.EditorUtilityLibrary = SimpleNamespace(
            get_selected_folder_paths=lambda: ["/All/Game/Props/Weapons"],
            get_selected_path_view_folder_paths=lambda: [],
        )
        self.commit.check_target.side_effect = (
            lambda target: "occupied" if (content_root / target.removeprefix("/Game/")).exists() else "available"
        )
        fbx = self.root / "MeetMat.fbx"
        fbx.write_bytes(disk_import_workbench.FBX_BINARY_MAGIC + b"\x00" * 64)
        self.workbench.act("add_files", {"paths": [str(fbx)]})
        state = self.workbench.payload()
        self.assertTrue(state["empty_target_dir"])
        self.assertEqual(state["suggested_main"], "MeetMat_02")
        self.assertIn("/Game/Props/Weapons", state["ue_dirs"])
        self.assertEqual(state["content_browser_dir"], "/Game/Props/Weapons")
        self.assertIn("空文件夹", state["issues"][0]["message"])

        self.workbench.act("remove_empty_target", {})
        self.assertFalse(empty_target.exists())
        self.assertTrue(self.workbench.payload()["can_import"])

        # Non-empty directory must be refused safely
        non_empty = content_root / "MeetMat"
        non_empty.mkdir(parents=True, exist_ok=True)
        (non_empty / "keep.uasset").write_bytes(b"asset")
        self.workbench.refresh()
        self.assertFalse(self.workbench.payload()["empty_target_dir"])
        with self.assertRaises(ValueError):
            self.workbench.act("remove_empty_target", {})
        self.assertTrue((non_empty / "keep.uasset").exists())

        # Content Browser sync and subdir creation
        self.workbench.act("sync_content_browser_dir", {})
        self.assertEqual(self.workbench.payload()["target_parent"], "/Game/Props/Weapons")
        self.workbench.act("create_ue_subdir", {"name": "Batch_01"})
        self.assertEqual(self.workbench.payload()["target_parent"], "/Game/Props/Weapons/Batch_01")

    def test_disk_mesh_options_persist_and_invalidate_token(self):
        fbx = self.root / "Prop.fbx"
        fbx.write_bytes(fbx_fixture(["Mat_A"]))
        self.workbench.act("set_import_mode", {"mode": "without_materials"})
        self.workbench.act("add_files", {"paths": [str(fbx)]})
        before = self.workbench.payload()
        self.assertEqual(len(before["mesh_option_groups"]), 3)
        self.assertTrue(before["mesh_options"]["combine_meshes"])
        self.assertFalse(before["mesh_options"]["build_nanite"])
        token1 = before["token"]
        self.assertTrue(token1)

        self.workbench.act("set_mesh_options", {"options": {"build_nanite": True, "combine_meshes": False, "import_uniform_scale": 2.5}})
        after = self.workbench.payload()
        self.assertTrue(after["mesh_options"]["build_nanite"])
        self.assertFalse(after["mesh_options"]["combine_meshes"])
        self.assertEqual(after["mesh_options"]["import_uniform_scale"], 2.5)
        self.assertNotEqual(after["token"], token1)

        # Persists across fresh workbench session
        reloaded = disk_import_workbench.DiskImportWorkbench(self.ue, default_import_mode="without_materials")
        self.assertTrue(reloaded.payload()["mesh_options"]["build_nanite"])
        self.assertFalse(reloaded.payload()["mesh_options"]["combine_meshes"])

        reloaded.act("reset_mesh_options", {})
        self.assertFalse(reloaded.payload()["mesh_options"]["build_nanite"])
        self.assertTrue(reloaded.payload()["mesh_options"]["combine_meshes"])

    def test_organize_published_subfolders_moves_materials_and_textures_cleanly(self):
        fbx = self.root / "MeetMat.fbx"
        fbx.write_bytes(fbx_fixture(["01_Head"]))
        tex = self.root / "MeetMat_Head_BaseColor.png"
        tex.write_bytes(png_header(8))
        self.workbench.act("set_import_mode", {"mode": "without_materials"})
        self.workbench.act("add_files", {"paths": [str(fbx), str(tex)]})

        target = "/Game/MeetMat"
        mesh_obj = SimpleNamespace(get_path_name=lambda: f"{target}/SM_MeetMat.SM_MeetMat")
        tex_obj = SimpleNamespace(get_path_name=lambda: f"{target}/T_MeetMat_Head_BaseColor.T_MeetMat_Head_BaseColor")
        mi_obj = SimpleNamespace(get_path_name=lambda: f"{target}/MI_MeetMat_01_Head.MI_MeetMat_01_Head")

        created_dirs, renamed, saved, deleted = [], [], [], []
        self.ue.EditorAssetLibrary = SimpleNamespace(
            make_directory=lambda d: created_dirs.append(d) or True,
            rename_asset=lambda src, dst: renamed.append((src, dst)) or True,
            load_asset=lambda pkg: SimpleNamespace(get_path_name=lambda p=pkg: f"{p}.{p.rsplit('/', 1)[-1]}"),
            save_asset=lambda pkg, only_if_is_dirty=False: saved.append(pkg) or True,
            find_asset_data=lambda pkg: SimpleNamespace(is_valid=lambda: True, is_redirector=lambda: True),
            delete_asset=lambda pkg: deleted.append(pkg) or True,
        )

        new_assets, new_instances, new_bindings = self.workbench._organize_published_subfolders(
            target,
            [mesh_obj, tex_obj],
            [mi_obj],
            [{"slot": "01_Head", "material": mi_obj.get_path_name(), "textures": {"base_color": tex_obj.get_path_name()}}],
        )
        self.assertEqual(created_dirs, [f"{target}/Textures", f"{target}/Materials"])
        self.assertIn((f"{target}/T_MeetMat_Head_BaseColor", f"{target}/Textures/T_MeetMat_Head_BaseColor"), renamed)
        self.assertIn((f"{target}/MI_MeetMat_01_Head", f"{target}/Materials/MI_MeetMat_01_Head"), renamed)
        self.assertEqual(new_assets[0].get_path_name(), f"{target}/SM_MeetMat.SM_MeetMat")
        self.assertEqual(new_assets[1].get_path_name(), f"{target}/Textures/T_MeetMat_Head_BaseColor.T_MeetMat_Head_BaseColor")
        self.assertEqual(new_instances[0].get_path_name(), f"{target}/Materials/MI_MeetMat_01_Head.MI_MeetMat_01_Head")
        self.assertEqual(new_bindings[0]["material"], f"{target}/Materials/MI_MeetMat_01_Head.MI_MeetMat_01_Head")
        self.assertEqual(new_bindings[0]["textures"]["base_color"], f"{target}/Textures/T_MeetMat_Head_BaseColor.T_MeetMat_Head_BaseColor")
        self.assertIn(f"{target}/SM_MeetMat", saved)
        self.assertEqual(set(deleted), {f"{target}/T_MeetMat_Head_BaseColor", f"{target}/MI_MeetMat_01_Head"})

    def test_stale_receipt_auto_resets_when_all_assets_deleted_and_warns_on_partial(self):
        receipt_path = self.root / "Saved" / "AssetForge" / "disk_import_receipt.json"
        receipt_data = {
            "receipt": "r-stale",
            "source": "disk",
            "target": "/Game/MeetMat",
            "meshes": ["/Game/MeetMat/SM_MeetMat.SM_MeetMat"],
            "material_instances": ["/Game/MeetMat/Materials/MI_Head.MI_Head"],
            "textures": ["/Game/MeetMat/Textures/T_Head_BC.T_Head_BC"],
        }
        receipt_path.parent.mkdir(parents=True, exist_ok=True)
        receipt_path.write_text(json.dumps(receipt_data), encoding="utf-8")
        self.workbench.receipt = dict(receipt_data)

        # Partial delete: only 1 texture remains, mesh is gone
        self.ue.EditorAssetLibrary = SimpleNamespace(
            does_asset_exist=lambda p: p.endswith("T_Head_BC")
        )
        partial = self.workbench.payload()
        self.assertEqual(partial["status"], "imported")
        self.assertTrue(partial["receipt_live"]["stale"])
        self.assertFalse(partial["receipt_live"]["mesh_exists"])
        self.assertEqual(partial["receipt_live"]["existing"], 1)
        self.assertEqual(partial["receipt_live"]["missing"], 2)

        # All assets deleted: receipt automatically clears and resets to empty intake
        self.ue.EditorAssetLibrary = SimpleNamespace(does_asset_exist=lambda _p: False)
        reset_payload = self.workbench.payload()
        self.assertIsNone(reset_payload["receipt"])
        self.assertEqual(reset_payload["status"], "empty")
        self.assertFalse(receipt_path.exists())
        self.assertIn("已自动重置", reset_payload["message"])

    def test_review_delete_batches_and_gate_package_removal(self):
        from asset_forge.unreal import web_workbench_library

        hist = self.root / "ReviewHistory"
        for bid in ("batchaaa", "batchbbb"):
            rdir = hist / bid / "r0001"
            rdir.mkdir(parents=True, exist_ok=True)
            report = {
                "schema": "asset_forge.asset_review.v1",
                "review_id": bid,
                "revision": 1,
                "created_at_utc": "2026-12-02T10:00:00Z",
                "scanned_paths": ["/Game/Props/SM_A"],
                "policy": {},
                "assets": [{"asset_path": "/Game/Props/SM_A", "asset_type": "StaticMesh", "status": "pass", "issues": [], "facts": {}}],
                "fix_plan": [],
            }
            (rdir / "review.json").write_text(json.dumps(report), encoding="utf-8")

        rb = review_workbench.ReviewWorkbench(self.ue, hist)
        rb.act("open")
        self.assertEqual(rb.delete_batches(["batchaaa"]), 1)
        self.assertFalse((hist / "batchaaa").exists())
        self.assertTrue((hist / "batchbbb").exists())
        self.assertEqual(rb.delete_batches(["batchbbb"]), 1)
        self.assertIsNone(rb.report)

        # Gate package hide/restore & strict manifest-checked delete
        pkg1 = self.root / "PkgOne"
        pkg1.mkdir()
        (pkg1 / "manifest.json").write_text("{}", encoding="utf-8")
        non_pkg = self.root / "NotAPkg"
        non_pkg.mkdir()

        gate = web_workbench_library._GatePage(self.ue)
        gate.packages = {
            str(pkg1): {"package_dir": str(pkg1), "asset_name": "SM_One"},
            str(non_pkg): {"package_dir": str(non_pkg), "asset_name": "Bad"},
        }
        gate.act("remove_packages", {"packages": [str(pkg1)]}, None)
        self.assertNotIn(str(pkg1), gate.packages)
        self.assertTrue(pkg1.exists())

        # Refuses deleting a folder without manifest.json
        with self.assertRaisesRegex(ValueError, "manifest.json"):
            gate.act("delete_packages", {"packages": [str(non_pkg)]}, None)
        self.assertTrue(non_pkg.exists())

        # Deletes a real verified package folder cleanly
        gate.packages[str(pkg1)] = {"package_dir": str(pkg1), "asset_name": "SM_One"}
        gate.act("delete_packages", {"packages": [str(pkg1)]}, None)
        self.assertFalse(pkg1.exists())
