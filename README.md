![Lightwave Importer: a page with an orange ball of triangles and the name .LWO](docs/images/banner.webp)

# BlenderLight

[![BlenderLight CI](https://github.com/Tzeentchnet/BlenderLight/actions/workflows/ci.yml/badge.svg)](https://github.com/Tzeentchnet/BlenderLight/actions/workflows/ci.yml)

BlenderLight is a Blender extension that imports LightWave objects (`.lwo`) with
their layers, maps, and materials. It reads the files of LightWave 4 and later.

## Install

You need Blender 5.2 or newer, and nothing else.

1. Download the `.zip` file of the
   [latest release](https://github.com/Tzeentchnet/BlenderLight/releases/latest).
2. In Blender, open **Edit > Preferences > Get Extensions**.
3. Open the menu in the top right, choose **Install from Disk**, and select the
   `.zip` file.

## Use

Choose **File > Import > LightWave Object (.lwo)**, or drag files into the 3D
View. You can import several files at once.

| Option | Default | What it does |
|---|---|---|
| Apply SubD Modifier | On | Adds a Subdivision Surface modifier to layers with subpatches |
| Load Hidden Layers | Off | Imports the layers that are hidden in the file, and shows the background layers of LightWave 5 objects |
| Create Armature | On | Makes an armature from Skelegons |
| Use Existing Materials | Off | Uses a material of your scene if it has the name of the surface |

**Missing images:** LightWave files often have the image paths of another
computer, so BlenderLight also looks for the images by name in the folders around
the object. If it can't find them all, it asks you for their folder. When you
import several files, or import from a script, it finishes without them and shows
a warning.

**Hidden layers:** Layered LightWave 5 objects also have the layers that were in
the background when they were saved, often older versions of the same part.
BlenderLight imports them hidden. To show them, turn on **Load Hidden Layers**
when you import, or press Alt+H, which shows them in the viewport but not in
renders.

## What is imported

| Format | Saved by |
|---|---|
| `LWOB`, and `LWLO` with layers | LightWave 4 and 5 |
| `LWO2` | LightWave 6 to 2015, and other programs such as Modo |
| `LWO3` | LightWave 2018 and later |

**Geometry**

- Layers, with their parents and pivots
- Polygons with any number of corners, loose points, edges, and curves
- Subpatches and Catmull-Clark surfaces
- Smoothing angles, smoothing groups, and custom normals
- Skelegons

**Maps**

- UV maps, also where they are split between polygons
- Weight maps as vertex groups, and morphs as shape keys
- Color maps, and the sharpness of subdivided edges
- Parts and point selection sets as attributes. In Edit Mode, use **Select >
  Select by Attribute**.

**Materials**

- Color, luminosity, diffuse, specular, glossiness, transparency, refraction,
  reflection, and bump of each surface
- Stacks of image layers with their opacity, blend mode, and alpha, placed by UV
  map or by planar, cylindrical, spherical, or cubic projection
- Procedural textures: Crumple, Crust, Fractal Bumps, Fractal Noise, Grid,
  Turbulence, Value, and Wood
- Gradients by Previous Layer, Incidence Angle, Slope, Distance to Camera, and
  Weight Map

## Limitations

- Scene files (`.lws`) are not imported.
- Metaballs, envelopes, shader plugins, translucency, and other procedural
  textures are left out. So are gradients that depend on lights, bumps, or other
  objects.
- LWO3 materials are read from the material node and the image layers in it. Other
  nodes, such as an Image node that is connected to the material, are left out.
- Procedural textures have the size and detail that they have in LightWave, but
  not the same shapes. Their contrast, and the height of bumps, are estimates.
- Curves become straight edges between their points.
- Color maps are imported, but the materials don't use them.
- An image sequence shows only its first image.
- A cubic projection repeats an image in the same way across and up.

If an object doesn't import as it should, please
[open an issue](https://github.com/Tzeentchnet/BlenderLight/issues), with a small
file that shows the problem and that may be shared.

## Development

The add-on is in `io_scene_lwo`. The first two commands check the code, and
import every [test file](tests/README.md) and test the features. GitHub Actions
runs both on Windows and Linux. The others build the `.zip` file.

```shell
python -m flake8 --select E9,F io_scene_lwo scripts
blender --background --factory-startup --python-exit-code 1 --python scripts/validate_blender52.py
mkdir dist
blender --command extension build --source-dir io_scene_lwo --output-dir dist
```

If your system can't find `blender`, use its whole path, such as
`"C:\Program Files\Blender Foundation\Blender 5.2\blender.exe"`. In PowerShell, put
an `&` before it.

The [documents](docs/README.md) describe how LightWave files work and what the add-on
does with each of their features. They are also for people who write other importers.
[Open work and references](docs/lightwave-handler-research.md) has what could be added
next.

## License

BlenderLight is maintained by Kenneth Peters and is under the
[GNU General Public License, version 3 or later](LICENSE). It began as a fork of
[blender-import-lwo](https://github.com/nangtani/blender-import-lwo) by Dave
Keeshan, Douglas Kastle, Gert De Roost, and Ken Nign. Their notices are in
[io_scene_lwo/LICENSE.txt](io_scene_lwo/LICENSE.txt), and the terms of the test
files are in [tests/README.md](tests/README.md).
