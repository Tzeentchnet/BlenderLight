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

# Copyright (C) 2026 Kenneth Peters

import copy
import math
import os
import struct
from pprint import pprint
from collections import OrderedDict
from .chunk import Chunk
from .find_files import ImageFinder

DEBUG = False


class lwoUnsupportedFileException(Exception):
    pass


class _lwo_base:
    def __eq__(self, x):
        if not isinstance(x, self.__class__):
            return False
        for k in self.__slots__:
            a = getattr(self, k)
            b = getattr(x, k)
            if not a == b:
                print(f"{k} mismatch:")
                print(f"\t{a} != {b}")
                return False
        return True

    @property
    def dict(self):
        d = OrderedDict()
        for k in self.__slots__:
            d[k] = getattr(self, k)
        return d

    def __repr__(self):
        return str(self.dict)


class _obj_layer(_lwo_base):
    __slots__ = (
        "name",
        "index",
        "parent_index",
        "pivot",
        "pols",
        "curves",
        "bones",
        "bone_names",
        "bone_rolls",
        "pnts",
        "vnorms",
        "lnorms",
        "wmaps",
        "colmaps",
        "uvmaps_vmad",
        "uvmaps_vmap",
        "morphs",
        "edge_weights",
        "surf_tags",
        "parts",
        "smoothing_groups",
        "point_sets",
        "has_subds",
        "hidden",
    )

    def __init__(self):
        self.name = ""
        self.index = -1
        self.parent_index = -1
        self.pivot = [0, 0, 0]
        self.pols = []
        self.curves = []
        self.bones = []
        self.bone_names = {}
        self.bone_rolls = {}
        self.pnts = []
        self.vnorms = {}
        self.lnorms = {}
        self.wmaps = {}
        self.colmaps = {}
        self.uvmaps_vmad = {}
        self.uvmaps_vmap = {}
        self.morphs = {}
        self.edge_weights = {}
        self.surf_tags = {}
        self.parts = {}  # The polygons by tag
        self.smoothing_groups = {}  # The tag by polygon
        self.point_sets = {}  # The points by name
        self.has_subds = False
        self.hidden = False  # Built, but not shown


def _first_layer():
    """Return the layer of a file that doesn't define any."""
    layer = _obj_layer()
    layer.name = "Layer 1"
    layer.index = 0
    return layer


class _obj_surf(_lwo_base):
    __slots__ = (
        "name",
        "source_name",
        "colr",
        "diff",
        "lumi",
        "spec",
        "refl",
        "refl_mode",
        "refl_clip",
        "refl_image",
        "rblr",
        "tran",
        "rind",
        "tblr",
        "trnl",
        "glos",
        "shrp",
        "bump",
        "angle",
        "smooth",
        "rough",
        "metal",
        "double_sided",
        "textures",
    )

    def __init__(self):
        self.name = "Default"
        self.source_name = ""
        self.colr = [0.78431, 0.78431, 0.78431]  # What LightWave starts with
        self.diff = 1.0  # Diffuse
        self.lumi = 0.0  # Luminosity
        self.spec = 0.0  # Specular
        self.refl = 0.0  # Reflectivity
        self.refl_mode = 0  # What is reflected, 2 and 3 are the image
        self.refl_clip = 0
        self.refl_image = None
        self.rblr = 0.0  # Reflection Bluring
        self.tran = 0.0  # Transparency (the opposite of Blender's Alpha value)
        self.rind = 1.0  # RT Transparency IOR
        self.tblr = 0.0  # Refraction Bluring
        self.trnl = 0.0  # Translucency
        self.glos = 0.4  # Glossiness
        self.shrp = 0.0  # Diffuse Sharpness
        self.bump = 1.0  # Bump
        self.angle = 0.0  # Largest angle that is smoothed, in radians
        self.smooth = False  # Surface Smoothing
        self.rough = None
        self.metal = 0.0
        self.double_sided = False
        self.textures = {}  # Textures list

    def lwoprint(self):  # debug: no cover
        print("SURFACE")
        print(f"Surface Name:       {self.name}")
        print(
            f"Color:              {int(self.colr[0]*256)} {int(self.colr[1]*256)} {int(self.colr[2]*256)}"
        )
        print(f"Luminosity:         {self.lumi*100:>8.1f}%")
        print(f"Diffuse:            {self.diff*100:>8.1f}%")
        print(f"Specular:           {self.spec*100:>8.1f}%")
        print(f"Glossiness:         {self.glos*100:>8.1f}%")
        print(f"Reflection:         {self.refl*100:>8.1f}%")
        print(f"Transparency:       {self.tran*100:>8.1f}%")
        print(f"Refraction Index:   {self.rind:>8.1f}")
        print(f"Translucency:       {self.trnl*100:>8.1f}%")
        print(f"Bump:               {self.bump*100:>8.1f}%")
        print(f"Smoothing:          {self.smooth:>8}")
        print(f"Smooth Threshold:   {math.degrees(self.angle):>8.1f}")
        print(f"Reflection Bluring: {self.rblr*100:>8.1f}%")
        print(f"Refraction Bluring: {self.tblr*100:>8.1f}%")
        print(f"Diffuse Sharpness:  {self.shrp*100:>8.1f}%")
        print()
        for textures_type in self.textures.keys():
            print(textures_type)
            for texture in self.textures[textures_type]:
                texture.lwoprint(indent=1)


class _gradient(_lwo_base):
    """The colors that a gradient layer gives to the values of its input."""

    __slots__ = ("parameter", "item", "end", "keys", "spans")

    def __init__(self):
        self.parameter = ""  # What the input is
        self.item = ""  # The weight map or scene item that the input is from
        self.end = 0.0  # The last input that LightWave shows
        self.keys = []  # The input and RGBA color of each, sorted by input
        self.spans = []  # How the colors change before each key, see _SPANS


class _surf_texture(_lwo_base):
    __slots__ = (
        "opac",
        "opactype",
        "enab",
        "ordinal",
        "clipid",
        "projection",
        "axis",
        "center",
        "size",
        "rotation",
        "wrap",
        "repeat",
        "uvname",
        "channel",
        "type",
        "func",
        "parameters",
        "value",
        "amplitude",
        "gradient",
        "image",
        "nega",
    )

    def __init__(self):
        self.clipid = 0  # No image
        self.opac = 1.0
        self.opactype = 0
        self.enab = True
        self.ordinal = b""  # Sorts the layers of a channel, the lowest one first
        self.projection = 5
        self.axis = 2
        # The placement is in LightWave's axes, where Y is up.
        self.center = (0.0, 0.0, 0.0)
        self.size = (1.0, 1.0, 1.0)
        self.rotation = (0.0, 0.0, 0.0)
        self.wrap = (1, 1)  # Across the image and up
        self.repeat = (1.0, 1.0)  # Around a cylinder or sphere
        self.uvname = ""
        self.channel = "COLR"
        self.type = "IMAP"
        # These are for procedural textures. The parameters are bytes, or the numbers
        # of an LWOB texture by block name. The value is always a color.
        self.func = None
        self.parameters = b""
        self.value = (0.0, 0.0, 0.0)
        self.amplitude = None  # How high the bumps are
        self.gradient = None
        self.image = None
        self.nega = None

    def lwoprint(self, indent=0):  # debug: no cover
        print("TEXTURE")
        print(f"ClipID:         {self.clipid}")
        print(f"Opacity:        {self.opac*100:.1f}%")
        print(f"Opacity Type:   {self.opactype}")
        print(f"Enabled:        {self.enab}")
        print(f"Projection:     {self.projection}")
        print(f"UVname:         {self.uvname}")
        print(f"Channel:        {self.channel}")
        print(f"Type:           {self.type}")
        print(f"Function:       {self.func}")
        print(f"Image:          {self.image}")
        print()


def read_lwostring(raw_name):
    """Parse a zero-padded string."""

    i = raw_name.find(b"\0")
    if i < 0:
        raise ValueError("Unterminated LightWave string")
    name_len = i + 1
    if name_len % 2 == 1:  # Test for oddness.
        name_len += 1

    if i > 0:
        # Older versions of LightWave used the encoding of Windows. Some plugins
        # put non-text strings in the tags chunk.
        try:
            name = raw_name[0:i].decode("utf-8")
        except UnicodeDecodeError:
            name = raw_name[0:i].decode("cp1252", "replace")
    else:
        name = ""

    return name, name_len


