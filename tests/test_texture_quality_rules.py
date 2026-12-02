# -*- coding: utf-8 -*-

import struct
import tempfile
import unittest
import zlib
from pathlib import Path

from asset_forge.shared.texture_metadata import PNG_SIGNATURE, read_texture_metadata
from asset_forge.shared.texture_quality_rules import (
    default_texture_policy,
    evaluate_texture,
    texture_usage_candidates,
)


def _chunk(kind, contents):
    crc = zlib.crc32(kind + contents)
    return struct.pack(">I", len(contents)) + kind + contents + struct.pack(">I", crc)


class TextureQualityRulesTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)

    def _read(self, name, data):
        path = self.root / name
        path.write_bytes(data)
        return read_texture_metadata(path)

    def _png(self, depth, color_type, size=(512, 512), srgb=False):
        payload = struct.pack(">IIBBBBB", *size, depth, color_type, 0, 0, 0)
        metadata = _chunk(b"sRGB", b"\0") if srgb else b""
        return PNG_SIGNATURE + _chunk(b"IHDR", payload) + metadata

    def _tga(self, pixel_depth, attributes=0):
        return struct.pack("<BBBHHBHHHHBB", 0, 0, 2, 0, 0, 0, 0, 0, 512, 512, pixel_depth, attributes)

    def _check(self, result, rule_id):
        return next(check for check in result["checks"] if check["rule_id"] == rule_id)

    def test_png_and_tga_report_per_channel_depth_and_physical_channels(self):
        for name, data, depth, channels in (
            ("Color.png", self._png(8, 6, srgb=True), 8, ("r", "g", "b", "a")),
            ("Normal.PNG", self._png(16, 2), 16, ("r", "g", "b")),
            ("Height.png", self._png(16, 0), 16, ("gray",)),
            ("Rgb.tga", self._tga(24), 8, ("r", "g", "b")),
            ("Rgba.tga", self._tga(32, 8), 8, ("r", "g", "b", "a")),
            ("Rgbx.tga", self._tga(32), 8, ("r", "g", "b")),
        ):
            with self.subTest(name=name):
                result = self._read(name, data)
                self.assertEqual(result["header_status"], "valid")
                self.assertEqual(result["bit_depth"], depth)
                self.assertEqual(result["channels"], channels)
        self.assertEqual(self._read("Color.png", self._png(8, 6, srgb=True))["encoding_hint"], "srgb")
        self.assertEqual(self._read("Rgba.tga", self._tga(32, 8))["pixel_depth"], 32)

    def test_bad_png_and_noncompliant_storage_cannot_pass_the_gate(self):
        good = self._png(8, 2)
        corrupt = good[:-1] + bytes([good[-1] ^ 1])
        for name, data, status in (
            ("BadCRC.png", corrupt, "invalid"),
            ("Short.png", good[:29], "invalid"),
            ("Indexed.png", self._png(8, 3), "unsupported"),
            ("Packed.tga", self._tga(16), "unsupported"),
        ):
            with self.subTest(name=name):
                metadata = self._read(name, data)
                self.assertEqual(metadata["header_status"], status)
                self.assertIsNone(metadata["bit_depth"])
                report = evaluate_texture(metadata, "base_color")
                self.assertFalse(report["can_import"])
                self.assertEqual(self._check(report, "texture.header")["status"], "error")
        metadata = self._read("Short.png", good[:29])
        self.assertEqual((metadata["status"], metadata["width"]), ("pass", 512))

    def test_color_16_is_warning_by_default_and_configurably_blocks(self):
        color = self._read("T_Prop_BaseColor.png", self._png(16, 6))
        report = evaluate_texture(color, "base_color", source_encoding="srgb")
        self.assertEqual(report["status"], "warning")
        self.assertTrue(report["can_import"])
        self.assertEqual(report["planned"]["source_encoding"], "srgb")
        self.assertTrue(report["planned"]["srgb"])
        strict = evaluate_texture(color, "base_color", {"color_16": "error"})
        self.assertFalse(strict["can_import"])
        self.assertEqual(strict["planned"]["source_encoding"], "")

    def test_explicit_prefix_preserves_the_actual_asset_name(self):
        color = self._read("TX_Prop_BaseColor.png", self._png(8, 2, srgb=True))
        for prefix, name, status in (
            ("TX_", "TX_Prop_BaseColor", "pass"),
            ("TX_", "T_Prop_BaseColor", "warning"),
            ("", "Prop_BaseColor", "pass"),
        ):
            with self.subTest(prefix=prefix, name=name):
                report = evaluate_texture(color, "base_color", {"texture_name_prefix": prefix}, planned_name=name)
                check = self._check(report, "texture.name")
                self.assertEqual((check["status"], check["actual"]), (status, name))

    def test_unknown_and_ambiguous_roles_are_visible_and_blocking(self):
        metadata = self._read("stripe.png", self._png(8, 2))
        self.assertEqual(texture_usage_candidates("stripe.png"), [])
        self.assertEqual(texture_usage_candidates("T_Prop_AmbientOcclusion.png"), ["ao"])
        self.assertEqual(texture_usage_candidates("C:\\Props\\T_Prop_Base Color.PNG"), ["base_color"])
        self.assertEqual(texture_usage_candidates("T_Prop_ORM.png"), ["packed_arm"])
        profile = {"texture_rules": [
            {"usage": "base_color", "suffixes": ["_Special"]},
            {"usage": "normal", "suffixes": ["_Special"]},
        ]}
        self.assertEqual(texture_usage_candidates("T_Prop_Special.png", profile), ["base_color", "normal"])
        report = evaluate_texture(metadata, "")
        self.assertEqual(report["status"], "unknown")
        self.assertFalse(report["can_import"])

    def test_orm_requires_physical_channels_and_explicit_semantics(self):
        rgb = self._read("T_Prop_ORM.png", self._png(8, 2))
        missing = evaluate_texture(rgb, "packed_arm")
        self.assertEqual(self._check(missing, "texture.channel_mapping")["status"], "unknown")
        self.assertFalse(missing["can_import"])
        expected = default_texture_policy()["packed_channels"]
        known = evaluate_texture(rgb, "packed_arm", declared_channels=expected)
        self.assertTrue(known["can_import"])
        reversed_mapping = dict(expected, r="metallic", b="ao")
        bad = evaluate_texture(rgb, "packed_arm", declared_channels=reversed_mapping)
        self.assertEqual(self._check(bad, "texture.channel_mapping")["status"], "error")
        gray = self._read("Gray_ORM.png", self._png(8, 0))
        bad = evaluate_texture(gray, "packed_arm", declared_channels=expected)
        self.assertEqual(self._check(bad, "texture.channels")["status"], "error")

    def test_orm_checks_both_source_tag_and_unreal_srgb_readback(self):
        metadata = self._read("T_Prop_ORM.png", self._png(8, 2, srgb=True))
        expected = default_texture_policy()["packed_channels"]
        report = evaluate_texture(metadata, "packed_arm", declared_channels=expected)
        self.assertEqual(self._check(report, "texture.source_encoding")["status"], "warning")
        self.assertFalse(report["planned"]["srgb"])
        report = evaluate_texture(metadata, "packed_arm", declared_channels=expected,
                                  actual={"srgb": True, "compression": "TC_MASKS"})
        self.assertEqual(self._check(report, "texture.srgb")["status"], "error")
        self.assertEqual(self._check(report, "texture.compression")["status"], "pass")

    def test_height_requires_a_true_grayscale_16_bit_source(self):
        gray = self._read("T_Prop_Height.png", self._png(16, 0))
        good = evaluate_texture(gray, "height")
        self.assertTrue(good["can_import"])
        self.assertEqual(good["planned"]["compression"], "grayscale")
        rgb = self._read("T_Prop_Height.png", self._png(16, 2))
        self.assertEqual(self._check(evaluate_texture(rgb, "height"), "texture.channels")["status"], "error")
        low = self._read("T_Prop_Height.png", self._png(8, 0))
        self.assertEqual(self._check(evaluate_texture(low, "height"), "texture.bit_depth")["status"], "error")

    def test_dimension_budget_and_naming_produce_actionable_checks(self):
        metadata = self._read("BoxBlue.png", self._png(8, 2, (513, 512)))
        report = evaluate_texture(metadata, "base_color", planned_name="BoxBlue")
        self.assertEqual(self._check(report, "texture.dimensions")["status"], "warning")
        self.assertEqual(self._check(report, "texture.name")["status"], "warning")
        strict = evaluate_texture(metadata, "base_color", {"max_texture_size": 512})
        self.assertFalse(strict["can_import"])

    def test_normal_accepts_either_depth_and_uses_normal_compression(self):
        for depth in (8, 16):
            metadata = self._read("T_Prop_Normal.png", self._png(depth, 2))
            result = evaluate_texture(metadata, "normal", planned_name="T_Prop_Normal")
            self.assertEqual(result["status"], "pass")
            self.assertFalse(result["planned"]["srgb"])
            self.assertEqual(result["planned"]["compression"], "normalmap")


if __name__ == "__main__":
    unittest.main()
