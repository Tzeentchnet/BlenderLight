# Copyright (C) 2026 Kenneth Peters
#
# SPDX-License-Identifier: GPL-3.0-or-later

import math
import os
from pathlib import Path
import shutil
import struct
import sys
import tempfile
import tomllib

import bpy
from mathutils import Vector


ROOT = Path(__file__).resolve().parents[1]
for folder in (ROOT, ROOT / "scripts"):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))

import io_scene_lwo  # noqa: E402
from io_scene_lwo import lwoObject  # noqa: E402
from io_scene_lwo.find_files import ImageFinder  # noqa: E402
import synthetic_lwo as lwo  # noqa: E402

# The gray that LightWave gives to surfaces without a color.
DEFAULT_COLOR = 0.78431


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


def in_folder(check):
    """Return the check with a temporary folder as its argument."""

    def run():
        with tempfile.TemporaryDirectory() as folder:
            check(folder)
            clear_scene()

    return run


def reset_importer():
    clear_scene()
    ch = bpy.types.Scene.ch
    ch.search_paths = []
    ch.recursive = True
    ch.images = {}
    return ch


def import_fixture(relative_path):
    reset_importer()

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
    manifest = tomllib.loads(
        (ROOT / "io_scene_lwo" / "blender_manifest.toml").read_text("utf-8")
    )
    version = ".".join(str(part) for part in io_scene_lwo.bl_info["version"])
    require(
        version == manifest["version"],
        f"bl_info has version {version}, the manifest has {manifest['version']}",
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
    require(len(mesh.polygons) == 2, f"a flat hole takes {len(mesh.polygons)} faces")


def validate_bent_polygon_with_hole(folder):
    """Blender could fold a large bent face in another place, so it has flat ones."""
    outer = ((-2, -2), (0, -2), (2, -2), (2, 2), (0, 2), (-2, 2))
    inner = ((-1, -1), (-1, 1), (0, 1), (1, 1), (1, -1), (0, -1))
    points = [(x, 0.6 * abs(x), z) for x, z in (*outer, *inner)]
    mesh = import_synthetic(
        folder,
        "bent.lwo",
        b"LWO2",
        lwo.layer(),
        lwo.points(points),
        lwo.polygons([(0, 1, 2, 3, 4, 5, 0, 6, 11, 10, 9, 8, 7, 6)]),
    ).data
    for face in mesh.polygons:
        corners = [mesh.vertices[index].co for index in face.vertices]
        height = max(abs(face.normal.dot(corner - corners[0])) for corner in corners)
        require(height < 1e-4, f"a face with {len(corners)} corners is bent by {height}")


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
    nodes = bpy.data.materials["QuickDraw_Plating_Dark"].node_tree.nodes
    types = {node.type for node in nodes}
    require("TEX_IMAGE" not in types, "procedural texture was given an image")
    require("TEX_NOISE" in types, "procedural texture has no noise")
    (place,) = [node for node in nodes if node.type == "MAPPING"]
    size = place.inputs["Scale"].default_value
    require(close(size, (0.3, 0.3, 0.3)), f"procedural texture has the size {size[:]}")
    (opacity,) = [node for node in nodes if node.type == "MATH"]
    require(close(opacity.inputs[1].default_value, 0.5), "texture has another opacity")

    nodes = bpy.data.materials["QuickDraw_Metal_Chrome"].node_tree.nodes
    (image,) = [node for node in nodes if node.type == "TEX_ENVIRONMENT"]
    require("Chrome" in image.image.name, "chrome has another reflection image")
    (reflection,) = [node for node in nodes if node.type == "EMISSION"]
    require(close(reflection.inputs["Strength"].default_value, 0.25), "reflection")


def validate_patterns(folder):
    """Every function that can be translated, in the new and in the old format."""
    noise = struct.pack(">Iff", 3, 2.0, 0.5)
    functions = {
        "Fractal Noise": (noise, "TEX_NOISE"),
        "Turbulence": (noise, "TEX_NOISE"),
        "Crumple": (struct.pack(">If", 4, 0.75), "TEX_VORONOI"),
        "Crust": (lwo.floats(0.3, 0.1, 0.2), "TEX_VORONOI"),
        "Grid": (lwo.floats(0.1, 1.0), "SEPXYZ"),
        "Wood": (struct.pack(">Ifff", 3, 0.2, 0.3, 4.0), "VECT_MATH"),
        "Value": (b"", "MIX"),
    }
    names = [*functions, "Unknown", "Broken"]
    layers = {
        name: lwo.procedural(b"COLR", name, data, (0.1, 0.2, 0.3))
        for name, (data, _) in functions.items()
    }
    layers["Unknown"] = lwo.procedural(b"COLR", "Plugin", b"\1\2", (1, 1, 1))
    layers["Broken"] = lwo.procedural(b"COLR", "Wood", b"\1\2", (1, 1, 1))
    mesh = import_synthetic(
        folder,
        "patterns.lwo",
        b"LWO2",
        lwo.tags(*names),
        lwo.layer(pivot=(1, 0, 0)),
        lwo.points(lwo.SQUARE * len(names)),
        lwo.polygons([range(4 * i, 4 * i + 4) for i in range(len(names))]),
        lwo.surface_tags(range(len(names))),
        *(lwo.surface(name, layers[name]) for name in names),
    ).data
    require("lwo_position" in mesh.attributes, "patterns don't ignore the pivot")
    for name in names:
        material = bpy.data.materials[name]
        color = shader_of(material).inputs["Base Color"]
        require(color.is_linked == (name in functions), f"{name} color")
        if name in functions:
            types = {node.type for node in material.node_tree.nodes}
            require(functions[name][1] in types, f"{name} has the nodes {types}")

    import_synthetic(
        folder,
        "old_patterns.lwo",
        b"LWOB",
        lwo.chunk(b"SRFS", lwo.string("Old")),
        lwo.points(lwo.SQUARE),
        lwo.old_polygons([((0, 1, 2, 3), 1, ())]),
        lwo.old_surface(
            "Old",
            lwo.block(b"DIFF", lwo.shorts(256)),
            lwo.block(b"DTEX", lwo.string("Fractal Noise")),
            lwo.block(b"TVAL", lwo.shorts(64)),
            lwo.block(b"TSIZ", lwo.floats(4, 2, 1)),
            lwo.block(b"TFP0", lwo.floats(2.0)),
            lwo.block(b"TIP0", lwo.shorts(5)),
        ),
    )
    nodes = bpy.data.materials["Old"].node_tree.nodes
    (texture,) = [node for node in nodes if node.type == "TEX_NOISE"]
    require(texture.inputs["Detail"].default_value == 4.0, "old noise has another detail")
    (place,) = [node for node in nodes if node.type == "MAPPING"]
    require(close(place.inputs["Scale"].default_value, (4, 1, 2)), "old noise size")
    values = [tuple(n.inputs["B"].default_value) for n in nodes if n.type == "MIX"]
    require(any(close(value[:3], (0.25,) * 3) for value in values), "old noise value")


def validate_bumps_and_reflections(folder):
    write_image(folder, "used.png")
    placed = (lwo.block(b"PROJ", lwo.shorts(0)), lwo.block(b"AXIS", lwo.shorts(1)))
    size = lwo.block(b"TMAP", lwo.block(b"SIZE", lwo.floats(10, 1, 5) + lwo.shorts(0)))
    mapped = (lwo.block(b"PROJ", lwo.shorts(5)), lwo.block(b"VMAP", lwo.string("Map")))
    noise = struct.pack(">Iff", 3, 0.5, 0.5)
    names = ("Projected", "Mapped", "Noise", "Mirror")
    points = [(8 * x, 0, 8 * z) for x, z, _ in lwo.SQUARE]
    # The square of 8 by 8 has a quarter of the image, which is 16 by 16 then.
    uvs = {index: (x / 2, z / 2) for index, (x, z, _) in enumerate(lwo.SQUARE)}
    import_synthetic(
        folder,
        "bumps.lwo",
        b"LWO2",
        lwo.tags(*names),
        lwo.layer(),
        lwo.points(points * 4),
        lwo.polygons([range(4 * i, 4 * i + 4) for i in range(4)]),
        lwo.surface_tags(range(4)),
        lwo.point_map(
            b"TXUV", "Map", 2, {4 * i + k: uvs[k] for i in range(4) for k in range(4)}
        ),
        lwo.image(1, "used.png"),
        lwo.surface("Projected", lwo.texture(b"BUMP", 1, *placed, size)),
        lwo.surface("Mapped", lwo.texture(b"BUMP", 1, *mapped)),
        lwo.surface(
            "Noise",
            lwo.block(b"BUMP", lwo.floats(0.5)),
            lwo.procedural(b"BUMP", "Fractal Noise", noise, (0.8,), size=(3, 3, 3)),
        ),
        lwo.surface("Mirror", lwo.block(b"REFL", lwo.floats(0.5))),
    )
    for name, height in (("Projected", 0.02), ("Mapped", 0.032), ("Noise", 0.12)):
        nodes = bpy.data.materials[name].node_tree.nodes
        (bump,) = [node for node in nodes if node.type == "BUMP"]
        distance = bump.inputs["Distance"].default_value
        require(close(distance, height), f"{name} bumps are {distance} high")
        require(bump.outputs["Normal"].is_linked, f"{name} bumps are not used")

    tree = bpy.data.materials["Mirror"].node_tree
    (glossy,) = [node for node in tree.nodes if node.type == "BSDF_GLOSSY"]
    require(close(glossy.inputs["Color"].default_value[:3], (0.5,) * 3), "reflection")
    surface = tree.get_output_node("ALL").inputs["Surface"].links[0].from_node
    require(surface.type == "ADD_SHADER", "the reflection is not used")


def validate_missing_image_prompt():
    prompts = []
    original_prompt = io_scene_lwo._prompt_for_images
    io_scene_lwo._prompt_for_images = prompts.append
    try:
        with tempfile.TemporaryDirectory() as temp:
            empty = Path(temp, "empty")
            images = Path(temp, "images")
            objects = Path(temp, "model")
            for folder in (empty, images, objects):
                folder.mkdir()
            source = ROOT / "tests" / "basic" / "src" / "LWO2" / "box"
            shutil.copy(source / "box1-uv.lwo", objects)
            shutil.copy(source / "cc0.png", images)

            def start_import():
                ch = reset_importer()
                pending = lwoObject(str(objects / "box1-uv.lwo"))
                pending.read(ch)
                bpy.types.Scene.lwo = pending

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
            require(bpy.types.Scene.lwo is None, "a finished import is still pending")

            start_import()
            bpy.ops.wm.lwo_open_browser(directory=str(empty), cancel_search=True)
            require(len(meshes()) == 1, "Cancel Search lost the import")
            start_import()
            bpy.ops.wm.lwo_open_browser(directory=str(empty))
            require(len(prompts) == 2, "Cancel Search disabled later prompts")
            clear_scene()
    finally:
        io_scene_lwo._prompt_for_images = original_prompt
        bpy.types.Scene.lwo = None


def import_synthetic(folder, name, kind, *chunks, **options):
    reset_importer()
    path = lwo.write(Path(folder, name), kind, *chunks)
    result = bpy.ops.import_scene.lwo(filepath=str(path), **options)
    require(result == {"FINISHED"}, f"{name}: operator returned {result}")
    return next(obj for obj in bpy.data.objects if obj.type == "MESH")


def write_image(folder, name):
    image = bpy.data.images.new(name, 4, 4)
    image.filepath_raw = str(Path(folder, name))
    image.file_format = "PNG"
    image.save()


def shader_of(material):
    return next(node for node in material.node_tree.nodes if node.type == "BSDF_PRINCIPLED")


def used_mixes(nodes):
    """Return the factor of each kind of mix that has an effect on the material."""
    return {
        node.blend_type: node.inputs[0].default_value
        for node in nodes
        if node.type == "MIX" and any(output.is_linked for output in node.outputs)
    }


def close(value, expected):
    values = value if hasattr(value, "__len__") else (value,)
    wanted = expected if hasattr(expected, "__len__") else (expected,)
    return all(abs(a - b) < 1e-4 for a, b in zip(values, wanted))


def validate_old_objects(folder):
    write_image(folder, "old.png")
    color = lwo.block(b"COLR", bytes((255, 0, 0, 0)))
    surfaces = (
        lwo.old_surface(
            "A",
            color,
            lwo.block(b"GLOS", lwo.shorts(256)),
            lwo.block(b"CTEX", lwo.string("Planar Image Map")),
            lwo.block(b"TFLG", lwo.shorts(4)),
            lwo.block(b"TSIZ", lwo.floats(2, 2, 2)),
            lwo.block(b"TIMG", lwo.string("old.png")),
        ),
        lwo.old_surface(
            "B",
            color,
            lwo.block(b"TFLG", lwo.shorts(4)),
            lwo.block(b"CTEX", lwo.string("Fractal Noise")),
            lwo.block(b"TIMG", lwo.string("(none)")),
            lwo.block(b"LUMI", lwo.shorts(128)),
        ),
    )
    second = [tuple(index + 4 for index in range(4))]
    obj = import_synthetic(
        folder,
        "old.lwo",
        b"LWOB",
        lwo.chunk(b"SRFS", lwo.string("A") + lwo.string("B")),
        lwo.points(lwo.CUBE),
        lwo.old_polygons([((0, 1, 2, 3), -1, [((0, 1, 2), 2)])]),
        lwo.old_polygons([(second[0], 2, ())], b"PCHS"),
        *surfaces,
    )
    mesh = obj.data
    names = [mesh.materials[face.material_index].name for face in mesh.polygons]
    require(names == ["A", "B", "B"], f"LWOB surfaces are {names}")
    shader = shader_of(mesh.materials["A"])
    require(close(shader.inputs["Roughness"].default_value, 2**-1.75), "LWOB gloss")
    require(shader.inputs["Base Color"].is_linked, "LWOB image is not used")
    shader = shader_of(mesh.materials["B"])
    require(
        close(shader.inputs["Emission Strength"].default_value, 0.5),
        "values after an image named (none) are lost",
    )


def validate_old_surfaces(folder):
    """The rules for surfaces that are different in LWOB files."""
    write_image(folder, "old.png")
    write_image(folder, "alpha.png")
    angle = lwo.block(b"SMAN", lwo.floats(0.5))
    planar = lwo.block(b"CTEX", lwo.string("Planar Image Map"))
    image = lwo.block(b"TIMG", lwo.string("old.png"))
    surfaces = {
        "Flat": (lwo.block(b"FLAG", lwo.shorts(0)), angle),
        "Smooth": (lwo.block(b"FLAG", lwo.shorts(4)), angle),
        "No angle": (lwo.block(b"FLAG", lwo.shorts(4)),),
        "No flags": (angle,),
        "Luminous": (lwo.block(b"FLAG", lwo.shorts(1)),),
        "Floats": (
            lwo.block(b"VDIF", lwo.floats(0.3)),
            lwo.block(b"DIFF", lwo.shorts(256)),
            lwo.block(b"VSPC", lwo.floats(0.7)),
        ),
        "Masked": (
            planar,
            image,
            lwo.block(b"TALP", lwo.string("alpha.png")),
            lwo.block(b"TWRP", lwo.shorts(1, 1)),
            lwo.block(b"TSIZ", lwo.floats(3, 3, 3)),
        ),
        "Repeated": (planar, image, lwo.block(b"TWRP", lwo.shorts(2, 2))),
        "Old names": (
            lwo.block(b"CTEX", lwo.string("Fractal Noise")),
            lwo.block(b"TFRQ", lwo.shorts(6)),
            lwo.block(b"TSP1", lwo.floats(0.75)),
        ),
    }
    reset_importer()
    path = lwo.write(
        Path(folder, "surfaces.lwo"),
        b"LWOB",
        lwo.chunk(b"SRFS", b"".join(lwo.string(name) for name in surfaces)),
        lwo.points(lwo.SQUARE * len(surfaces)),
        lwo.old_polygons(
            [(range(4 * i, 4 * i + 4), i + 1, ()) for i in range(len(surfaces))]
        ),
        *(lwo.old_surface(name, *blocks) for name, blocks in surfaces.items()),
    )
    parsed = lwoObject(str(path))
    parsed.read(bpy.types.Scene.ch)
    smooth = {name: surf.angle for name, surf in parsed.surfs.items() if surf.smooth}
    expected = {"Smooth": 0.5, "No angle": math.radians(89.5), "No flags": 0.5}
    require(smooth == expected, f"smooth LWOB surfaces are {smooth}")
    require(parsed.surfs["Smooth"].diff == 0.0, "a missing value is not zero")
    require(parsed.surfs["Luminous"].lumi == 1.0, "luminous flag is not used")
    require(parsed.surfs["Smooth"].lumi == 0.0, "every LWOB surface is luminous")

    result = bpy.ops.import_scene.lwo(filepath=str(path))
    require(result == {"FINISHED"}, f"operator returned {result}")
    materials = bpy.data.materials
    inputs = shader_of(materials["Floats"]).inputs
    color = inputs["Base Color"].default_value[:3]
    require(close(color, (0.3 * DEFAULT_COLOR,) * 3), "float diffuse")
    require(close(inputs["Specular IOR Level"].default_value, 0.7), "float specular")

    for name, extension in (("Masked", "EXTEND"), ("Repeated", "REPEAT")):
        nodes = materials[name].node_tree.nodes
        images = [node for node in nodes if node.type == "TEX_IMAGE"]
        wraps = {node.extension for node in images}
        require(wraps == {extension}, f"{name} image has the wrap modes {wraps}")
        names = {node.image.name for node in images}
        wanted = {"old.png", "alpha.png"} if name == "Masked" else {"old.png"}
        require(names == wanted, f"{name} surface has the images {names}")
    require(used_mixes(materials["Masked"].node_tree.nodes), "alpha image is not used")

    nodes = materials["Old names"].node_tree.nodes
    (noise,) = [node for node in nodes if node.type == "TEX_NOISE"]
    require(noise.inputs["Detail"].default_value == 5.0, "old name of the detail")
    require(noise.inputs["Roughness"].default_value == 0.75, "old name of a parameter")


def validate_old_layers(folder):
    """LWLO files keep the layers that were in the background of the modeler."""

    def write(name, *layers):
        chunks = [lwo.chunk(b"SRFS", lwo.string("Default"))]
        for layer in layers:
            chunks += [layer, lwo.points(lwo.SQUARE)]
            chunks.append(lwo.old_polygons([((0, 1, 2, 3), 1, ())]))
        return lwo.write(Path(folder, name), b"LWLO", *chunks)

    def hidden_layers(path, **options):
        reset_importer()
        result = bpy.ops.import_scene.lwo(filepath=str(path), **options)
        require(result == {"FINISHED"}, f"operator returned {result}")
        states = {}
        for obj in bpy.data.objects:
            if obj.type == "MESH":
                states[obj.name] = obj.hide_get()
                require(obj.hide_render == obj.hide_get(), "rendering is different")
                require(obj.select_get() != obj.hide_get(), "wrong layers are selected")
        return states

    path = write(
        "layers.lwo",
        lwo.old_layer(3),
        lwo.old_layer(1, False),
        lwo.old_layer(2, False, "Old"),
    )
    expected = {"Layer 3": False, "Layer 1": True, "Old": True}
    states = hidden_layers(path)
    require(states == expected, f"hidden LWLO layers are {states}")
    active = bpy.context.view_layer.objects.active
    require(active.name == "Layer 3", f"active object is {active.name}")
    # The surface has a name and nothing else.
    color = shader_of(active.data.materials["Default"]).inputs["Base Color"]
    require(close(color.default_value[:3], (DEFAULT_COLOR,) * 3), "color is not the default")

    states = hidden_layers(path, LOAD_HIDDEN=True)
    require(states == dict.fromkeys(expected, False), "background layers don't show")

    # Something has to show, also if the layer in the foreground is empty.
    empty = lwo.old_layer(3)
    path = write("empty.lwo", empty + lwo.old_layer(1, False), lwo.old_layer(2, False))
    states = hidden_layers(path)
    require(not any(states.values()), "every layer is hidden")


def validate_smoothing(folder):
    def sharp_edges(angle):
        obj = import_synthetic(
            folder,
            "cube.lwo",
            b"LWO2",
            lwo.tags("S"),
            lwo.layer(),
            lwo.points(lwo.CUBE),
            lwo.polygons(lwo.CUBE_FACES),
            lwo.surface_tags([0] * 6),
            lwo.surface("S", lwo.block(b"SMAN", lwo.floats(math.radians(angle)))),
        )
        require(all(face.use_smooth for face in obj.data.polygons), "cube is not smooth")
        return sum(edge.use_edge_sharp for edge in obj.data.edges)

    require(sharp_edges(30) == 12, "edges above the smoothing angle are not sharp")
    require(sharp_edges(95) == 0, "edges below the smoothing angle are sharp")


def validate_point_and_corner_maps(folder):
    pivot = (10, 0, 0)
    moved = [(x + 10, y, z) for x, y, z in lwo.CUBE]
    faces = lwo.CUBE_FACES
    obj = import_synthetic(
        folder,
        "maps.lwo",
        b"LWO2",
        lwo.layer(pivot=pivot, name="Maps"),
        lwo.points(moved),
        lwo.polygons(faces[:1]),
        lwo.polygons(faces[1:2]),
        lwo.point_map(b"SPOT", "Absolute", 3, {0: moved[0]}),
        lwo.point_map(b"MORF", "Relative", 3, {0: (0, 0, 5)}),
        *(lwo.point_map(b"TXUV", f"UV{i}", 2, {0: (0.5, 0.5)}) for i in range(9)),
        lwo.point_map(b"RGB ", "UV0", 3, {0: (1, 0, 0)}),
        # Point 4 of the second block of polygons, where (4, 7) is the next edge.
        lwo.corner_map(b"WGHT", "Edge Weight", 1, {(4, 0): (1.0,)}),
        lwo.corner_map(b"NORM", "Normals", 3, {(4, 0): (0, 0.6, -0.8)}),
    )
    mesh = obj.data
    keys = mesh.shape_keys.key_blocks
    require(all(keys[n].value == 0.0 for n in ("Absolute", "Relative")), "morphs are on")
    require(close(keys["Absolute"].data[0].co, keys[0].data[0].co), "absolute morph moved")
    require(close(keys["Relative"].data[0].co, (0, 5, 0)), "relative morph is wrong")
    require(len(mesh.uv_layers) == 8 and "UV0" in mesh.uv_layers, "UV maps are lost")
    require(len(mesh.color_attributes) == 1, "color map is lost")
    creased = [
        tuple(sorted(edge.vertices))
        for edge, crease in zip(mesh.edges, mesh.attributes["crease_edge"].data)
        if crease.value > 0.0
    ]
    require(creased == [(4, 7)], f"edge weight is on {creased}")
    corner = next(i for i in mesh.polygons[1].loop_indices if mesh.loops[i].vertex_index == 4)
    normal = mesh.attributes["custom_normal"].data[corner].vector
    require(close(normal, (0, -0.8, 0.6)), f"corner normal is {tuple(normal)}")


def validate_materials(folder):
    write_image(folder, "used.png")
    size = lwo.block(b"TMAP", lwo.block(b"SIZE", lwo.floats(4, 2, 1) + lwo.shorts(0)))
    placed = (lwo.block(b"PROJ", lwo.shorts(0)), lwo.block(b"AXIS", lwo.shorts(2)), size)
    obj = import_synthetic(
        folder,
        "materials.lwo",
        b"LWO2",
        lwo.tags("Glass", "Images", "Absent"),
        lwo.layer(pivot=(3, 0, 0), name="Materials"),
        lwo.points(lwo.CUBE),
        lwo.polygons(lwo.CUBE_FACES[:4]),
        lwo.surface_tags([0, 1, 2]),
        lwo.image(1, "used.png"),
        lwo.surface(
            "Glass",
            lwo.block(b"TRAN", lwo.floats(0.5)),
            lwo.block(b"DIFF", lwo.floats(0.25)),
            lwo.block(b"RIND", lwo.floats(1.0)),
        ),
        lwo.surface(
            "Images",
            lwo.block(b"DIFF", lwo.floats(0.5)),
            # Written from top to bottom, the ordinals have the order.
            lwo.texture(b"COLR", 1, *placed, ordinal=b"\x90\x80", opacity=0.25),
            lwo.texture(b"COLR", 1, *placed, ordinal=b"\x80"),
            lwo.texture(b"BUMP", 1, *placed, ordinal=b"\x80\x80"),
        ),
    )
    mesh = obj.data
    names = [mesh.materials[face.material_index].name for face in mesh.polygons]
    require(names[:3] == ["Glass", "Images", "Absent"], f"materials are {names}")
    require(names[3] not in names[:3], "a face without a surface shares a material")

    glass = shader_of(mesh.materials["Glass"]).inputs
    color = glass["Base Color"].default_value[:3]
    require(close(color, (0.25 * DEFAULT_COLOR,) * 3), "diffuse")
    require(close(glass["Alpha"].default_value, 0.5), "transparency")
    require(glass["Transmission Weight"].default_value == 0.0, "transparent twice")
    require(glass["IOR"].default_value > 1.0, "refraction index removes highlights")

    material = mesh.materials["Images"]
    shader = shader_of(material)
    nodes = material.node_tree.nodes
    images = [node for node in nodes if node.type == "TEX_IMAGE"]
    spaces = {node.label[:4]: node.image.colorspace_settings.name for node in images}
    require(spaces == {"COLR": "sRGB", "BUMP": "Non-Color"}, f"color spaces are {spaces}")
    mixes = used_mixes(nodes)
    require(close(mixes.get("MIX", 0), 0.25) and "MULTIPLY" in mixes, f"mixes are {mixes}")
    require(shader.inputs["Normal"].is_linked, "bump image is not used")
    require(not shader.inputs["Alpha"].is_linked, "an image makes the surface transparent")
    scales = {tuple(n.inputs["Scale"].default_value) for n in nodes if n.type == "MAPPING"}
    require((4.0, 1.0, 2.0) in scales, f"projection sizes are {scales}")
    position = mesh.attributes["lwo_position"].data[0].vector
    require(close(position, (0, 0, 0)), "projection doesn't ignore the pivot")


def validate_new_texture_layers(folder):
    """An attribute of an LWO3 surface has a stack of layers, each with its own place."""
    hull = Path(ROOT, "tests/lwo_interceptor/src/LWO3/Federation - Interceptor/objects")
    reset_importer()
    parsed = io_scene_lwo.lwoObject(str(hull / "interceptor_hull.lwo"))
    parsed.read(bpy.types.Scene.ch)
    noise, texture = parsed.surfs["inc_hull"].textures["DIFF"]
    require((noise.type, noise.func) == ("PROC", "Fractal Noise"), "noise is not read")
    require(texture.size == (100.0, 100.0, 100.0), f"hull size is {texture.size}")
    require(texture.center == (0.0, 0.0, 0.0), f"hull center is {texture.center}")

    write_image(folder, "used.png")
    planar = (
        lwo.chunk(b"PROJ", lwo.shorts(0)),
        lwo.chunk(b"AXIS", lwo.shorts(2)),
        lwo.chunk(b"IMAG", lwo.shorts(1)),
    )
    obj = import_synthetic(
        folder,
        "layers.lwo",
        b"LWO3",
        lwo.tags("Stack"),
        lwo.layer(),
        lwo.points(lwo.SQUARE),
        lwo.polygons([(0, 1, 2, 3)]),
        lwo.surface_tags([0]),
        lwo.new_image(1, "used.png"),
        lwo.new_surface(
            "Stack",
            lwo.new_entry(
                "Diffuse",
                0.5,
                lwo.new_layer(*planar, size=(4, 2, 1), ordinal=b"\x90", opacity=0.25),
                lwo.new_layer(size=(9, 9, 9), ordinal=b"\xa0", kind=b"PROC"),
                lwo.new_layer(*planar, size=(6, 3, 1), ordinal=b"\x80"),
            ),
        ),
    )
    nodes = obj.data.materials["Stack"].node_tree.nodes
    scales = {tuple(n.inputs["Scale"].default_value) for n in nodes if n.type == "MAPPING"}
    require({(4, 1, 2), (6, 1, 3)} <= scales, f"projection sizes are {scales}")
    require((9, 9, 9) not in scales, "a procedural is used as an image")
    mixes = used_mixes(nodes)
    require(close(mixes.get("MIX", 0), 0.25), f"the layers are in the wrong order: {mixes}")


def validate_tolerance(folder):
    square = (lwo.points(lwo.SQUARE), lwo.polygons([(0, 1, 2, 3)]))
    obj = import_synthetic(folder, "no_layer.lwo", b"LWO2", *square)
    require(obj.name == "no_layer", "a file without a layer has the wrong name")

    path = lwo.write(Path(folder, "no_pad.lwo"), b"LWO2", *square, lwo.chunk(b"DESC", b"a"))
    path.write_bytes(path.read_bytes()[:-1])
    reset_importer()
    require(bpy.ops.import_scene.lwo(filepath=str(path)) == {"FINISHED"}, "no padding")

    # Scripts can't answer a prompt, so they get the object without the image.
    import_synthetic(folder, "no_image.lwo", b"LWO2", *square, lwo.image(1, "absent.png"))
    require(bpy.types.Scene.lwo is None, "a script left an import pending")

    reset_importer()
    files = [{"name": "no_layer.lwo"}, {"name": "no_image.lwo"}]
    bpy.ops.import_scene.lwo(directory=str(folder), files=files)
    require(len(bpy.data.meshes) == 2, "not all of the chosen files are imported")

    # The weight is for a point that doesn't exist.
    weights = lwo.point_map(b"WGHT", "W", 1, {99: (1.0,)})
    try:
        import_synthetic(folder, "broken.lwo", b"LWO2", *square, weights)
    except RuntimeError:
        left = [*bpy.data.objects, *bpy.data.meshes]
        require(not left, f"a failed import left {left}")
    else:
        raise RuntimeError("a broken file was imported")


def validate_doubled_polygons(folder):
    def faces(surfaces):
        obj = import_synthetic(
            folder,
            "doubled.lwo",
            b"LWO2",
            lwo.tags("Front", "Back"),
            lwo.layer(),
            lwo.points(lwo.SQUARE * 2),
            lwo.polygons([(0, 1, 2, 3), (7, 6, 5, 4)]),
            lwo.surface_tags(surfaces),
            lwo.surface("Front"),
            lwo.surface("Back"),
        )
        return len(obj.data.polygons)

    require(faces([0, 0]) == 1, "the back of a polygon is not left out")
    require(faces([0, 1]) == 2, "a back with its own surface is lost")


def validate_mirrored_normals():
    mesh = import_fixture("tests/assimp/src/LWO/LWO2/ModoExport_vertNormals.lwo")[0].data
    require(
        all(
            mesh.corner_normals[index].vector.dot(face.normal) > 0.5
            for face in mesh.polygons
            for index in face.loop_indices
        ),
        "custom normals point away from their faces",
    )


def validate_image_search(folder):
    project = Path(folder, "project")
    for name in ("Objects/Ship", "Images/Hull"):
        Path(project, name).mkdir(parents=True)
    stored = Path(project, "Images", "Hull", "Plate.png")
    stored.write_bytes(b"")
    source = Path(project, "Objects", "Ship", "ship.lwo")

    finder = ImageFinder(source)
    for path in ("images/hull/plate.PNG", r"D:\Work\Images\Hull\plate.png", "plate.png"):
        found = finder.find(path)
        require(found and Path(found) == stored, f"{path} was found at {found}")
    require(finder.find("other.png") is None, "found an image that doesn't exist")

    probed = []
    original = os.path.isfile
    os.path.isfile = lambda path: probed.append(str(path)) or False
    try:
        ImageFinder(source).find(r"\\unknown.invalid\share\plate.png")
        ImageFinder(source).find("//unknown.invalid/share/plate.png")
    finally:
        os.path.isfile = original
    if os.name == "nt":
        contacted = [path for path in probed if "unknown.invalid" in path.split("project")[0]]
        require(not contacted, f"contacted a server named in the file: {contacted}")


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
            ("bent polygon with a hole", in_folder(validate_bent_polygon_with_hole)),
            ("nested layer positions", validate_nested_layers),
            ("procedural textures", validate_procedural_textures),
            ("missing image prompt", validate_missing_image_prompt),
            ("mirrored normals", validate_mirrored_normals),
            ("LWOB objects", in_folder(validate_old_objects)),
            ("LWOB surfaces", in_folder(validate_old_surfaces)),
            ("LWLO layers", in_folder(validate_old_layers)),
            ("smoothing angle", in_folder(validate_smoothing)),
            ("point and corner maps", in_folder(validate_point_and_corner_maps)),
            ("material values and images", in_folder(validate_materials)),
            ("LWO3 texture layers", in_folder(validate_new_texture_layers)),
            ("procedural patterns", in_folder(validate_patterns)),
            ("bumps and reflections", in_folder(validate_bumps_and_reflections)),
            ("unusual files", in_folder(validate_tolerance)),
            ("doubled polygons", in_folder(validate_doubled_polygons)),
            ("image search", in_folder(validate_image_search)),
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
