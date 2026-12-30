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
# The projections, the height of bumps, the reflections, and get_roughness are
# adapted from gen_material.py in nangtani/blender-import-lwo 1.6.0.

import copy
import math
import os

import bpy
from mathutils import Euler, Matrix

from . import gradients
from .patterns import add_pattern, read_pattern

# How each axis of a texture is made from the X, Y and Z of the object, by the
# major axis of the texture. Blender's Y is LightWave's Z, and the reverse. The
# first two are across and up the image.
_PLANAR = (
    ((0, 1, 0), (0, 0, 1), (1, 0, 0)),
    ((1, 0, 0), (0, 1, 0), (0, 0, 1)),
    ((1, 0, 0), (0, 0, 1), (0, -1, 0)),
)
# Here the last one is the major axis, which the image is wrapped around.
_WRAPPED = (
    ((0, 1, 0), (0, 0, 1), (1, 0, 0)),
    ((-1, 0, 0), (0, -1, 0), (0, 0, 1)),
    ((-1, 0, 0), (0, 0, 1), (0, 1, 0)),
)
_UNCHANGED = ((1, 0, 0), (0, 1, 0), (0, 0, 1))

# LightWave's projections: Blender's name, and how to turn the texture. Front
# projection (4) depends on the camera, so it isn't here.
_PROJECTIONS = {
    0: ("FLAT", _PLANAR),
    1: ("TUBE", _WRAPPED),
    2: ("SPHERE", _WRAPPED),
    3: ("BOX", (_UNCHANGED,) * 3),
}
_UV_PROJECTION = 5
# Blender can't repeat an image around an axis, these node groups can.
_WRAP_GROUPS = {1: "LightWave Cylinder", 2: "LightWave Sphere"}

# The mesh attribute with the points as they are without the pivot of the layer.
POSITION_ATTRIBUTE = "lwo_position"

_EXTENSIONS = {0: "CLIP", 1: "REPEAT", 2: "MIRROR", 3: "EXTEND"}
# If an image has two of these, the first one is done without the image node.
_WRAP_ORDER = (0, 3, 1, 2)

# LightWave's opacity types. Texture displacement (6) isn't a color.
_BLEND_TYPES = {
    0: "MIX",
    1: "SUBTRACT",
    2: "DIFFERENCE",
    3: "MULTIPLY",
    4: "DIVIDE",
    7: "ADD",
}
# Cuts out the layer below it, which only shows where this one is white.
_ALPHA = 5

# How high the bumps are, as a part of the size of the texture. LightWave's own
# height isn't known, these look right.
_IMAGE_HEIGHT = 0.002
_PATTERN_HEIGHT = 0.1


class _material:
    __slots__ = (
        "name",
        "mat",
        "smooth",
        "angle",
        "bumps",
    )

    def __init__(self, surf, mat, bumps=()):
        self.name = surf.name
        self.mat = mat
        # The Bump nodes whose height depends on the size of a UV map, by its name.
        self.bumps = list(bumps)
        self.smooth = surf.smooth
        self.angle = surf.angle


def get_existing(surf, use_existing_materials):
    if use_existing_materials:
        mat = bpy.data.materials.get(surf.name)
        if mat is not None:
            return _material(surf, mat)
    return None


def _clamp(value):
    return max(0.0, min(1.0, value))


def _set_input(node, name, value):
    socket = node.inputs.get(name)
    if socket is not None:
        socket.default_value = value


def get_roughness(glossiness):
    """Return the roughness that gives a highlight of about the same size.

    LightWave's highlight has the exponent 2 ** (10 * glossiness + 2), which is
    close to a roughness of (2 / exponent) ** (1 / 4).
    """
    return 2 ** (-(10 * max(0.0, glossiness) + 1) / 4)


def load_image(image_path, has_colors):
    """Return an image with the color space for colors, or the one for values.

    The color space belongs to the image, so an image that is used for both is
    loaded twice. Never change an image that is already in the file.
    """
    wanted = os.path.normcase(os.path.abspath(image_path))
    for image in bpy.data.images:
        if image.source != "FILE" or image.library is not None:
            continue
        path = os.path.abspath(bpy.path.abspath(image.filepath))
        if os.path.normcase(path) == wanted:
            if image.colorspace_settings.is_data != has_colors:
                return image
    image = bpy.data.images.load(image_path)
    if not has_colors:
        image.colorspace_settings.name = "Non-Color"
    return image


