# Copyright (C) 2026 Kenneth Peters
#
# SPDX-License-Identifier: GPL-3.0-or-later

"""Write small LWO files for cases that the fixtures don't have."""

import struct

SQUARE = ((0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0))
CUBE = (*SQUARE, *((x, y, 1) for x, y, _ in SQUARE))
CUBE_FACES = (
    (0, 1, 2, 3),
    (4, 7, 6, 5),
    (0, 4, 5, 1),
    (1, 5, 6, 2),
    (2, 6, 7, 3),
    (3, 7, 4, 0),
)


def _pad(data):
    return data + b"\0" * (len(data) & 1)


def chunk(name, data):
    return name + struct.pack(">I", len(data)) + _pad(data)


def block(name, data):
    return name + struct.pack(">H", len(data)) + _pad(data)


def string(text):
    return _pad(text.encode("utf-8") + b"\0")


def floats(*values):
    return struct.pack(f">{len(values)}f", *values)


def shorts(*values):
    return struct.pack(f">{len(values)}H", *values)


def write(path, kind, *chunks):
    path.write_bytes(chunk(b"FORM", kind + b"".join(chunks)))
    return path


def points(values):
    return chunk(b"PNTS", b"".join(floats(*value) for value in values))


def layer(index=0, pivot=(0, 0, 0), name="", parent=-1):
    header = shorts(index, 0) + floats(*pivot) + string(name)
    return chunk(b"LAYR", header + struct.pack(">h", parent))


def polygons(faces, kind=b"FACE", flags=0):
    data = b""
    for face in faces:
        # Only curves can have more than 1023 points. The flags are in bits 10 and 11,
        # so the rest of the number starts at bit 12.
        rest, count = divmod(len(face), 1024)
        data += shorts(rest << 12 | flags | count, *face)
    return chunk(b"POLS", kind + data)


def polygon_tags(kind, tags):
    """Write a tag for each polygon, or for some of them from a dict."""
    pairs = tags.items() if isinstance(tags, dict) else enumerate(tags)
    return chunk(b"PTAG", kind + b"".join(shorts(*pair) for pair in pairs))


def surface_tags(tags):
    return polygon_tags(b"SURF", tags)


def tags(*names):
    return chunk(b"TAGS", b"".join(string(name) for name in names))


def point_map(kind, name, dimension, values):
    data = b"".join(shorts(index) + floats(*value) for index, value in values.items())
    return chunk(b"VMAP", kind + shorts(dimension) + string(name) + data)


def corner_map(kind, name, dimension, values):
    data = b"".join(
        shorts(point, polygon) + floats(*value)
        for (point, polygon), value in values.items()
    )
    return chunk(b"VMAD", kind + shorts(dimension) + string(name) + data)


def clip(index, *blocks):
    return chunk(b"CLIP", struct.pack(">I", index) + b"".join(blocks))


def image(index, path):
    return clip(index, block(b"STIL", string(path)))


def surface(name, *blocks):
    return chunk(b"SURF", string(name) + string("") + b"".join(blocks))


def texture(channel, clip, *blocks, ordinal=b"\x80", opacity=1.0, blend=0, kind=b"IMAP"):
    header = _pad(ordinal + b"\0") + block(b"CHAN", channel)
    header += block(b"OPAC", shorts(blend) + floats(opacity) + shorts(0))
    content = block(kind, header) + block(b"IMAG", shorts(clip)) + b"".join(blocks)
    return block(b"BLOK", content)


def procedural(channel, name, parameters, value, *blocks, size=(1, 1, 1), **options):
    """Write a texture layer with a function. The parameters are bytes."""
    place = block(b"TMAP", block(b"SIZE", floats(*size) + shorts(0)))
    function = block(b"FUNC", string(name) + parameters)
    blocks = (place, block(b"VALU", floats(*value)), function, *blocks)
    return texture(channel, 0, *blocks, kind=b"PROC", **options)


def gradient(channel, parameter, keys, spans=(), *blocks, item="", end=0.0, **options):
    """Write a gradient layer. The keys are the input and the RGBA color of each."""
    blocks = (
        block(b"PNAM", string(parameter)),
        block(b"INAM", string(item)),
        block(b"GRST", floats(0.0)),
        block(b"GREN", floats(end)),
        block(b"FKEY", b"".join(floats(place, *color) for place, color in keys)),
        block(b"IKEY", shorts(*spans)),
        *blocks,
    )
    return texture(channel, 0, *blocks, kind=b"GRAD", **options)


def form(kind, *blocks):
    """Write a form, LWO3 files keep almost everything in these."""
    return chunk(b"FORM", kind + b"".join(blocks))


def value(data):
    """Write the unnamed block that has the value of a form."""
    return chunk(b"    ", data)


def new_image(index, path):
    still = form(b"STIL", value(string(path)))
    return form(b"CLIP", value(struct.pack(">I", index)), still)


def new_surface(name, *entries):
    return form(b"SURF", value(string(name) + string("")), *entries)


def new_entry(name, number, *layers):
    """Write an attribute of a surface, with its value and texture layers."""
    amount = form(b"VALU", value(struct.pack(">Id", 1, number)))
    content = form(b"VALU", value(string("vparam")), amount, form(b"TXTR", *layers))
    return form(b"ENTR", chunk(b"NAME", string(name)), content)


def new_layer(*blocks, size, ordinal=b"\x80", opacity=1.0, kind=b"IMAP"):
    header = (
        value(_pad(ordinal + b"\0")),
        chunk(b"CHAN", b"txtr"),
        form(b"OPAC", value(shorts(0) + floats(opacity) + shorts(0))),
        chunk(b"ENAB", shorts(1)),
        chunk(b"NEGA", shorts(0)),
    )
    place = form(b"TMAP", form(b"SIZE", value(floats(*size) + shorts(0))))
    return form(b"BLOK", form(kind, *header), place, *blocks)


def old_polygons(faces, kind=b"POLS"):
    """Write the polygons of an LWOB file, as (points, surface, details)."""
    data = b""
    for face, number, details in faces:
        data += shorts(len(face), *face) + struct.pack(">h", number)
        if number < 0:
            data += shorts(len(details))
            for detail, detail_number in details:
                data += shorts(len(detail), *detail) + struct.pack(">h", detail_number)
    return chunk(kind, data)


def old_curve(points, number, flags=0):
    return chunk(b"CRVS", shorts(len(points), *points, number, flags))


def old_layer(number, active=True, name="noname"):
    return chunk(b"LAYR", shorts(number, active) + string(name))


def old_surface(name, *blocks):
    return chunk(b"SURF", string(name) + b"".join(blocks))