def read_vx(pointdata):
    """Read a variable-length index."""
    if len(pointdata) < 2:
        raise ValueError("Truncated LightWave variable-length index")
    if pointdata[0] != 255:
        index = pointdata[0] * 256 + pointdata[1]
        size = 2
    else:
        if len(pointdata) < 4:
            raise ValueError("Truncated LightWave variable-length index")
        index = pointdata[1] * 65536 + pointdata[2] * 256 + pointdata[3]
        size = 4

    return index, size


def read_tags(tag_bytes, lwo):
    """Read the object's Tags chunk."""
    offset = 0
    chunk_len = len(tag_bytes)

    while offset < chunk_len:
        tag, tag_len = read_lwostring(tag_bytes[offset:])
        offset += tag_len
        lwo.tags.append(tag)


def read_layr(layr_bytes, object_layers, load_hidden):
    """Read the object's layer data."""
    new_layr = _obj_layer()
    new_layr.index, flags = struct.unpack(">HH", layr_bytes[0:4])

    if flags & 1 and not load_hidden:
        return False

    print("Reading Object Layer")
    offset = 4
    pivot = struct.unpack(">fff", layr_bytes[offset : offset + 12])
    # Swap Y and Z to match Blender's pitch.
    new_layr.pivot = [pivot[0], pivot[2], pivot[1]]
    offset += 12
    layr_name, name_len = read_lwostring(layr_bytes[offset:])
    offset += name_len

    if layr_name:
        new_layr.name = layr_name
    else:
        new_layr.name = "Layer %d" % (new_layr.index + 1)

    if len(layr_bytes) >= offset + 2:
        (new_layr.parent_index,) = struct.unpack(">h", layr_bytes[offset : offset + 2])

    object_layers.append(new_layr)
    return True


def read_layr_5(layr_bytes, object_layers, load_hidden):
    """Read the object's layer data."""
    new_layr = _obj_layer()
    # The number is that of the layer's button in Modeler. The flag is set for the
    # layers that were in the foreground when the file was saved, not for hidden
    # ones as in a LWO2 file.
    new_layr.index, flags = struct.unpack(">HH", layr_bytes[0:4])
    new_layr.hidden = not flags & 1 and not load_hidden

    print("Reading Object Layer")
    offset = 4
    layr_name, name_len = read_lwostring(layr_bytes[offset:])
    offset += name_len

    if name_len > 2 and layr_name != "noname":
        new_layr.name = layr_name
    else:
        # new_layr.name = f"Layer {new_layr.index}"
        new_layr.name = "Layer {}".format(new_layr.index)

    object_layers.append(new_layr)


def read_pnts(pnt_bytes, object_layers):
    """Read the layer's points."""
    print(f"\tReading Layer ({object_layers[-1].name }) Points")
    offset = 0
    chunk_len = len(pnt_bytes)

    while offset < chunk_len:
        pnts = struct.unpack(">fff", pnt_bytes[offset : offset + 12])
        offset += 12
        # Re-order the points so that the mesh has the right pitch,
        # the pivot already has the correct order.
        pnts = [
            pnts[0] - object_layers[-1].pivot[0],
            pnts[2] - object_layers[-1].pivot[1],
            pnts[1] - object_layers[-1].pivot[2],
        ]
        object_layers[-1].pnts.append(pnts)


def read_weightmap(weight_bytes, object_layers):
    """Read a weight map's values."""
    chunk_len = len(weight_bytes)
    offset = 2
    name, name_len = read_lwostring(weight_bytes[offset:])
    offset += name_len
    weights = []

    while offset < chunk_len:
        pnt_id, pnt_id_len = read_vx(weight_bytes[offset : offset + 4])
        offset += pnt_id_len
        (value,) = struct.unpack(">f", weight_bytes[offset : offset + 4])
        offset += 4
        weights.append([pnt_id, value])

    object_layers[-1].wmaps[name] = weights


def read_morph(morph_bytes, object_layers, is_abs):
    """Read an endomorph's relative or absolute displacement values."""
    chunk_len = len(morph_bytes)
    offset = 2
    name, name_len = read_lwostring(morph_bytes[offset:])
    offset += name_len
    deltas = []

    while offset < chunk_len:
        pnt_id, pnt_id_len = read_vx(morph_bytes[offset : offset + 4])
        offset += pnt_id_len
        pos = struct.unpack(">fff", morph_bytes[offset : offset + 12])
        offset += 12
        pnt = object_layers[-1].pnts[pnt_id]

        if is_abs:
            pivot = object_layers[-1].pivot
            deltas.append(
                [pnt_id, pos[0] - pivot[0], pos[2] - pivot[1], pos[1] - pivot[2]]
            )
        else:
            # Swap the Y and Z to match Blender's pitch.
            deltas.append([pnt_id, pnt[0] + pos[0], pnt[1] + pos[2], pnt[2] + pos[1]])

        object_layers[-1].morphs[name] = deltas


def read_colmap(col_bytes, object_layers):
    """Read the RGB or RGBA color map."""
    chunk_len = len(col_bytes)
    (dia,) = struct.unpack(">H", col_bytes[0:2])
    offset = 2
    name, name_len = read_lwostring(col_bytes[offset:])
    offset += name_len
    colors = {}

    if dia == 3:
        while offset < chunk_len:
            pnt_id, pnt_id_len = read_vx(col_bytes[offset : offset + 4])
            offset += pnt_id_len
            col = struct.unpack(">fff", col_bytes[offset : offset + 12])
            offset += 12
            colors[pnt_id] = (col[0], col[1], col[2])
    elif dia == 4:
        while offset < chunk_len:
            pnt_id, pnt_id_len = read_vx(col_bytes[offset : offset + 4])
            offset += pnt_id_len
            col = struct.unpack(">ffff", col_bytes[offset : offset + 16])
            offset += 16
            colors[pnt_id] = col

    if name in object_layers[-1].colmaps:
        if "PointMap" in object_layers[-1].colmaps[name]:
            object_layers[-1].colmaps[name]["PointMap"].update(colors)
        else:
            object_layers[-1].colmaps[name]["PointMap"] = colors
    else:
        object_layers[-1].colmaps[name] = dict(PointMap=colors)


def read_point_set(set_bytes, layer):
    """Read a selection set, a map that has points and no values."""
    name, name_len = read_lwostring(set_bytes[2:])
    offset = 2 + name_len
    points = layer.point_sets.setdefault(name, [])
    while offset < len(set_bytes):
        point, size = read_vx(set_bytes[offset : offset + 4])
        offset += size
        points.append(point)


def read_normmap(norm_bytes, object_layers):
    """Read vertex normal maps."""
    chunk_len = len(norm_bytes)
    offset = 2
    name, name_len = read_lwostring(norm_bytes[offset:])
    offset += name_len
    vnorms = {}

    while offset < chunk_len:
        pnt_id, pnt_id_len = read_vx(norm_bytes[offset : offset + 4])
        offset += pnt_id_len
        norm = struct.unpack(">fff", norm_bytes[offset : offset + 12])
        offset += 12
        vnorms[pnt_id] = [norm[0], norm[2], norm[1]]

    object_layers[-1].vnorms = vnorms