def _get_pattern(texture):
    if texture.type != "PROC":
        return None
    return read_pattern(texture.func, texture.parameters)


def _is_projected(texture):
    if texture.type != "IMAP":
        return _get_pattern(texture) is not None
    return texture.image is not None and texture.projection in _PROJECTIONS


class _MaterialBuilder:
    """Adds the textures of a surface to the nodes of a material."""

    def __init__(self, surf, tree, shader, use_positions):
        self.surf = surf
        self.tree = tree
        self.shader = shader
        self.use_positions = use_positions
        self.rows = []  # The nodes of each texture, only to place them
        self.bumps = []  # The same as in _material

    def new(self, node_type, row=None):
        node = self.tree.nodes.new(node_type)
        if row is None:
            row = self.rows[-1]
        row.append(node)
        return node

    def math(self, operation, *values):
        """Return the result of a Math node. The values are numbers or sockets."""
        node = self.new("ShaderNodeMath")
        node.operation = operation
        for socket, value in zip(node.inputs, values):
            if isinstance(value, float):
                socket.default_value = value
            else:
                self.tree.links.new(value, socket)
        return node.outputs[0]

    def _multiply(self, first, second):
        """Multiply numbers or sockets, without a node if it has no effect."""
        if isinstance(first, float) and isinstance(second, float):
            return first * second
        if first == 1.0:
            return second
        return first if second == 1.0 else self.math("MULTIPLY", first, second)

    def _mix(self, blend_type, factor, below, above):
        """Return a color. The arguments are values, colors or sockets."""
        node = self.new("ShaderNodeMix")
        node.data_type = "RGBA"
        node.blend_type = blend_type
        colors = [socket for socket in node.inputs if socket.type == "RGBA"]
        for socket, value in zip((node.inputs[0], *colors), (factor, below, above)):
            if isinstance(value, bpy.types.NodeSocket):
                self.tree.links.new(value, socket)
            else:
                socket.default_value = value
        return next(socket for socket in node.outputs if socket.type == "RGBA")

    def _place(self, texture):
        """Add the nodes for the place of a texture, and return the vector."""
        if self.use_positions:
            coordinates = self.new("ShaderNodeAttribute")
            coordinates.attribute_name = POSITION_ATTRIBUTE
            position = coordinates.outputs["Vector"]
        else:
            position = self.new("ShaderNodeTexCoord").outputs["Object"]

        x, y, z = texture.center
        heading, pitch, bank = texture.rotation
        place = self.new("ShaderNodeMapping")
        place.vector_type = "TEXTURE"
        place.inputs["Location"].default_value = (x, z, y)
        place.inputs["Rotation"].default_value = (
            Euler((-pitch, bank, -heading), "YXZ").to_matrix().to_euler("XYZ")
        )
        # A size of zero is one that isn't set.
        x, y, z = (size or 1.0 for size in texture.size)
        place.inputs["Scale"].default_value = (x, z, y)
        self.tree.links.new(position, place.inputs["Vector"])
        return place.outputs["Vector"]

    def _project(self, texture):
        """Add the nodes that project an image, and return its vector."""
        vector = self._place(texture)
        # Blender's images start in a corner, LightWave's in the middle.
        turns = _PROJECTIONS[texture.projection][1]
        turn = turns[texture.axis if texture.axis in (0, 1, 2) else 2]
        center = self.new("ShaderNodeMapping")
        center.inputs["Location"].default_value = (0.5, 0.5, 0.5)
        center.inputs["Rotation"].default_value = Matrix(turn).to_euler("XYZ")
        self.tree.links.new(vector, center.inputs["Vector"])
        return center.outputs["Vector"]

    def _wrap(self, vector, wraps, image):
        """Add the nodes for an image that repeats in another way across than up.

        An image node does the same for both. Here one of them is done with the
        coordinate, so that it doesn't matter what the node does with it. Return the
        vector, what the node has to do, and where the image shows or None.
        """
        if vector is None:  # The node uses the first UV map.
            vector = self.new("ShaderNodeUVMap").outputs["UV"]
        separate = self.new("ShaderNodeSeparateXYZ")
        self.tree.links.new(vector, separate.inputs[0])
        coordinates = list(separate.outputs)

        axis = min((0, 1), key=lambda axis: _WRAP_ORDER.index(wraps[axis]))
        value = coordinates[axis]
        inside = None
        if wraps[axis] == 0:
            inside = self.math("COMPARE", value, 0.5, 0.5)
        elif wraps[axis] == 3:
            # Stay in the middle of the last pixel, the next one is another side.
            half = 0.5 / max(image.size[axis], 1)
            value = self.math("MINIMUM", self.math("MAXIMUM", value, half), 1.0 - half)
        else:
            value = self.math("FRACT", value)
        coordinates[axis] = value

        combine = self.new("ShaderNodeCombineXYZ")
        for source, socket in zip(coordinates, combine.inputs):
            self.tree.links.new(source, socket)
        return combine.outputs[0], wraps[1 - axis], inside

    def _image(self, texture, has_colors):
        """Add an image, and return its color."""
        vector = None
        projection = "FLAT"
        if texture.projection in _PROJECTIONS:
            projection = _PROJECTIONS[texture.projection][0]
            vector = self._project(texture)
            width, height = texture.repeat
            if texture.projection == 1:
                height = 1.0  # Only spheres have this.
            if texture.projection in _WRAP_GROUPS and (width, height) != (1.0, 1.0):
                projection = "FLAT"
                wrap = self.new("ShaderNodeGroup")
                wrap.node_tree = _get_wrap_group(texture.projection)
                wrap.inputs["Width"].default_value = width
                wrap.inputs["Height"].default_value = height
                self.tree.links.new(vector, wrap.inputs["Vector"])
                vector = wrap.outputs["Vector"]
        elif texture.uvname:
            uv_map = self.new("ShaderNodeUVMap")
            uv_map.uv_map = texture.uvname
            vector = uv_map.outputs["UV"]

        image = load_image(texture.image, has_colors)
        wraps = texture.wrap
        if texture.projection in _WRAP_GROUPS:
            wraps = wraps[1:] * 2  # The image always goes around the object.
        inside = None
        if wraps[0] != wraps[1]:
            if projection == "BOX":
                name = os.path.basename(texture.image)
                print(f"WARNING: {self.surf.name}: {name} repeats the same both ways")
            else:
                vector, wrap, inside = self._wrap(vector, wraps, image)
                wraps = (wrap,)

        node = self.new("ShaderNodeTexImage")
        node.image = image
        node.label = f"{texture.channel}: {os.path.basename(texture.image)}"
        node.projection = projection
        node.extension = _EXTENSIONS.get(wraps[0], "REPEAT")
        if vector is not None:
            self.tree.links.new(vector, node.inputs["Vector"])

        color = node.outputs["Color"]
        if inside is not None:
            color = self._mix("MULTIPLY", 1.0, color, inside)
        if texture.nega:
            invert = self.new("ShaderNodeInvert")
            self.tree.links.new(color, invert.inputs["Color"])
            color = invert.outputs["Color"]
        return color

    def _pattern(self, texture):
        """Add a procedural texture, and return how much it shows."""
        pattern = _get_pattern(texture)
        if pattern.name == "Value":  # It is the same everywhere.
            return 0.0 if texture.nega else 1.0
        x, y, z = (size or 1.0 for size in texture.size)
        axis = {0: 0, 1: 2}.get(texture.axis, 1)
        value = add_pattern(self, pattern, self._place(texture), (x, z, y), axis)
        return self.math("SUBTRACT", 1.0, value) if texture.nega else value

    def _mask(self, texture, below):
        """Add an alpha layer, and return how much of the layer below it shows."""
        if texture.type == "IMAP":
            return self._image(texture, False)
        if texture.type == "GRAD":
            color, alpha = gradients.add_gradient(self, texture, below, False)
            if isinstance(color, tuple):
                color = _clamp(color[0])
            return self._multiply(color, alpha)
        return self._multiply(self._pattern(texture), _clamp(sum(texture.value) / 3.0))

    def _is_supported(self, texture):
        if texture.type == "IMAP":
            if texture.image is None:
                return False
            name = os.path.basename(texture.image)
            known = texture.projection in (*_PROJECTIONS, _UV_PROJECTION)
        elif texture.type == "GRAD":
            name = f"{getattr(texture.gradient, 'parameter', '')} gradient"
            known = gradients.is_supported(texture.gradient)
        else:
            name = f"{texture.func or texture.type} texture"
            known = _get_pattern(texture) is not None
        if not known or texture.opactype not in (*_BLEND_TYPES, _ALPHA):
            print(f"WARNING: {self.surf.name}: {name} is left out")
            return False
        return True

    def get_textures(self, channel):
        """Return the textures of a channel that can be used, the lowest first.

        An alpha layer is left out with the layer below it, it can't have another.
        """
        textures = self.surf.textures.get(channel, ())
        result = []
        is_used = True
        for texture in sorted(textures, key=lambda texture: texture.ordinal):
            if texture.opactype != _ALPHA:
                is_used = texture.enab and self._is_supported(texture)
                if is_used:
                    result.append(texture)
            elif is_used and texture.enab and self._is_supported(texture):
                result.append(texture)
        return result

    def stack(self, textures, base, has_colors=False):
        """Stack textures on a base color, and return the color.

        Return None if there are no textures. The alpha of an image isn't used, it
        doesn't make a surface transparent in LightWave.
        """
        result = None
        for index, texture in enumerate(textures):
            if texture.opactype == _ALPHA:
                continue  # Used by the layer below it.
            self.rows.append([])
            factor = _clamp(texture.opac)
            below = base if result is None else result
            if texture.type == "IMAP":
                color = self._image(texture, has_colors)
            elif texture.type == "GRAD":
                color, alpha = gradients.add_gradient(self, texture, below, has_colors)
                factor = self._multiply(alpha, factor)
            else:
                color = (*texture.value, 1.0)
                factor = self._multiply(self._pattern(texture), factor)
            if index + 1 < len(textures) and textures[index + 1].opactype == _ALPHA:
                self.rows.append([])
                mask = self._mask(textures[index + 1], color)
                factor = self._multiply(mask, factor)
            blend_type = _BLEND_TYPES[texture.opactype]
            is_socket = isinstance(color, bpy.types.NodeSocket)
            if is_socket and blend_type == "MIX" and factor == 1.0:
                result = color
            else:
                result = self._mix(blend_type, factor, below, color)
        return result

    def values(self, channel, base):
        """Stack the textures of a channel that has values instead of colors."""
        base = 0.0 if base is None else base
        return self.stack(self.get_textures(channel), (base, base, base, 1.0))

    def add_bumps(self):
        """Add the bumps of the surface, and return the normal or None.

        The images share one Bump node. Each pattern has its own, because its height
        depends on its size. A gradient only changes the layers below it.
        """
        images = []
        groups = [images]
        group = images
        for texture in self.get_textures("BUMP"):
            if texture.opactype != _ALPHA and texture.type != "GRAD":
                group = images
                if texture.type != "IMAP":
                    groups.append(group := [])
            group.append(texture)

        normal = None
        for group in groups:
            top = None
            for texture in group:
                if texture.opactype != _ALPHA and texture.type != "GRAD":
                    top = texture
            if top is None:
                continue
            height = self.surf.bump * _IMAGE_HEIGHT
            amplitude = top.amplitude
            if top.type != "IMAP":
                height = self.surf.bump * _PATTERN_HEIGHT
                amplitude = top.value[0] if amplitude is None else amplitude
                group[0] = copy.copy(top)
                group[0].value = (1.0, 1.0, 1.0)
            height *= 1.0 if amplitude is None else amplitude

            values = self.stack(group, (0.0, 0.0, 0.0, 1.0))
            bump = self.new("ShaderNodeBump")
            if _is_projected(top):
                height *= max(abs(size) for size in top.size) or 1.0
            else:
                self.bumps.append((bump, top.uvname))
            bump.invert = height < 0.0
            bump.inputs["Strength"].default_value = 1.0
            bump.inputs["Distance"].default_value = abs(height)
            self.tree.links.new(values, bump.inputs["Height"])
            if normal is not None:
                self.tree.links.new(normal, bump.inputs["Normal"])
            normal = bump.outputs["Normal"]
        return normal

    def add_reflection(self, normal, output):
        """Add the reflection of the surface on top of its shader.

        In LightWave it is equally strong from every side, and doesn't have the
        color of the surface. No input of the shader does that. If the surface has
        a reflection image, that is reflected instead of the other objects.
        """
        strength = _clamp(self.surf.refl)
        values = self.values("REFL", strength)
        if values is None and strength == 0.0:
            return
        self.rows.append([])
        if self.surf.refl_image is not None:
            around = self.new("ShaderNodeTexCoord")
            image = self.new("ShaderNodeTexEnvironment")
            image.image = load_image(self.surf.refl_image, True)
            self.tree.links.new(around.outputs["Reflection"], image.inputs["Vector"])
            reflection = self.new("ShaderNodeEmission")
            self.tree.links.new(image.outputs["Color"], reflection.inputs["Color"])
            socket = reflection.inputs["Strength"]
            socket.default_value = strength
        else:
            reflection = self.new("ShaderNodeBsdfAnisotropic")
            reflection.inputs["Roughness"].default_value = _clamp(self.surf.rblr)
            if normal is not None:
                self.tree.links.new(normal, reflection.inputs["Normal"])
            socket = reflection.inputs["Color"]
            socket.default_value = (strength, strength, strength, 1.0)
        if values is not None:
            self.tree.links.new(values, socket)

        both = self.tree.nodes.new("ShaderNodeAddShader")
        both.location = output.location
        output.location.x += 200
        self.tree.links.new(self.shader.outputs["BSDF"], both.inputs[0])
        self.tree.links.new(reflection.outputs[0], both.inputs[1])
        self.tree.links.new(both.outputs[0], output.inputs["Surface"])

    def link(self, output, name):
        self.tree.links.new(output, self.shader.inputs[name])

    def arrange(self):
        """Place each row of nodes to the left of the shader."""
        left, y = self.shader.location
        for row in self.rows:
            for index, node in enumerate(reversed(row)):
                node.location = (left - 300 * (index + 1), y)
            y -= 450


