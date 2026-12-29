# ##### BEGIN GPL LICENSE BLOCK #####
#
#  This program is free software; you can redistribute it and/or
#  modify it under the terms of the GNU General Public License
#  as published by the Free Software Foundation; either version 2
#  of the License, or (at your option) any later version.
#
#  This program is distributed in the hope that it will be useful,
#  but WITHOUT ANY WARRANTY; without even the implied warranty of
#  MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#  GNU General Public License for more details.
#
#  You should have received a copy of the GNU General Public License
#  along with this program; if not, write to the Free Software Foundation,
#  Inc., 51 Franklin Street, Fifth Floor, Boston, MA 02110-1301, USA.
#
# ##### END GPL LICENSE BLOCK #####

# Copyright (C) 2019-2026 Dave Keeshan
# Copyright (C) 2026 Kenneth Peters
#
# The checks for doubled polygons and mirrored normals are adapted from
# construct_mesh.py in nangtani/blender-import-lwo 1.6.0, and the size of images on
# the mesh from gen_material.py.

import math
from itertools import chain

import bpy
import mathutils
import numpy as np
from bpy_extras.mesh_utils import ngon_tessellate
from .gen_material import (
    POSITION_ATTRIBUTE,
    get_existing,
    lwo2cycles,
)
from .lwoObject import _obj_surf

# Blender doesn't have more in a mesh.
_MAX_UV_MAPS = 8
# The cosine of the largest angle between triangles that are in one plane
_SAME_PLANE = 0.9995


def _newell_normal(points):
    """Return the area-weighted normal of a closed outline."""
    normal = mathutils.Vector((0.0, 0.0, 0.0))
    for index, point in enumerate(points):
        normal += points[index - 1].cross(point)
    return normal


def _join_triangles(normals):
    """Join the triangles of one polygon, given with their area-weighted normals.

    No face visits a point twice, so there are at least two around a hole. Only
    triangles in one plane are joined, Blender could fold a bent face elsewhere.
    """
    # The direction of a tiny triangle isn't exact, so start with the large ones.
    triangles = sorted(normals, key=lambda triangle: -normals[triangle].length)
    # A neighbor has the same edge in the other direction.
    neighbors = {}
    for triangle in triangles:
        for index, point_id in enumerate(triangle):
            neighbors[triangle[index - 1], point_id] = (triangle, triangle[index - 2])

    faces = []
    used = set()
    for triangle in triangles:
        if triangle in used:
            continue
        used.add(triangle)
        direction = normals[triangle].normalized()
        first, second, third = triangle
        following = {first: second, second: third, third: first}
        edges = list(following.items())
        while edges:
            start, end = edges.pop()
            neighbor, corner = neighbors.get((end, start), (None, None))
            if neighbor is None or neighbor in used or corner in following:
                continue
            normal = normals[neighbor]
            if normal.dot(direction) < _SAME_PLANE * normal.length:
                continue
            used.add(neighbor)
            following[start] = corner
            following[corner] = end
            edges += ((start, corner), (corner, end))
        face = [first]
        while following[face[-1]] != first:
            face.append(following[face[-1]])
        faces.append(face)
    return faces


def _split_polygon(coordinates, polygon):
    """Convert a polygon that repeats a point into faces Blender accepts.

    LightWave cuts holes by running the outline in and back out along the same
    edge, which visits those points twice. A Blender face cannot do that.
    """
    outline = [
        point_id
        for index, point_id in enumerate(polygon)
        if point_id != polygon[index - 1]
    ]
    if len(set(outline)) < 3:
        return []
    if len(set(outline)) == len(outline):
        return [outline]

    points = [mathutils.Vector(coordinates[point_id].tolist()) for point_id in outline]
    normal = _newell_normal(points)
    normals = {}
    for triangle in ngon_tessellate(points, list(range(len(points))), debug_print=False):
        face = [outline[index] for index in triangle]
        if len(set(face)) < 3:
            continue
        face_normal = _newell_normal([points[index] for index in triangle])
        if face_normal.dot(normal) < 0.0:
            face.reverse()
            face_normal.negate()
        normals[tuple(face)] = face_normal
    return _join_triangles(normals)


def _polygon_loops(source_polygon_id, polygon_remap, loop_starts, polygon_sizes):
    """Yield the loops of every face made from a LightWave polygon."""
    for face_id in polygon_remap.get(source_polygon_id, ()):
        start = int(loop_starts[face_id])
        yield from range(start, start + int(polygon_sizes[face_id]))


