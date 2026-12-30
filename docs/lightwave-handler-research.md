# Open work and references

This has what could be added to the importer next, how it differs from upstream, and
where to look things up. Last checked on 2026-12-29. How LightWave files work is in the
[other documents](README.md).

## What could be added

1. **LWO3 nodes.** Only the material node and the image layers in it are read. In
   all six LWO3 test files, a Standard node is the only thing that is connected to
   the surface, so this needs a sample file first. An Image node that is connected
   to the material is the best place to start.
2. **Gradients from LightWave.** Gradient layers work, but no test file has one, so
   they were only tested with files that the validator writes. A real one would show
   if our [guesses](materials.md#gradients) are right.
3. **Color maps in materials.** They are imported, but no material uses them,
   because the `VCOL` block of a surface isn't read.
4. **The roll of bones, and bones in more than one chunk.** They come out wrong, see
   [Known faults](file-formats.md#known-faults). A file from LightWave with skelegons
   would show what the up direction means.
5. **Envelopes**, at least their value at the first frame.
6. **Translucency, refraction blur, and diffuse sharpness.**
7. **Scenes and export.** Both are large, and upstream has them.

## Compared with upstream

BlenderLight is a fork of
[blender-import-lwo](https://github.com/nangtani/blender-import-lwo). This compares
it with version 1.6.0.

| Upstream | BlenderLight |
|---|---|
| Looks for images around the object | Adapted, but only contacts a network server that a file names if the object is on it too |
| Planar, cylindrical, spherical, and cubic projections | Adapted |
| Procedural textures | Adapted |
| Reflections and reflection images | Adapted, without the seam angle of the image |
| Bump height from the size of the texture | Adapted |
| Roughness from glossiness | Adapted |
| Leaves out doubled polygons, fixes mirrored normals of Modo | Adapted |
| Imports several files | Own code |
| Cuts up polygons with holes | Own code, which keeps the shape of a bent polygon |
| Option for a folder with images | Asks for the folder if images are missing |
| Nodes in `LWO2` and `LWO3`: images, normal maps, and glass | Not included |
| UV maps from projected images | Not included |
| Amiga images (IFF/ILBM) | Not included |
| Scenes (`.lws`) | Not included |
| Export of objects and scenes | Not included |

## References

### Format documents

| Document | What it has |
|---|---|
| [LWO2](https://www.randelshofer.ch/animations/anims/ernie_wright/mywebpages.comcast.net/erniew/lwsdk/docs/filefmts/lwo2.html) | Every chunk and block, from the LightWave SDK of 2001. Upstream has a [Markdown copy](https://github.com/nangtani/blender-import-lwo/blob/main/docs/lwo2-file-format.md). |
| [LWOB](https://www.oocities.org/tokyo/9996/fmtlwob.html), and an [older version](http://www.martinreddy.net/gfx/3d/LWOB.txt) | The surface blocks and their default values |
| [LWLO](http://www.martinreddy.net/gfx/3d/LWLO.txt) | The layers of LightWave 5 objects |
| [LWSC](https://www.randelshofer.ch/animations/anims/ernie_wright/mywebpages.comcast.net/erniew/lwsdk/docs/filefmts/lwsc.html) | Scene files, also from the SDK of 2001 |
| [LightWave's page about LWO2 and LWO3](https://docs.lightwave3d.com/2026/lightwave-object-format.html) | Only an overview of the differences |

We found no public document of `LWO3`. The one in the SDK of 2019 is no longer
online. Use [our description](lwo3.md) and the code of the programs below instead.

### Other programs

Apart from upstream, BlenderLight has no code from these. They were only used to
see how files are read.

| Program | Reads | Good for | License |
|---|---|---|---|
| [lwo_strut](https://github.com/nangtani/lwo_strut) (Python) | `LWOB`, `LWLO`, `LWO2`, `LWO3`, and scenes | The parser that upstream uses, also for nodes | GPL-3.0 |
| [Three.js](https://github.com/mrdoob/three.js/tree/r185/examples/jsm/loaders/lwo) (JavaScript) | `LWO2`, `LWO3` | LWO3 nodes. The link is to r185, because the loader will be removed in r195. | MIT |
| [Assimp](https://github.com/assimp/assimp/tree/master/code/AssetLib/LWO) (C++) | `LWOB`, `LWO2`, `LWO3` | Surfaces and envelopes. Most of our test files are from it. | BSD-3-Clause |
| [LightWaveObjectViewer](https://github.com/laubryan/LightWaveObjectViewer) (C++) | `LWO2`, some `LWO3` | A small parser that is easy to follow | MIT |
| [K3D](https://www.kevs3d.co.uk/k3d2.html) (C#) | `LWOB`, `LWO2` | Subpatches | LGPL |
| [Lightwave-object-loader](https://github.com/ipr/Lightwave-object-loader) (C++) | `LWOB`, `LWLO`, `LWO2` | Comparing chunks | MIT |
| [LWO-library](https://github.com/LogicalError/LWO-library) (C#) | `LWOB`, `LWO2` | Comparing chunks | MIT |
| [D-Lwo2Writer](https://github.com/shulc/D-Lwo2Writer) (D) | Writes `LWO2` | Making test files | MIT |
