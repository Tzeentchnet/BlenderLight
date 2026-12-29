# LightWave handler research

Research date: 2026-11-16. Upstream reviewed again: 2026-12-29.

This survey is used to prioritize BlenderLight format coverage. External
implementations are treated as behavioral references only, except for the
upstream project that BlenderLight was forked from. No source code from K3D,
Assimp, Three.js, or the other projects listed below is vendored into the
add-on.

## Upstream

[nangtani/blender-import-lwo](https://github.com/nangtani/blender-import-lwo)
1.6.0 (GPL-3.0-or-later) has grown well past the version that BlenderLight
started from.

| Upstream feature | In BlenderLight |
|---|---|
| Search for images around the object | Adapted, but a network server named in a file is only contacted if the object is on it too |
| Planar, cylindrical, spherical, and cubic projections | Adapted |
| Glossiness to roughness | Adapted |
| Doubled polygons and mirrored Modo normals | Adapted |
| Procedural textures | Adapted |
| Reflections and reflection images | Adapted, without the seam angle of the image |
| Height of bumps from the size of the texture | Adapted |
| Import of several files | Own implementation |
| Large faces around holes | Own implementation, a bent polygon keeps its shape |
| LWO2 and LWO3 node connections | Not included |
| IFF/ILBM images | Not included |
| Scene (`.lws`) import | Not included |
| Object and scene export | Not included |

## Primary format references

| Reference | Coverage and useful details | License/status |
|---|---|---|
| [LightWave SDK file formats](https://docs.lightwave3d.com/2025/sdk-file-formats.html) and [object format overview](https://docs.lightwave3d.com/2026/lightwave-object-format.html) | Authoritative EA-IFF basis, LWO2 specification, and LWO3's 32-bit nested `FORM` structure | Official documentation |
| [LWO2 object format](https://www.randelshofer.ch/animations/anims/ernie_wright/mywebpages.comcast.net/erniew/lwsdk/docs/filefmts/lwo2.html) | Every chunk and block of LWO2, including gradients, curves, and polygon tags | Copy of the document from 2001 in the LightWave SDK |
| [LightWave 5 object format](https://www.oocities.org/tokyo/9996/fmtlwob.html), [older `LWOB` text](http://www.martinreddy.net/gfx/3d/LWOB.txt), and [`LWLO` text](http://www.martinreddy.net/gfx/3d/LWLO.txt) | The surface blocks, their default values, and the layers of objects from before LightWave 6 | Copies of NewTek's documents |
| [Three.js LWOLoader](https://github.com/mrdoob/three.js/tree/dev/examples/jsm/loaders/lwo) | Separate LWO2/LWO3 parsers; nested forms, layers, UVs, morphs, clips, LWO3 node entries, and material conversion | MIT; loader deprecated since Three.js r185 but parser remains a valuable reference |
| [Assimp LWO importer](https://github.com/assimp/assimp/tree/master/code/AssetLib/LWO) | Mature LWOB/LWO2 loader with LWO3 surface, clip, envelope, and nodal entry points; extensive public LWO fixture corpus | BSD 3-Clause-style Assimp license |
| [K3D LightWave Object Viewer](https://www.kevs3d.co.uk/k3d2.html) | LightWave 4/5 and 6/7/8 multi-layer objects, core surface parameters, smoothing, and subpatch tessellation | LGPL-2.1; C# source released in 2005, predates LWO3 |
| [LightWaveObjectViewer](https://github.com/laubryan/LightWaveObjectViewer) | Direct3D viewer with preliminary LWO3 support and a compact modern C++ parser | MIT |

## Additional parsers and writers

| Project | Relevance | License |
|---|---|---|
| [LogicalError/LWO-library](https://github.com/LogicalError/LWO-library) | Small C# LWO loader useful for cross-checking basic chunk boundaries | MIT |
| [ipr/Lightwave-object-loader](https://github.com/ipr/Lightwave-object-loader) | C++ LWO2 parser with older LWOB handling | MIT-style |
| [D-Lwo2Writer](https://github.com/shulc/D-Lwo2Writer) | Current clean-room LWO2 writer covering points, polygons, subpatches, surfaces, and surface tags; useful for round-trip fixtures | MIT |
| [nangtani/lwo_strut](https://github.com/nangtani/lwo_strut) | Standalone Python extraction of the historical Blender parser | GPL-3.0 |

## Findings applied in BlenderLight 2.0

1. LWO3 retains LWO2-compatible top-level geometry chunks (`LAYR`, `PNTS`,
   `POLS`, `TAGS`, `PTAG`, `VMAP`, and `VMAD`).
2. LWO3 moves clips and surfaces into 32-bit nested `FORM CLIP` and
   `FORM SURF` blocks.
3. Standard LWO3 material values are stored as named `FORM ENTR` values inside
   the surface node data. BlenderLight maps core color, diffuse, luminosity,
   specular, glossiness/roughness, reflection, transparency, refraction,
   translucency, metallic, and bump values.
4. A texture of an LWO3 entry is a stack of `FORM BLOK` layers. Each one has its
   own type, order, opacity, placement, clip ID, and UV-map name, and clip ID 0
   means that it has no image.
5. Blender 5.2's attribute API and bundled NumPy allow topology and corner data
   to be transferred in bulk without legacy `MeshEdge.crease` or per-element
   assignment.
6. LightWave shows only the front of a polygon, so objects often have a second
   polygon for the back. BlenderLight leaves out the ones that look the same.
7. The alpha of an image doesn't make a LightWave surface transparent.
8. A LightWave reflection is equally strong from every side and doesn't have the
   color of the surface, so it is a shader of its own next to the Principled BSDF.
9. The fixtures use Fractal Noise 69 times, and one plugin that isn't translated.
   The other patterns are only tested with objects that the validator writes.
10. `LWOB` and `LWLO` surfaces have rules of their own. Smoothing is a flag, and
    the angle is in the file without it too. The float blocks (`VDIF` and so on)
    win over the integer ones, a missing value is zero, and the numbers of the
    wrap modes differ from those of LWO2.
11. The flag of an `LWLO` layer is set if the layer is active, and not if it is
    in the background. It is the opposite of the hidden flag of LWO2. Background
    layers are often older versions in the same place, so they are imported
    hidden.
12. A surface that has a name and nothing else gets LightWave's default gray, 200
    of 255. Assimp uses the same.
13. The rules for old files were also checked with layered LightWave 5 objects
    that can't be shared. Apart from doubled polygons, every face, surface, and
    layer of them is imported.
14. Tags and corner maps belong to the last `POLS` chunk before them, also if its
    polygons are curves, metaballs, or bones. They must not go to the faces before
    those.
15. No sample file has a gradient. The keys, and the way that colors change between
    them, follow the LWO2 document, and rendered colors were compared with it.
    Three things are not documented. BlenderLight takes 0 as the edge for Incidence
    Angle and as level for Slope, as LightWave's manual suggests. It takes angles as
    degrees if a gradient goes beyond half a turn in radians, and it takes the name
    of a weight map from `INAM` or `VMAP`.
16. An image can wrap in another way across than up, and a Blender image node does
    the same for both. BlenderLight does one of them with the coordinate. All 16
    pairs were rendered and compared with the document.

## Coverage priorities

1. Translate LWO3 node connections, starting with an Image node that is connected
   to the material. No fixture has one yet, so this needs a sample file first.
2. Check gradients with a file from LightWave, see the findings above. Gradient
   nodes of LWO3 are a separate kind. Upstream has the ones that recolor an image,
   and the two fixtures with such a node have nothing connected to its input.
3. Add envelopes, at least their value at the first frame.
4. Evaluate LightWave scene (`.lws`) import and object export separately from
   object import. Upstream has both.