def _find_doubled_polygons(layer_data):
    """Return the polygons that are at the same place as an earlier one.

    LightWave only shows the front of a polygon, so objects often have a second
    one for the back. Blender shows both sides, and in Cycles the two would be in
    each other's shadow. Keep the ones that look different.
    """
    coordinates = np.asarray(layer_data.pnts, dtype=np.float32).reshape((-1, 3))
    coordinates = coordinates + 0.0  # There is a negative zero too.
    if not len(coordinates):
        return set()
    _, places = np.unique(coordinates, axis=0, return_inverse=True)
    places = places.ravel()
    if int(places.max()) + 1 == len(places):
        return set()  # _create_mesh removes the ones that share their points.

    polygons = layer_data.pols
    sizes = np.fromiter(map(len, polygons), dtype=np.int64, count=len(polygons))
    point_ids = np.fromiter(chain.from_iterable(polygons), dtype=np.int64)
    if not point_ids.size or int(point_ids.max()) >= len(places):
        return set()  # _create_mesh reports the point that doesn't exist.

    # Give each place a random number, and add up the ones of each polygon. Only
    # polygons with the same sum can be at the same place.
    numbers = np.random.default_rng(0).integers(2**63, size=len(places), dtype=np.uint64)
    sums = np.zeros(len(point_ids) + 1, dtype=np.uint64)
    np.cumsum(numbers[places[point_ids]], out=sums[1:])
    ends = np.cumsum(sizes)
    sums = sums[ends] - sums[ends - sizes]
    _, sum_ids, counts = np.unique(sums, return_inverse=True, return_counts=True)
    candidates = np.flatnonzero((counts[sum_ids] > 1) & (sizes >= 3))

    places = places.tolist()
    groups = {}
    for polygon_id in candidates.tolist():
        key = tuple(sorted(places[point_id] for point_id in polygons[polygon_id]))
        groups.setdefault(key, []).append(polygon_id)
    groups = [group for group in groups.values() if len(group) > 1]
    if not groups:
        return set()

    surfaces = {
        polygon_id: tag
        for tag, polygon_ids in layer_data.surf_tags.items()
        for polygon_id in polygon_ids
    }
    point_maps = [
        {values[0]: tuple(values[1:]) for values in point_map}
        for point_map in (*layer_data.wmaps.values(), *layer_data.morphs.values())
    ]
    corner_maps = [
        (maps.get("PointMap", {}), maps.get("FaceMap", {}))
        for maps in (
            *layer_data.colmaps.values(),
            *(
                layer_data.uvmaps_vmap.get(name, {})
                | layer_data.uvmaps_vmad.get(name, {})
                for name in {*layer_data.uvmaps_vmap, *layer_data.uvmaps_vmad}
            ),
        )
    ]

    def describe(polygon_id):
        corners = frozenset(
            (
                places[point_id],
                *(point_map.get(point_id) for point_map in point_maps),
                *(
                    faces.get(polygon_id, {}).get(point_id, points.get(point_id))
                    for points, faces in corner_maps
                ),
            )
            for point_id in layer_data.pols[polygon_id]
        )
        return surfaces.get(polygon_id), corners

    doubled = set()
    for group in groups:
        found = set()
        for polygon_id in group:
            description = describe(polygon_id)
            if description in found:
                doubled.add(polygon_id)
            found.add(description)
    return doubled


