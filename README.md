[![BlenderLight CI](https://github.com/Tzeentchnet/BlenderLight/actions/workflows/ci.yml/badge.svg)](https://github.com/Tzeentchnet/BlenderLight/actions/workflows/ci.yml)

# BlenderLight

BlenderLight is an independently maintained Blender 5.2 extension for
importing LightWave object files. It supports classic LWOB objects, LWO2, and
the commonly used geometry and material portions of LWO3.

## Features

- LightWave 4/5 `LWOB` and layered `LWLO`
- LightWave 6+ `LWO2`
- LightWave 2018+ `LWO3`
- Multi-layer meshes and layer parenting
- Faces, loose points and edges, subpatches, Catmull-Clark subdivision, and
  native Blender n-gons
- Surface assignments and Principled BSDF material conversion
- LWO3 standard-node values and their image layers
- Image layers with opacity, blend modes, and alpha layers, placed by UV map or
  by planar, cylindrical, spherical, or cubic projection
- Procedural textures: Fractal Noise, Fractal Bumps, Turbulence, Crumple, Crust,
  Grid, Wood, and Value
- Gradients by Previous Layer, Incidence Angle, Slope, Distance to Camera, and
  Weight Map
- Reflections, also of a reflection image, and bumps that fit the texture's size
- Images found by name in the folders around the object, also when the file has
  the path of another computer
- Point and discontinuous UV maps
- RGB/RGBA color attributes
- Weight maps, relative and absolute morphs, edge creases, smoothing groups, and
  custom normals
- Parts and point selection sets as boolean attributes, for **Select > Select by
  Attribute** in Edit Mode
- Skelegon-to-armature conversion
- Import of several files at once, from the file browser or by drag-and-drop of
  `.lwo`, `.lwo2`, and `.lwo3`
- NumPy-backed bulk mesh and attribute transfer

See the [LightWave handler research](docs/lightwave-handler-research.md) for
the implementations reviewed and future format-coverage priorities.

## Requirements

- Blender 5.2 LTS or newer
- No external Python packages at runtime

BlenderLight uses Blender's bundled NumPy.

## Install

Download a release archive, or build one from the repository:

```powershell
& "D:\Blender Foundation\Blender 5.2\blender.exe" `
  --command extension build `
  --source-dir io_scene_lwo `
  --output-dir dist
```

In Blender, open **Edit > Preferences > Get Extensions**, open the menu in the
top-right, choose **Install from Disk**, and select
`dist/blenderlight-2.0.0.zip`.

Import through **File > Import > LightWave Object (.lwo)** or drag supported
files into the 3D View.

If images of a single file can't be found, BlenderLight asks for their folder.
When you import several files, or import from a script, it finishes without them
and shows a warning.

A layered LightWave 5 object (`LWLO`) also has the layers that were in the
background when it was saved, often older versions of the same part. BlenderLight
imports them hidden, in the viewport and in renders. Turn on **Load Hidden
Layers** to show them, or press Alt+H to show them only in the viewport.

## Development

The fixture corpus contains 83 LWOB, LWO2, and LWO3 objects. The validator
imports every fixture and checks Blender 5.2 geometry, materials, UVs, color
attributes, and custom normals. It also writes small objects of its own for
cases that no fixture has.

```powershell
python -m flake8 io_scene_lwo scripts

& "D:\Blender Foundation\Blender 5.2\blender.exe" `
  --background `
  --factory-startup `
  --python-exit-code 1 `
  --python scripts\validate_blender52.py
```

The same validation runs in GitHub Actions on Windows and Linux.

## Project layout

- `io_scene_lwo/` - installable Blender extension
- `scripts/validate_blender52.py` - dependency-free regression validator
- `scripts/synthetic_lwo.py` - writes the validator's small test objects
- `tests/` - active LightWave fixtures and referenced images
- `docs/` - format-handler research and coverage roadmap

## Current limitations

- LightWave scene (`.lws`) files are not imported.
- Envelopes, shader plugins, and other procedural textures are left out. Blender's
  noise has the same size and detail as LightWave's, but not the same shapes.
- Gradients that depend on lights, bumps, or other objects are left out.
- Only the first image of an image sequence is used.
- A cubic projection repeats an image in the same way across and up.
- LWO3 materials are read from the material node and the image layers in it.
  Other nodes, such as an Image node connected to the material, are not
  translated.
- Curves become straight edges between their points, and metaballs are left out.
- The contrast of noise and the height of bumps are estimates.

## Credits and license

BlenderLight is maintained by Kenneth Peters. It began with the
[nangtani/blender-import-lwo](https://github.com/nangtani/blender-import-lwo)
codebase, includes code adapted from its later releases, and preserves its
authorship in [NOTICE.md](NOTICE.md).

BlenderLight is distributed under the
[GNU General Public License v3.0 or later](LICENSE). The upstream MIT notice is
preserved in [LICENSES/MIT.txt](LICENSES/MIT.txt).

Please report reproducible gaps with a small redistributable fixture in the
[issue tracker](https://github.com/Tzeentchnet/BlenderLight/issues).
