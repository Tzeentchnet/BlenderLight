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
# Adapted from patterns.py in nangtani/blender-import-lwo 1.6.0.

"""Make LightWave's procedural textures from Blender nodes.

A pattern is a value from 0 to 1 for each place, how much the color or value of the
texture shows there. Blender's noise has other shapes than LightWave's. The size,
the detail, and roughly the contrast are the same.
"""

import struct
from dataclasses import dataclass


@dataclass
class Pattern:
    name: str
    count: int = 1  # Of the sizes that are added up
    contrast: float = 0.0
    roughness: float = 0.5  # How strong the small sizes are
    width: float = 0.0  # Of the lines of a Grid, or the edges of a Crust
    coverage: float = 0.0  # The size of the patches of a Crust
    ledge: float = 0.0  # Around the patches of a Crust, not used
    turbulence: float = 0.0  # How much the rings of a Wood are bent
    spacing: float = 1.0  # Between the rings, without the size of the texture
    sharpness: float = 2.0  # A higher value makes the rings narrower


# The parameters of each function in an LWO2 or LWO3 file.
_LAYOUTS = {
    "Fractal Noise": (">Iff", ("count", "contrast", "roughness")),
    "Turbulence": (">Iff", ("count", "contrast", "roughness")),
    "Crumple": (">If", ("count", "roughness")),
    "Grid": (">ff", ("width", "contrast")),
    "Value": (">", ()),
    "Crust": (">fff", ("coverage", "ledge", "width")),
    "Wood": (">Ifff", ("count", "turbulence", "spacing", "sharpness")),
}
# The same for LWOB files, where each parameter has its own block.
_OLD_BLOCKS = {
    "Fractal Noise": {b"TIP0": "count", b"TFP0": "contrast", b"TFP1": "roughness"},
    "Fractal Bumps": {b"TIP0": "count"},
    "Turbulence": {b"TIP0": "count", b"TFP0": "contrast", b"TFP1": "roughness"},
    "Crumple": {b"TIP0": "count", b"TFP0": "roughness"},
    "Grid": {b"TFP0": "width"},
    "Crust": {b"TFP0": "coverage", b"TFP1": "ledge", b"TFP2": "width"},
    "Wood": {
        b"TIP0": "count",
        b"TFP0": "turbulence",
        b"TFP1": "spacing",
        b"TFP2": "sharpness",
    },
}


def read_pattern(name, parameters):
    """Return the pattern of a function, or None if it isn't known.

    parameters has the bytes of an LWO2 or LWO3 function, or the numbers of an
    LWOB texture by block name.
    """
    if isinstance(parameters, dict):
        fields = _OLD_BLOCKS.get(name)
        if fields is None:
            return None
        values = {
            field: parameters[block]
            for block, field in fields.items()
            if block in parameters
        }
        return Pattern(name, **values)
    layout, fields = _LAYOUTS.get(name, (None, ()))
    if layout is None or len(parameters) < struct.calcsize(layout):
        return None
    return Pattern(name, **dict(zip(fields, struct.unpack_from(layout, parameters))))


def _clamp(value, low=0.0, high=1.0):
    return max(low, min(high, value))


def _add_ramp(builder, value, start, end, first, last):
    """Return a value that goes from first to last between start and end."""
    ramp = builder.new("ShaderNodeMapRange")
    for name, number in (
        ("From Min", start),
        ("From Max", end),
        ("To Min", first),
        ("To Max", last),
    ):
        ramp.inputs[name].default_value = number
    builder.tree.links.new(value, ramp.inputs["Value"])
    return ramp.outputs["Result"]


def _add_noise(builder, pattern, position):
    noise = builder.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 1.0
    noise.inputs["Detail"].default_value = _clamp(pattern.count - 1.0, 0.0, 15.0)
    noise.inputs["Roughness"].default_value = _clamp(pattern.roughness)
    builder.tree.links.new(position, noise.inputs["Vector"])
    return noise.outputs[0]