def _create_mesh(name, points, polygons, doubled=frozenset(), curves=()):
    coordinates = np.asarray(points, dtype=np.float32)
    if coordinates.size == 0:
        coordinates = coordinates.reshape((0, 3))
    if coordinates.ndim != 2 or coordinates.shape[1] != 3:
        raise ValueError(f"Layer {name!r} has invalid point data")

    referenced_vertices = np.fromiter(
        chain.from_iterable(
            polygon for polygon in chain(polygons, curves) if len(polygon) >= 2
        ),
        dtype=np.int64,
    )
    if referenced_vertices.size and (
        int(referenced_vertices.min()) < 0
        or int(referenced_vertices.max()) >= len(coordinates)
    ):
        raise ValueError(f"Layer {name!r} contains an out-of-range point index")

    # Blender requires that a face never repeats a vertex and that no two faces
    # use the same set of vertices. LightWave files break both rules.
    faces = []
    polygon_remap = {}  # LightWave polygon index -> Blender face indices
    used_vertex_sets = set()
    split_count = 0
    duplicate_count = 0
    for polygon_id, polygon in enumerate(polygons):
        if len(polygon) < 3:
            continue
        if polygon_id in doubled:
            duplicate_count += 1
            continue
        pieces = (polygon,)
        if len(set(polygon)) != len(polygon):
            pieces = _split_polygon(coordinates, polygon)
            split_count += 1
        for piece in pieces:
            vertex_set = tuple(sorted(piece))
            if vertex_set in used_vertex_sets:
                duplicate_count += 1
                continue
            used_vertex_sets.add(vertex_set)
            polygon_remap.setdefault(polygon_id, []).append(len(faces))
            faces.append(piece)
    if split_count:
        print(f"Rebuilt {split_count} polygons that repeat a point")
    if duplicate_count:
        print(f"Skipped {duplicate_count} duplicate faces")

    loose_edges = [
        polygon
        for polygon in polygons
        if len(polygon) == 2 and polygon[0] != polygon[1]
    ]
    loose_edges += [
        edge for curve in curves for edge in zip(curve, curve[1:]) if edge[0] != edge[1]
    ]

    polygon_sizes = np.fromiter(
        (len(face) for face in faces),
        dtype=np.int32,
        count=len(faces),
    )

    loop_count = int(polygon_sizes.sum())
    loop_vertices = np.fromiter(
        chain.from_iterable(faces),
        dtype=np.int32,
        count=loop_count,
    )
    loose_edge_vertices = np.asarray(loose_edges, dtype=np.int32).reshape((-1, 2))

    loop_starts = np.zeros(len(faces), dtype=np.int32)
    if len(faces) > 1:
        np.cumsum(polygon_sizes[:-1], out=loop_starts[1:])

    mesh = bpy.data.meshes.new(name)
    mesh.vertices.add(len(coordinates))
    mesh.edges.add(len(loose_edge_vertices))
    mesh.loops.add(loop_count)
    mesh.polygons.add(len(faces))
    mesh.vertices.foreach_set("co", coordinates.ravel())
    if len(loose_edge_vertices):
        mesh.edges.foreach_set("vertices", loose_edge_vertices.ravel())
    mesh.loops.foreach_set("vertex_index", loop_vertices)
    mesh.polygons.foreach_set("loop_start", loop_starts)
    mesh.polygons.foreach_set("loop_total", polygon_sizes)
    mesh.update(calc_edges=True, calc_edges_loose=True)

    return (
        mesh,
        coordinates,
        loop_vertices,
        loop_starts,
        polygon_sizes,
        polygon_remap,
    )


def _get_material(lwo, ch, name):
    """Return a material, a plain one if the file doesn't have the surface."""
    surf = _obj_surf()
    name = surf.name = name or surf.name
    if name not in lwo.materials:
        print(f"WARNING: surface {name!r} is not in the file")
        lwo.materials[name] = _build_material(surf, ch)
    return lwo.materials[name]


def _set_materials(mesh, layer_data, lwo, ch, polygon_remap):
    """Assign the materials, and return the smoothing angle of each face."""
    material_indices = np.full(len(mesh.polygons), -1, dtype=np.int32)
    smoothing_angles = np.zeros(len(mesh.polygons), dtype=np.float64)

    def add_material(name):
        material = _get_material(lwo, ch, name)
        mesh.materials.append(material.mat)
        return max(material.angle, 0.0) if material.smooth else 0.0

    for tag_index, polygon_indices in layer_data.surf_tags.items():
        if not 0 <= tag_index < len(lwo.tags):
            raise ValueError(f"Surface tag index {tag_index} is out of range")
        face_indices = np.asarray(
            [
                face_id
                for polygon_id in polygon_indices
                for face_id in polygon_remap.get(polygon_id, ())
            ],
            dtype=np.int32,
        )
        material_indices[face_indices] = len(mesh.materials)
        smoothing_angles[face_indices] = add_material(lwo.tags[tag_index])

    unassigned = material_indices < 0
    if len(mesh.materials) and unassigned.any():
        # These would get the first material otherwise.
        material_indices[unassigned] = len(mesh.materials)
        add_material(None)
    material_indices[material_indices < 0] = 0

    if len(mesh.polygons):
        mesh.polygons.foreach_set("material_index", material_indices)
        mesh.polygons.foreach_set("use_smooth", smoothing_angles > 0.0)
    return smoothing_angles


def _get_smoothing_groups(mesh, layer_data, polygon_remap):
    """Return the number of the smoothing group of each face."""
    groups = np.full(len(mesh.polygons), -1, dtype=np.int32)
    for polygon_id, group in layer_data.smoothing_groups.items():
        for face_id in polygon_remap.get(polygon_id, ()):
            groups[face_id] = group
    return groups


