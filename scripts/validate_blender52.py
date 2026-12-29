# Copyright (C) 2026 Kenneth Peters
#
# SPDX-License-Identifier: GPL-3.0-or-later

from pathlib import Path
import shutil
import sys
import tempfile

import bpy
from mathutils import Vector


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import io_scene_lwo  # noqa: E402
from io_scene_lwo import lwoObject  # noqa: E402


def clear_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def fixture_files():
    roots = (
        ROOT / "tests" / "basic" / "src",
        ROOT / "tests" / "assimp" / "src",
        ROOT / "tests" / "lwo_interceptor" / "src",
    )
    return sorted(
        path
        for root in roots
        for path in root.rglob("*")
        if path.is_file() and path.suffix.lower() in {".lwo", ".lwo2", ".lwo3"}
    )


def reset_importer(cancel_search):
    clear_scene()
    ch = bpy.types.Scene.ch
    ch.search_paths = []
    ch.cancel_search = cancel_search
    ch.recursive = True
    ch.images = {}
    return ch


def import_fixture(relative_path):
    reset_importer(cancel_search=True)

    path = ROOT / relative_path
    result = bpy.ops.import_scene.lwo(filepath=str(path))
    if result != {"FINISHED"}:
        raise RuntimeError(f"operator returned {result}")

    mesh_objects = [obj for obj in bpy.data.objects if obj.type == "MESH"]
    if not mesh_objects:
        raise RuntimeError("no mesh object was created")
    return mesh_objects


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def validate_version():
    require(
        io_scene_lwo.bl_info["version"] == (2, 0, 0),
        f"unexpected add-on version {io_scene_lwo.bl_info['version']}",
    )


def validate_lwo3_geometry():
    mesh = import_fixture("tests/basic/src/LWO3/box/box1.lwo")[0].data
    require(len(mesh.vertices) == 8, "LWO3 box should have 8 vertices")
    require(len(mesh.polygons) == 6, "LWO3 box should have 6 polygons")
    require(len(mesh.materials) == 6, "LWO3 box should have 6 materials")


def validate_lwo3_uv_texture():
    mesh = import_fixture("tests/basic/src/LWO3/box/box1-uv.lwo")[0].data
    require("Texture" in mesh.uv_layers, "LWO3 Texture UV map is missing")
    image_nodes = [
        node
        for material in mesh.materials
        for node in material.node_tree.nodes
        if node.bl_idname == "ShaderNodeTexImage"
    ]
    require(image_nodes, "LWO3 image texture node is missing")
    require(
        any(node.outputs["Color"].is_linked for node in image_nodes),
        "LWO3 image texture is not connected to a material",
    )


def validate_color_attributes():
    mesh = import_fixture(
        "tests/assimp/src/LWO/LWO2/box_2vc_1unused.lwo"
    )[0].data
    attribute = mesh.color_attributes.get("Vertex Color 0")
    require(attribute is not None, "Vertex Color 0 attribute is missing")
    require(attribute.domain == "CORNER", "vertex color domain should be CORNER")
    require(
        attribute.data_type == "FLOAT_COLOR",
        "vertex color type should be FLOAT_COLOR",
    )


def validate_custom_normals():
    mesh = import_fixture(
        "tests/assimp/src/LWO/LWO2/ModoExport_vertNormals.lwo"
    )[0].data
    attribute = mesh.attributes.get("custom_normal")
    require(attribute is not None, "custom_normal attribute is missing")
    require(attribute.domain == "CORNER", "custom normals should use CORNER domain")
    require(
        attribute.data_type == "FLOAT_VECTOR",
        "custom normals should use FLOAT_VECTOR data",
    )
    require(mesh.has_custom_normals, "custom vertex normals are missing")


def validate_geometry(mesh_objects):
    """Blender's validate() returns True when it had to repair the mesh."""
    for obj in mesh_objects:
        require(not obj.data.validate(), f"{obj.name} has invalid geometry")


def validate_polygon_with_hole():
    path = "tests/assimp/src/LWO/LWO2/concave_polygon.lwo"
    mesh = import_fixture(path)[0].data

    source = lwoObject(str(ROOT / path))
    source.read(bpy.types.Scene.ch)
    layer = source.layers[0]
    require(
        any(len(set(polygon)) != len(polygon) for polygon in layer.pols),
        "fixture no longer contains a polygon that repeats a point",
    )
    expected = Vector((0.0, 0.0, 0.0))
    for polygon in layer.pols:
        points = [Vector(layer.pnts[index]) for index in polygon]
        for index, point in enumerate(points):
            expected += points[index - 1].cross(point) / 2.0
    actual = Vector((0.0, 0.0, 0.0))
    for polygon in mesh.polygons:
        actual += polygon.normal * polygon.area
    require(
        (actual - expected).length < 1e-3 * expected.length,
        f"polygon area changed from {expected.length} to {actual.length}",
    )