def read_color_vmad(col_bytes, object_layers, last_pols_count):
    """Read the Discontinuous (per-polygon) RGB values."""
    chunk_len = len(col_bytes)
    (dia,) = struct.unpack(">H", col_bytes[0:2])
    offset = 2
    name, name_len = read_lwostring(col_bytes[offset:])
    offset += name_len
    colors = {}
    abs_pid = len(object_layers[-1].pols) - last_pols_count

    if dia == 3:
        while offset < chunk_len:
            pnt_id, pnt_id_len = read_vx(col_bytes[offset : offset + 4])
            offset += pnt_id_len
            pol_id, pol_id_len = read_vx(col_bytes[offset : offset + 4])
            offset += pol_id_len

            # The PolyID in a VMAD can be relative, this offsets it.
            pol_id += abs_pid
            col = struct.unpack(">fff", col_bytes[offset : offset + 12])
            offset += 12
            if pol_id in colors:
                colors[pol_id][pnt_id] = (col[0], col[1], col[2])
            else:
                colors[pol_id] = dict({pnt_id: (col[0], col[1], col[2])})
    elif dia == 4:
        while offset < chunk_len:
            pnt_id, pnt_id_len = read_vx(col_bytes[offset : offset + 4])
            offset += pnt_id_len
            pol_id, pol_id_len = read_vx(col_bytes[offset : offset + 4])
            offset += pol_id_len

            pol_id += abs_pid
            col = struct.unpack(">ffff", col_bytes[offset : offset + 16])
            offset += 16
            if pol_id in colors:
                colors[pol_id][pnt_id] = col
            else:
                colors[pol_id] = dict({pnt_id: col})

    if name in object_layers[-1].colmaps:
        if "FaceMap" in object_layers[-1].colmaps[name]:
            object_layers[-1].colmaps[name]["FaceMap"].update(colors)
        else:
            object_layers[-1].colmaps[name]["FaceMap"] = colors
    else:
        object_layers[-1].colmaps[name] = dict(FaceMap=colors)


def read_uvmap(uv_bytes, object_layers):
    """Read the simple UV coord values."""
    chunk_len = len(uv_bytes)
    offset = 2
    name, name_len = read_lwostring(uv_bytes[offset:])
    offset += name_len
    uv_coords = {}

    while offset < chunk_len:
        pnt_id, pnt_id_len = read_vx(uv_bytes[offset : offset + 4])
        offset += pnt_id_len
        pos = struct.unpack(">ff", uv_bytes[offset : offset + 8])
        offset += 8
        uv_coords[pnt_id] = (pos[0], pos[1])

    if name in object_layers[-1].uvmaps_vmap:
        if "PointMap" in object_layers[-1].uvmaps_vmap[name]:
            object_layers[-1].uvmaps_vmap[name]["PointMap"].update(uv_coords)
        else:
            object_layers[-1].uvmaps_vmap[name]["PointMap"] = uv_coords
    else:
        object_layers[-1].uvmaps_vmap[name] = dict(PointMap=uv_coords)


def read_uv_vmad(uv_bytes, object_layers, last_pols_count):
    """Read the Discontinuous (per-polygon) uv values."""
    chunk_len = len(uv_bytes)
    offset = 2
    name, name_len = read_lwostring(uv_bytes[offset:])
    offset += name_len
    uv_coords = {}
    abs_pid = len(object_layers[-1].pols) - last_pols_count

    while offset < chunk_len:
        pnt_id, pnt_id_len = read_vx(uv_bytes[offset : offset + 4])
        offset += pnt_id_len
        pol_id, pol_id_len = read_vx(uv_bytes[offset : offset + 4])
        offset += pol_id_len

        pol_id += abs_pid
        pos = struct.unpack(">ff", uv_bytes[offset : offset + 8])
        offset += 8
        if pol_id in uv_coords:
            uv_coords[pol_id][pnt_id] = (pos[0], pos[1])
        else:
            uv_coords[pol_id] = dict({pnt_id: (pos[0], pos[1])})

    if name in object_layers[-1].uvmaps_vmad:
        if "FaceMap" in object_layers[-1].uvmaps_vmad[name]:
            object_layers[-1].uvmaps_vmad[name]["FaceMap"].update(uv_coords)
        else:
            object_layers[-1].uvmaps_vmad[name]["FaceMap"] = uv_coords
    else:
        object_layers[-1].uvmaps_vmad[name] = dict(FaceMap=uv_coords)


def read_weight_vmad(ew_bytes, object_layers, last_pols_count):
    """Read the VMAD Weight values."""
    chunk_len = len(ew_bytes)
    offset = 2
    name, name_len = read_lwostring(ew_bytes[offset:])
    if name != "Edge Weight":
        return  # We just want the Catmull-Clark edge weights

    offset += name_len
    # Some info: LW stores a face's points in a clock-wize order (with the
    # normal pointing at you). This gives edges a 'direction' which is used
    # when it comes to storing CC edge weight values. The weight is given
    # to the point preceding the edge that the weight belongs to.
    abs_pid = len(object_layers[-1].pols) - last_pols_count
    while offset < chunk_len:
        pnt_id, pnt_id_len = read_vx(ew_bytes[offset : offset + 4])
        offset += pnt_id_len
        pol_id, pol_id_len = read_vx(ew_bytes[offset : offset + 4])
        offset += pol_id_len
        (weight,) = struct.unpack(">f", ew_bytes[offset : offset + 4])
        offset += 4

        face_pnts = object_layers[-1].pols[pol_id + abs_pid]
        if pnt_id not in face_pnts:
            continue

        # read_pols reverses the points, so the next one is before this one.
        second_pnt = face_pnts[face_pnts.index(pnt_id) - 1]

        object_layers[-1].edge_weights["{0} {1}".format(second_pnt, pnt_id)] = weight


def read_normal_vmad(norm_bytes, object_layers, last_pols_count):
    """Read the VMAD Split Vertex Normals"""
    chunk_len = len(norm_bytes)
    offset = 2
    name, name_len = read_lwostring(norm_bytes[offset:])
    lnorms = object_layers[-1].lnorms
    offset += name_len
    abs_pid = len(object_layers[-1].pols) - last_pols_count

    while offset < chunk_len:
        pnt_id, pnt_id_len = read_vx(norm_bytes[offset : offset + 4])
        offset += pnt_id_len
        pol_id, pol_id_len = read_vx(norm_bytes[offset : offset + 4])
        offset += pol_id_len
        norm = struct.unpack(">fff", norm_bytes[offset : offset + 12])
        offset += 12
        lnorms.setdefault(pol_id + abs_pid, []).append(
            [pnt_id, norm[0], norm[2], norm[1]]
        )


# The flags of a curve, in the number of its points. The first or last point only
# bends the curve, which doesn't reach it.
_CURVE_CONTROLS = (0x0400, 0x0800)


def _add_curve(layer, points, bends_start, bends_end):
    layer.curves.append(points[bool(bends_start) : len(points) - bool(bends_end)])


def read_curves(curve_bytes, layer):
    """Read the curves of an LWO2 file."""
    offset = 0
    while offset < len(curve_bytes):
        (count,) = struct.unpack(">H", curve_bytes[offset : offset + 2])
        offset += 2
        points = []
        for _ in range(count & 0x03FF):
            point, size = read_vx(curve_bytes[offset : offset + 4])
            offset += size
            points.append(point)
        _add_curve(layer, points, *(count & control for control in _CURVE_CONTROLS))


def read_curves_5(curve_bytes, layer):
    """Read the curves of an LWOB file. Their surface isn't visible."""
    offset = 0
    while offset < len(curve_bytes):
        (count,) = struct.unpack(">H", curve_bytes[offset : offset + 2])
        end = offset + 2 + 2 * count
        points = list(struct.unpack(f">{count}H", curve_bytes[offset + 2 : end]))
        _, flags = struct.unpack(">hH", curve_bytes[end : end + 4])
        offset = end + 4
        _add_curve(layer, points, flags & 1, flags & 2)


def read_pols(pol_bytes, object_layers):
    """Read the layer's polygons, each one is just a list of point indexes."""
    print(f"\tReading Layer ({object_layers[-1].name}) Polygons")
    offset = 0
    pols_count = len(pol_bytes)
    old_pols_count = len(object_layers[-1].pols)

    while offset < pols_count:
        (pnts_count,) = struct.unpack(">H", pol_bytes[offset : offset + 2])
        pnts_count &= 0x03FF
        offset += 2
        all_face_pnts = []
        for j in range(pnts_count):
            face_pnt, data_size = read_vx(pol_bytes[offset : offset + 4])
            offset += data_size
            all_face_pnts.append(face_pnt)
        all_face_pnts.reverse()  # correct normals

        object_layers[-1].pols.append(all_face_pnts)

    return len(object_layers[-1].pols) - old_pols_count