def _mark_sharp_edges(mesh, smoothing_angles, groups):
    """Stop the smoothing at edges that are sharper than the surface allows.

    It doesn't go from one smoothing group to another one either.
    """
    if not smoothing_angles.any():
        return

    face_count = len(mesh.polygons)
    loop_edges = np.empty(len(mesh.loops), dtype=np.int32)
    mesh.loops.foreach_get("edge_index", loop_edges)
    face_sizes = np.empty(face_count, dtype=np.int32)
    mesh.polygons.foreach_get("loop_total", face_sizes)
    normals = np.empty(3 * face_count, dtype=np.float32)
    mesh.polygons.foreach_get("normal", normals)
    normals = normals.reshape((-1, 3)).astype(np.float64)

    # List the faces by edge, and take the edges between two of them.
    order = np.argsort(loop_edges, kind="stable")
    edge_faces = np.repeat(np.arange(face_count), face_sizes)[order]
    counts = np.bincount(loop_edges, minlength=len(mesh.edges))
    starts = np.cumsum(counts) - counts
    shared = np.flatnonzero(counts == 2)
    first = edge_faces[starts[shared]]
    second = edge_faces[starts[shared] + 1]

    # Unlike arccos, this is exact for small angles.
    angles = np.arctan2(
        np.linalg.norm(np.cross(normals[first], normals[second]), axis=1),
        np.einsum("ij,ij->i", normals[first], normals[second]),
    )
    limits = np.minimum(smoothing_angles[first], smoothing_angles[second])
    sharp = np.zeros(len(mesh.edges), dtype=np.bool_)
    # The angles are stored as floats, so allow for some rounding.
    sharp[shared] = (angles > limits + 1e-4) | (groups[first] != groups[second])
    if sharp.any():
        attribute = mesh.attributes.new(
            name="sharp_edge", type="BOOLEAN", domain="EDGE"
        )
        attribute.data.foreach_set("value", sharp)


def _reads_positions(material):
    """Return whether a material, which can be an existing one, needs the points."""
    return any(
        node.type == "ATTRIBUTE" and node.attribute_name == POSITION_ATTRIBUTE
        for node in material.node_tree.nodes
    )


def _set_positions(mesh, coordinates, pivot):
    """Store the points without the pivot, for images that are projected."""
    positions = coordinates + np.asarray(pivot, dtype=np.float32)
    attribute = mesh.attributes.new(
        name=POSITION_ATTRIBUTE, type="FLOAT_VECTOR", domain="POINT"
    )
    attribute.data.foreach_set("vector", positions.ravel())


def _set_shape_keys(ob, layer_data, coordinates):
    if not layer_data.morphs:
        return

    print(f"Adding {len(layer_data.morphs)} Shapes Keys")
    ob.shape_key_add(name="Basis")
    for morph_name, morph_data in layer_data.morphs.items():
        shape_key = ob.shape_key_add(name=morph_name)
        shape_key.value = 0.0  # Blender 5.2 turns new shape keys on.
        shape_coordinates = coordinates.copy()
        for point_id, x, y, z in morph_data:
            if point_id < 0 or point_id >= len(shape_coordinates):
                raise ValueError(f"Morph {morph_name!r} references point {point_id}")
            shape_coordinates[point_id] = (x, y, z)
        shape_key.data.foreach_set("co", shape_coordinates.ravel())


def _to_rgba(value):
    color = np.ones(4, dtype=np.float32)
    components = np.asarray(value, dtype=np.float32)
    color[: min(4, len(components))] = components[:4]
    return color


def _set_color_attributes(
    mesh,
    layer_data,
    loop_vertices,
    loop_starts,
    polygon_sizes,
    polygon_remap,
):
    if not layer_data.colmaps:
        return

    print(f"Adding {len(layer_data.colmaps)} Color Attributes")
    for map_name, map_data in layer_data.colmaps.items():
        point_colors = np.ones((len(mesh.vertices), 4), dtype=np.float32)
        for point_id, color in map_data.get("PointMap", {}).items():
            if point_id < 0 or point_id >= len(point_colors):
                raise ValueError(f"Color map {map_name!r} references point {point_id}")
            point_colors[point_id] = _to_rgba(color)
        loop_colors = point_colors[loop_vertices].copy()

        for source_polygon_id, face_colors in map_data.get("FaceMap", {}).items():
            for loop_index in _polygon_loops(
                source_polygon_id, polygon_remap, loop_starts, polygon_sizes
            ):
                color = face_colors.get(int(loop_vertices[loop_index]))
                if color is not None:
                    loop_colors[loop_index] = _to_rgba(color)

        color_attribute = mesh.color_attributes.new(
            name=map_name,
            type="FLOAT_COLOR",
            domain="CORNER",
        )
        color_attribute.data.foreach_set("color", loop_colors.ravel())