def _get_wrap_group(projection):
    """Return the node group that wraps an image around the Z axis, with repeats.

    It does the same as Blender's own Tube and Sphere projections, except that the
    place in the image is multiplied by how often it is repeated.
    """
    name = _WRAP_GROUPS[projection]
    tree = bpy.data.node_groups.get(name)
    if tree is not None:
        return tree
    tree = bpy.data.node_groups.new(name, "ShaderNodeTree")
    tree.interface.new_socket("Vector", in_out="INPUT", socket_type="NodeSocketVector")
    for socket_name in ("Width", "Height"):
        tree.interface.new_socket(
            socket_name, in_out="INPUT", socket_type="NodeSocketFloat"
        ).default_value = 1.0
    tree.interface.new_socket("Vector", in_out="OUTPUT", socket_type="NodeSocketVector")
    inputs = tree.nodes.new("NodeGroupInput")
    outputs = tree.nodes.new("NodeGroupOutput")
    row = [inputs]

    def add_math(operation, *values):
        node = tree.nodes.new("ShaderNodeMath")
        node.operation = operation
        for socket, value in zip(node.inputs, values):
            if isinstance(value, float):
                socket.default_value = value
            else:
                tree.links.new(value, socket)
        row.append(node)
        return node.outputs[0]

    separate = tree.nodes.new("ShaderNodeSeparateXYZ")
    row.append(separate)
    tree.links.new(inputs.outputs["Vector"], separate.inputs[0])
    # The middle of the image is at 0.5.
    x = add_math("SUBTRACT", separate.outputs[0], 0.5)
    y = add_math("SUBTRACT", separate.outputs[1], 0.5)
    v = separate.outputs[2]
    u = add_math("MULTIPLY_ADD", add_math("ARCTAN2", x, y), -0.5 / math.pi, 0.5)
    # Around the axis it is always repeated, even if the image has an end.
    u = add_math("FRACT", add_math("MULTIPLY", u, inputs.outputs["Width"]))
    if projection == 2:
        square = add_math("MULTIPLY_ADD", x, x, add_math("MULTIPLY", y, y))
        height = add_math("SUBTRACT", v, 0.5)
        pitch = add_math("ARCTAN2", height, add_math("SQRT", square))
        # LightWave starts at the top.
        down = add_math("MULTIPLY_ADD", pitch, -1.0 / math.pi, 0.5)
        down = add_math("MULTIPLY", down, inputs.outputs["Height"])
        v = add_math("SUBTRACT", 1.0, add_math("FRACT", down))
    combine = tree.nodes.new("ShaderNodeCombineXYZ")
    tree.links.new(u, combine.inputs["X"])
    tree.links.new(v, combine.inputs["Y"])
    tree.links.new(combine.outputs[0], outputs.inputs["Vector"])
    for index, node in enumerate((*row, combine, outputs)):
        node.location = (200 * index, 0)
    return tree


