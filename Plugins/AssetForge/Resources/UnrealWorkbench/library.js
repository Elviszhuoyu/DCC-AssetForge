/* Package gate and batch review pages (LookDevSuite v6 aligned, zero native OS popups). */
(() => {
  "use strict";

  const workspaces = new WeakMap();
  const LOOKDEV_TIP = "送入 LookDevSuite 标准棚进行色彩、材质与光照检查";

  function ui() {
    return window.assetForgeUI;
  }

  function node(tag, className, ...content) {
    return ui().node(tag, className, ...content);
  }

  function btn(label, onClick, options = {}) {
    let cls = options.primary ? "btn-hero" : (options.ghost ? "btn-ghost" : "btn-subtle");
    if (options.compact) cls += " compact";
    const item = node("button", cls, label);
    item.type = "button";
    item.disabled = !!options.disabled;
    if (options.title) item.dataset.tooltip = options.title;
    item.addEventListener("click", onClick);
    return item;
  }

  function profileLabel(value) {
    const labels = {
      Props_Opaque_PBR: "不透明道具 · PBR ORM",
      Props_Opaque_PainterUE_ARM: "不透明道具 · Painter ARM",
      Props_Masked_PainterUE_ARM: "镂空道具 · Painter ARM",
      Props_Translucent_PainterUE_ARM: "透明道具 · Painter ARM",
      Environment_Opaque_PainterUE_ARM: "不透明场景 · Painter ARM",
      Environment_Masked_PainterUE_ARM: "镂空场景 · Painter ARM",
      Character_Basic_PainterUE_ARM: "角色材质 · Painter ARM",
      Emissive_Surface_PainterUE: "自发光表面 · Painter",
    };
    return labels[value] || value;
  }

  function fieldLabel(name, control) {
    return node("label", "field", node("span", "label", name), control);
  }

  function inputBox(type, value = "", placeholder = "") {
    const field = node("input", "input-well");
    field.type = type;
    field.value = value;
    if (placeholder) field.placeholder = placeholder;
    return field;
  }

  function infoKV(name, value) {
    return value ? node("div", "info-kv", node("span", "info-k", name), node("span", "info-v", String(value))) : null;
  }

  function infoBox(rows) {
    const valid = rows.filter(Boolean);
    return valid.length ? node("div", "info-summary", valid) : null;
  }

  function copyText(value, okMsg = "已复制路径。") {
    if (!value) return;
    navigator.clipboard?.writeText(value).then(
      () => ui().setStatus(okMsg, "online"),
      () => ui().setStatus("无法写入剪贴板，请手动复制。", "warn")
    );
  }

  function compactPath(raw) {
    const clean = String(raw || "").replaceAll("\\", "/");
    if (clean.length <= 36) return clean;
    const parts = clean.split("/").filter(Boolean);
    if (parts.length <= 2) return clean;
    const head = clean.startsWith("/") ? `/${parts[0]}` : parts[0];
    const tail2 = `${head}/…/${parts.slice(-2).join("/")}`;
    return tail2.length <= 38 ? tail2 : `${head}/…/${parts[parts.length - 1]}`;
  }

  function addressStrip(rows) {
    const valid = rows.filter(r => r && r.value);
    if (!valid.length) return null;
    return node("div", "af-address-strip", valid.map(row => {
      const val = node("span", "af-address-val", row.value);
      if (String(row.value).length > 42) val.dataset.tooltip = row.value;
      return node("div", "af-address-row",
        node("span", "af-address-label", row.label),
        val,
        ...(row.actions || []));
    }));
  }

  function statusNotice(title, entries, tone) {
    if (!entries?.length) return null;
    return node("div", `diag-card ${tone}`,
      node("div", "bar-between", node("span", "sub-title", `${title} · ${entries.length}`),
        ui().pill(tone === "danger" ? "阻断" : "非阻断", tone)),
      node("ul", "", entries.map(v => node("li", "", String(v)))));
  }

  function shortTime(text) {
    const raw = String(text || "").trim();
    if (!raw || raw === "使用文件修改时间") return "";
    // 2026-12-02 11:39:14 -> 12-02 11:39
    const m = raw.match(/\d{4}[-/](\d{2}[-/]\d{2})\s+(\d{2}:\d{2})/);
    if (m) return `${m[1].replace("/", "-")} ${m[2]}`;
    return raw.slice(0, 16);
  }

  function action(ctx, operation, params = {}) {
    return ctx.run(`${ctx.mode}.${operation}`, params);
  }

  /* ======================== Page 1: 包体导入 (Gate) ======================== */
  const RISK_MAP = {
    imported: ["已导入", "ok"],
    pass: ["可导入", "cyan"],
    ready: ["可导入", "cyan"],
    warning: ["需复核", "warn"],
    needs_review: ["需复核", "warn"],
    blocked: ["阻断", "danger"],
    error: ["阻断", "danger"],
  };

  function riskPill(risk) {
    const entry = RISK_MAP[String(risk || "").toLowerCase()];
    if (!entry) return ui().pill("待检查");
    return ui().pill(entry[0], entry[1], true);
  }

  function gateOptions(ctx, data) {
    const groups = data.option_groups || [];
    const options = data.options || {};
    const draft = ctx.gateOptions || {...options};
    ctx.gateOptions = draft;
    const defaults = {};
    let totalCount = 0;
    let changedCount = 0;
    for (const [, fields] of groups) {
      for (const [key, , def] of fields) {
        defaults[key] = Array.isArray(def) ? [...def] : def;
        totalCount += 1;
        const cur = draft[key] ?? def;
        if (JSON.stringify(cur) !== JSON.stringify(def)) changedCount += 1;
      }
    }

    const body = node("div", "col-stack");
    const resetBar = node("div", "bar-between",
      node("span", "quiet", `完整对齐 UE 静态网格导入配置（共 ${totalCount} 项）`),
      btn("恢复默认选项", () => {
        ctx.gateOptions = {...defaults};
        draw(ctx);
        ui().setStatus("已恢复 UE 静态网格默认导入选项。", "online");
      }, {compact: true, disabled: changedCount === 0}));
    body.append(resetBar);

    for (const [title, fields] of groups) {
      const grid = node("div", "af-field-grid");
      for (const [key, label, def, minimum, maximum] of fields) {
        if (key === "vertex_override_color" && (draft.vertex_color_import_option || "replace") !== "override") continue;
        const value = draft[key] ?? def;
        if (typeof def === "boolean") {
          grid.append(ui().switchControl(label, Boolean(value), checked => { draft[key] = checked; }));
        } else if (typeof def === "string") {
          const entries = Object.entries(minimum || {}).map(([id, text]) => ({value: id, label: text}));
          const dd = ui().dropdown(entries, value, next => {
            draft[key] = next;
            if (key === "vertex_color_import_option") draw(ctx);
          });
          grid.append(fieldLabel(label, dd));
        } else if (Array.isArray(def)) {
          const current = Array.isArray(value) ? [...value] : [...def];
          const boxes = current.map((number, index) => {
            const box = inputBox("number", number);
            box.step = maximum === 1 ? "0.05" : "1";
            box.min = String(minimum);
            box.max = String(maximum);
            box.addEventListener("change", () => {
              const parsed = Number(box.value);
              if (Number.isFinite(parsed)) {
                current[index] = parsed;
                draft[key] = [...current];
              }
            });
            return box;
          });
          grid.append(fieldLabel(label, node("div", "af-vector", boxes)));
        } else {
          const box = inputBox("number", value);
          box.step = "0.1";
          box.min = String(minimum);
          box.max = String(maximum);
          box.addEventListener("change", () => {
            const parsed = Number(box.value);
            if (Number.isFinite(parsed)) draft[key] = parsed;
          });
          grid.append(fieldLabel(label, box));
        }
      }
      body.append(node("div", "af-option-group", node("div", "af-option-group-title", title), grid));
    }
    const badge = changedCount > 0 ? `已调整 ${changedCount} / ${totalCount} 项` : `UE 默认策略 · ${totalCount} 项`;
    return ui().fold("导入选项", body, {icon: "sliders", badge});
  }

  function gatePage(ctx, data) {
    const packages = data.packages || [];
    const selected = data.selected || {};
    const dccFilter = ctx.gateDcc || "all";
    const sortBy = ctx.gateSort || "time";

    // Detect duplicate asset_name & find newest per duplicate name so artist can disambiguate instantly
    const nameCounts = new Map();
    const newestByName = new Map();
    for (const item of packages) {
      const n = String(item.asset_name || "").toLowerCase();
      nameCounts.set(n, (nameCounts.get(n) || 0) + 1);
      const prev = newestByName.get(n);
      if (!prev || (item.sort_ts || 0) > (prev.sort_ts || 0)) newestByName.set(n, item);
    }

    const search = inputBox("search", ctx.query.gate, "搜索包体名、文件夹、DCC 或目标路径…");
    const list = node("div", "af-list-scroll");
    if (!ctx.gateSelectedDirs) ctx.gateSelectedDirs = new Set();
    const validDirs = new Set(packages.map(p => p.package_dir));
    for (const d of [...ctx.gateSelectedDirs]) if (!validDirs.has(d)) ctx.gateSelectedDirs.delete(d);

    function confirmDeletePackages(itemsToDelete) {
      if (!itemsToDelete.length) return;
      const dirs = itemsToDelete.map(it => it.package_dir);
      const details = itemsToDelete.map(it => `${it.asset_name}（${compactPath(it.package_dir)}）`);
      ui().confirmModal(
        `彻底删除 ${itemsToDelete.length} 个本地导出包体？`,
        "该操作将永久删除磁盘上的导出包文件夹（含 FBX、贴图与清单），不可撤销。",
        `彻底删除 (${itemsToDelete.length})`,
        () => {
          dirs.forEach(d => ctx.gateSelectedDirs.delete(d));
          if (!ctx.gateSelectedDirs.size) ctx.gateManageMode = false;
          action(ctx, "delete_packages", {packages: dirs});
        },
        {danger: true, details, note: "不会删除已导入 UE 工程的 .uasset 资产；若仅想清理列表，请选「从列表移除」。"}
      );
    }

    function showPackageContextMenu(event, item) {
      event.preventDefault();
      ui().contextMenu(event.clientX, event.clientY, [
        {
          title: item.asset_name || "包体操作",
          items: [
            {
              label: "从列表移除（保留磁盘文件）",
              icon: "x",
              onClick: () => action(ctx, "remove_packages", {packages: [item.package_dir]}),
            },
            {
              label: "打开本地包体目录",
              icon: "folderOpen",
              onClick: () => {
                if (item.package_dir !== selected.package_dir) {
                  action(ctx, "select", {package: item.package_dir}).then(() => action(ctx, "open_dir"));
                } else {
                  action(ctx, "open_dir");
                }
              },
            },
            {
              label: "复制本地目录路径",
              icon: "copy",
              onClick: () => copyText(item.package_dir, "已复制包体本地目录。"),
            },
          ],
        },
        {
          title: "危险操作",
          items: [
            {
              label: "彻底删除本地包体…",
              icon: "trash",
              danger: true,
              onClick: () => confirmDeletePackages([item]),
            },
          ],
        },
      ]);
    }

    function filteredPackages() {
      const needle = (ctx.query.gate || "").trim().toLowerCase();
      let items = packages.filter(item => {
        if (dccFilter !== "all" && ui().normalizeDccKey(item.source_dcc || item.source_dcc_label) !== dccFilter) {
          return false;
        }
        if (!needle) return true;
        return [item.asset_name, item.package_name, item.source_dcc_label, item.target_path, item.package_dir, item.profile_name]
          .some(v => String(v || "").toLowerCase().includes(needle));
      });
      if (sortBy === "name") {
        items = [...items].sort((a, b) => String(a.asset_name || "").localeCompare(String(b.asset_name || "")));
      } else {
        items = [...items].sort((a, b) => (b.sort_ts || 0) - (a.sort_ts || 0));
      }
      return items;
    }

    function renderPackages() {
      const items = filteredPackages();
      list.replaceChildren(...items.map(item => {
        const keyLower = String(item.asset_name || "").toLowerCase();
        const isDup = (nameCounts.get(keyLower) || 0) > 1;
        const isNewestDup = isDup && newestByName.get(keyLower)?.package_dir === item.package_dir;
        const tText = shortTime(item.display_time || item.export_time);
        const counts = [
          item.mesh_count ? `${item.mesh_count} 网格` : "",
          item.material_count ? `${item.material_count} 槽` : "",
          item.texture_count ? `${item.texture_count} 贴图` : "",
        ].filter(Boolean).join(" · ");
        const folderDistinction = item.package_name && item.package_name !== item.asset_name
          ? `${item.package_name}  →  ${item.target_path || "/Game"}`
          : (item.target_path || item.package_dir || "");
        const dccMark = ui().dccWatermark(item.source_dcc || item.source_dcc_label);
        const checked = ctx.gateSelectedDirs.has(item.package_dir);

        const inner = node("div", "af-list-item-inner",
          node("div", "af-list-top",
            node("span", "af-list-title-wrap",
              node("span", "af-list-name", item.asset_name),
              isNewestDup ? ui().pill("最新", "cyan") : null),
            riskPill(item.risk_status)),
          node("div", "af-list-subline",
            node("span", "af-list-subline-left", counts || item.source_dcc_label || "静态道具包"),
            tText ? node("span", "af-list-time", tText) : null),
          node("div", "af-list-path-row",
            node("span", "af-list-path", folderDistinction),
            dccMark));
        const row = node("button", "af-list-item" + (ctx.gateManageMode ? " af-list-item-selectable" : ""),
          ctx.gateManageMode ? ui().checkBox(checked, next => {
            if (next) ctx.gateSelectedDirs.add(item.package_dir);
            else ctx.gateSelectedDirs.delete(item.package_dir);
            draw(ctx);
          }) : null,
          inner);
        row.type = "button";
        const tipLines = [];
        if (item.target_path) tipLines.push(`目标：${item.target_path}`);
        if (item.package_dir) tipLines.push(`目录：${compactPath(item.package_dir)}`);
        tipLines.push(ctx.gateManageMode ? "点击勾选，支持批量移除或删除" : "右键可移除或彻底删除包体");
        row.dataset.tooltip = tipLines.join("\n");
        row.setAttribute("aria-pressed", String(ctx.gateManageMode ? checked : item.package_dir === selected.package_dir));
        row.addEventListener("click", () => {
          if (ctx.gateManageMode) {
            if (checked) ctx.gateSelectedDirs.delete(item.package_dir);
            else ctx.gateSelectedDirs.add(item.package_dir);
            draw(ctx);
          } else {
            action(ctx, "select", {package: item.package_dir});
          }
        });
        row.addEventListener("contextmenu", e => showPackageContextMenu(e, item));
        return row;
      }));
      if (!items.length) {
        list.replaceChildren(node("div", "af-empty-copy",
          packages.length ? "没有符合筛选条件的包体。" : "尚未发现导出包。请点击上方「选择包体目录」。"));
      }
    }
    search.addEventListener("input", () => { ctx.query.gate = search.value; renderPackages(); });
    renderPackages();

    const extraDccs = [
      ["3dsmax", "3ds Max"],
      ["houdini", "Houdini"],
      ["cinema4d", "Cinema 4D"],
      ["zbrush", "ZBrush"],
      ["rhino", "Rhino"],
      ["sketchup", "SketchUp"],
    ].filter(([id]) => packages.some(p => ui().normalizeDccKey(p.source_dcc || p.source_dcc_label) === id));
    const dccChoices = [
      ["all", "全部"],
      ["maya", "Maya"],
      ["blender", "Blender"],
      ...extraDccs,
    ];
    const dccBar = node("div", "seg-group", dccChoices.map(([id, label]) => {
      const mark = id === "all" ? null : ui().dccWatermark(id, {inline: true, tip: false});
      const b = node("button", "seg-btn", mark ? node("span", "flow", mark, label) : label);
      b.type = "button";
      b.setAttribute("aria-pressed", String(dccFilter === id));
      b.addEventListener("click", () => { ctx.gateDcc = id; draw(ctx); });
      return b;
    }));
    const sortBtn = btn(sortBy === "time" ? "按最新排序" : "按名称排序", () => {
      ctx.gateSort = sortBy === "time" ? "name" : "time";
      draw(ctx);
    }, {compact: true, title: "切换包体列表排序方式（默认最新导出置顶）"});

    const visibleItems = filteredPackages();
    const allVisibleSelected = visibleItems.length > 0 && visibleItems.every(it => ctx.gateSelectedDirs.has(it.package_dir));
    const selectedItems = packages.filter(it => ctx.gateSelectedDirs.has(it.package_dir));
    const bulkBar = ctx.gateManageMode ? node("div", "af-bulk-bar",
      node("div", "btn-row",
        btn(allVisibleSelected ? "取消全选" : "全选当前", () => {
          if (allVisibleSelected) visibleItems.forEach(it => ctx.gateSelectedDirs.delete(it.package_dir));
          else visibleItems.forEach(it => ctx.gateSelectedDirs.add(it.package_dir));
          draw(ctx);
        }, {compact: true, disabled: !visibleItems.length}),
        btn(`从列表移除 (${selectedItems.length})`, () => {
          const dirs = selectedItems.map(it => it.package_dir);
          dirs.forEach(d => ctx.gateSelectedDirs.delete(d));
          ctx.gateManageMode = false;
          action(ctx, "remove_packages", {packages: dirs});
        }, {compact: true, disabled: !selectedItems.length, title: "仅隐藏列表记录，保留磁盘文件"}),
        ui().button(`彻底删除 (${selectedItems.length})`, () => confirmDeletePackages(selectedItems),
          "btn-danger compact", "永久删除磁盘上的选中导出包体（需二次确认）"))
    ) : null;
    if (bulkBar) {
      const delBtn = bulkBar.querySelector(".btn-danger");
      if (delBtn) delBtn.disabled = !selectedItems.length;
    }

    const sidebar = node("section", "af-card",
      node("div", "bar-between",
        node("span", "card-title", ui().icon("box"), "包体来源"),
        node("span", "flow",
          ui().pill(`${packages.length} 个包体`),
          data.hidden_count ? btn(`恢复隐藏 (${data.hidden_count})`, () => action(ctx, "restore_hidden"),
            {ghost: true, compact: true, title: "重新显示此前从列表移除的包体"}) : null)),
      node("div", "btn-row",
        btn("选择包体目录", () => action(ctx, "pick"), {compact: true}),
        btn("刷新", () => action(ctx, "refresh"), {compact: true}),
        btn(node("span", "flow", ui().icon("listChecks"), ctx.gateManageMode ? "退出多选" : "多选管理"), () => {
          ctx.gateManageMode = !ctx.gateManageMode;
          if (!ctx.gateManageMode) ctx.gateSelectedDirs.clear();
          draw(ctx);
        }, {compact: true, disabled: !packages.length, title: "单选、多选或全选移除/删除旧导出包体"})),
      bulkBar,
      node("div", "bar-between",
        ui().switchControl("只看已选目录", data.manual_only, enabled => action(ctx, "manual_only", {enabled})),
        sortBtn),
      dccBar,
      search,
      list);

    const detail = node("div", "af-lib-detail");
    if (!selected.package_dir) {
      detail.append(node("section", "af-card intake",
        node("div", "intake-icon", ui().icon("box")),
        node("div", "section-title", "选择一个 Maya 或 Blender 导出的包体"),
        node("p", "quiet", "列表已按最新导出时间排序；同名包体自动标注「最新」并显示文件夹名与 UE 目标路径。")));
      return node("div", "af-lib-layout", sidebar, detail);
    }

    const confirmation = data.confirmation || {};
    if (confirmation.target_path) {
      const counts = confirmation.expected_counts || {};
      const overwrite = confirmation.overwrite_strategy || {};
      const summary = [
        `${counts.mesh_count ?? 0} 个网格`,
        `${counts.material_count ?? 0} 个材质实例`,
        `${counts.texture_count ?? 0} 张贴图`,
      ].join(" · ");
      const existing = confirmation.existing_assets || [];
      detail.append(node("section", "af-card confirm-card",
        node("div", "bar-between",
          node("span", "card-title", ui().dot("cyan"), "确认本次写入"),
          ui().pill(existing.length ? `覆盖 ${existing.length} 项已有资产` : "目标位置干净", existing.length ? "warn" : "ok")),
        infoBox([
          infoKV("包体", confirmation.asset_name),
          infoKV("UE 导入目录", confirmation.target_path),
          infoKV("预计写入", summary),
          infoKV("同名处理", [overwrite.mesh, overwrite.textures, overwrite.materials].filter(Boolean).join(" · ")),
        ]),
        node("p", "af-pre", existing.length ? existing.join("\n") : "目标路径尚无现有资产。"),
        node("div", "btn-row",
          btn("确认写入 UE", () => action(ctx, "apply", {options: ctx.gateOptions}), {primary: true}),
          btn("取消", () => action(ctx, "cancel")))));
    }

    const receipt = data.receipt || {};
    if (receipt.target_path) {
      const counts = receipt.result_counts || {};
      const elapsed = data.receipt_time_ms ? `${(data.receipt_time_ms / 1000).toFixed(2)} 秒` : "";
      detail.append(node("section", "af-card receipt-card",
        node("div", "bar-between",
          node("span", "card-title", ui().dot("online"), "导入完成"),
          node("div", "btn-row",
            ui().pill("已写入 UE", "ok"),
            btn("收起", () => action(ctx, "dismiss_receipt"), {compact: true, title: "收起本次导入完成提示"}))),
        node("div", "totals",
          node("div", "total-box", node("strong", "", String(counts.mesh_count ?? 0)), node("span", "", "静态网格")),
          node("div", "total-box", node("strong", "", String(counts.material_count ?? 0)), node("span", "", "材质实例")),
          node("div", "total-box", node("strong", "", String(counts.texture_count ?? 0)), node("span", "", "贴图"))),
        infoBox([infoKV("UE 目标目录", receipt.target_path), infoKV("耗时", elapsed)]),
        receipt.meshes?.[0] ? node("div", "af-pre", receipt.meshes[0]) : null,
        node("div", "btn-row",
          btn(node("span", "flow", ui().icon("shield"), "开始资产质检"), () => action(ctx, "open_review"), {primary: true}),
          receipt.meshes?.[0] ? btn("打开静态网格", () => action(ctx, "open_mesh")) : null,
          btn("继续选择包体", () => action(ctx, "dismiss_receipt")))));
    }

    const materialRows = (selected.materials || []).map(mat => node("div", "af-row-line",
      node("strong", "", mat.name || "未命名材质"),
      node("span", "quiet", `${mat.texture_set || "默认贴图组"} · ${mat.texture_count ?? 0} 张贴图`)));
    const textureRows = (selected.textures || []).map(tex => node("div", "af-row-line",
      node("span", "", tex.file_name || tex.usage || "贴图"),
      ui().pill(tex.usage || "贴图")));

    const reportHistory = (selected.recent_reports || []).map(row => node("div", "af-row-line",
      node("span", "", [row.kind_label || row.kind, row.status_label || row.status, row.timestamp].filter(Boolean).join(" · ")),
      row.can_open ? btn("定位报告", () => action(ctx, "report", {path: row.report_path}), {compact: true}) : null));

    const exportTimeDisplay = selected.display_time || selected.export_time_label || "";
    const detailDccMark = ui().dccWatermark(selected.source_dcc || selected.source_dcc_label, {inline: true, withLabel: true});

    detail.append(
      node("section", "af-card",
        node("div", "bar-between",
          node("div", "col-stack",
            node("div", "flow",
              node("div", "section-title", selected.asset_name),
              selected.package_name && selected.package_name !== selected.asset_name
                ? ui().pill(`目录：${selected.package_name}`) : null),
            node("div", "flow quiet",
              detailDccMark,
              detailDccMark ? node("span", "", "·") : null,
              node("span", "", [
                exportTimeDisplay ? `导出时间：${exportTimeDisplay}` : "",
                selected.last_import_status ? `导入状态：${selected.last_import_status}` : "",
                selected.profile_name ? `规则：${profileLabel(selected.profile_name)}` : "",
              ].filter(Boolean).join("  ·  ")))),
          riskPill(selected.risk_status)),
        addressStrip([
          {
            label: "UE 导入地址",
            value: selected.target_path || "/Game/Props",
            actions: [btn("复制", () => copyText(selected.target_path, "已复制 UE 目标目录。"), {compact: true})],
          },
          {
            label: "本地包体目录",
            value: selected.package_dir,
            actions: [
              btn("打开目录", () => action(ctx, "open_dir"), {compact: true, title: "在文件资源管理器中打开该包体目录"}),
              btn("复制", () => copyText(selected.package_dir, "已复制包体本地目录。"), {compact: true}),
            ],
          },
        ]),
        node("div", "totals",
          node("div", "total-box", node("strong", "", String(selected.mesh_count ?? 0)), node("span", "", "静态网格")),
          node("div", "total-box", node("strong", "", String(selected.material_count ?? 0)), node("span", "", "材质实例")),
          node("div", "total-box", node("strong", "", String(selected.texture_count ?? 0)), node("span", "", "贴图"))),
        selected.next_action ? node("p", "quiet", selected.next_action) : null,
        statusNotice("导入阻断", data.errors, "danger"),
        statusNotice("导入提醒", data.warnings, "warn"),
        node("div", "btn-row",
          btn("确认导入", () => action(ctx, "prepare", {options: ctx.gateOptions}), {primary: true, disabled: !data.can_prepare}),
          btn("检查包体", () => action(ctx, "check", {options: ctx.gateOptions})),
          btn("不写入验证", () => action(ctx, "dry_run", {options: ctx.gateOptions})),
          data.can_review ? btn("开始资产质检", () => action(ctx, "open_review")) : null,
          data.report_path ? btn("定位检查报告", () => action(ctx, "report", {path: data.report_path}), {ghost: true}) : null)),
      gateOptions(ctx, data),
      ui().fold("材质与贴图映射", node("div", "col-stack",
        materialRows.length ? materialRows : node("div", "af-empty-copy", "包体清单未列出材质槽。"),
        textureRows.length ? node("div", "af-separated", textureRows) : null),
        {icon: "layers", badge: `${selected.material_count ?? 0} 槽 · ${selected.texture_count ?? 0} 贴图`}),
      ui().fold("清单与历史排查", node("div", "col-stack",
        infoBox([
          infoKV("包体目录名", selected.package_name),
          infoKV("版本标记", selected.package_version_label),
          infoKV("清单文件", selected.manifest_path),
          infoKV("材质规则", profileLabel(selected.profile_name)),
          infoKV("最近刷新", data.refreshed_at),
        ]),
        node("div", "btn-row",
          btn("导出排查快照", () => action(ctx, "export_debug"), {compact: true}),
          data.debug_ready ? btn("定位排查快照", () => action(ctx, "reveal_debug"), {compact: true}) : null),
        reportHistory.length ? node("div", "af-separated", reportHistory) : null),
        {icon: "clock", badge: reportHistory.length ? `${reportHistory.length} 条记录` : "详情"})
    );
    return node("div", "af-lib-layout", sidebar, detail);
  }

  /* ======================== Page 3: 入库批审 (Review) ======================== */
  function reviewAction(ctx, operation, argument = "") {
    return action(ctx, operation, {argument});
  }

  function parseBatchLabel(batch) {
    const raw = String(batch.label || batch.id || "");
    const parts = raw.split("·").map(s => s.trim()).filter(Boolean);
    // e.g. "10 件资产", "第 1 轮", "12-02 12:08", "1c9e50dd"
    if (parts.length >= 4) {
      return {
        value: batch.id,
        label: `${parts[2]} · ${parts[0]}`,
        sub: `批次 #${parts[3]}`,
        badge: parts[1],
      };
    }
    return {value: batch.id, label: raw, sub: batch.id ? `批次 #${batch.id.slice(0, 8)}` : ""};
  }

  function openGroupPopover(ctx, anchor, existing = null, moveAssetPath = "") {
    const isEdit = !!existing;
    const nameInput = inputBox("text", existing?.name || "", "输入分组名称（如：武器主模型、待返修）…");
    const submit = () => {
      const name = nameInput.value.trim();
      if (!name) return;
      ui().closeOverlays();
      if (isEdit) {
        reviewAction(ctx, "rename_group", {group: existing.id, name, original_name: existing.name});
      } else {
        reviewAction(ctx, "create_group", moveAssetPath ? {name, path: moveAssetPath} : {name});
      }
    };
    nameInput.addEventListener("keydown", e => { if (e.key === "Enter") { e.preventDefault(); submit(); } });
    const panel = node("div", "af-pop-panel",
      node("div", "af-pop-head",
        node("span", "", isEdit ? "重命名分组" : "新建资产分组"),
        btn(ui().icon("x"), () => ui().closeOverlays(), {ghost: true, compact: true})),
      nameInput,
      node("div", "btn-row",
        btn(isEdit ? "保存名称" : "创建分组", submit, {primary: true, compact: true}),
        btn("取消", () => ui().closeOverlays(), {ghost: true, compact: true})));
    ui().openPopover(anchor, panel, {minWidth: 268});
    setTimeout(() => nameInput.focus(), 0);
  }

  function openTagPopover(ctx, anchor, data, assetRow = null, editTarget = null) {
    const tags = data.tags || [];
    const assigned = new Set(assetRow?.tags || []);
    let editing = editTarget;
    let pickedColor = editing?.color || ui().TAG_COLORS[0];

    const panel = node("div", "af-pop-panel");
    const renderPanel = () => {
      panel.replaceChildren();
      panel.append(node("div", "af-pop-head",
        node("span", "", editing ? `编辑标签 · ${editing.name}` : (assetRow ? "资产颜色标签" : "管理颜色标签")),
        btn(ui().icon("x"), () => ui().closeOverlays(), {ghost: true, compact: true})));

      if (!editing && tags.length) {
        const list = node("div", "af-popover-list");
        list.style.maxHeight = "168px";
        for (const tag of tags) {
          const isOn = assetRow ? assigned.has(tag.id) : false;
          const dotEl = node("span", "af-tag-dot");
          dotEl.style.background = tag.color;
          const editBtn = node("button", "af-icon-mini", ui().icon("edit"));
          editBtn.type = "button";
          editBtn.dataset.tooltip = "编辑标签名称与颜色";
          editBtn.addEventListener("click", e => {
            e.stopPropagation();
            editing = tag;
            pickedColor = tag.color;
            renderPanel();
          });
          const item = node("button", "af-pop-item",
            node("span", "af-pop-item-body", dotEl, node("span", "af-pop-title", tag.name)),
            isOn ? ui().icon("check", "af-pop-check") : null,
            editBtn);
          item.type = "button";
          item.setAttribute("aria-selected", String(isOn));
          item.addEventListener("click", () => {
            if (assetRow) {
              ui().closeOverlays();
              reviewAction(ctx, "set_tag", {path: assetRow.path, tag: tag.id, assigned: !isOn});
            } else {
              editing = tag;
              pickedColor = tag.color;
              renderPanel();
            }
          });
          list.append(item);
        }
        panel.append(list, node("div", "af-pop-sep"));
      }

      const nameInput = inputBox("text", editing?.name || "", editing ? "修改标签名称…" : "新建标签名（如：待返修、精模）…");
      const swatches = ui().colorSwatches(pickedColor, hex => { pickedColor = hex; });
      const save = () => {
        const name = nameInput.value.trim();
        if (!name) return;
        ui().closeOverlays();
        if (editing) {
          reviewAction(ctx, "update_tag", {
            tag: editing.id,
            name,
            color: pickedColor,
            original_name: editing.name,
            original_color: editing.color,
          });
        } else {
          reviewAction(ctx, "create_tag", assetRow
            ? {name, color: pickedColor, path: assetRow.path}
            : {name, color: pickedColor});
        }
      };
      nameInput.addEventListener("keydown", e => { if (e.key === "Enter") { e.preventDefault(); save(); } });

      panel.append(
        node("span", "label", editing ? "标签名称与颜色" : (assetRow ? "快速新建并打给此资产" : "新建颜色标签")),
        nameInput,
        swatches,
        node("div", "btn-row",
          btn(editing ? "保存修改" : (assetRow ? "创建并打标" : "创建标签"), save, {primary: true, compact: true}),
          editing ? btn("返回列表", () => { editing = null; pickedColor = ui().TAG_COLORS[0]; renderPanel(); }, {ghost: true, compact: true}) : null));
      setTimeout(() => nameInput.focus(), 0);
    };

    renderPanel();
    ui().openPopover(anchor, panel, {minWidth: 276});
  }

  function reviewRules(ctx, data) {
    const stock = data.stock_policy || {};
    const budget = data.batch_budget || {};
    const triangles = inputBox("number", stock.triangles ?? "");
    triangles.min = "1";
    const slots = inputBox("number", stock.material_slots ?? "");
    slots.min = "1";
    const batchTriangles = inputBox("number", budget.triangles ?? "");
    batchTriangles.min = "1";
    const batchSlots = inputBox("number", budget.material_slots ?? "");
    batchSlots.min = "1";

    const platformDd = ui().dropdown(
      (stock.platforms || []).map(item => ({value: item.id, label: item.label})),
      stock.platform,
      value => reviewAction(ctx, "rules_platform", value)
    );
    const profileDd = ui().dropdown(
      (stock.profiles || []).map(item => ({value: item.id, label: profileLabel(item.label)})),
      stock.profile,
      value => reviewAction(ctx, "rules_profile", value)
    );

    const body = node("div", "col-stack",
      node("div", "af-option-group",
        node("div", "af-option-group-title", "批审默认规则"),
        node("div", "af-field-grid",
          fieldLabel("目标平台", platformDd),
          fieldLabel("材质规则", profileDd),
          fieldLabel("默认三角面预算", triangles),
          fieldLabel("默认材质槽上限", slots)),
        node("div", "btn-row",
          btn("保存三角面预算", () => reviewAction(ctx, "rules_triangles", triangles.value), {compact: true}),
          btn("保存材质槽上限", () => reviewAction(ctx, "rules_material_slots", slots.value), {compact: true}))),
      data.batch_budget ? node("div", "af-option-group",
        node("div", "af-option-group-title", "当前批次预算覆盖"),
        node("div", "af-field-grid",
          fieldLabel("本批次三角面预算", batchTriangles),
          fieldLabel("本批次材质槽上限", batchSlots)),
        node("div", "btn-row",
          btn("按新预算复验本批次", () => reviewAction(ctx, "rules_batch_budget", {
            max_triangles: Number(batchTriangles.value),
            max_material_slots: Number(batchSlots.value),
          }), {primary: true, compact: true}))) : null);
    const badge = data.budget_summary
      ? `${data.platform || "PC"} · ${data.budget_summary}`
      : (stock.limits || "默认批审规则");
    return ui().fold("批审规则", body, {icon: "sliders", badge});
  }

  function issueCard(ctx, issue, selected) {
    const tone = issue.severity === "blocked" ? "danger" : (issue.severity === "fixable" ? "cyan" : "warn");
    const statusLabel = issue.severity === "blocked" ? "阻断" : (issue.severity === "fixable" ? "可修复" : "待核实");
    const actions = [];
    if (issue.can_fix) actions.push(btn("预览影响并修复", () => reviewAction(ctx, "preview", issue.id), {primary: true, compact: true}));
    if (issue.can_open) actions.push(btn(issue.open_label || "打开资产", () => reviewAction(ctx, "open_issue", issue.id), {compact: true}));
    if (selected.path) actions.push(btn("在内容浏览器定位", () => action(ctx, "locate_asset"), {compact: true}));
    return node("div", `diag-card ${tone}`,
      node("div", "bar-between", node("span", "sub-title", issue.title || issue.id), ui().pill(statusLabel, tone)),
      node("p", "quiet", issue.summary || ""),
      issue.impact ? node("p", "quiet", issue.impact) : null,
      issue.action ? node("p", "quiet", issue.action) : null,
      actions.length ? node("div", "btn-row", actions) : null);
  }

  function lookdevStatusText(info) {
    if (!info?.message) return "";
    if (info.status === "ready" && info.studio_ready === false) return "";
    return info.message;
  }

  function reviewLookdev(ctx, data) {
    const info = data.lookdev;
    if (!info) return null;
    const outcome = data.lookdev_result;
    const busy = outcome?.status === "opening";
    const enabled = info.status === "ready" && !busy;
    const cls = "btn-lookdev" + (enabled ? "" : " unavailable");
    const button = node("button", cls,
      ui().lookdevIcon(),
      busy ? "正在打开标准棚并居中取景…" : "LookDevSuite · 色彩与棚检");
    button.type = "button";
    button.disabled = !enabled;
    button.dataset.tooltip = enabled ? LOOKDEV_TIP : (outcome?.message || info.message || LOOKDEV_TIP);
    button.addEventListener("click", () => action(ctx, "lookdev"));
    const retry = outcome?.can_retry_panel
      ? btn("重新连接面板", () => action(ctx, "lookdev_retry"), {compact: true})
      : null;
    const banner = ui().lookdevBanner(
      outcome || (info.status !== "ready" ? info : null),
      data.name || "",
      outcome?.can_retry_panel ? () => action(ctx, "lookdev_retry") : null
    );
    return {button, retry, banner, note: banner ? "" : lookdevStatusText(info)};
  }

  function reviewPage(ctx, data) {
    const assets = data.assets || [];
    const groups = data.groups || [];
    const tags = data.tags || [];
    const byTag = new Map(tags.map(tag => [tag.id, tag]));
    const byGroup = new Map(groups.map(group => [group.id, group]));
    const selectedRow = assets.find(row => row.path === data.selected);
    const statusFilter = ctx.reviewStatus || "all";
    const activeTagFilter = ctx.reviewTag && byTag.has(ctx.reviewTag) ? ctx.reviewTag : "";

    // Custom pure-charcoal history batch selector (ZERO native blue <select>!)
    const batchOptions = (data.batches || []).map(parseBatchLabel);

    function openHistoryManagerModal() {
      const existing = document.querySelector("#afHistoryMgrMask");
      if (existing) existing.remove();
      ui().closeOverlays();
      const chosen = new Set();
      const mask = node("div", "modal-mask");
      mask.id = "afHistoryMgrMask";
      const close = () => {
        document.removeEventListener("keydown", onEsc);
        mask.remove();
      };
      const onEsc = e => { if (e.key === "Escape") close(); };
      document.addEventListener("keydown", onEsc);
      mask.addEventListener("click", e => { if (e.target === mask) close(); });

      const listEl = node("div", "af-history-modal-list");
      const selAllBtn = btn("全选", () => {}, {compact: true});
      const keepCurBtn = btn("选中其他旧批次", () => {
        chosen.clear();
        for (const opt of batchOptions) {
          if (opt.value && opt.value !== data.batch_id) chosen.add(opt.value);
        }
        redraw();
      }, {compact: true, disabled: batchOptions.length <= 1, title: "勾选除当前批次外的全部旧记录，一键清理测试残留"});
      const delSelBtn = ui().button("删除所选 (0)", () => {}, "btn-danger compact");

      function confirmDelete(ids, labels) {
        if (!ids.length) return;
        ui().confirmModal(
          `确认删除 ${ids.length} 条历史质检记录？`,
          "将永久删除这些批次的本地历史报告文件（JSON / HTML 返修单）。",
          `确认删除 (${ids.length})`,
          () => {
            close();
            action(ctx, "delete_batches", {batch_ids: ids});
          },
          {danger: true, details: labels, note: "仅清理本地质检历史报告，绝不会删除 UE 工程中的任何模型或贴图资产。"}
        );
      }

      selAllBtn.addEventListener("click", () => {
        const allPicked = batchOptions.length > 0 && batchOptions.every(opt => chosen.has(opt.value));
        chosen.clear();
        if (!allPicked) batchOptions.forEach(opt => chosen.add(opt.value));
        redraw();
      });
      delSelBtn.addEventListener("click", () => {
        const picked = batchOptions.filter(opt => chosen.has(opt.value));
        confirmDelete(picked.map(p => p.value), picked.map(p => `${p.label}${p.sub ? " · " + p.sub : ""}`));
      });

      function redraw() {
        const allPicked = batchOptions.length > 0 && batchOptions.every(opt => chosen.has(opt.value));
        selAllBtn.textContent = allPicked ? "取消全选" : "全选";
        delSelBtn.textContent = `删除所选 (${chosen.size})`;
        delSelBtn.disabled = chosen.size === 0;
        listEl.replaceChildren(...batchOptions.map(opt => {
          const isCur = opt.value === data.batch_id;
          const isSel = chosen.has(opt.value);
          const singleDel = ui().button(ui().icon("trash"), e => {
            e.stopPropagation();
            confirmDelete([opt.value], [`${opt.label}${opt.sub ? " · " + opt.sub : ""}`]);
          }, "af-icon-mini", "删除此条历史质检记录");
          const row = node("div", "af-history-modal-row" + (isSel ? " selected" : ""),
            node("div", "af-history-modal-main",
              ui().checkBox(isSel, next => {
                if (next) chosen.add(opt.value);
                else chosen.delete(opt.value);
                redraw();
              }),
              node("div", "af-history-modal-text",
                node("div", "flow",
                  node("span", "af-pop-title", opt.label),
                  isCur ? ui().pill("当前", "cyan") : null),
                opt.sub ? node("span", "af-pop-sub", opt.sub) : null)),
            singleDel);
          row.addEventListener("click", () => {
            if (chosen.has(opt.value)) chosen.delete(opt.value);
            else chosen.add(opt.value);
            redraw();
          });
          return row;
        }));
        if (!batchOptions.length) {
          listEl.replaceChildren(node("div", "af-empty-copy", "当前工程暂无历史质检批次记录。"));
        }
      }
      redraw();

      const panel = node("div", "modal-panel af-history-modal-panel",
        node("div", "modal-head",
          node("div", "modal-title", ui().icon("trash"), node("span", "", `管理历史质检批次 · 共 ${batchOptions.length} 条`)),
          ui().button(ui().icon("x"), close, "icon-btn")),
        node("div", "bar-between",
          node("div", "btn-row", selAllBtn, keepCurBtn),
          delSelBtn),
        listEl,
        node("p", "micro-note", "提示：此处仅管理 Saved/AssetForge 下的历史质检报告，不会改动或删除 UE 工程中的资产。"));
      mask.append(panel);
      document.body.append(mask);
    }

    const historyDd = ui().dropdown(
      batchOptions,
      data.batch_id || "",
      id => reviewAction(ctx, "batch", id),
      {
        placeholder: "选择历史批次…",
        searchable: true,
        searchPlaceholder: "搜索批次时间、数量或批号…",
        minWidth: 280,
        title: "切换查看或复验历史批审记录",
        footerAction: batchOptions.length ? {label: "管理 / 批量删除历史批次…", onClick: openHistoryManagerModal} : null,
      }
    );

    const search = inputBox("search", ctx.query.review, "搜索资产名、路径、分组或标签…");
    const statusChoices = [
      ["all", "全部"],
      ["blocked", "阻断"],
      ["fixable", "可修"],
      ["review", "待核"],
      ["pass", "通过"],
    ];
    const statusBar = node("div", "seg-group", statusChoices.map(([id, label]) => {
      const b = node("button", "seg-btn", label);
      b.type = "button";
      b.setAttribute("aria-pressed", String(statusFilter === id));
      b.addEventListener("click", () => { ctx.reviewStatus = id; draw(ctx); });
      return b;
    }));

    const list = node("div", "af-list-scroll");

    function showAssetContextMenu(event, row) {
      event.preventDefault();
      const groupItems = groups.map(g => ({
        label: `移入「${g.name}」`,
        icon: "folder",
        checked: row.group === g.id,
        disabled: row.group === g.id,
        onClick: () => reviewAction(ctx, "move_asset", {path: row.path, group: g.id}),
      }));
      if (row.group) {
        groupItems.push({
          label: "移出分组",
          icon: "x",
          onClick: () => reviewAction(ctx, "move_asset", {path: row.path, group: ""}),
        });
      }
      groupItems.push({
        label: "新建分组…",
        icon: "plus",
        onClick: () => openGroupPopover(ctx, event.currentTarget, null, row.path),
      });

      const assignedSet = new Set(row.tags || []);
      const tagItems = tags.map(t => ({
        label: t.name,
        color: t.color,
        checked: assignedSet.has(t.id),
        onClick: () => reviewAction(ctx, "set_tag", {path: row.path, tag: t.id, assigned: !assignedSet.has(t.id)}),
      }));
      tagItems.push({
        label: "新建彩色标签并打标…",
        icon: "plus",
        onClick: () => openTagPopover(ctx, event.currentTarget, data, row),
      });

      ui().contextMenu(event.clientX, event.clientY, [
        {title: "分组归类", items: groupItems},
        {title: "颜色标签（点击切换）", items: tagItems},
      ]);
    }

    function renderAssets() {
      const needle = (ctx.query.review || "").trim().toLowerCase();
      const matched = assets.filter(row => {
        if (statusFilter !== "all" && row.status !== statusFilter) return false;
        if (activeTagFilter && !(row.tags || []).includes(activeTagFilter)) return false;
        if (!needle) return true;
        const tagNames = (row.tags || []).map(id => byTag.get(id)?.name || "");
        const groupName = byGroup.get(row.group)?.name || "";
        return [row.name, row.path, row.label, groupName, ...tagNames]
          .some(v => String(v || "").toLowerCase().includes(needle));
      });

      function assetRow(row) {
        const rowTags = (row.tags || []).map(id => byTag.get(id)).filter(Boolean);
        const dccMark = ui().dccWatermark(row.source_dcc);
        const item = node("button", "af-list-item",
          node("div", "af-list-top",
            node("span", "af-list-name", row.name),
            ui().pill(row.label, row.status, row.status !== "pass")),
          (rowTags.length || dccMark)
            ? node("div", "af-list-tags",
                node("span", "af-list-tags-left", rowTags.map(t => ui().tagPill(t))),
                dccMark)
            : null);
        item.type = "button";
        item.dataset.tooltip = `${compactPath(row.path)}\n右键分组或打标签`;
        item.setAttribute("aria-pressed", String(row.path === data.selected));
        item.addEventListener("click", () => reviewAction(ctx, "select", row.path));
        item.addEventListener("contextmenu", e => showAssetContextMenu(e, row));
        return item;
      }

      const buckets = [];
      for (const group of groups) {
        const rows = matched.filter(row => row.group === group.id);
        if (needle && !rows.length) continue;
        const collapsed = needle ? ctx.filteredFolded.has(group.id) : Boolean(group.collapsed);
        const renameBtn = node("button", "af-icon-mini", ui().icon("edit"));
        renameBtn.type = "button";
        renameBtn.dataset.tooltip = "重命名分组";
        renameBtn.addEventListener("click", e => {
          e.stopPropagation();
          openGroupPopover(ctx, renameBtn, group);
        });
        const head = node("div", "af-group-head",
          node("span", "af-group-head-left",
            ui().icon("chev", "af-group-chev"),
            ui().icon(collapsed ? "folder" : "folderOpen"),
            node("span", "af-group-name", group.name)),
          node("span", "af-group-actions",
            ui().pill(String(rows.length)),
            renameBtn));
        head.setAttribute("aria-expanded", String(!collapsed));
        head.addEventListener("click", () => {
          if (needle) {
            if (collapsed) ctx.filteredFolded.delete(group.id);
            else ctx.filteredFolded.add(group.id);
            renderAssets();
          } else {
            reviewAction(ctx, "toggle_group", {group: group.id, collapsed: !collapsed});
          }
        });
        head.addEventListener("contextmenu", e => {
          e.preventDefault();
          ui().contextMenu(e.clientX, e.clientY, [{
            title: `分组 · ${group.name}`,
            items: [{label: "重命名分组", icon: "edit", onClick: () => openGroupPopover(ctx, head, group)}],
          }]);
        });
        const body = collapsed ? null : node("div", "af-group-items",
          rows.length ? rows.map(assetRow) : node("div", "af-empty-copy", "此分组暂无资产（右键资产可移入）"));
        buckets.push(node("div", "af-group-block", head, body));
      }

      const ungrouped = matched.filter(row => !byGroup.has(row.group));
      if (groups.length && ungrouped.length) {
        buckets.push(node("div", "af-group-block",
          node("div", "af-pop-section-label", `未分组 (${ungrouped.length})`),
          node("div", "col-stack", ungrouped.map(assetRow))));
      } else {
        buckets.push(...ungrouped.map(assetRow));
      }

      list.replaceChildren(...buckets);
      if (!matched.length && !groups.length) {
        list.replaceChildren(node("div", "af-empty-copy",
          assets.length ? "当前筛选条件下没有匹配资产。" : "先在内容浏览器选中资产，点击「检查选区」或「检查文件夹」。"));
      }
    }
    search.addEventListener("input", () => { ctx.query.review = search.value; renderAssets(); });
    renderAssets();

    const newGroupBtn = btn(node("span", "flow", ui().icon("plus"), "分组"), e => {
      openGroupPopover(ctx, e.currentTarget);
    }, {compact: true, disabled: !assets.length, title: "新建资产分类分组"});
    const manageTagBtn = btn(node("span", "flow", ui().icon("tag"), "标签"), e => {
      openTagPopover(ctx, e.currentTarget, data, null);
    }, {compact: true, disabled: !assets.length, title: "新建或管理颜色标签"});

    const tagFilterBar = tags.length ? node("div", "af-tag-filter-bar",
      ...tags.map(t => ui().tagPill(t, {
        clickable: true,
        active: activeTagFilter === t.id,
        title: activeTagFilter === t.id ? "点击取消按此标签筛选" : `按标签「${t.name}」筛选`,
        onClick: () => { ctx.reviewTag = activeTagFilter === t.id ? "" : t.id; draw(ctx); },
      })),
      activeTagFilter ? btn("清除", () => { ctx.reviewTag = ""; draw(ctx); }, {ghost: true, compact: true}) : null
    ) : null;

    const sidebar = node("section", "af-card",
      node("div", "bar-between",
        node("span", "card-title", ui().icon("shield"), "批次资产"),
        node("span", "af-sidebar-head-actions", newGroupBtn, manageTagBtn)),
      node("div", "quiet", data.summary || "暂无检查批次"),
      node("div", "btn-row",
        btn("检查选区", () => reviewAction(ctx, "scan"), {primary: true, compact: true}),
        btn("检查文件夹", () => reviewAction(ctx, "folders"), {compact: true}),
        btn("批次报告", () => reviewAction(ctx, "report"), {compact: true, disabled: !data.can_report})),
      node("div", "af-history-row",
        historyDd,
        btn(ui().icon("refresh"), () => reviewAction(ctx, "history"), {compact: true, title: "刷新历史批次"}),
        btn(ui().icon("trash"), openHistoryManagerModal, {compact: true, disabled: !batchOptions.length, title: "单选、多选或全选删除旧质检批次记录"})),
      search,
      statusBar,
      tagFilterBar,
      list);

    const detail = node("div", "af-lib-detail", reviewRules(ctx, data));
    if (!data.path) {
      detail.append(node("section", "af-card intake",
        node("div", "intake-icon", ui().icon("shield")),
        node("div", "section-title", "选择一个资产查看诊断详情"),
        node("p", "quiet", "点击上方「检查选区」或「检查文件夹」发起体检；可在左侧直接建分组、打彩色标签或右键资产归类。")));
      return node("div", "af-lib-layout", sidebar, detail);
    }

    const lookdev = reviewLookdev(ctx, data);
    const issues = data.issues || [];
    const passed = data.passed || [];
    const blockerCount = issues.filter(i => i.severity === "blocked").length;

    // First-class inline Group + Color Tags strip right inside the detail header!
    const currentGroupId = selectedRow?.group || "";
    const groupDd = ui().dropdown(
      [{value: "", label: "未分组"}, ...groups.map(g => ({value: g.id, label: g.name}))],
      currentGroupId,
      value => reviewAction(ctx, "move_asset", {path: data.path, group: value}),
      {
        compact: true,
        icon: "folder",
        title: "将当前资产归入或移出分类分组",
        footerAction: {
          label: "新建分组…",
          onClick: trigger => openGroupPopover(ctx, trigger, null, data.path),
        },
      }
    );
    const assignedTags = (selectedRow?.tags || []).map(id => byTag.get(id)).filter(Boolean);
    const addTagBtn = node("button", "af-tag-add-btn", ui().icon("plus"), "添加标签");
    addTagBtn.type = "button";
    addTagBtn.dataset.tooltip = "添加或新建颜色标签";
    addTagBtn.addEventListener("click", () => openTagPopover(ctx, addTagBtn, data, selectedRow || {path: data.path, tags: []}));

    const inlineMetaTagBar = node("div", "af-meta-tag-bar",
      groupDd,
      node("span", "af-meta-tag-sep"),
      node("div", "af-meta-tag-list",
        ...assignedTags.map(t => ui().tagPill(t, {
          onRemove: () => reviewAction(ctx, "set_tag", {path: data.path, tag: t.id, assigned: false}),
        })),
        addTagBtn));

    const reviewDccMark = ui().dccWatermark(data.source_dcc, {inline: true, withLabel: true});
    detail.append(node("section", "af-card",
      node("div", "bar-between",
        node("div", "col-stack",
          node("div", "section-title", data.name || data.path),
          node("div", "flow quiet",
            reviewDccMark,
            (reviewDccMark && data.asset_summary) ? node("span", "", "·") : null,
            data.asset_summary ? node("span", "", data.asset_summary) : null)),
        blockerCount
          ? ui().pill(`${blockerCount} 项阻断`, "danger", true)
          : issues.length ? ui().pill(`${issues.length} 项待核`, "warn", true) : ui().pill("已通过", "ok", true)),
      inlineMetaTagBar,
      addressStrip([
        {
          label: "UE 资产路径",
          value: data.path,
          actions: [
            btn("复制", () => copyText(data.path, "已复制 UE 资产路径。"), {compact: true}),
            btn("定位", () => action(ctx, "locate_asset"), {compact: true, title: "在 UE 内容浏览器中定位此资产"}),
          ],
        },
        data.source_dir ? {
          label: data.source_kind || "本地目录",
          value: data.source_dir,
          actions: [
            btn("打开目录", () => action(ctx, "open_dir"), {compact: true, title: "在文件资源管理器中打开本地目录"}),
          ],
        } : null,
      ]),
      infoBox([
        infoKV(data.updated_kind || "最近检查", data.updated_at),
        infoKV("材质规则", profileLabel(data.profile)),
        infoKV("目标平台", data.platform),
        infoKV("批次预算", data.budget_summary),
      ]),
      node("div", "btn-row",
        btn("复验当前资产", () => reviewAction(ctx, "recheck"), {primary: true}),
        btn("打开返修单", () => reviewAction(ctx, "open_report"), {disabled: !data.can_report}),
        lookdev?.button,
        lookdev?.retry),
      lookdev?.banner || (lookdev?.note ? node("p", "quiet", lookdev.note) : null)));

    if (data.fix) {
      detail.append(node("section", "af-card confirm-card",
        node("div", "bar-between",
          node("span", "card-title", ui().dot("cyan"), "确认本次修复"),
          ui().pill("等待确认", "cyan")),
        ...(data.plans || []).map(item => node("div", "af-row-line",
          node("strong", "", item.title || "修复项"),
          node("span", "quiet", [item.before, "→", item.after, item.impact].filter(Boolean).join(" ")))),
        node("div", "btn-row",
          btn("确认修改并复扫", () => reviewAction(ctx, "apply"), {primary: true}),
          btn("取消", () => reviewAction(ctx, "cancel")))));
    }

    if (data.changes?.length) {
      detail.append(node("section", "af-card receipt-card",
        node("div", "card-title", ui().dot("online"), "本轮已修复"),
        ...data.changes.map(item => node("div", "af-row-line",
          node("strong", "", item.title || "已修改"),
          node("span", "quiet", [item.before, "→", item.after].filter(Boolean).join(" "))))));
    }

    detail.append(node("section", "af-card",
      node("div", "bar-between",
        node("span", "card-title", issues.length ? `待处理问题 · ${issues.length}` : "检查结果"),
        ui().pill(issues.length ? `${issues.length} 项` : "0 项问题", blockerCount ? "danger" : (issues.length ? "warn" : "ok"))),
      issues.length
        ? node("div", "col-stack", issues.map(issue => issueCard(ctx, issue, data)))
        : node("p", "quiet", "检查通过，无待处理问题。")));

    if (passed.length) {
      detail.append(ui().fold(`已通过检查 · ${passed.length}`,
        node("div", "col-stack", passed.map(item => node("div", "af-row-line",
          node("span", "flow", ui().dot("online"), node("strong", "", item.title || item.id)),
          node("span", "quiet", item.summary || "通过")))),
        {dot: "online", badge: `${passed.length} 项通过`}));
    }

    return node("div", "af-lib-layout", sidebar, detail);
  }

  /* ======================== Lifecycle & Polling ======================== */
  function visible(ctx) {
    return document.body.contains(ctx.panel) && ctx.panel.dataset.currentMode === ctx.mode;
  }

  function scheduleLookdevStatus(ctx) {
    clearTimeout(ctx.poll);
    if (ctx.mode !== "review" || ctx.busy || !visible(ctx)) return;
    if (ctx.data.review?.lookdev_result?.status === "opening") {
      ctx.poll = setTimeout(() => action(ctx, "lookdev_status"), 500);
    }
  }

  function draw(ctx) {
    if (!ctx.mode || !visible(ctx)) return;
    ui().closeOverlays();
    const state = ctx.data[ctx.mode];
    const listScroll = ctx.panel.querySelector(".af-list-scroll")?.scrollTop || 0;
    if (state) {
      const page = ctx.mode === "gate" ? gatePage(ctx, state) : reviewPage(ctx, state);
      ctx.panel.replaceChildren(node("div", "af-library", page));
      const msg = ctx.notice || state.message;
      if (msg) ui().setStatus(msg, ctx.notice ? "warn" : "online");
    } else {
      ctx.panel.replaceChildren(node("div", "af-library",
        node("section", "af-card intake",
          node("div", "section-title", ctx.busy ? "正在连接 Unreal Editor…" : "工作台暂未就绪"),
          ctx.busy ? null : btn("重新连接", () => action(ctx, "open"), {primary: true}))));
    }
    const list = ctx.panel.querySelector(".af-list-scroll");
    if (list) list.scrollTop = listScroll;
    scheduleLookdevStatus(ctx);
  }

  function createContext(panel) {
    const ctx = {
      panel, data: {}, busy: false, notice: "",
      query: {gate: "", review: ""},
      filteredFolded: new Set(),
      gateDcc: "all", gateSort: "time",
      reviewStatus: "all", reviewTag: "",
    };
    ctx.run = async (operation, params) => {
      if (ctx.busy || !visible(ctx)) return;
      ctx.busy = true;
      ctx.notice = "";
      clearTimeout(ctx.poll);
      const kind = operation.split(".")[0];
      let quietStatus = false;
      ctx.panel.setAttribute("aria-busy", "true");
      if (operation !== "review.lookdev_status") {
        ui().setStatus(
          operation === "gate.pick" ? "等待系统文件窗口…"
            : operation === "review.lookdev" ? "正在唤起 LookDevSuite…" : "正在处理…",
          "cyan"
        );
      }
      try {
        const result = await ctx.request(operation, params);
        if (!result || (!result[kind] && !result.message)) throw new Error("工作台没有返回当前操作的结果。");
        if (operation === "review.lookdev_status" && !result.message) {
          const prev = ctx.data.review?.lookdev_result;
          const next = result.review?.lookdev_result;
          quietStatus = !!prev && !!next && prev.status === next.status && prev.message === next.message;
        }
        if (result.gate) ctx.data.gate = result.gate;
        if (result.review) ctx.data.review = result.review;
        if (ctx.mode === kind) ctx.notice = result.message || "";
      } catch (error) {
        if (ctx.mode === kind) ctx.notice = error.message || "无法连接 Unreal Editor，请重新打开工作台。";
      } finally {
        ctx.busy = false;
        ctx.panel.removeAttribute("aria-busy");
        if (quietStatus) scheduleLookdevStatus(ctx);
        else draw(ctx);
        if (ctx.mode !== kind && !ctx.data[ctx.mode] && visible(ctx)) action(ctx, "open");
      }
    };
    return ctx;
  }

  function render(panel, mode, state, request) {
    const next = mode === "package" ? "gate" : mode;
    if (!panel || (next !== "gate" && next !== "review")) return;
    const ctx = workspaces.get(panel) || createContext(panel);
    ctx.mode = next;
    ctx.request = request;
    if (state?.gate) ctx.data.gate = state.gate;
    if (state?.review) ctx.data.review = state.review;
    ctx.notice = state?.message || "";
    workspaces.set(panel, ctx);
    if (!ctx.data[next] && !ctx.busy) action(ctx, "open");
    draw(ctx);
  }

  window.assetForgeLibrary = {render};
})();