def _set_uv_layers(
    mesh,
    layer_data,
    used_names,
    loop_vertices,
    loop_starts,
    polygon_sizes,
    polygon_remap,
):
    # The maps that the surfaces use come first, in case there are too many.
    map_names = sorted(
        set(layer_data.uvmaps_vmap).union(layer_data.uvmaps_vmad),
        key=lambda name: (name not in used_names, name),
    )
    if not map_names:
        return
    if len(map_names) > _MAX_UV_MAPS:
        left_out = ", ".join(map_names[_MAX_UV_MAPS:])
        print(f"WARNING: Blender has room for {_MAX_UV_MAPS} UV maps, not: {left_out}")
        map_names = map_names[:_MAX_UV_MAPS]

    print(f"Adding {len(map_names)} UV Maps")
    for map_name in map_names:
        point_uvs = np.zeros((len(mesh.vertices), 2), dtype=np.float32)
        point_map = layer_data.uvmaps_vmap.get(map_name, {}).get("PointMap", {})
        for point_id, uv in point_map.items():
            if point_id < 0 or point_id >= len(point_uvs):
                raise ValueError(f"UV map {map_name!r} references point {point_id}")
            point_uvs[point_id] = uv
        loop_uvs = point_uvs[loop_vertices].copy()

        face_map = layer_data.uvmaps_vmad.get(map_name, {}).get("FaceMap", {})
        for source_polygon_id, face_uvs in face_map.items():
            for loop_index in _polygon_loops(
                source_polygon_id, polygon_remap, loop_starts, polygon_sizes
            ):
                uv = face_uvs.get(int(loop_vertices[loop_index]))
                if uv is not None:
                    loop_uvs[loop_index] = uv

        uv_layer = mesh.uv_layers.new(name=map_name)
        uv_layer.uv.foreach_set("vector", loop_uvs.ravel())


def _scale_bumps(mesh, lwo, polygon_sizes, loop_starts):
    """Set the height of the bumps that a UV map places on the mesh.

    It depends on the size that the image has there. If more than one mesh has the
    material, the first one with the UV map is used.
    """
    materials = {material.mat: material for material in lwo.materials.values()}
    for slot, mat in enumerate(mesh.materials):
        material = materials.get(mat)
        if material is None or not material.bumps:
            continue
        indices = np.empty(len(mesh.polygons), dtype=np.int32)
        areas = np.empty(len(mesh.polygons), dtype=np.float32)
        mesh.polygons.foreach_get("material_index", indices)
        mesh.polygons.foreach_get("area", areas)
        used = np.repeat(indices == slot, polygon_sizes)
        # The corner after each one, around its polygon
        following = np.arange(len(mesh.loops)) + 1
        following[loop_starts + polygon_sizes - 1] = loop_starts
        remaining = []
        for bump, name in material.bumps:
            layer = mesh.uv_layers.get(name) if name else mesh.uv_layers.active
            uv_area = 0.0
            if layer is not None:
                uvs = np.empty((len(mesh.loops), 2), dtype=np.float32)
                layer.uv.foreach_get("vector", uvs.ravel())
                after = uvs[following]
                crosses = uvs[:, 0] * after[:, 1] - uvs[:, 1] * after[:, 0]
                crosses[~used] = 0.0
                uv_area = float(np.abs(np.add.reduceat(crosses, loop_starts)).sum()) / 2.0
            area = float(areas[indices == slot].sum())
            if uv_area > 0.0 and area > 0.0:
                bump.inputs["Distance"].default_value *= math.sqrt(area / uv_area)
            else:
                remaining.append((bump, name))
        material.bumps = remaining


def _normalize(vectors):
    lengths = np.linalg.norm(vectors, axis=1)
    nonzero = lengths > 0.0
    vectors[nonzero] /= lengths[nonzero, np.newaxis]
    return vectors


