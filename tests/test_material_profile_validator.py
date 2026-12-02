from __future__ import absolute_import

import struct
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest.mock import patch

from asset_forge.shared.material_profile_schema import get_default_material_profile
from asset_forge.shared.material_profile_validator import (
    validate_material_texture_coverage,
    validate_material_texture_quality,
    validate_packed_texture_channel_rules,
)

def _png_header(depth, color_type, width=512, height=512):
    chunk = b"IHDR" + struct.pack(">IIBBBBB", width, height, depth, color_type, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + chunk + struct.pack(">I", zlib.crc32(chunk))


class MaterialProfileValidatorTest(unittest.TestCase):
    def test_reports_missing_required_texture_usages(self):
        profile = get_default_material_profile("Props_Opaque_PainterUE_ARM")

        report = validate_material_texture_coverage(profile, [{"usage": "base_color"}])

        self.assertEqual(report["status"], "warning")
        self.assertEqual(report["missing_usages"], ["normal", "packed_arm"])

    def test_passes_when_required_texture_usages_exist(self):
        profile = get_default_material_profile("Props_Opaque_PainterUE_ARM")

        report = validate_material_texture_coverage(profile, [{"usage": "base_color"}, {"usage": "normal"}, {"usage": "packed_arm"}])

        self.assertEqual(report["status"], "pass")
        self.assertEqual(report["missing_usages"], [])

    def test_validates_default_arm_channel_rule(self):
        profile = get_default_material_profile("Props_Opaque_PainterUE_ARM")

        report = validate_packed_texture_channel_rules(profile)
        usages = [check["usage"] for check in report["checks"]]

        self.assertEqual(report["status"], "pass")
        self.assertIn("packed_arm", usages)
        self.assertIn("imperfection_mask", usages)

    def test_warns_when_packed_arm_channels_are_remapped_unexpectedly(self):
        profile = get_default_material_profile("Props_Opaque_PainterUE_ARM")
        profile = dict(profile, texture_rules=[dict(rule) for rule in profile["texture_rules"]])
        for rule in profile["texture_rules"]:
            if rule["usage"] == "packed_arm":
                rule["channels"] = {"r": "metallic", "g": "roughness", "b": "ao"}

        report = validate_packed_texture_channel_rules(profile)

        self.assertEqual(report["status"], "warning")
        self.assertIn("packed_arm", report["warning_usages"])

    def test_texture_quality_validates_manifest_metadata_without_image_dependency(self):
        profile = get_default_material_profile("Props_Opaque_PainterUE_ARM")

        report = validate_material_texture_quality(
            profile,
            [
                {
                    "usage": "base_color",
                    "package_path": "D:/Pkg/Textures/SM_Crate_BaseColor.png",
                    "width": 1024,
                    "height": 1024,
                    "srgb": True,
                    "compression": "default",
                },
                {
                    "usage": "normal",
                    "package_path": "D:/Pkg/Textures/SM_Crate_N.jpg",
                    "width": 1000,
                    "height": 1024,
                    "srgb": True,
                    "compression": "default",
                },
            ],
        )

        self.assertEqual(report["status"], "warning")
        messages = [item["message"] for item in report["checks"] if item["status"] == "warning"]
        self.assertTrue(any("格式不在推荐列表" in message for message in messages))
        self.assertTrue(any("尺寸建议使用 2 的幂" in message for message in messages))
        self.assertTrue(any("sRGB 与 profile 不一致" in message for message in messages))

    def test_package_checks_actual_dimensions_depth_and_physical_channels(self):
        profile = get_default_material_profile("Props_Opaque_PainterUE_ARM")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            base_color = root / "T_Crate_BaseColor.png"
            base_color.write_bytes(_png_header(16, 2, width=1024))
            packed_arm = root / "T_Crate_ORM.png"
            packed_arm.write_bytes(_png_header(8, 0))
            report = validate_material_texture_quality(profile, [
                {"usage": "base_color", "copied": True, "package_path": str(base_color),
                 "width": 999, "height": 999},
                {"usage": "packed_arm", "copied": True, "package_path": str(packed_arm),
                 "channels": {"r": "ao", "g": "roughness", "b": "metallic"}},
            ], package_dir=root)

        checks = {(check["usage"], check["id"]): check for check in report["checks"]}
        self.assertEqual(checks["base_color", "texture_dimensions"]["actual"], "1024 × 512")
        self.assertEqual(checks["base_color", "texture_dimensions"]["status"], "pass")
        self.assertEqual(checks["base_color", "texture_bit_depth"]["status"], "warning")
        self.assertEqual(checks["packed_arm", "texture_channels"]["status"], "warning")
        self.assertNotIn(("packed_arm", "texture_channel_mapping"), checks)

    def test_packed_channel_declaration_and_external_source_are_not_treated_as_evidence(self):
        profile = get_default_material_profile("Props_Opaque_PainterUE_ARM")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "Package"
            root.mkdir()
            packed_arm = root / "T_Crate_ORM.png"
            packed_arm.write_bytes(_png_header(8, 2))
            external = root.parent / "T_Crate_BaseColor.png"
            external.write_bytes(_png_header(16, 2))
            report = validate_material_texture_quality(profile, [
                {"usage": "packed_arm", "copied": True, "package_path": packed_arm.name,
                 "channels": {"r": "ao", "g": "roughness", "b": "metallic"}},
                {"usage": "base_color", "copied": True, "package_path": str(external), "width": 512, "height": 512},
            ], package_dir=root)

        checks = {(check["usage"], check["id"]): check for check in report["checks"]}
        self.assertEqual(checks["packed_arm", "texture_channels"]["status"], "pass")
        self.assertEqual(checks["packed_arm", "texture_channel_mapping"]["status"], "info")
        self.assertEqual(checks["base_color", "texture_dimensions"]["status"], "pass")
        self.assertEqual(checks["base_color", "texture_source_unverified"]["status"], "info")
        self.assertNotIn(("base_color", "texture_bit_depth"), checks)

    def test_legacy_formats_and_paths_keep_the_metadata_quality_result(self):
        profile = get_default_material_profile("Props_Opaque_PainterUE_ARM")
        with patch("asset_forge.shared.material_profile_validator.read_texture_metadata") as header:
            report = validate_material_texture_quality(profile, [
                {"usage": "base_color", "copied": True, "package_path": "T_Crate_BaseColor.exr",
                 "width": 512, "height": 512},
            ])
        header.assert_not_called()
        checks = {check["id"]: check for check in report["checks"] if check["usage"] == "base_color"}
        self.assertEqual(checks["texture_format"]["status"], "pass")
        self.assertEqual(checks["texture_dimensions"]["status"], "pass")
        self.assertEqual(checks["texture_source_unverified"]["status"], "info")

    def test_texture_quality_counts_usage_per_texture_set(self):
        profile = get_default_material_profile("Props_Opaque_PainterUE_ARM")

        report = validate_material_texture_quality(
            profile,
            [
                {"usage": "base_color", "package_path": "D:/Pkg/T_A_BaseColor.png", "selected_texture_set": "A", "width": 1024, "height": 1024, "srgb": True, "compression": "default"},
                {"usage": "normal", "package_path": "D:/Pkg/T_A_Normal.png", "selected_texture_set": "A", "width": 1024, "height": 1024, "srgb": False, "compression": "normalmap"},
                {"usage": "base_color", "package_path": "D:/Pkg/T_B_BaseColor.png", "selected_texture_set": "B", "width": 1024, "height": 1024, "srgb": True, "compression": "default"},
                {"usage": "normal", "package_path": "D:/Pkg/T_B_Normal.png", "selected_texture_set": "B", "width": 1024, "height": 1024, "srgb": False, "compression": "normalmap"},
            ],
        )

        duplicate_warnings = [
            item for item in report["checks"]
            if item["status"] == "warning" and item["id"] == "texture_count" and "同一 usage" in item["message"]
        ]
        self.assertEqual(duplicate_warnings, [])

    def test_texture_quality_infers_texture_sets_from_profile_suffixes(self):
        profile = get_default_material_profile("Props_Opaque_PainterUE_ARM")

        report = validate_material_texture_quality(
            profile,
            [
                {"usage": "base_color", "package_path": "D:/Pkg/T_HK416_D_B_a1_BaseColor.png", "width": 1024, "height": 1024, "srgb": True, "compression": "default"},
                {"usage": "normal", "package_path": "D:/Pkg/T_HK416_D_B_a1_Normal.png", "width": 1024, "height": 1024, "srgb": False, "compression": "normalmap"},
                {"usage": "base_color", "package_path": "D:/Pkg/T_HK416_D_B_b1_BaseColor.png", "width": 1024, "height": 1024, "srgb": True, "compression": "default"},
                {"usage": "normal", "package_path": "D:/Pkg/T_HK416_D_B_b1_Normal.png", "width": 1024, "height": 1024, "srgb": False, "compression": "normalmap"},
            ],
        )

        duplicate_warnings = [
            item for item in report["checks"]
            if item["status"] == "warning" and item["id"] == "texture_count" and "同一 usage" in item["message"]
        ]
        self.assertEqual(duplicate_warnings, [])


if __name__ == "__main__":
    unittest.main()