def read_pols_5(pol_bytes, object_layers):
    """
    Read the polygons, each one is just a list of point indexes.
    But it also includes the surface index.
    """
    layer = object_layers[-1]
    print(f"\tReading Layer ({layer.name}) Polygons")
    offset = 0
    chunk_len = len(pol_bytes)
    old_pols_count = len(layer.pols)

    while offset < chunk_len:
        (pnts_count,) = struct.unpack(">H", pol_bytes[offset : offset + 2])
        offset += 2
        end = offset + 2 * pnts_count
        points = list(struct.unpack(f">{pnts_count}H", pol_bytes[offset:end]))
        points.reverse()
        (sid,) = struct.unpack(">h", pol_bytes[end : end + 2])
        offset = end + 2

        # Surfaces are numbered from 1.
        if sid != 0:
            layer.surf_tags.setdefault(abs(sid) - 1, []).append(len(layer.pols))
        layer.pols.append(points)
        if sid < 0:
            # The number of detail polygons, which follow like any other polygon.
            offset += 2

    return len(layer.pols) - old_pols_count


def read_bones(bone_bytes, lwo):
    """Read the layer's skelegons."""
    # print(f"\tReading Layer ({object_layers[-1].name}) Bones")
    offset = 0
    bones_count = len(bone_bytes)

    while offset < bones_count:
        (pnts_count,) = struct.unpack(">H", bone_bytes[offset : offset + 2])
        pnts_count &= 0x03FF
        offset += 2
        all_bone_pnts = []
        for j in range(pnts_count):
            bone_pnt, data_size = read_vx(bone_bytes[offset : offset + 4])
            offset += data_size
            all_bone_pnts.append(bone_pnt)

        lwo.layers[-1].bones.append(all_bone_pnts)


def read_bone_tags(tag_bytes, lwo, type):
    """Read the bone name or roll tags."""
    offset = 0
    chunk_len = len(tag_bytes)

    if type == "BONE":
        bone_dict = lwo.layers[-1].bone_names
    elif type == "BNUP":
        bone_dict = lwo.layers[-1].bone_rolls
    else:
        return

    while offset < chunk_len:
        pid, pid_len = read_vx(tag_bytes[offset : offset + 4])
        offset += pid_len
        (tid,) = struct.unpack(">H", tag_bytes[offset : offset + 2])
        offset += 2
        bone_dict[pid] = lwo.tags[tid]


def _iter_polygon_tags(tag_bytes, layer, last_pols_count):
    """Yield the polygons of a PTAG chunk, each with the index of its tag."""
    # The numbers start at the last polygons that were read.
    first = len(layer.pols) - last_pols_count
    offset = 0
    while offset < len(tag_bytes):
        polygon, size = read_vx(tag_bytes[offset : offset + 4])
        offset += size
        (tag,) = struct.unpack(">H", tag_bytes[offset : offset + 2])
        offset += 2
        yield first + polygon, tag


def read_surf_tags(tag_bytes, object_layers, last_pols_count):
    """Read which polygons have each surface."""
    layer = object_layers[-1]
    print(f"\tReading Layer ({layer.name}) Surface Assignments")
    for polygon, tag in _iter_polygon_tags(tag_bytes, layer, last_pols_count):
        layer.surf_tags.setdefault(tag, []).append(polygon)


def read_part_tags(tag_bytes, layer, last_pols_count):
    """Read which polygons are in each part."""
    for polygon, tag in _iter_polygon_tags(tag_bytes, layer, last_pols_count):
        layer.parts.setdefault(tag, []).append(polygon)


def read_smoothing_tags(tag_bytes, layer, last_pols_count):
    """Read the smoothing group of each polygon."""
    layer.smoothing_groups.update(_iter_polygon_tags(tag_bytes, layer, last_pols_count))


def read_clip(clip_bytes, lwo):
    """Read the path of the image of an LWO2 clip.

    Of an image sequence this is the first image.
    """
    if len(clip_bytes) < 4:
        raise ValueError("Truncated LWO2 CLIP chunk")

    (index,) = struct.unpack(">L", clip_bytes[:4])
    for name, data in _iter_lwo2_blocks(clip_bytes[4:]):
        path = None
        if name in (b"STIL", b"ANIM"):
            path, _ = read_lwostring(data)
        elif name == b"STCC":  # A still with colors that change
            path, _ = read_lwostring(data[4:])
        elif name == b"ISEQ":
            digits, _, _, _, start, _ = struct.unpack(">BBhHhh", data[:10])
            prefix, size = read_lwostring(data[10:])
            suffix, _ = read_lwostring(data[10 + size :])
            path = f"{prefix}{start:0{digits}d}{suffix}"
        elif name == b"XREF":  # A copy of another clip
            path = lwo.clips.get(struct.unpack(">L", data[:4])[0])
        if path is not None:
            lwo.clips[index] = path
            return


def _iter_lwo3_blocks(data):
    """Yield 32-bit LWO3 blocks from a form body."""
    offset = 0
    while offset + 8 <= len(data):
        block_name = data[offset : offset + 4]
        block_len = struct.unpack(">L", data[offset + 4 : offset + 8])[0]
        data_start = offset + 8
        data_end = data_start + block_len
        if data_end > len(data):
            raise ValueError(f"Truncated LWO3 block {block_name!r}")
        yield block_name, data[data_start:data_end]
        offset = data_end + (block_len & 1)

    if offset != len(data):
        raise ValueError("Trailing bytes in LWO3 form")


def _find_lwo3_blocks(data, block_name):
    """Find validated blocks in nested LWO3 form data."""
    offset = 0
    while True:
        offset = data.find(block_name, offset)
        if offset < 0:
            return
        if offset + 8 <= len(data):
            block_len = struct.unpack(">L", data[offset + 4 : offset + 8])[0]
            data_start = offset + 8
            data_end = data_start + block_len
            if data_end <= len(data):
                yield data[data_start:data_end]
        offset += 4


def _find_lwo3_forms(data, form_type):
    for form_data in _find_lwo3_blocks(data, b"FORM"):
        if len(form_data) >= 4 and form_data[:4] == form_type:
            yield form_data[4:]


def _read_lwo3_value(value_form):
    blocks = list(_iter_lwo3_blocks(value_form))
    if not blocks:
        return None

    value_type, value_type_len = read_lwostring(blocks[0][1])
    inline_value = blocks[0][1][value_type_len:]

    if value_type == "double":
        if len(inline_value) < 8:
            return None
        return struct.unpack(">d", inline_value[:8])[0]
    if value_type == "int":
        if len(inline_value) < 4:
            return None
        return struct.unpack(">L", inline_value[:4])[0]
    if value_type not in {"vparam", "vparam3"}:
        return None

    for block_name, block_data in blocks[1:]:
        if block_name != b"FORM" or len(block_data) < 4 or block_data[:4] != b"VALU":
            continue
        inner_blocks = list(_iter_lwo3_blocks(block_data[4:]))
        if not inner_blocks or len(inner_blocks[0][1]) < 4:
            return None
        payload = inner_blocks[0][1]
        count = struct.unpack(">L", payload[:4])[0]
        if count == 0 or count > 16 or len(payload) < 4 + count * 8:
            return None
        values = struct.unpack(f">{count}d", payload[4 : 4 + count * 8])
        return values[0] if count == 1 else values

    return None


def _read_lwo3_entry(entry_data):
    name = None
    value = None

    for block_name, block_data in _iter_lwo3_blocks(entry_data):
        if block_name == b"NAME":
            name, _ = read_lwostring(block_data)
        elif block_name == b"FORM" and len(block_data) >= 4 and block_data[:4] == b"VALU":
            value = _read_lwo3_value(block_data[4:])

    return name, value


_TEXTURE_PLACEMENT = {b"CNTR": "center", b"SIZE": "size", b"ROTA": "rotation"}


def _read_lwo3_layer_blocks(data):
    """Return the blocks of a texture layer by name.

    A form counts as the unnamed block in it, that has its value.
    """
    blocks = {}
    for name, block_data in _iter_lwo3_blocks(data):
        if name == b"FORM":
            name, form_data = block_data[:4], block_data[4:]
            if name not in {b"IMAP", b"PROC", b"GRAD", b"SHDR", b"TMAP"}:
                form_data = dict(_iter_lwo3_blocks(form_data)).get(b"    ", b"")
            block_data = form_data
        blocks[name] = block_data
    return blocks