def _unmirror_normals(mesh, layer_data, polygon_remap):
    """Return the normals of the points and corners in the right direction.

    Modo mirrors the normals that it exports, but not the points: Z in the file,
    Y here. Use whichever direction agrees with the faces.
    """
    pairs = [
        (normal, mesh.vertices[point_id].normal)
        for point_id, normal in layer_data.vnorms.items()
        if 0 <= point_id < len(mesh.vertices)
    ]
    pairs += [
        (values[1:], mesh.polygons[polygon_remap[polygon_id][0]].normal)
        for polygon_id, normals in layer_data.lnorms.items()
        if polygon_id in polygon_remap
        for values in normals
    ]
    if not pairs:
        return layer_data.vnorms, layer_data.lnorms
    stored = np.asarray([normal for normal, _ in pairs], dtype=np.float64)
    actual = np.asarray([normal[:] for _, normal in pairs], dtype=np.float64)
    # Turning Y around only changes the sign of its part of the dot product.
    if float((stored[:, 1] * actual[:, 1]).sum()) >= 0.0:
        return layer_data.vnorms, layer_data.lnorms

    print("Custom normals are mirrored, turning them around")
    vnorms = {point_id: (x, -y, z) for point_id, (x, y, z) in layer_data.vnorms.items()}
    lnorms = {
        polygon_id: [(point_id, x, -y, z) for point_id, x, y, z in normals]
        for polygon_id, normals in layer_data.lnorms.items()
    }
    return vnorms, lnorms


def _set_custom_normals(
    mesh,
    layer_data,
    loop_vertices,
    loop_starts,
    polygon_sizes,
    polygon_remap,
):
    if not layer_data.vnorms and not layer_data.lnorms:
        return

    print("Adding Custom Normals")
    vnorms, lnorms = _unmirror_normals(mesh, layer_data, polygon_remap)
    vertex_normals = np.empty((len(mesh.vertices), 3), dtype=np.float32)
    mesh.vertices.foreach_get("normal", vertex_normals.ravel())
    for point_id, normal in vnorms.items():
        if point_id < 0 or point_id >= len(vertex_normals):
            raise ValueError(f"Normal map references point {point_id}")
        vertex_normals[point_id] = normal
    _normalize(vertex_normals)

    if not lnorms:
        normal_attribute = mesh.attributes.new(
            name="custom_normal",
            type="FLOAT_VECTOR",
            domain="POINT",
        )
        normal_attribute.data.foreach_set("vector", vertex_normals.ravel())
        return

    loop_normals = vertex_normals[loop_vertices].copy()
    for source_polygon_id, normals in lnorms.items():
        point_normals = {point_id: (x, y, z) for point_id, x, y, z in normals}
        for loop_index in _polygon_loops(
            source_polygon_id, polygon_remap, loop_starts, polygon_sizes
        ):
            normal = point_normals.get(int(loop_vertices[loop_index]))
            if normal is not None:
                loop_normals[loop_index] = normal
    _normalize(loop_normals)
    normal_attribute = mesh.attributes.new(
        name="custom_normal",
        type="FLOAT_VECTOR",
        domain="CORNER",
    )
    normal_attribute.data.foreach_set("vector", loop_normals.ravel())


def _set_selections(mesh, layer_data, tags, polygon_remap):
    """Store the parts and the selection sets, to select them by attribute."""
    faces = {}
    for tag, polygon_ids in layer_data.parts.items():
        if tag < len(tags) and tags[tag]:
            face_ids = faces.setdefault(tags[tag], [])
            for polygon_id in polygon_ids:
                face_ids.extend(polygon_remap.get(polygon_id, ()))
    points = {
        name: [index for index in point_ids if index < len(mesh.vertices)]
        for name, point_ids in layer_data.point_sets.items()
        if name
    }
    for domain, count, selections in (
        ("FACE", len(mesh.polygons), faces),
        ("POINT", len(mesh.vertices), points),
    ):
        for name, indices in selections.items():
            if indices:
                selected = np.zeros(count, dtype=np.bool_)
                selected[indices] = True
                attribute = mesh.attributes.new(name=name, type="BOOLEAN", domain=domain)
                attribute.data.foreach_set("value", selected)


def _set_edge_creases(mesh, edge_weights):
    if not edge_weights:
        return

    edge_lookup = {
        tuple(sorted((edge.vertices[0], edge.vertices[1]))): edge.index
        for edge in mesh.edges
    }
    crease_values = np.zeros(len(mesh.edges), dtype=np.float32)
    for edge_key, weight in edge_weights.items():
        first, second = (int(value) for value in edge_key.split())
        edge_index = edge_lookup.get(tuple(sorted((first, second))))
        if edge_index is not None:
            crease_values[edge_index] = max(0.0, min(1.0, weight))

    crease_attribute = mesh.attributes.get("crease_edge")
    if crease_attribute is None:
        crease_attribute = mesh.attributes.new(
            name="crease_edge",
            type="FLOAT",
            domain="EDGE",
        )
    crease_attribute.data.foreach_set("value", crease_values)


