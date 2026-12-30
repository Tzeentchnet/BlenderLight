# Copyright (C) 2026 Kenneth Peters
#
# SPDX-License-Identifier: GPL-3.0-or-later

"""The gradient layers of LightWave as shader nodes."""

import math

import bpy

from .lwoObject import SPAN_LINEAR, SPAN_SPLINE, SPAN_STEP

# Blender's Color Ramp doesn't have more.
_MAX_STOPS = 32
_STOP_DISTANCE = 1e-5
_LAST_STEP = 0.995
_INTERPOLATIONS = {
    SPAN_LINEAR: "LINEAR",
    SPAN_SPLINE: "EASE",
    SPAN_STEP: "CONSTANT",
}
# The inputs that are angles. Files have angles in radians, but it isn't documented
# if these are too, so a gradient that goes beyond half a turn has them in degrees.
_ANGLES = ("Incidence Angle", "Slope")
_HALF_TURN = 3.2


def is_supported(gradient):
    """Return whether Blender has the input of a gradient.

    An object file doesn't have the scene that the other inputs depend on.
    """
    if gradient is None or not gradient.keys:
        return False
    if gradient.parameter == "Weight Map":
        return bool(gradient.item)
    return gradient.parameter in ("Previous Layer", "Distance to Camera", *_ANGLES)


def _get_input(builder, gradient, below):
    """Add the nodes for the input of a gradient, and return its value."""
    if gradient.parameter == "Previous Layer":
        brightness = builder.new("ShaderNodeRGBToBW")
        if isinstance(below, bpy.types.NodeSocket):
            builder.tree.links.new(below, brightness.inputs[0])
        else:
            brightness.inputs[0].default_value = below
        return brightness.outputs[0]
    if gradient.parameter == "Distance to Camera":
        return builder.new("ShaderNodeCameraData").outputs["View Distance"]
    if gradient.parameter == "Weight Map":
        weights = builder.new("ShaderNodeAttribute")  # It can read vertex groups too.
        weights.attribute_name = gradient.item
        return weights.outputs["Fac"]

    geometry = builder.new("ShaderNodeNewGeometry")
    if gradient.parameter == "Slope":  # Zero is level, a wall is at a right angle.
        normal = builder.new("ShaderNodeSeparateXYZ")
        builder.tree.links.new(geometry.outputs["Normal"], normal.inputs[0])
        angle = builder.math("ARCCOSINE", normal.outputs["Z"])
    else:  # Zero is the edge, what faces the camera is at a right angle.
        facing = builder.new("ShaderNodeVectorMath")
        facing.operation = "DOT_PRODUCT"
        builder.tree.links.new(geometry.outputs["Normal"], facing.inputs[0])
        builder.tree.links.new(geometry.outputs["Incoming"], facing.inputs[1])
        facing = builder.math("ABSOLUTE", facing.outputs["Value"])
        angle = builder.math("ARCSINE", builder.math("MINIMUM", facing, 1.0))
    largest = max(abs(gradient.end), *(abs(place) for place, _ in gradient.keys))
    if largest > _HALF_TURN:
        angle = builder.math("DEGREES", angle)
    return angle


def _separate(stops):
    """Return the stops without two at the same place, which Blender could swap."""
    result = []
    following = 1.0 + _STOP_DISTANCE
    for place, color in reversed(stops):
        following = max(0.0, min(place, following - _STOP_DISTANCE))
        result.append((following, color))
    return result[::-1]


def _get_stops(keys, spans):
    """Return the stops of a Color Ramp, from 0 to 1, and its interpolation.

    Each span of a gradient has its own interpolation, and a ramp has only one. If
    they are different, the ramp is linear and has more stops.
    """
    start = keys[0][0]
    length = keys[-1][0] - start
    keys = [((place - start) / length, color) for place, color in keys]
    spans = spans[1:]  # There is none before the first key.
    if spans[-1] == SPAN_STEP:
        # An input of 1 can be slightly less, which must not show the color before
        # the step. Cycles has 256 colors of a ramp.
        keys[-1] = (max(keys[-2][0], _LAST_STEP), keys[-1][1])
    if len(set(spans)) == 1 and len(keys) <= _MAX_STOPS:
        return _separate(keys), _INTERPOLATIONS[spans[0]]

    curved = spans.count(SPAN_SPLINE)
    room = _MAX_STOPS - len(keys) - spans.count(SPAN_STEP)
    pieces = 1 + max(0, min(7, room // curved)) if curved else 1
    stops = keys[:1]
    for (left, before), (right, after), span in zip(keys, keys[1:], spans):
        if span == SPAN_STEP:
            stops.append((right, before))
        elif span == SPAN_SPLINE:
            for piece in range(1, pieces):
                part = piece / pieces
                eased = part * part * (3.0 - 2.0 * part)
                color = tuple(a + (b - a) * eased for a, b in zip(before, after))
                stops.append((left + (right - left) * part, color))
        stops.append((right, after))
    if len(stops) > _MAX_STOPS:
        last = len(stops) - 1
        stops = [
            stops[round(index * last / (_MAX_STOPS - 1))] for index in range(_MAX_STOPS)
        ]
    return _separate(stops), "LINEAR"


def add_gradient(builder, texture, below, has_colors):
    """Add a gradient layer, and return its color and how much of it shows.

    below is the color of the layers below it. Each result is a socket or a value.
    """
    gradient = texture.gradient
    keys = gradient.keys
    if texture.nega:
        keys = [
            (place, (*(1.0 - value for value in color[:3]), color[3]))
            for place, color in keys
        ]
    if not has_colors:  # Only the first number of a value is sure to be there.
        keys = [(place, (*color[:1] * 3, color[3])) for place, color in keys]

    start = keys[0][0]
    length = keys[-1][0] - start
    if length <= 0.0 or not math.isfinite(length):
        color = keys[-1][1]
        return (*color[:3], 1.0), color[3]

    value = _get_input(builder, gradient, below)
    if (start, length) != (0.0, 1.0):
        value = builder.math("SUBTRACT", value, start) if start else value
        value = builder.math("DIVIDE", value, length)
    ramp = builder.new("ShaderNodeValToRGB")
    ramp.label = f"{texture.channel}: {gradient.parameter}"
    builder.tree.links.new(value, ramp.inputs[0])

    stops, ramp.color_ramp.interpolation = _get_stops(keys, gradient.spans)
    elements = ramp.color_ramp.elements
    elements[0].position, elements[0].color = stops[0]
    elements[1].position, elements[1].color = stops[-1]
    for position, color in stops[1:-1]:
        elements.new(position).color = color
    is_opaque = all(color[3] == 1.0 for _, color in keys)
    return ramp.outputs["Color"], 1.0 if is_opaque else ramp.outputs["Alpha"]
