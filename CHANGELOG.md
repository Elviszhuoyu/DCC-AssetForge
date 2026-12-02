# Changelog

All notable changes to DCC AssetForge will be documented in this file.

The project follows semantic versioning for released repository versions. JSON preset schema versions are independent of the product release version.

## [Unreleased]

No unreleased changes are currently documented.

## [0.3.0] — 2026-12-02

### Added

- **Redesigned Unreal Editor Workbench**: Unified neutral-charcoal industrial UI with dual-group top navigation (`DCC 导入 | 本地导入` separated from `资产质检`), responsive layout, and zero native-control leaks.
- **Local Disk Import Workflow**: Direct multi-file FBX + PBR texture import inside Unreal Editor, including 22 configurable UE Static Mesh import options, visual UE target directory picker with Content Browser sync and subfolder creation, per-slot multi-file texture group assignment, honest empty-folder detection/cleanup, and automatic post-import organization (`SM_*` at target root, `Materials/` for material instances, `Textures/` for textures).
- **Single / Multi-Select History & Package Cleanup**: Right-click context menu and multi-select management (`全选` / `从列表移除` / `彻底删除`) for `DCC 导入` packages, plus a dedicated batch history cleanup dialog for `资产质检`, all protected by two-step charcoal confirmation modals.
- **LookDevSuite Studio Integration**: Razor-sharp vector studio CTA (`LookDevSuite · 色彩与棚检`), prominent live studio status banners, and an optional persisted setting to automatically minimize the floating AssetForge workbench after opening LookDevSuite.
- **Unified Brand Icon System**: Rolled out the stroked rounded-square AF icon consistently across Unreal Editor, Maya, Blender, and the Windows Setup `.ico` (multi-resolution 16–256 px).

### Fixed

- Fixed floating tooltip horizontal overflow and collapsed multiline formatting for long paths.
- Fixed stale local-import receipts after UE assets are manually deleted: fully deleted receipts auto-reset cleanly, and partially deleted receipts mark missing assets and elevate the primary re-import CTA.

## [0.2.0] — 2026-11-28

- Added a Windows installer, including engine-level and project-level Unreal installation.
- Added the Maya inspection and texture-matching workbench and the Unreal batch-review workflow.
- Added exact-build Windows UE 5.8.4 and 5.6.1 plugin binaries. Other supported build paths are documented in the release notes.
- Fixed Unreal package checks for plugins installed into the engine Marketplace directory.

## [0.1.0] — 2026-08-11

### Added

- English and Simplified Chinese public entry pages.
- Public contribution, security, third-party, and repository hygiene guidance.
- Minimal host-independent CI and public-repository checks.

### Changed

- User-facing brand normalized to DCC AssetForge while compatibility identifiers remain unchanged.
- Public version statement aligned with code manifests at `0.1.0`; project preset schema `0.3` is no longer presented as release `v0.3.0`.

### Verification boundary

- Offline tests are required for this preparation pass.
- Fresh Maya, Blender, and Unreal host validation remains pending and must not be inferred from CI.

[Unreleased]: https://github.com/Elviszhuoyu/DCC-AssetForge/compare/v0.3.0...HEAD
[0.3.0]: https://github.com/Elviszhuoyu/DCC-AssetForge/releases/tag/v0.3.0
[0.2.0]: https://github.com/Elviszhuoyu/DCC-AssetForge/releases/tag/v0.2.0
[0.1.0]: https://github.com/Elviszhuoyu/DCC-AssetForge/releases/tag/v0.1.0