def build_armature(layer_data, bones):
    """Build an armature from the skelegon data in the mesh."""
    print("Building Armature")

    # New Armatures include a default bone, remove it.
    bones.remove(bones[0])

    # Now start adding the bones at the point locations.
    prev_bone = None
    for skb_idx in range(len(layer_data.bones)):
        if skb_idx in layer_data.bone_names:
            nb = bones.new(layer_data.bone_names[skb_idx])
        else:
            nb = bones.new("Bone")

        nb.head = layer_data.pnts[layer_data.bones[skb_idx][0]]
        nb.tail = layer_data.pnts[layer_data.bones[skb_idx][1]]

        if skb_idx in layer_data.bone_rolls:
            xyz = layer_data.bone_rolls[skb_idx].split(" ")
            vec = mathutils.Vector((float(xyz[0]), float(xyz[1]), float(xyz[2])))
            quat = vec.to_track_quat("Y", "Z")
            nb.roll = max(quat.to_euler("YZX"))
            if nb.roll == 0.0:
                nb.roll = min(quat.to_euler("YZX")) * -1
            # YZX order seems to produce the correct roll value.
        else:
            nb.roll = 0.0

        if prev_bone is not None:
            if nb.head == prev_bone.tail:
                nb.parent = prev_bone

        nb.use_connect = True
        prev_bone = nb


def _build_material(surf, ch, use_positions=False):
    material = get_existing(surf, ch.use_existing_materials)
    if material is None:
        material = lwo2cycles(surf, use_positions)
    return material


def build_materials(lwo, ch, use_positions):
    print(f"Adding {len(lwo.surfs)} Materials")

    for key, surf in lwo.surfs.items():
        lwo.materials[key] = _build_material(surf, ch, use_positions)


def _data_blocks():
    return {
        block
        for collection in (
            bpy.data.objects,
            bpy.data.meshes,
            bpy.data.armatures,
            bpy.data.materials,
            bpy.data.images,
            bpy.data.node_groups,
        )
        for block in collection
    }


def build_objects(lwo, ch):
    """Using the gathered data, create the objects, or nothing if that fails."""
    before = _data_blocks()
    try:
        _build_objects(lwo, ch)
    except Exception:
        if bpy.context.mode != "OBJECT":
            bpy.ops.object.mode_set(mode="OBJECT")
        bpy.data.batch_remove(_data_blocks() - before)
        raise


def _hide_layers(objects, layers):
    """Hide the objects of hidden layers, and make the last of the others active."""
    shown = [ob for ob, layer in zip(objects, layers) if not layer.hidden]
    if len(shown) == len(objects):
        return

    bpy.context.view_layer.objects.active = shown[-1]
    for ob, layer in zip(objects, layers):
        if layer.hidden:
            ob.select_set(state=False)
            ob.hide_set(True)
            ob.hide_render = True


