# How BlenderLight reads LightWave files

These documents are for people who study LightWave files or write their own importer.
They describe what is in the files, how BlenderLight turns it into Blender data, and
what is left out.

| Document | What it has |
|---|---|
| [File formats](file-formats.md) | The four formats, which chunks are read, and where real files differ from the published documents |
| [The structure of LWO3](lwo3.md) | A map of an LWO3 file, made from test files because there is no public document |
| [Geometry](geometry.md) | Coordinates, layers, polygons, maps, normals, and bones |
| [Materials](materials.md) | Surfaces, image layers, projections, procedural textures, gradients, and how images are found |
| [Open work and references](lightwave-handler-research.md) | What could be added, the differences from upstream, and links to documents and other programs |

## How sure we are

Most of what the add-on does with `LWOB`, `LWLO`, and `LWO2` follows the published
documents. The text says so where something comes from another source:

- **Seen in files** means that the test files have it. The text names the files where
  that helps, and you can find them in [`tests`](../tests/README.md).
- **Estimate** means that we chose a value that looks right, because LightWave's own
  method isn't published. We didn't have LightWave to compare with.

## Checking it yourself

- `scripts/validate_blender52.py` imports all test files and tests each feature. The
  [main README](../README.md#development) has the command.
- `scripts/synthetic_lwo.py` writes small files with chosen chunks. It is a quick way
  to see what a program does with one feature.
- The parser is in `io_scene_lwo/lwoObject.py`. The rest of the add-on doesn't read
  any bytes of the object file.