def _add_contrast(builder, pattern, position):
    """Add a noise. What LightWave does with the contrast is only estimated."""
    value = _add_noise(builder, pattern, position)
    if pattern.name == "Fractal Noise":
        gain = max(2.0 * pattern.contrast, 0.1)
    elif pattern.name == "Turbulence":
        gain = 1.5 / (1.0 - _clamp(pattern.contrast, 0.0, 0.95))
    else:
        gain = 1.0
    if gain == 1.0:
        return value
    return _add_ramp(builder, value, 0.5 - 0.5 / gain, 0.5 + 0.5 / gain, 0.0, 1.0)


def _add_cells(builder, position):
    cells = builder.new("ShaderNodeTexVoronoi")
    cells.inputs["Scale"].default_value = 1.0
    builder.tree.links.new(position, cells.inputs["Vector"])
    return cells


def _add_crumple(builder, pattern, position):
    cells = _add_cells(builder, position)
    cells.normalize = True
    cells.inputs["Detail"].default_value = _clamp(pattern.count - 1.0, 0.0, 15.0)
    cells.inputs["Roughness"].default_value = _clamp(pattern.roughness)
    return cells.outputs["Distance"]


def _add_crust(builder, pattern, position):
    """Add round patches that run into each other."""
    distance = _add_cells(builder, position).outputs["Distance"]
    end = pattern.coverage + max(pattern.width, 0.001)
    return _add_ramp(builder, distance, pattern.coverage, end, 1.0, 0.0)


def _add_grid(builder, pattern, position):
    """Add lines around cubes with a size of 1."""
    split = builder.new("ShaderNodeSeparateXYZ")
    builder.tree.links.new(position, split.inputs["Vector"])
    distances = [
        builder.math(
            "ABSOLUTE", builder.math("SUBTRACT", builder.math("FRACT", axis), 0.5)
        )
        for axis in split.outputs
    ]
    farthest = builder.math("MAXIMUM", *distances[:2])
    farthest = builder.math("MAXIMUM", farthest, distances[2])
    return builder.math("GREATER_THAN", farthest, 0.5 - pattern.width / 2.0)


def _add_wood(builder, pattern, position, size, axis):
    """Add rings around an axis, that are bent by noise.

    The texture shows most at the start of a ring. With a sharpness of 4 it is gone
    halfway to the next one.
    """
    across = [0.0 if index == axis else value for index, value in enumerate(size)]
    place = builder.new("ShaderNodeVectorMath")
    place.operation = "MULTIPLY"
    place.inputs[1].default_value = across
    builder.tree.links.new(position, place.inputs[0])
    radius = builder.new("ShaderNodeVectorMath")
    radius.operation = "LENGTH"
    builder.tree.links.new(place.outputs["Vector"], radius.inputs[0])

    noise = _add_noise(builder, pattern, position)
    strength = pattern.turbulence * sum(abs(value) for value in across) / 2.0
    bent = builder.math("MULTIPLY_ADD", noise, strength, radius.outputs["Value"])
    ring = builder.math("DIVIDE", bent, abs(pattern.spacing) or 1.0)
    ring = builder.math("FRACT", ring)
    end = min(2.0 / max(pattern.sharpness, 0.01), 1.0)
    return _add_ramp(builder, ring, 0.0, end, 1.0, 0.0)


def add_pattern(builder, pattern, position, size, axis):
    """Add the nodes of a pattern, and return its value.

    position is a socket with the place, where the texture has a size of 1. size and
    axis have the real size and the major axis, in the axes of Blender.
    """
    if pattern.name == "Grid":
        return _add_grid(builder, pattern, position)
    if pattern.name == "Crust":
        return _add_crust(builder, pattern, position)
    if pattern.name == "Crumple":
        return _add_crumple(builder, pattern, position)
    if pattern.name == "Wood":
        return _add_wood(builder, pattern, position, size, axis)
    return _add_contrast(builder, pattern, position)