def _build_objects(lwo, ch):
    objects = []  # That of each layer.
    ob_dict = {}  # Used for the parenting setup.
    # The origin of an object is the pivot of its layer, but the place of a
    # projected image doesn't depend on that.
    use_positions = any(any(layer_data.pivot) for layer_data in lwo.layers)
    used_uv_maps = {
        texture.uvname
        for surf in lwo.surfs.values()
        for textures in surf.textures.values()
        for texture in textures
    }

    build_materials(lwo, ch, use_positions)

    # Single layer objects use the object file's name instead.
    if len(lwo.layers) == 1 and lwo.layers[0].name == "Layer 1":
        lwo.layers[0].name = lwo.name
        print(f"Building '{lwo.name}' Object")
    else:
        print(f"Building {len(lwo.layers)} Objects")

    # Before adding any meshes or armatures go into Object mode.
    if bpy.ops.object.mode_set.poll():
        bpy.ops.object.mode_set(mode="OBJECT")

    for layer_data in lwo.layers:
        (
            me,
            coordinates,
            loop_vertices,
            loop_starts,
            polygon_sizes,
            polygon_remap,
        ) = _create_mesh(
            layer_data.name,
            layer_data.pnts,
            layer_data.pols,
            _find_doubled_polygons(layer_data),
            layer_data.curves,
        )

        ob = bpy.data.objects.new(layer_data.name, me)

        scn = bpy.context.collection
        scn.objects.link(ob)
        bpy.context.view_layer.objects.active = ob
        ob.select_set(state=True)

        pivot = mathutils.Vector(layer_data.pivot)
        objects.append(ob)
        ob_dict[layer_data.index] = [ob, layer_data.parent_index, pivot]

        # Move the object so the pivot is in the right place.
        ob.location = pivot

        smoothing_angles = _set_materials(me, layer_data, lwo, ch, polygon_remap)
        add_subd = layer_data.has_subds and ch.add_subd_mod
        if not add_subd:  # The edges aren't sharp once they are subdivided.
            groups = _get_smoothing_groups(me, layer_data, polygon_remap)
            _mark_sharp_edges(me, smoothing_angles, groups)
        if any(_reads_positions(material) for material in me.materials):
            _set_positions(me, coordinates, layer_data.pivot)

        # Create the Vertex Groups (LW's Weight Maps).
        if len(layer_data.wmaps) > 0:
            print(f"Adding {len(layer_data.wmaps)} Vertex Groups")
            for wmap_key in layer_data.wmaps:
                vgroup = ob.vertex_groups.new()
                vgroup.name = wmap_key
                wlist = layer_data.wmaps[wmap_key]
                for pvp in wlist:
                    if pvp[0] < 0 or pvp[0] >= len(me.vertices):
                        raise ValueError(
                            f"Weight map {wmap_key!r} references point {pvp[0]}"
                        )
                    vgroup.add((pvp[0],), pvp[1], "REPLACE")

        _set_shape_keys(ob, layer_data, coordinates)
        # Attributes can't share a name, and materials need those of the UV maps.
        _set_uv_layers(
            me,
            layer_data,
            used_uv_maps,
            loop_vertices,
            loop_starts,
            polygon_sizes,
            polygon_remap,
        )
        _scale_bumps(me, lwo, polygon_sizes, loop_starts)
        _set_color_attributes(
            me,
            layer_data,
            loop_vertices,
            loop_starts,
            polygon_sizes,
            polygon_remap,
        )
        _set_edge_creases(me, layer_data.edge_weights)
        _set_custom_normals(
            me,
            layer_data,
            loop_vertices,
            loop_starts,
            polygon_sizes,
            polygon_remap,
        )
        _set_selections(me, layer_data, lwo.tags, polygon_remap)
        print(f"{int(np.count_nonzero(polygon_sizes > 4))} native NGONs")
        me.update()
        # Damaged files can have coordinates and weights that aren't numbers.
        if me.validate():
            print(f"WARNING: {me.name} had invalid data, which is repaired")

        # Unfortunately we can't exlude certain faces from the subdivision.
        if add_subd:
            ob.modifiers.new(name="Subsurf", type="SUBSURF")

        # Should we build an armature from the embedded rig?
        if len(layer_data.bones) > 0 and ch.skel_to_arm:
            bpy.ops.object.armature_add()
            arm_object = bpy.context.active_object
            arm_object.name = "ARM_" + layer_data.name
            arm_object.data.name = arm_object.name
            arm_object.location = layer_data.pivot
            bpy.ops.object.mode_set(mode="EDIT")
            build_armature(layer_data, arm_object.data.edit_bones)
            bpy.ops.object.mode_set(mode="OBJECT")

        # Clear out the dictionaries for this layer.
        layer_data.bone_names.clear()
        layer_data.bone_rolls.clear()
        layer_data.wmaps.clear()
        layer_data.colmaps.clear()
        layer_data.uvmaps_vmad.clear()
        layer_data.uvmaps_vmap.clear()
        layer_data.morphs.clear()
        layer_data.surf_tags.clear()

        print("done!")

    # With the objects made, setup the parents and re-adjust the locations.
    if len(ob_dict.keys()) > 1:
        empty = bpy.data.objects.new(name=lwo.name + "_empty", object_data=None)

        bpy.context.collection.objects.link(empty)

    for ob_key in ob_dict:
        if ob_dict[ob_key][1] != -1 and ob_dict[ob_key][1] in ob_dict:
            parent_ob = ob_dict[ob_dict[ob_key][1]]
            ob_dict[ob_key][0].parent = parent_ob[0]
            # Pivots are in world space. The parent's own location may already be
            # relative to its parent, so work from the pivots instead.
            ob_dict[ob_key][0].location = ob_dict[ob_key][2] - parent_ob[2]
        elif len(ob_dict.keys()) > 1:
            ob_dict[ob_key][0].parent = empty

    _hide_layers(objects, lwo.layers)
    bpy.context.view_layer.update()

    print("Done Importing LWO File")