def _read_wraps(data):
    """Return how an image is wrapped, one that isn't known is repeated."""
    (width,) = struct.unpack(">H", data[:2])
    (height,) = struct.unpack(">H", data[2:4]) if len(data) >= 4 else (width,)
    return tuple(wrap if wrap in range(4) else 1 for wrap in (width, height))


def _read_texture_value(data):
    """Return the color of a procedural texture, which can also be one value."""
    if len(data) >= 12:
        return struct.unpack(">fff", data[:12])
    return struct.unpack(">f", data[:4]) * 3 if len(data) >= 4 else (0.0, 0.0, 0.0)


# How the colors of a gradient change
SPAN_LINEAR, SPAN_SPLINE, SPAN_STEP = _SPANS = range(3)
_GRADIENT_BLOCKS = {b"PNAM", b"INAM", b"VMAP", b"GREN", b"FKEY", b"IKEY"}


def _read_gradient(blocks):
    """Return a gradient. The blocks are by name, and any can be missing."""
    gradient = _gradient()
    gradient.parameter, _ = read_lwostring(blocks.get(b"PNAM", b"\0"))
    gradient.item, _ = read_lwostring(blocks.get(b"INAM", b"\0"))
    if not gradient.item:
        gradient.item, _ = read_lwostring(blocks.get(b"VMAP", b"\0"))
    if len(blocks.get(b"GREN", b"")) >= 4:
        (gradient.end,) = struct.unpack(">f", blocks[b"GREN"][:4])

    data = blocks.get(b"FKEY", b"")
    keys = list(struct.iter_unpack(">5f", data[: len(data) // 20 * 20]))
    data = blocks.get(b"IKEY", b"")
    spans = [span for (span,) in struct.iter_unpack(">H", data[: len(data) // 2 * 2])]
    spans += [SPAN_LINEAR] * (len(keys) - len(spans))
    pairs = sorted(zip(keys, spans), key=lambda pair: pair[0][0])
    gradient.keys = [(key[0], key[1:]) for key, _ in pairs]
    gradient.spans = [span if span in _SPANS else SPAN_LINEAR for _, span in pairs]
    return gradient


def _read_lwo3_texture(layer_data, channel):
    """Read one texture layer, a BLOK. Return None if it has no image."""
    blocks = _read_lwo3_layer_blocks(layer_data)
    kind = next((k for k in (b"IMAP", b"PROC", b"GRAD", b"SHDR") if k in blocks), None)
    if kind is None:
        return None

    texture = _surf_texture()
    texture.type = kind.decode("ascii")
    texture.channel = channel
    if kind == b"IMAP":
        texture.clipid, _ = read_vx(blocks.get(b"IMAG", b"\0\0"))
        if texture.clipid == 0:
            return None
    if blocks.get(b"FUNC"):
        texture.func, name_len = read_lwostring(blocks[b"FUNC"])
        texture.parameters = blocks[b"FUNC"][name_len:]
    if kind == b"GRAD":
        texture.gradient = _read_gradient(blocks)
    texture.value = _read_texture_value(blocks.get(b"VALU", b""))
    if len(blocks.get(b"TAMP", b"")) >= 4:
        (texture.amplitude,) = struct.unpack(">f", blocks[b"TAMP"][:4])

    header = _read_lwo3_layer_blocks(blocks[kind])
    texture.ordinal = header.get(b"    ", b"").split(b"\0")[0]
    if len(header.get(b"OPAC", b"")) >= 6:
        texture.opactype, texture.opac = struct.unpack(">Hf", header[b"OPAC"][:6])
    if len(header.get(b"ENAB", b"")) >= 2:
        texture.enab = bool(struct.unpack(">H", header[b"ENAB"][:2])[0])
    if len(header.get(b"NEGA", b"")) >= 2:
        texture.nega = bool(struct.unpack(">H", header[b"NEGA"][:2])[0])

    for name, attribute in {
        b"PROJ": "projection",
        b"AXIS": "axis",
    }.items():
        if len(blocks.get(name, b"")) >= 2:
            setattr(texture, attribute, struct.unpack(">H", blocks[name][:2])[0])
    if len(blocks.get(b"WRAP", b"")) >= 2:
        texture.wrap = _read_wraps(blocks[b"WRAP"])
    if b"VMAP" in blocks:
        texture.uvname, _ = read_lwostring(blocks[b"VMAP"])

    texture.repeat = tuple(
        struct.unpack(">f", blocks[name][:4])[0] or 1.0
        if len(blocks.get(name, b"")) >= 4
        else 1.0
        for name in (b"WRPW", b"WRPH")
    )
    placement = _read_lwo3_layer_blocks(blocks.get(b"TMAP", b""))
    for name, attribute in _TEXTURE_PLACEMENT.items():
        if len(placement.get(name, b"")) >= 12:
            setattr(texture, attribute, struct.unpack(">fff", placement[name][:12]))
    return texture


def read_clip_3(clip_bytes, lwo):
    """Read an LWO3 CLIP form."""
    c_id = None
    image_path = None

    for block_name, block_data in _iter_lwo3_blocks(clip_bytes):
        if block_name == b"    " and len(block_data) >= 4 and c_id is None:
            c_id = struct.unpack(">L", block_data[:4])[0]
        elif block_name == b"FORM" and len(block_data) >= 4 and block_data[:4] == b"STIL":
            for still_name, still_data in _iter_lwo3_blocks(block_data[4:]):
                if still_name == b"    ":
                    image_path, _ = read_lwostring(still_data)
                    break

    if c_id is None:
        raise ValueError("Malformed LWO3 CLIP form")
    if image_path is None:
        print(f"WARNING: clip {c_id} has no still image")
        return
    lwo.clips[c_id] = image_path


def read_surf_3(surf_bytes, lwo):
    """Read LWO3 nodal and legacy surface values."""
    if len(surf_bytes) < 8:
        raise ValueError("Truncated LWO3 SURF form")

    offset = 8
    surf = _obj_surf()
    surf.name, name_len = read_lwostring(surf_bytes[offset:])
    offset += name_len
    surf.source_name, source_len = read_lwostring(surf_bytes[offset:])
    offset += source_len
    surface_data = surf_bytes[offset:]

    scalar_chunks = {
        b"DIFF": "diff",
        b"LUMI": "lumi",
        b"SPEC": "spec",
        b"REFL": "refl",
        b"RBLR": "rblr",
        b"TRAN": "tran",
        b"RIND": "rind",
        b"TBLR": "tblr",
        b"TRNL": "trnl",
        b"GLOS": "glos",
        b"SHRP": "shrp",
        b"BUMP": "bump",
    }
    color_chunks = list(_find_lwo3_blocks(surface_data, b"COLR"))
    if color_chunks and len(color_chunks[-1]) >= 12:
        surf.colr = list(struct.unpack(">fff", color_chunks[-1][:12]))
    for chunk_name, attribute in scalar_chunks.items():
        chunks = list(_find_lwo3_blocks(surface_data, chunk_name))
        if chunks and len(chunks[-1]) >= 4:
            setattr(surf, attribute, struct.unpack(">f", chunks[-1][:4])[0])

    smoothing_chunks = list(_find_lwo3_blocks(surface_data, b"SMAN"))
    if smoothing_chunks and len(smoothing_chunks[-1]) >= 4:
        smoothing_angle = struct.unpack(">f", smoothing_chunks[-1][:4])[0]
        surf.angle = smoothing_angle
        surf.smooth = smoothing_angle > 0.0

    side_chunks = list(_find_lwo3_blocks(surface_data, b"SIDE"))
    if side_chunks and len(side_chunks[-1]) >= 2:
        surf.double_sided = struct.unpack(">H", side_chunks[-1][:2])[0] == 3

    entry_properties = {
        "Color": "colr",
        "Diffuse": "diff",
        "Luminosity": "lumi",
        "Specular": "spec",
        "Glossiness": "glos",
        "Roughness": "rough",
        "Reflection": "refl",
        "Metallic": "metal",
        "Transparency": "tran",
        "Refraction Index": "rind",
        "Refraction Blur": "tblr",
        "Translucency": "trnl",
        "Diffuse Sharpness": "shrp",
        "Bump Height": "bump",
    }
    texture_channels = {
        "Color": "COLR",
        "Diffuse": "DIFF",
        "Luminosity": "LUMI",
        "Specular": "SPEC",
        "Glossiness": "GLOS",
        "Reflection": "REFL",
        "Transparency": "TRAN",
        "Bump": "BUMP",
    }

    for entry_data in _find_lwo3_forms(surface_data, b"ENTR"):
        entry_name, value = _read_lwo3_entry(entry_data)
        attribute = entry_properties.get(entry_name)
        if attribute is not None and value is not None:
            if attribute == "colr":
                if isinstance(value, tuple) and len(value) >= 3:
                    surf.colr = list(value[:3])
            elif not isinstance(value, tuple):
                setattr(surf, attribute, value)

        channel = texture_channels.get(entry_name)
        if channel is not None:
            for layer_data in _find_lwo3_forms(entry_data, b"BLOK"):
                texture = _read_lwo3_texture(layer_data, channel)
                if texture is not None:
                    surf.textures.setdefault(channel, []).append(texture)

    lwo.surfs[surf.name] = surf


def _iter_lwo2_blocks(data):
    """Yield the blocks of a chunk, which have 16-bit lengths."""
    offset = 0
    while offset + 6 <= len(data):
        block_name, block_len = struct.unpack(">4sH", data[offset : offset + 6])
        offset += 6
        yield block_name, data[offset : offset + block_len]
        offset += block_len + (block_len & 1)


def read_texture(block_data):
    """Read one texture layer, a BLOK of an LWO2 surface."""
    texture = _surf_texture()
    blocks = _iter_lwo2_blocks(block_data)
    block_type, header = next(blocks, (b"", b""))
    if block_type not in {b"IMAP", b"PROC", b"SHDR", b"GRAD"}:
        print(f"Unimplemented texture type: {block_type}")
        return None

    texture.type = block_type.decode("ascii")
    # The header starts with a string of any length.
    _, ordinal_len = read_lwostring(header)
    texture.ordinal = header[: header.find(b"\0")]
    for name, data in _iter_lwo2_blocks(header[ordinal_len:]):
        if name == b"CHAN":
            texture.channel = data[:4].decode("ascii", "replace")
        elif name == b"OPAC":
            texture.opactype, texture.opac = struct.unpack(">Hf", data[:6])
        elif name == b"ENAB":
            texture.enab = bool(struct.unpack(">H", data[:2])[0])
        elif name == b"NEGA":
            texture.nega = bool(struct.unpack(">H", data[:2])[0])

    repeat = [1.0, 1.0]
    gradient_blocks = {}
    for name, data in blocks:
        if name in _GRADIENT_BLOCKS:
            gradient_blocks[name] = data
        if name == b"IMAG":
            texture.clipid, _ = read_vx(data)
        elif name == b"PROJ":
            (texture.projection,) = struct.unpack(">H", data[:2])
        elif name == b"AXIS":
            (texture.axis,) = struct.unpack(">H", data[:2])
        elif name == b"VMAP":
            texture.uvname, _ = read_lwostring(data)
        elif name == b"FUNC":  # This is the procedural
            texture.func, name_len = read_lwostring(data)
            texture.parameters = data[name_len:]
        elif name == b"VALU":
            texture.value = _read_texture_value(data)
        elif name == b"TAMP":
            (texture.amplitude,) = struct.unpack(">f", data[:4])
        elif name == b"WRAP":
            texture.wrap = _read_wraps(data)
        elif name == b"WRPW":
            repeat[0] = struct.unpack(">f", data[:4])[0] or 1.0
        elif name == b"WRPH":
            repeat[1] = struct.unpack(">f", data[:4])[0] or 1.0
        elif name == b"NEGA":
            texture.nega = bool(struct.unpack(">H", data[:2])[0])
        elif name == b"TMAP":
            for place_name, place_data in _iter_lwo2_blocks(data):
                attribute = _TEXTURE_PLACEMENT.get(place_name)
                if attribute is not None:
                    setattr(texture, attribute, struct.unpack(">fff", place_data[:12]))
    texture.repeat = tuple(repeat)
    if texture.type == "GRAD":
        texture.gradient = _read_gradient(gradient_blocks)
    return texture


# The blocks of an LWO2 surface that have one value
_LWO2_VALUES = {
    b"DIFF": "diff",
    b"LUMI": "lumi",
    b"SPEC": "spec",
    b"REFL": "refl",
    b"RBLR": "rblr",
    b"TRAN": "tran",
    b"RIND": "rind",
    b"TBLR": "tblr",
    b"TRNL": "trnl",
    b"GLOS": "glos",
    b"SHRP": "shrp",
    b"BUMP": "bump",
}
# The ones that nothing is done with
_LWO2_UNUSED = {
    *(b"VERS", b"NODS", b"GVAL", b"NVSK", b"CLRF", b"CLRH", b"ADTR", b"SIDE"),
    *(b"TROP", b"ALPH", b"BUF1", b"BUF2", b"BUF3", b"BUF4"),
}


def read_surf(surf_bytes, lwo):
    """Read the object's surface data."""
    if len(lwo.surfs) == 0:
        print("Reading Object Surfaces")

    surf = _obj_surf()
    name, name_len = read_lwostring(surf_bytes)
    if len(name) != 0:
        surf.name = name

    surf.source_name, source_len = read_lwostring(surf_bytes[name_len:])
    for name, data in _iter_lwo2_blocks(surf_bytes[name_len + source_len :]):
        # Don't bother with any envelopes for now, they come after the value.
        if name == b"COLR":
            surf.colr = struct.unpack(">fff", data[:12])
        elif name in _LWO2_VALUES:
            setattr(surf, _LWO2_VALUES[name], struct.unpack(">f", data[:4])[0])
        elif name == b"SMAN":
            (surf.angle,) = struct.unpack(">f", data[:4])
            surf.smooth = surf.angle > 0.0
        elif name == b"RFOP":
            (surf.refl_mode,) = struct.unpack(">H", data[:2])
        elif name == b"RIMG":
            surf.refl_clip, _ = read_vx(data)
        elif name == b"BLOK":
            texture = read_texture(data)
            if texture is not None:
                surf.textures.setdefault(texture.channel, []).append(texture)
        elif name not in _LWO2_UNUSED:
            print(f"Unimplemented SubBlock: {name}")

    lwo.surfs[surf.name] = surf


_LWOB_CHANNELS = {
    b"CTEX": "COLR",
    b"DTEX": "DIFF",
    b"STEX": "SPEC",
    b"RTEX": "REFL",
    b"TTEX": "TRAN",
    b"BTEX": "BUMP",
    b"LTEX": "LUMI",
}
_LWOB_PROJECTIONS = {
    "Planar Image Map": 0,
    "Cylindrical Image Map": 1,
    "Spherical Image Map": 2,
    "Cubic Image Map": 3,
}
_FRONT_PROJECTION = 4  # From the camera, so it isn't used.
# LWOB files have the wrap modes black, clamp, repeat and mirror. These are the
# numbers that LWO2 has for them.
_LWOB_WRAPS = {0: 0, 1: 3, 2: 1, 3: 2}
# Each value has an integer block and a float block, which is the exact one.
_LWOB_VALUES = {
    b"LUMI": (b"VLUM", "lumi"),
    b"DIFF": (b"VDIF", "diff"),
    b"SPEC": (b"VSPC", "spec"),
    b"REFL": (b"VRFL", "refl"),
    b"TRAN": (b"VTRN", "tran"),
}
_LWOB_FLOATS = tuple(name for name, _ in _LWOB_VALUES.values())
# Used if a surface is smooth but has no angle, 89.5 degrees.
_LWOB_ANGLE = math.radians(89.5)


def _read_lwob_texture_block(texture, name, data):
    """Read how a texture is placed. LWOB files have no UV maps."""
    if name == b"TFLG":
        (flags,) = struct.unpack(">H", data[:2])
        texture.axis = 0 if flags & 1 else 1 if flags & 2 else 2
        texture.nega = bool(flags & 16)
    elif name == b"TSIZ":
        texture.size = struct.unpack(">fff", data[:12])
    elif name == b"TCTR":
        texture.center = struct.unpack(">fff", data[:12])
    elif name == b"TOPC":
        (texture.opac,) = struct.unpack(">f", data[:4])
    elif name == b"TWRP":
        texture.wrap = tuple(_LWOB_WRAPS.get(wrap, 1) for wrap in _read_wraps(data))
    elif name == b"TCLR":
        texture.value = tuple(value / 255.0 for value in data[:3])
    elif name == b"TVAL":
        texture.value = (struct.unpack(">h", data[:2])[0] / 256.0,) * 3
    elif name == b"TAMP":
        (texture.amplitude,) = struct.unpack(">f", data[:4])
    elif name[:3] in (b"TFP", b"TSP"):  # TSP is an older name.
        name = b"TFP" + name[3:]
        (texture.parameters[name],) = struct.unpack(">f", data[:4])
        # An image uses these for how often it goes around the object.
        texture.repeat = tuple(
            texture.parameters.get(block) or 1.0 for block in (b"TFP0", b"TFP1")
        )
    elif name[:3] == b"TIP" or name == b"TFRQ":  # TFRQ is an older name.
        name = b"TIP0" if name == b"TFRQ" else name
        (texture.parameters[name],) = struct.unpack(">h", data[:2])
    else:
        return False
    return True


def _add_lwob_clip(lwo, path):
    """Give an image a clip as in an LWO2 file, and return its index."""
    index = len(lwo.clips) + 1
    lwo.clips[index] = path
    return index


def read_surf_5(surf_bytes, lwo):
    """Read a surface of an LWOB or LWLO file."""
    if len(lwo.surfs) == 0:
        print("Reading Object Surfaces 5")

    surf = _obj_surf()
    name, name_len = read_lwostring(surf_bytes)
    if len(name) != 0:
        surf.name = name
    surf.refl_mode = 3

    flags = angle = None
    values = {}
    texture = None
    masks = []
    for name, data in _iter_lwo2_blocks(surf_bytes[name_len:]):
        if name == b"COLR":
            surf.colr = [value / 255.0 for value in data[:3]]
        elif name == b"FLAG":
            (flags,) = struct.unpack(">H", data[:2])
        elif name in _LWOB_VALUES:
            values[name] = struct.unpack(">h", data[:2])[0] / 256.0  # Not 255
        elif name in _LWOB_FLOATS:
            (values[name],) = struct.unpack(">f", data[:4])
        elif name == b"RIND":
            (surf.rind,) = struct.unpack(">f", data[:4])
        elif name == b"GLOS":
            # The exponent of the highlight, from 16 (low) to 1024 (maximum). LWO2
            # has the same range from 0.2 to 0.8.
            (exponent,) = struct.unpack(">h", data[:2])
            surf.glos = max((math.log2(max(exponent, 1)) - 2.0) / 10.0, 0.0)
        elif name == b"SMAN":
            (angle,) = struct.unpack(">f", data[:4])
        elif name == b"RFLT":
            (surf.refl_mode,) = struct.unpack(">H", data[:2])
        elif name == b"RIMG":
            path, _ = read_lwostring(data)
            if path not in ("", "(none)"):
                surf.refl_clip = _add_lwob_clip(lwo, path)
        elif name in _LWOB_CHANNELS:
            texture = _surf_texture()
            texture.channel = _LWOB_CHANNELS[name]
            texture.func, _ = read_lwostring(data)
            texture.parameters = {}
            texture.projection = _LWOB_PROJECTIONS.get(texture.func, _FRONT_PROJECTION)
            if not texture.func.endswith("Image Map"):
                texture.type = "PROC"
                surf.textures.setdefault(texture.channel, []).append(texture)
        elif name == b"TIMG":
            path, _ = read_lwostring(data)
            if (
                texture is not None
                and texture.type == "IMAP"
                and path not in ("", "(none)")
            ):
                texture.clipid = _add_lwob_clip(lwo, path)
                surf.textures.setdefault(texture.channel, []).append(texture)
        elif name == b"TALP":
            path, _ = read_lwostring(data)
            if texture is not None and path not in ("", "(none)"):
                masks.append((texture, path))
        elif texture is None or not _read_lwob_texture_block(texture, name, data):
            if name not in (b"ALPH", b"EDGE", b"GLOW", b"TAAS"):
                print(f"Unimplemented SubBlock: {name}")

    # A value that isn't in the file is zero, also the diffuse one.
    for name, (float_name, attribute) in _LWOB_VALUES.items():
        default = 1.0 if name == b"LUMI" and flags and flags & 1 else 0.0
        value = values.get(float_name, values.get(name, default))
        setattr(surf, attribute, value)

    # The angle is in the file too if the surface isn't smooth.
    is_smooth = angle is not None if flags is None else bool(flags & 4)
    surf.angle = _LWOB_ANGLE if angle is None else angle
    surf.smooth = is_smooth and surf.angle > 0.0

    # The alpha image of a texture is a layer of its own in newer files.
    for texture, path in masks:
        layers = surf.textures.get(texture.channel, [])
        places = [index for index, layer in enumerate(layers) if layer is texture]
        if not places:
            continue  # The texture has no image.
        mask = copy.copy(texture)
        mask.type = "IMAP"
        mask.clipid = _add_lwob_clip(lwo, path)
        mask.opactype = 5
        mask.nega = False
        layers.insert(places[0] + 1, mask)

    lwo.surfs[surf.name] = surf


class lwoObject:
    def __init__(self, filename):
        self.name, self.ext = os.path.splitext(os.path.basename(filename))
        self.filename = os.path.abspath(filename)
        self.dirpath = os.path.dirname(self.filename)
        self.layers = []
        self.surfs = {}
        self.materials = {}
        self.tags = []
        self.clips = {}
        self.images = []

    def __eq__(self, x):
        __slots__ = (
            "layers",
            "surfs",
            "tags",
            "clips",
            "images",
        )
        for k in __slots__:
            a = getattr(self, k)
            b = getattr(x, k)
            if not a == b:
                #                 print(f"{k} mismatch:")
                #                 print(f"\t{a} != {b}")
                return False
        return True

    def read(self, ch):
        self.ch = ch

        with open(self.filename, "rb") as lwo_file:
            self.f = lwo_file
            try:
                header_data = self.f.read(12)
                if len(header_data) != 12:
                    raise lwoUnsupportedFileException(
                        f"Truncated LWO file header: {self.filename}"
                    )
                header, chunk_size, chunk_name = struct.unpack(">4s1L4s", header_data)
                if header != b"FORM":
                    raise lwoUnsupportedFileException(
                        f"Invalid LWO FORM header: {self.filename}"
                    )

                if chunk_name == b"LWO2":
                    self.read_lwo2()
                elif chunk_name == b"LWO3":
                    self.read_lwo2("LWO3")
                elif chunk_name == b"LWOB" or chunk_name == b"LWLO":
                    # LWOB and LWLO are the old format, LWLO is a layered object.
                    self.read_lwob()
                else:
                    raise lwoUnsupportedFileException(
                        f"Invalid LWO File Type {chunk_name!r}: {self.filename}"
                    )
            finally:
                del self.f

    def pprint(self):

        layers = []
        for x in self.layers:
            layers.append(x.dict)
        surfs = {}
        for x in self.surfs:
            surfs[x] = self.surfs[x].dict
        d = OrderedDict()
        d["layers"] = (layers,)
        d["surfs"] = (surfs,)
        d["tags"] = (self.tags,)
        d["clips"] = (self.clips,)
        d["images"] = (self.images,)
        pprint(d)

    def resolve_clips(self):
        """Look for the images, and return the stored paths of the missing ones."""
        finder = ImageFinder(self.filename, self.ch.search_paths, self.ch.recursive)
        missing = []
        for c_id, clip in self.clips.items():
            image_path = finder.find(clip)
            self.ch.images[c_id] = image_path
            if image_path is None:
                missing.append(clip)
            elif image_path not in self.images:
                self.images.append(image_path)
        return missing

    def validate_lwo(self):
        print(f"Validating LWO: {self.filename}")
        for surf_key in self.surfs:
            surf_data = self.surfs[surf_key]
            if surf_data.refl_mode in (2, 3):
                surf_data.refl_image = self.ch.images.get(surf_data.refl_clip)
            for textures_type in surf_data.textures.keys():
                for texture in surf_data.textures[textures_type]:
                    if texture.type != "IMAP":
                        continue  # Procedurals, gradients and shaders have no image.
                    ci = texture.clipid
                    if ci not in self.clips.keys():
                        # if ci not in self.ch.images.keys():
                        print(f"WARNING in material {surf_data.name}")
                        print(f"\tci={ci}, not present in self.clips.keys():")
                        self.ch.images[ci] = None
                    texture.image = self.ch.images[ci]

    def read_lwo2(self, format_name="LWO2"):
        """Read LWO2 geometry and LWO3's compatible geometry chunks."""
        self.handle_layer = True
        self.last_pols_count = 0
        # The maps and tags of polygons belong to the last ones before them, also
        # if those have a type that isn't read.
        self.last_pols_are_faces = False
        print(f"Importing LWO: {self.filename}\n{format_name} Format")

        while True:
            try:
                rootchunk = Chunk(self.f)
            except EOFError:
                break

            if (
                rootchunk.chunkname in {b"PNTS", b"POLS", b"VMAP", b"VMAD", b"PTAG"}
                and self.handle_layer
                and not self.layers
            ):
                # The layer chunk is optional.
                self.layers.append(_first_layer())

            if rootchunk.chunkname == b"TAGS":
                read_tags(rootchunk.read(), self)
            elif rootchunk.chunkname == b"LAYR":
                self.handle_layer = read_layr(
                    rootchunk.read(), self.layers, self.ch.load_hidden
                )
            elif rootchunk.chunkname == b"PNTS" and self.handle_layer:
                read_pnts(rootchunk.read(), self.layers)
            elif rootchunk.chunkname == b"VMAP" and self.handle_layer:
                vmap_type = rootchunk.read(4)

                if vmap_type == b"WGHT":
                    read_weightmap(rootchunk.read(), self.layers)
                elif vmap_type == b"MORF":
                    read_morph(rootchunk.read(), self.layers, False)
                elif vmap_type == b"SPOT":
                    read_morph(rootchunk.read(), self.layers, True)
                elif vmap_type == b"TXUV":
                    read_uvmap(rootchunk.read(), self.layers)
                elif vmap_type == b"RGB " or vmap_type == b"RGBA":
                    read_colmap(rootchunk.read(), self.layers)
                elif vmap_type == b"NORM":
                    read_normmap(rootchunk.read(), self.layers)
                elif vmap_type == b"PICK":
                    read_point_set(rootchunk.read(), self.layers[-1])
                else:
                    print(f"Skipping vmap_type: {vmap_type}")
                    rootchunk.skip()

            elif rootchunk.chunkname == b"VMAD" and self.handle_layer:
                vmad_type = rootchunk.read(4)

                if not self.last_pols_are_faces:
                    rootchunk.skip()
                elif vmad_type == b"TXUV":
                    read_uv_vmad(rootchunk.read(), self.layers, self.last_pols_count)
                elif vmad_type == b"RGB " or vmad_type == b"RGBA":
                    read_color_vmad(rootchunk.read(), self.layers, self.last_pols_count)
                elif vmad_type == b"WGHT":
                    # We only read the Edge Weight map if it's there.
                    read_weight_vmad(
                        rootchunk.read(), self.layers, self.last_pols_count
                    )
                elif vmad_type == b"NORM":
                    read_normal_vmad(
                        rootchunk.read(), self.layers, self.last_pols_count
                    )
                else:
                    print(f"Skipping vmad_type: {vmad_type}")
                    rootchunk.skip()

            elif rootchunk.chunkname == b"POLS" and self.handle_layer:
                face_type = rootchunk.read(4)
                # PTCH is LW's Subpatches, SUBD is CatmullClark.
                self.last_pols_are_faces = face_type in (b"FACE", b"PTCH", b"SUBD")
                if self.last_pols_are_faces:
                    self.last_pols_count = read_pols(rootchunk.read(), self.layers)
                    if face_type != b"FACE":
                        self.layers[-1].has_subds = True
                elif face_type == b"BONE":
                    read_bones(rootchunk.read(), self)
                elif face_type == b"CURV":
                    read_curves(rootchunk.read(), self.layers[-1])
                else:
                    print(f"Skipping face_type: {face_type}")
                    rootchunk.skip()

            elif rootchunk.chunkname == b"PTAG" and self.handle_layer:
                tag_type = rootchunk.read(4)
                tags = rootchunk.read()
                if tag_type in (b"BNUP", b"BONE"):
                    if self.ch.skel_to_arm:
                        read_bone_tags(tags, self, tag_type.decode("ascii"))
                elif not self.last_pols_are_faces:
                    pass  # Those of bones, curves and metaballs aren't used.
                elif tag_type == b"SURF":
                    read_surf_tags(tags, self.layers, self.last_pols_count)
                elif tag_type == b"PART":
                    read_part_tags(tags, self.layers[-1], self.last_pols_count)
                elif tag_type == b"SMGP":
                    read_smoothing_tags(tags, self.layers[-1], self.last_pols_count)
                elif tag_type != b"COLR":
                    print(f"Skipping tag: {tag_type}")
            elif rootchunk.chunkname == b"SURF":
                read_surf(rootchunk.read(), self)
            elif rootchunk.chunkname == b"CLIP":
                read_clip(rootchunk.read(), self)
            elif rootchunk.chunkname == b"FORM" and format_name == "LWO3":
                form_data = rootchunk.read()
                if len(form_data) < 4:
                    raise ValueError("Truncated LWO3 FORM")
                form_type = form_data[:4]
                if form_type == b"SURF":
                    read_surf_3(form_data[4:], self)
                elif form_type == b"CLIP":
                    read_clip_3(form_data[4:], self)
                else:
                    print(f"Skipping LWO3 Form: {form_type}")
            elif rootchunk.chunkname == b"BBOX":
                rootchunk.skip()  # SKIPPING
            elif rootchunk.chunkname == b"VMPA":
                rootchunk.skip()  # SKIPPING
            elif rootchunk.chunkname == b"PNTS":
                rootchunk.skip()  # SKIPPING
            elif rootchunk.chunkname == b"POLS":
                rootchunk.skip()  # SKIPPING
            elif rootchunk.chunkname == b"PTAG":
                rootchunk.skip()  # SKIPPING
            else:
                # if self.handle_layer:
                print(f"Skipping Chunk: {rootchunk.chunkname}")
                rootchunk.skip()

    def read_lwob(self):
        """Read version 1 file, LW < 6."""
        self.last_pols_count = 0
        print(f"Importing LWO: {self.filename}\nLWO v1 Format")

        while True:
            try:
                rootchunk = Chunk(self.f)
            except EOFError:
                break

            if rootchunk.chunkname == b"SRFS":
                read_tags(rootchunk.read(), self)
            elif rootchunk.chunkname == b"LAYR":
                read_layr_5(rootchunk.read(), self.layers, self.ch.load_hidden)
            elif rootchunk.chunkname == b"PNTS":
                if len(self.layers) == 0:
                    # LWOB files have no LAYR chunk to set this up.
                    self.layers.append(_first_layer())
                read_pnts(rootchunk.read(), self.layers)
            elif rootchunk.chunkname == b"POLS":
                self.last_pols_count = read_pols_5(rootchunk.read(), self.layers)
            elif rootchunk.chunkname == b"PCHS":
                self.last_pols_count = read_pols_5(rootchunk.read(), self.layers)
                self.layers[-1].has_subds = True
            elif rootchunk.chunkname == b"CRVS" and self.layers:
                read_curves_5(rootchunk.read(), self.layers[-1])
            elif rootchunk.chunkname == b"SURF":
                read_surf_5(rootchunk.read(), self)
            else:
                # For Debugging \/.
                # if handle_layer:
                print(f"Skipping Chunk: {rootchunk.chunkname}")
                rootchunk.skip()

        # Don't leave the user with nothing to see.
        if not any(layer.pnts and not layer.hidden for layer in self.layers):
            for layer in self.layers:
                layer.hidden = False
