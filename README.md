<p align="center"><img src="Plugins/AssetForge/Resources/Icon128.png" width="72" height="72" alt="DCC AssetForge 图标"></p>

<h1 align="center">DCC AssetForge</h1>

<p align="center"><strong>把 Maya、Blender 或本地磁盘里的静态道具规范交付给 Unreal Editor</strong><br>导出前先体检模型与贴图，导入时自动归档目录，入库后无缝衔接资产质检与 LookDevSuite 棚检。</p>

<p align="center"><strong>简体中文</strong> · <a href="README.en.md">English</a></p>

<p align="center"><a href="https://github.com/Elviszhuoyu/DCC-AssetForge/releases/download/v0.3.0/DCC-AssetForge-v0.3.0-Win64.zip"><strong>下载 v0.3.0 · Windows 64 位</strong></a> · <a href="#快速开始">快速开始</a> · <a href="#工具界面">工具界面</a> · <a href="#兼容范围">兼容范围</a></p>

## 为什么做 DCC AssetForge

一个道具在 Maya 里看着没问题，进 UE 才发现贴图通道错配、目录杂乱，或者换个人接手时搞不清楚用了哪套规范、哪些问题已经修过。AssetForge 想省掉的就是这段反复返工和人工核对：

- **统一团队规范与包体留痕**：团队共用一份 **JSON 项目预设**，把命名、面数/材质槽预算、目标路径和 PBR 通道规则写清楚。Maya 查出零面积面或零长度边可直接一键定位到具体组件；导出包体完整保留本次预设快照、贴图绑定与检查记录。
- **DCC 导入与本地导入双通道**：既支持直接接收 Maya / Blender 导出的完整 AF 包体，也支持在 UE 里**直接从本地磁盘选择 FBX 与贴图文件**，按材质槽逐槽匹配或批量指认 PBR 贴图组、配置 22 项 UE 静态网格导入选项，并在写入后自动整理为 `SM_*` 根目录 + `Materials/` + `Textures/` 规范结构。
- **资产质检与 LookDevSuite 棚检联动**：导入后直接进入「资产质检」复验网格、材质槽与贴图采样，支持多选管理历史包体与质检批次；配合 [LookDevSuite](https://github.com/Elviszhuoyu/LookDevSuite) 可一键将资产送入 18% 标准灰棚进行实时色彩与打光检查。

## 工具界面

### Unreal Editor · DCC 导入

工作台顶部按「导入来源（DCC 导入 / 本地导入）」与「资产质检」双分组排布。选中包体即可核对目标目录、贴图映射与导入策略，支持多选管理历史包体；写入完成后可从回执直接发起资产质检或送入 LookDevSuite 棚检。

![UE DCC 导入工作台 v0.3.0，展示双分组导航、包体来源管理与 SG552 导入详情](docs/images/unreal-import.png)

### Unreal Editor · 本地导入

手头只有裸 FBX 和贴图时，可以直接在「本地导入」多选模型与贴图文件，可视化选择或新建 UE 目标目录、调整 22 项静态网格导入选项并逐槽核对 PBR 贴图匹配。导入完成后自动将材质实例归档至 `Materials/`、贴图归档至 `Textures/`。

![UE 本地导入工作台 v0.3.0，展示 22 项静态网格导入选项与三槽 PBR 材质映射](docs/images/unreal-disk-import.png)

### Unreal Editor · 资产质检与 LookDevSuite 棚检

导入或修模后进入「资产质检」，对照项目预算检查网格与贴图，支持自定义分组、颜色标签与批量清理旧质检批次；点「LookDevSuite · 色彩与棚检」可将主模型直接送入标准棚，并可选自动最小化悬浮工作台让出视口。

![UE 资产质检工作台 v0.3.0，展示全部通过状态、LookDevSuite 棚检状态条与历史批次管理](docs/images/unreal-review.png)

### Maya · 资产检查与贴图匹配

左图查出了 3 条零长度边，点选问题行即可在 Maya 中选中对应的边。右图是「贴图匹配」，按材质槽核对基础色、法线和 ARM/ORM。

<p align="center">
  <a href="docs/images/maya-panel-checks.png"><img src="docs/images/maya-panel-checks.png" width="43%" alt="Maya 独立检查面板，显示零长度边及组件定位操作"></a>
  <a href="docs/images/maya-panel-textures.png"><img src="docs/images/maya-panel-textures.png" width="43%" alt="Maya 独立贴图匹配面板，显示 21 张贴图的汇总"></a>
</p>

[查看 Maya 1920×1080 检查原图](docs/images/maya-workbench.png) · [查看 1920×1080 贴图匹配原图](docs/images/maya-texture-settings.png)

### Blender · 基础导出（Beta）

在 3D 视图按 <kbd>N</kbd>，找到「DCC AssetForge」侧栏。选中模型后，可以先点「只检查」，也可以直接点「检查并导出 Package」。

<p align="center"><a href="docs/images/blender-panel.png"><img src="docs/images/blender-panel.png" width="274" alt="Blender 独立侧栏，显示扫描、检查和基础导出入口"></a></p>

[查看 Blender 宿主原图](docs/images/blender-export-beta.png)

### SG552 · Unreal 实机渲染

![SG552 静态道具在 UE 5.8.4 中的材质渲染](docs/images/unreal-sg552.png)

## 快速开始

### Windows 安装助手

1. 下载上面的 Windows ZIP，完整解压到**纯英文、无空格**的本地文件夹。`Payload` 要和 EXE 放在一起。
2. 双击 **DCC-AssetForge-Setup.exe**，选好软件、版本和安装位置，再点「安装」。
3. 如果已经装到 UE 引擎里，新建工程后在「编辑 → 插件」勾选 **DCC AssetForge** 就能用。只给一个项目装时，选工程级安装。

<p align="center"><a href="docs/images/installer-unreal.png"><img src="docs/images/installer-unreal.png" width="660" alt="独立 Windows 安装助手，显示 UE 引擎级安装页和预编译选项"></a></p>

如果 Windows 弹出 SmartScreen，先确认文件是从这个仓库的发布页下载的，再点「更多信息」→「仍要运行」。[安装、手动安装与卸载指南](安装指南.md) · [下载 SHA-256 校验文件](https://github.com/Elviszhuoyu/DCC-AssetForge/releases/download/v0.3.0/DCC-AssetForge-v0.3.0-Win64.zip.sha256)

### 第一次导出和导入

1. **导出包体（或跳过直接本地导入）**：在 Maya 里选中道具，从「AssetForge」工具架打开 **AF**，先点「检查资产」，再点「检查并导出 Package」。Blender 入口在 3D 视图 N 侧栏。
2. **在 UE 导入**：在 UE 工具栏点 **AF**，在「DCC 导入」选中包体并确认导入；若只有裸 FBX 与贴图，切换到「本地导入」直接多选文件、确认目录与贴图槽后导入。
3. **质检与棚检**：从导入回执点「开始资产质检」核对网格、材质槽与贴图；若工程已安装 LookDevSuite，可直接点「LookDevSuite · 色彩与棚检」进入 18% 标准棚验收。

## 兼容范围

| 软件 | 当前支持 | 实测情况 |
| --- | --- | --- |
| Maya 2022–2026 | Python 3，2022–2024 使用 PySide2，2025–2026 使用 PySide6 | Maya 2024.2 验证了拖放安装、工作台和 21 张贴图样例。其他版本按标准接口兼容，未逐版实测。 |
| UE 5.8.4 / 5.6.1 Win64 | 两版提供对应构建的预编译插件 | UE 5.8.4 已完整走通 v0.3.0 全链路（DCC 导入、本地导入、自动分文件夹归档、资产质检、多选清理、LookDevSuite 棚检联动）。UE 5.6.1 已验证预编译构建与内置资源加载。 |
| UE 5.3–5.8 其他构建 | 可选工程级源码安装，需要兼容的 Visual Studio C++ 编译工具和 Windows SDK | 尚未逐版测试。UE 5.3–5.5 可能读不出包里以 UE 5.6.1 保存的资源。 |
| Blender 4.2 LTS 起 | 基础导出（Beta） | Blender 5.2.1 LTS 已验证安装、打开侧栏和卸载。 |
| 3ds Max | 暂不支持 | — |

## 文档与许可

[中文版使用手册](README.zh-CN.md) · [English guide](README.en.md) · [v0.3.0 发布说明](RELEASE_NOTES.md) · [更新日志](CHANGELOG.md) · [反馈问题](https://github.com/Elviszhuoyu/DCC-AssetForge/issues)

开发者 **卓雨 / Elviszhuoyu**。代码与文档采用 **MIT License**，品牌素材的使用范围另有说明。[作者主页](https://work.zhuoyulabs.com) · [MIT License](LICENSE) · [品牌素材许可](BRAND_ASSET_POLICY.md)
