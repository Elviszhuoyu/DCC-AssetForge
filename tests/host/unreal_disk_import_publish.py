"""Run from a designated QA Unreal Editor with ASSET_FORGE_QA_PROJECT set.

The successful synthetic batch stays under /Game/AssetForgeQA for inspection.
This tests the native publisher, independent of FBX import and presentation.
"""

import json
import os
from pathlib import Path
from uuid import uuid4

import unreal


_PROJECT_NAMES = {
    "5.6.1": "AssetForgeAutomation.uproject",
    "5.8.4": "sandbox_ue58.uproject",
}
_SLOTS = ("01_Head", "02_Body", "03_Base")
_ROLES = ("BC", "NRM", "ORM")
_MESH_NAME = "SM_PublisherFixture"


def _fixed_project():
    engine = unreal.SystemLibrary.get_engine_version().split("-", 1)[0]
    project = Path(unreal.Paths.get_project_file_path()).resolve()
    expected = os.environ.get("ASSET_FORGE_QA_PROJECT")
    if (
        not expected
        or project != Path(expected).resolve()
        or project.name != _PROJECT_NAMES.get(engine)
    ):
        raise RuntimeError("Run this smoke test only in the designated QA editor.")
    return project, engine


def _record(owned, asset, name):
    if asset is None:
        raise RuntimeError(f"Cannot create fixture asset {name}.")
    owned.append(asset)
    return asset


def _create_batch(target, owned, with_mesh):
    tools = unreal.AssetToolsHelpers.get_asset_tools()
    cube = unreal.load_asset("/Engine/BasicShapes/Cube")
    source_texture = unreal.load_asset("/Engine/EngineResources/DefaultTexture")
    parent = unreal.load_asset("/Engine/BasicShapes/BasicShapeMaterial")
    if not isinstance(cube, unreal.StaticMesh) or not isinstance(source_texture, unreal.Texture2D) or parent is None:
        raise RuntimeError("Expected stock editor fixture assets are unavailable.")

    instances = []
    for slot in _SLOTS:
        name = f"MI_PublisherFixture_{slot}"
        instance = _record(
            owned,
            tools.create_asset(name, target, unreal.MaterialInstanceConstant, unreal.MaterialInstanceConstantFactoryNew()),
            name,
        )
        unreal.MaterialEditingLibrary.set_material_instance_parent(instance, parent)
        instances.append(instance)

        if with_mesh:
            for role in _ROLES:
                name = f"T_PublisherFixture_{slot}_{role}"
                _record(owned, tools.duplicate_asset(name, target, source_texture), name)

    if with_mesh:
        mesh = _record(owned, tools.duplicate_asset(_MESH_NAME, target, cube), _MESH_NAME)
        mesh.set_editor_property(
            "static_materials",
            [
                unreal.StaticMaterial(material_interface=instance, material_slot_name=slot)
                for slot, instance in zip(_SLOTS, instances)
            ],
        )
        if [mesh.get_material(index) for index in range(len(_SLOTS))] != instances:
            raise RuntimeError("The prepared fixture mesh does not reference all three instances.")


def _run_batch(project, suffix, with_mesh):
    commit = unreal.AssetForgeDiskImportCommit
    registry = unreal.AssetRegistryHelpers.get_asset_registry()
    target = f"/Game/AssetForgeQA/Publisher_{suffix}_{uuid4().hex[:8]}"
    directory = project.parent / "Content" / target.removeprefix("/Game/")
    if commit.check_target(target) != "available":
        raise RuntimeError(f"Unexpected existing QA destination {target}.")

    owned = []
    published = False
    try:
        _create_batch(target, owned, with_mesh)
        attempted = [f"{target}/{asset.get_name()}" for asset in owned]
        if directory.exists():
            raise RuntimeError("Fixture prep wrote files before native publication.")
        result = commit.publish(target, owned if with_mesh else owned[:-1])
        published = result in ("published", "published_needs_refresh")

        if with_mesh:
            if result != "published":
                raise RuntimeError(f"Native publisher reported {result}.")
            expected_assets = {asset.get_name() for asset in owned}
            actual_assets = {file.stem for file in directory.glob("*.uasset")}
            registry_assets = {
                str(data.asset_name) for data in registry.get_assets_by_path(target, False, True)
            }
            if len(expected_assets) != 13 or actual_assets != expected_assets or registry_assets != expected_assets:
                raise RuntimeError("The 13 expected packages must all be present on disk and in the registry.")
            if commit.check_target(target) != "occupied":
                raise RuntimeError("Published target must block an overwrite.")
        else:
            if result != "unexpected_assets":
                raise RuntimeError(f"An incomplete package plan reported {result}.")
            if not commit.discard(target, owned, attempted):
                raise RuntimeError("The native bridge did not discard the rejected material instances.")
            owned.clear()
            if directory.exists() or registry.get_assets_by_path(target, False, False):
                raise RuntimeError("The rejected batch left files or asset registry entries.")
            if commit.check_target(target) != "available":
                raise RuntimeError("The rejected batch left packages loaded in the target.")
        return {"target": target, "result": result, "asset_count": len(owned)}
    finally:
        if not published and owned:
            attempted = [f"{target}/{asset.get_name()}" for asset in owned]
            if not commit.discard(target, owned, attempted):
                raise RuntimeError(f"Could not verify fixture cleanup under {target}.")


def main():
    project, engine = _fixed_project()
    result = {
        "engine": engine,
        "rollback": _run_batch(project, "Rollback", with_mesh=False),
        "published": _run_batch(project, "Complete", with_mesh=True),
    }
    unreal.log("AssetForge publisher host smoke: " + json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