def _find_node(tree, node_type, new_type):
    """Return a node by type, as names are translated in other languages."""
    for node in tree.nodes:
        if node.type == node_type:
            return node
    return tree.nodes.new(new_type)


def lwo2cycles(surf, use_positions=False):
    """Convert a surface to a material.

    With use_positions, projected textures use POSITION_ATTRIBUTE of the mesh
    instead of the coordinates of the object.
    """
    mat = bpy.data.materials.new(surf.name)
    tree = mat.node_tree
    shader = _find_node(tree, "BSDF_PRINCIPLED", "ShaderNodeBsdfPrincipled")
    output = _find_node(tree, "OUTPUT_MATERIAL", "ShaderNodeOutputMaterial")
    if not output.inputs["Surface"].is_linked:
        tree.links.new(shader.outputs["BSDF"], output.inputs["Surface"])

    color = tuple(surf.colr[:3])
    diffuse = _clamp(surf.diff)
    alpha = 1.0 - _clamp(surf.tran)
    roughness = get_roughness(surf.glos) if surf.rough is None else surf.rough
    mat.diffuse_color = (*color, alpha)

    _set_input(shader, "Base Color", (*(diffuse * value for value in color), 1.0))
    _set_input(shader, "Metallic", _clamp(surf.metal))
    _set_input(shader, "Roughness", _clamp(roughness))
    _set_input(shader, "Alpha", alpha)
    _set_input(shader, "Specular IOR Level", _clamp(surf.spec))
    _set_input(shader, "Emission Color", (*color, 1.0))
    _set_input(shader, "Emission Strength", max(0.0, surf.lumi))
    # LightWave's default of 1 only means that light isn't bent. In Blender it
    # also takes away the highlights.
    if surf.rind > 1.0:
        _set_input(shader, "IOR", surf.rind)
    if alpha < 1.0:
        mat.surface_render_method = "DITHERED"

    builder = _MaterialBuilder(surf, tree, shader, use_positions)

    base = builder.stack(builder.get_textures("COLR"), (*color, 1.0), has_colors=True)
    diffuse_values = builder.values("DIFF", diffuse)
    if base is not None:
        # The light that a surface gives has the same color.
        builder.link(base, "Emission Color")
    if diffuse_values is not None or (base is not None and diffuse < 1.0):
        if diffuse_values is None:
            diffuse_values = (diffuse, diffuse, diffuse, 1.0)
        below = (*color, 1.0) if base is None else base
        base = builder._mix("MULTIPLY", 1.0, below, diffuse_values)
    if base is not None:
        builder.link(base, "Base Color")

    for channel, value, name in (
        ("LUMI", surf.lumi, "Emission Strength"),
        ("SPEC", surf.spec, "Specular IOR Level"),
    ):
        values = builder.values(channel, value)
        if values is not None:
            builder.link(values, name)

    glossiness = builder.values("GLOS", surf.glos)
    if glossiness is not None:  # The same as get_roughness
        power = builder.math("POWER", 2**-2.5, glossiness)
        builder.link(builder.math("MULTIPLY", power, 2**-0.25), "Roughness")

    transparency = builder.values("TRAN", surf.tran)
    if transparency is not None:
        builder.link(builder.math("SUBTRACT", 1.0, transparency), "Alpha")

    normal = builder.add_bumps()
    if normal is not None:
        builder.link(normal, "Normal")
    builder.add_reflection(normal, output)

    builder.arrange()
    return _material(surf, mat, builder.bumps)
