# Geometry

How points, polygons, maps, and bones become Blender objects. The code is in
`io_scene_lwo/lwoObject.py` (reading) and `io_scene_lwo/construct_mesh.py` (building).

## Coordinates

LightWave has Y up, and Blender has Z up. A point (x, y, z) becomes (x, z, y). This
mirrors the space, so the points of each polygon are put in reverse order. Then the
front of a polygon in LightWave is also the front in Blender. One unit stays one unit,
which is a meter in both.

## Layers

Each layer becomes an object.

- **Pivot:** the origin of the object. Points in the file aren't relative to it, so it
  is subtracted from them and the object is moved there.
- **Parent:** the object of the parent layer. If there is more than one layer, the
  others get an empty as their parent, with the name of the file.
- **Name:** the name of the layer, or "Layer" and a number. An object with one unnamed
  layer gets the name of the file.
- **Hidden:** a hidden layer of `LWO2` or `LWO3` is skipped, unless the option Load
  Hidden Layers is on. If its children are imported, they get the empty as their parent.
  A background layer of `LWLO` is imported, but hidden.

## Polygons

LightWave allows polygons that Blender doesn't. These rules are applied in order:

1. **One point:** the polygon is left out. The point stays.
2. **Two points:** it becomes a loose edge.
3. **The same place as an earlier polygon:** it is left out if it also has the same
   surface, weights, morphs, colors, and UVs. LightWave only shows the front of a
   polygon, so objects often have a second one for the back. In Cycles the two would be
   in each other's shadow. The points can be other ones, only their places count.
4. **A point more than once:** the polygon has a hole, or an edge that goes in and out
   again. It is cut into triangles, and the triangles in one plane are joined again as
   far as possible. A bent polygon keeps its shape.
5. **The same points as an earlier polygon:** it is left out, because Blender can't
   have two of them.

Maps and tags follow a polygon to all of its pieces. Points that no polygon uses are
kept.

## Subdivision

`PTCH` (subpatches) and `SUBD` (Catmull-Clark) become a Subdivision Surface modifier,
and so does `PCHS` of `LWOB`.

- Blender can't subdivide only a part of an object. If a layer has any of these
  polygons, all of its polygons are subdivided.
- LightWave's method for subpatches isn't published, so the surface isn't exactly the
  same.
- The weights for the shape of subpatches (`MNVW`) are left out.

## Curves

A curve becomes a row of loose edges between its points. Its flags say that the first
or last point only bends the curve, which doesn't reach that point. Such a point gets no
edge.

| Format | First point | Last point |
|---|---|---|
| `LWO2` | `0x0400` in the number of points | `0x0800` in the number of points |
| `LWOB` | Bit 0 of the flags | Bit 1 of the flags |

A curve in `LWO2` can have up to 16383 points, and any other polygon 1023. The document
says that the four highest bits belong to the number, but not how. BlenderLight puts them
in front of the ten lowest ones:

number = (value & `0x03FF`) + ((value & `0xF000`) >> 2)

No test file has a curve in `LWO2`, so this was only tested with files that the validator
writes.

## Maps

| Map | In Blender |
|---|---|
| `TXUV` | UV map |
| `WGHT` | Vertex group |
| `MORF`, `SPOT` | Shape key. `MORF` is relative to the point, and `SPOT` is a place. |
| `RGB `, `RGBA` | Color attribute of the corners |
| `PICK` | Boolean attribute of the points |
| `NORM` | Custom normals |
| `VMAD` `WGHT` with the name "Edge Weight" | Edge crease, from 0 to 1 |

A `VMAD` has values for a point in one polygon. They replace those of the `VMAP` with
the same name. A corner that has no value in either gets (0, 0) as UV and white as
color.

- **UV maps:** Blender has room for eight in a mesh. The ones that a surface uses come
  first, and the others follow by name.
- **Color maps** aren't connected to a material, because `VCOL` isn't read.
- **Edge weights** are stored with a point of a polygon. The weight belongs to the edge
  that starts there, in the order of the points in the file.

## Tags

- **Parts** (`PART`) become boolean attributes of the faces, with the name of the part.
- **Smoothing groups** (`SMGP`) aren't smoothed into each other.
- **Surfaces** (`SURF`) become material slots. A polygon without a surface gets a
  material with the name "Default", if other polygons have one.
- A surface that is used but isn't in the file gets LightWave's default gray, 200 of
  255.

## Smoothing

A surface with a smoothing angle above zero is shaded smooth. Edges are marked as sharp
if the angle between the two faces is larger than the smaller angle of their surfaces,
or if the faces are in different smoothing groups. This isn't done for objects with a
Subdivision Surface modifier.

The angles in the test files are in radians in every format, see
[File formats](file-formats.md#where-files-differ-from-the-documents).

## Normals

`NORM` maps give each point or corner a normal, with Y and Z swapped like in points.

Modo mirrors the Z of the normals that it exports, but not that of the points. This was
seen in `ModoExport_vertNormals.lwo`. A file doesn't say so, so BlenderLight compares
the stored normals with the direction of the faces, and turns them all around if that
fits better.

## Bones

Skelegons (`POLS` of the type `BONE`) become an armature. Each one is a bone from its
first point to its second.

- A bone gets the one before it as its parent, if it starts where that one ends.
- `PTAG` of the type `BONE` has the name, and `BNUP` has the up direction as text with
  three numbers. The bone is rolled so that its Z axis in Blender points that way.
- **This direction is a guess.** The documents don't mention `BNUP`. BlenderLight takes
  the numbers as X, Y, and Z in LightWave's axes.
- **No test file has skelegons.** They were only tested with a file that the validator
  writes.
