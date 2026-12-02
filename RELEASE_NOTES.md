# DCC AssetForge v0.3.0

本版全面升级了 Unreal Editor 工作台交互、新增「本地导入」双通道工作流、实现导入后自动子目录分类与多选历史清理，并与 LookDevSuite 18% 标准棚深度联动，同时在 Unreal Editor、Maya、Blender 与 Windows 安装助手中统一为新版圆角线框 AF 品牌图标。

**[下载 DCC-AssetForge-v0.3.0-Win64.zip](https://github.com/Elviszhuoyu/DCC-AssetForge/releases/download/v0.3.0/DCC-AssetForge-v0.3.0-Win64.zip)** · [SHA-256 校验文件](https://github.com/Elviszhuoyu/DCC-AssetForge/releases/download/v0.3.0/DCC-AssetForge-v0.3.0-Win64.zip.sha256) · [发行页](https://github.com/Elviszhuoyu/DCC-AssetForge/releases/tag/v0.3.0)

| 项目 | 内容 |
| --- | --- |
| 系统 | Windows x64，安装助手使用 .NET Framework 4.8 |
| 包大小 | 6,001,213 字节（约 5.72 MB） |
| ZIP SHA-256 | `d12f0faba14de2ced7038b21719e66598e54dc754bf7ffee559bc625fd32f39b` |
| 安装助手 EXE | `DCC-AssetForge-Setup.exe`（205,312 字节 / 约 200 KB，SHA-256 `45c5d124163a0e515d2c6a00e7888e293ac3c50d9f09dacb5b80d28d5519e801`） |

右键 ZIP 选择「全部解压缩」，请解压至纯英文、无空格的本地目录，避开 OneDrive 同步目录。双击根目录的 **DCC-AssetForge-Setup.exe**，选择宿主和版本后安装。

安装程序未签名。确认从官方发行页下载后，如果 SmartScreen 出现「Windows 已保护你的电脑」，点「更多信息」→「仍要运行」。[图示和手动安装步骤](https://github.com/Elviszhuoyu/DCC-AssetForge/blob/v0.3.0/README.zh-CN.md#遇到-windows-smartscreen) · [安装指南](https://github.com/Elviszhuoyu/DCC-AssetForge/blob/v0.3.0/安装指南.md)

## 本版核心更新

- **全新 UE 统一工作台（中性炭灰工业风）**：采用「导入来源（DCC 导入 / 本地导入）」与「资产质检」双分组导航，统一文案、悬浮提示防溢出与自定义深色控件，消除原生控件泄露。
- **本地导入（FBX + PBR 贴图直导）**：支持文件优先入口、22 项 UE 静态网格导入选项、可视化 UE 目标目录选择器（支持同步内容浏览器与新建子目录）、按材质槽逐槽多选指认贴图组、空目录诚实检测与清理。
- **导入后自动子目录分类**：导入完成后自动整理资产结构——`SM_*` 静态网格置于目标根目录，材质实例归档至 `Materials/`，贴图归档至 `Textures/`，并清理零引用重定向器。
- **单选 / 多选 / 全选历史清理**：在「DCC 导入」新增右键菜单与多选管理（支持仅从列表移除或二次确认彻底删除本地包体）；在「资产质检」新增历史质检批次批量管理与删除弹窗；本地导入自动检测已被删除的过期回执并重置入口。
- **LookDevSuite 色彩与棚检联动**：矢量高清按钮图标、醒目棚检状态条，以及「送入 LookDevSuite 后自动最小化悬浮窗」持久化偏好设置。
- **全宿主统一新品牌图标**：UE、Maya、Blender 与 Windows 安装助手 `.ico`（16–256 px 多分辨率）全面换装新版线框圆角 AF 图标。

## 支持与验证范围

| 宿主 | 支持与验证范围 |
| --- | --- |
| Maya 2022–2026 | 使用 Python 3（2022–2024 PySide2，2025–2026 PySide6）。Maya 2024.2 已验证拖拽安装、工作台重开、21 张贴图样例和 100% / 150% 缩放布局；其他版本按标准接口兼容，未逐版实机验收。 |
| Unreal Editor 5.8.4 Win64 | 预编译版需匹配引擎补丁与构建编号（BuildId `55116800`）。v0.3.0 全链路实机通过，且 DLL 通过零泄露隐私门禁校验。 |
| Unreal Editor 5.6.1 Win64 | 预编译版需匹配引擎补丁与构建编号（BuildId `43139311`）。v0.3.0 DLL 通过零泄露隐私门禁与 36 项内置资源校验。 |
| UE 5.3–5.8 其他构建 | 可选择工程级源码安装（需匹配的 Visual Studio C++ 工具与 Windows SDK）。随包内置资源以 UE 5.6.1 保存，UE 5.3–5.5 即使编译通过也可能无法读取。 |
| Blender 4.2 LTS–5.x | 基础导出支持（Beta，已在 Blender 5.2.1 LTS 验证安装、侧栏打开与卸载）。 |
| 3ds Max | 暂不支持。 |

安装助手自动安装 Maya 和 Windows 管理员权限提示尚未实测。UE 引擎级卸载前，先在使用此插件的工程中禁用它。

开发者 **卓雨 (Elviszhuoyu)**。项目代码与文档采用 MIT License，许可范围见发行包根目录的 `LICENSE`、`NOTICE.md` 与 `BRAND_ASSET_POLICY.md`。 [作者主页](https://work.zhuoyulabs.com)

---

# DCC AssetForge v0.2.0

本版面向 Maya 或 Blender 到 Unreal Editor 的静态道具发布与验收。资产体检、Painter PBR/ARM 贴图匹配、增量材质复用、UE 入库批审和可共享的 JSON 项目预设，把命名、贴图通道和写入目标在导入前说明清楚，减少反复导出和人工核对。

**[下载 DCC-AssetForge-v0.2.0-Win64.zip](https://github.com/Elviszhuoyu/DCC-AssetForge/releases/download/v0.2.0/DCC-AssetForge-v0.2.0-Win64.zip)** · [SHA-256 校验文件](https://github.com/Elviszhuoyu/DCC-AssetForge/releases/download/v0.2.0/DCC-AssetForge-v0.2.0-Win64.zip.sha256) · [发行页](https://github.com/Elviszhuoyu/DCC-AssetForge/releases/tag/v0.2.0)

| 项目 | 内容 |
| --- | --- |
| 系统 | Windows x64，安装助手使用 .NET Framework 4.8 |
| 包大小 | 5,478,917 字节 |
| ZIP SHA-256 | `a517b4280d9b24d8a12d92b5d8b81e2e469148b8a6cf30f161cf3f3952d02c0e` |

- **Maya 发布工作台**：检查资产、匹配外部贴图、逐槽绑定贴图集，导出包含交换资产、贴图和报告的 AF 包体。
- **Unreal 导入和批审**：导入前核对目标和写入策略，复用兼容的材质实例和贴图，导入后定位问题、预览可修贴图影响并复验。
- **Windows 安装**：原生 WPF 安装助手与 UE 5.8.4、5.6.1 Win64 预编译插件。

---

# DCC AssetForge 0.1.0

Released on 2026-08-11 as the first tagged public version of DCC AssetForge.

- Shared JSON project preset (schema `0.3`) for paths, naming, budgets, materials, texture matching, target platform, and package versioning.
- Maya and Blender static-prop workbenches that scan, check, and export versioned packages.
- Unreal Gate for package discovery, check-before-import, import history, cleanup preview, and validation reporting.
- Fixed-action localhost MCP bridges for Maya and Blender.
- English and Simplified Chinese documentation, security policy, contribution guide, third-party inventory, issue/PR templates, and host-independent CI.