def validate_nested_layers():
    import_fixture("tests/assimp/src/LWO/LWO2/hierarchy_smoothed.lwo")
    grandchild = bpy.data.objects["GrandChildOfRoot0"]
    require(grandchild.parent.parent is not None, "layer is not nested")
    location = grandchild.matrix_world.translation
    require(
        (location - Vector((3.25, 1.75, 3.1))).length < 1e-4,
        f"nested layer is at {tuple(location)}",
    )


def validate_procedural_textures():
    import_fixture(
        "tests/assimp/src/LWO/LWO2/LWSReferences/QuickDraw--Arm-Tip.lwo"
    )
    material = bpy.data.materials["QuickDraw_Plating_Dark"]
    images = [node for node in material.node_tree.nodes if node.type == "TEX_IMAGE"]
    require(not images, "procedural texture was given an image")


def validate_missing_image_prompt():
    prompts = []
    original_prompt = io_scene_lwo._prompt_for_images
    io_scene_lwo._prompt_for_images = prompts.append
    try:
        with tempfile.TemporaryDirectory() as temp:
            empty = Path(temp, "empty")
            images = Path(temp, "images")
            objects = Path(temp, "objects")
            for folder in (empty, images, objects):
                folder.mkdir()
            source = ROOT / "tests" / "basic" / "src" / "LWO2" / "box"
            shutil.copy(source / "box1-uv.lwo", objects)
            shutil.copy(source / "cc0.png", images)

            def start_import():
                ch = reset_importer(cancel_search=False)
                lwo = lwoObject(str(objects / "box1-uv.lwo"))
                lwo.read(ch)
                bpy.types.Scene.lwo = lwo

            def meshes():
                return [obj for obj in bpy.data.objects if obj.type == "MESH"]

            start_import()
            bpy.ops.wm.lwo_open_browser(directory=str(empty))
            require(len(prompts) == 1, "missing image did not prompt again")
            bpy.ops.wm.lwo_open_browser(directory=str(images))
            require(len(meshes()) == 1, "second folder did not finish the import")
            require("cc0.png" in bpy.data.images, "second folder's image is missing")

            start_import()
            io_scene_lwo._finish_without_images()
            require(len(meshes()) == 1, "cancelling the prompt lost the import")
            require(
                not bpy.types.Scene.ch.cancel_search,
                "cancelling one prompt disabled later prompts",
            )
            clear_scene()
    finally:
        io_scene_lwo._prompt_for_images = original_prompt
        bpy.types.Scene.lwo = None


def main():
    io_scene_lwo.register()
    failures = []
    imported = 0

    try:
        for path in fixture_files():
            try:
                validate_geometry(import_fixture(path.relative_to(ROOT)))
                imported += 1
                print(f"PASS {path.relative_to(ROOT)}")
            except Exception as error:
                failures.append((str(path.relative_to(ROOT)), error))
                print(f"FAIL {path.relative_to(ROOT)}: {error}")

        feature_checks = (
            ("add-on version", validate_version),
            ("LWO3 geometry and materials", validate_lwo3_geometry),
            ("LWO3 UV texture nodes", validate_lwo3_uv_texture),
            ("Blender 5.2 color attributes", validate_color_attributes),
            ("Blender 5.2 custom normals", validate_custom_normals),
            ("polygon with a hole", validate_polygon_with_hole),
            ("nested layer positions", validate_nested_layers),
            ("procedural textures", validate_procedural_textures),
            ("missing image prompt", validate_missing_image_prompt),
        )
        for label, check in feature_checks:
            try:
                check()
                print(f"PASS {label}")
            except Exception as error:
                failures.append((label, error))
                print(f"FAIL {label}: {error}")
    finally:
        clear_scene()
        io_scene_lwo.unregister()

    print(
        f"Validated {imported} files and {len(feature_checks)} feature checks; "
        f"{len(failures)} failures"
    )
    if failures:
        summary = "\n".join(f"{label}: {error}" for label, error in failures)
        raise RuntimeError(f"BlenderLight fixture validation failed:\n{summary}")


if __name__ == "__main__":
    main()
