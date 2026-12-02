"""Author the AssetForge browser shell in Unreal Editor.

For unattended creation, pass this per-process setting to Unreal:
-ini:Editor:[/Script/Blutility.EditorUtilityWidgetProjectSettings]:bUseWidgetTemplateSelector=False
"""

from asset_forge.unreal.web_workbench_host import BROWSER_NAME, WIDGET_ASSET


def create_widget(unreal):
    library = unreal.EditorAssetLibrary
    if library.does_asset_exist(WIDGET_ASSET):
        raise RuntimeError("AssetForge already has a workbench blueprint. This command does not overwrite it.")
    folder, name = WIDGET_ASSET.rsplit("/", 1)
    factory = unreal.EditorUtilityWidgetBlueprintFactory()
    asset = unreal.AssetToolsHelpers.get_asset_tools().create_asset(name, folder, None, factory)
    if asset is None:
        raise RuntimeError("Unreal did not create the Editor Utility Widget.")

    tree = unreal.find_object(asset, "WidgetTree")
    if tree is None:
        raise RuntimeError("Unreal did not expose the editor utility widget tree.")
    root = next(
        (canvas for canvas in unreal.ObjectIterator(unreal.CanvasPanel) if canvas.get_outer() == tree),
        None,
    )
    if root is None:
        raise RuntimeError("Editor utility canvas missing. Set the per-process INI override documented above.")

    browser = unreal.new_object(unreal.WebBrowser, outer=tree, name=BROWSER_NAME)
    browser.set_editor_property("initial_url", "about:blank")
    slot = root.add_child_to_canvas(browser)
    if slot is None:
        raise RuntimeError("Unreal did not attach the browser to the canvas.")
    anchors = unreal.Anchors()
    anchors.set_editor_property("minimum", unreal.Vector2D(0, 0))
    anchors.set_editor_property("maximum", unreal.Vector2D(1, 1))
    slot.set_anchors(anchors)
    slot.set_offsets(unreal.Margin(0, 0, 0, 0))

    unreal.BlueprintEditorLibrary.compile_blueprint(asset)
    default_widget = unreal.get_default_object(asset.generated_class())
    default_widget.set_editor_property("tab_display_name", "AssetForge 工作台")
    if not library.save_asset(WIDGET_ASSET, only_if_is_dirty=False):
        raise RuntimeError("Unreal did not save the AssetForge workbench blueprint.")
    unreal.log("AssetForge editor workbench blueprint saved: " + WIDGET_ASSET)
    return asset


if __name__ == "__main__":
    import unreal

    create_widget(unreal)
