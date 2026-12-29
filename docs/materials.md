# Materials

How a LightWave surface becomes a Blender material. The code is in
`io_scene_lwo/gen_material.py`, `patterns.py` (procedural textures), `gradients.py`, and
`find_files.py` (images).

## Surface values

Each surface becomes a material with one Principled BSDF.

| LightWave | Blender | How |
|---|---|---|
| Color and diffuse | Base Color | Color × diffuse |
| Luminosity | Emission Strength | The Emission Color is the color of the surface |
| Specular | Specular IOR Level | The same value |
| Glossiness | Roughness | See below |
| Transparency | Alpha | 1 − transparency |
| Refraction index | IOR | Only if it is above 1. A 1 only means that light isn't bent, and in Blender it would also remove the highlights. |
| Reflection | A second shader | See [Reflection](#reflection) |
| Metallic and roughness (`LWO3`) | Metallic, Roughness | The same values |

A color without a value is LightWave's default gray, 200 of 255. A missing glossiness is
40%.

### Glossiness

The `LWO2` document gives a highlight the exponent 2^(10 × glossiness + 2). A roughness
of (2 / exponent)^(1/4) has a highlight of about the same size, which gives:

roughness = 2^(−(10 × glossiness + 1) / 4)

| Glossiness | 0 | 0.2 | 0.4 | 0.6 | 0.8 | 1 |
|---|---|---|---|---|---|---|
| Exponent | 4 | 16 | 64 | 256 | 1024 | 4096 |
| Roughness | 0.841 | 0.595 | 0.420 | 0.297 | 0.210 | 0.149 |

`GLOS` in `LWOB` has the exponent itself, from 16 to 1024. It is converted to the
glossiness in this table first.

### Reflection

In LightWave a reflection is equally strong from every side and doesn't have the color
of the surface. No input of the Principled BSDF does that, so an Add Shader adds one of
these:

- **An image:** if the surface has a reflection image, and its mode is 2 or 3, an
  Emission shader shows it with the Reflection coordinate. The other objects are then
  not reflected. The seam angle of the image is left out.
- **The scene:** otherwise a Glossy BSDF, with the reflection as its color and the
  reflection blur (`RBLR`) as its roughness.

The mode is in `RFOP`, or in `RFLT` in `LWOB`. If it is missing, it is 0 in `LWO2` and 3
in `LWOB`.

## Texture layers

Each channel of a surface can have a stack of layers. They are sorted by their ordinal,
which is compared byte by byte. `LWOB` has no ordinals, so there the order in the file
counts. The lowest layer is mixed with the value of the surface.

| Channel | Name in `LWOB` | Goes to |
|---|---|---|
| `COLR` | `CTEX` | Base Color and Emission Color |
| `DIFF` | `DTEX` | Base Color, multiplied |
| `LUMI` | `LTEX` | Emission Strength |
| `SPEC` | `STEX` | Specular IOR Level |
| `GLOS` | | Roughness, with the formula above |
| `REFL` | `RTEX` | The second shader |
| `TRAN` | `TTEX` | Alpha |
| `BUMP` | `BTEX` | Normal, see [Bumps](#bumps) |

Layers in other channels, such as `RIND` and `TRNL`, are left out.

### Opacity

| Type | Name | In Blender |
|---|---|---|
| 0 | Normal | Mix |
| 1 | Subtractive | Subtract |
| 2 | Difference | Difference |
| 3 | Multiply | Multiply |
| 4 | Divide | Divide |
| 5 | Alpha | Decides where the layer just below it shows |
| 6 | Texture displacement | Left out |
| 7 | Additive | Add |

- **No `OPAC` block:** the layer is Normal with 100%. The document gives "Additive" as
  the default. `rifle.lwo` has a layer without the block.
- **Alpha:** white shows the layer below, and black hides it. The document speaks of the
  "previous layers", but BlenderLight only uses it for the one just below. If the layer below is
  switched off or can't be used, the alpha layer is left out with it. The alpha image of
  an `LWOB` texture (`TALP`) becomes such a layer.
- **The alpha of an image** isn't used, because it doesn't make a surface transparent in
  LightWave.

### Color space

Images for the color channel and for reflections are sRGB. For all other channels they
are Non-Color. An image that is used for both is loaded twice, because the color space
belongs to the image in Blender.

## Projections

A UV map (type 5) becomes a UV Map node. The other types place the image on the object:

| Type | Name | In Blender |
|---|---|---|
| 0 | Planar | Flat |
| 1 | Cylindrical | Tube |
| 2 | Spherical | Sphere |
| 3 | Cubic | Box |
| 4 | Front | Left out, because it depends on the camera |

The middle of the image is at `CNTR`, and the image is as large as `SIZE`. `ROTA` has
heading, pitch, and bank in radians.

The place on the object doesn't depend on the pivot of the layer. If a layer of the file
has a pivot, the points are therefore also stored without it, in the attribute
`lwo_position`. The materials then use that instead of the Object coordinates.

These are the directions of an image, in LightWave's axes:

| Axis | Planar: right | Planar: up | Cylinder and sphere: middle faces | Cylinder and sphere: up |
|---|---|---|---|---|
| X | +Z | +Y | +Y | +X |
| Y | +X | +Z | −Z | +Y |
| Z | +X | +Y | +Y | +Z |

An image can go around a cylinder or sphere more than once (`WRPW`), and on a sphere
also from top to bottom (`WRPH`). Blender's projections can't do that, so the node groups
"LightWave Cylinder" and "LightWave Sphere" are used for it.

### Wrapping

| Mode | Name | Outside of the image | In Blender | Number in `LWOB` |
|---|---|---|---|---|
| 0 | Reset | Black | Clip | 0 |
| 1 | Repeat | The image again | Repeat | 2 |
| 2 | Mirror | The image, mirrored | Mirror | 3 |
| 3 | Edge | The color of the edge | Extend | 1 |

`WRAP` has one mode for across and one for up. An image node in Blender has only one, so
if they are different, one of them is done with math on the coordinate. A cubic
projection uses the first mode for both.

### Left out

Reference objects (`OREF`), falloff (`FALL`), world coordinates (`CSYS`), the settings
for antialiasing and pixel blending (`AAST`, `PIXB`), and sticky projection (`STCK`).

## Bumps

Blender needs a height for bumps, and LightWave's own isn't published. The factors here
are estimates.

| Layer | Height |
|---|---|
| Image | Bump strength × `TAMP` × size × 0.002 |
| Procedural texture | Bump strength × `TAMP` × size × 0.1 |

- **Size** is the largest part of `SIZE`. An image on a UV map has none, so it is
  √(area of the polygons / area of their UVs).
- **A missing `TAMP`** counts as 1, or for a procedural texture as its value.
- All images of a surface share one Bump node, and each procedural texture has its own.

## Procedural textures

A procedural texture has a color or value in `VALU`. Its pattern decides how much of it
shows at each place. The parameters follow the name in `FUNC`. The documents don't
describe them, so these are from
[upstream](lightwave-handler-research.md#compared-with-upstream):

| Function | Parameters in `LWO2` and `LWO3` | Blocks in `LWOB` | Made from |
|---|---|---|---|
| Fractal Noise, Turbulence | Integer: frequencies. Floats: contrast, small scale | `TIP0`, `TFP0`, `TFP1` | Noise |
| Fractal Bumps | | `TIP0`: frequencies | Noise |
| Crumple | Integer: frequencies. Float: small scale | `TIP0`, `TFP0` | Voronoi |
| Crust | Floats: coverage, ledge level, ledge width | `TFP0`, `TFP1`, `TFP2` | Voronoi |
| Grid | Floats: line thickness, contrast | `TFP0`: line thickness | Math |
| Wood | Integer: frequencies. Floats: turbulence, ring spacing, ring sharpness | `TIP0`, `TFP0`, `TFP1`, `TFP2` | Rings, bent by noise |
| Value | None | | The same everywhere |

Integers and floats have 32 bits, and the blocks in `LWOB` have 16-bit integers.

- **Only Fractal Noise is in the test files.** There it has the 12 bytes that the table
  gives. The others were only tested with files that the validator writes.
- **The shapes are others** than in LightWave, because Blender has another noise. The
  size and the detail are the same.
- **The contrast is an estimate.** The noise is stretched around its middle, by
  2 × contrast for Fractal Noise and by 1.5 / (1 − contrast) for Turbulence.
- The ledge level of Crust and the contrast of Grid are read, but not used.

Other functions, and shaders (`SHDR`), are left out.

## Gradients

A gradient layer becomes a Color Ramp. These inputs are supported:

| Input (`PNAM`) | In Blender |
|---|---|
| Previous Layer | The brightness of the layers below |
| Weight Map | The vertex group with the name in `INAM`, or in `VMAP` if that is missing |
| Distance to Camera | View Distance |
| Incidence Angle | 0 at the edge of an object, and a right angle where it faces the camera |
| Slope | 0 where the surface is level, and a right angle at a wall |

- `FKEY` has the keys, each with five floats: the input, and the color with its alpha.
  The alpha is the opacity of the layer at that key.
- `IKEY` has how the colors change before each key: 0 linear, 1 spline, or 2 step. A
  Color Ramp has only one way. If a gradient has several, it becomes a linear ramp with
  more stops.
- A Color Ramp has room for 32 stops. Longer gradients lose some of their keys.

Gradients that depend on bumps, lights, or other objects are left out.

**No test file has a gradient layer.** These are our guesses, because the document leaves
them open:

- What 0 means for the two angles. LightWave's manual suggests this.
- The unit of the angles. They are read as radians, or as degrees if the gradient goes
  beyond 3.2.
- The block with the name of the weight map.

`sphere_with_gradient.lwo` and `UglyVertexColors.lwo` have a gradient *node*, which is
something else. It sets the surface color, but nothing is connected to its input.

## Finding images

A file has the image paths of the computer that saved it, or paths below LightWave's
content folder. BlenderLight tries these places in this order, and ignores case:

1. The stored path, if it exists on this computer.
2. The end of the stored path, below the folder of the object and up to four folders
   above it. For `Images/Ship/hull.png` it tries the whole path, then `Ship/hull.png`,
   and then `hull.png`, which is only looked for next to the object.
3. The file name, anywhere in the project folder. This is the folder above one with a
   name like "Objects" or "Scenes". Without a project folder, only the folder of the
   object is searched.
4. The file name, in the folders that you chose.

If several files have the name, the one that shares most of the stored path is used. A
whole drive or home folder is never searched as a project folder.

**Network paths:** a file could name any server, and Windows signs in to a server when a
program opens a file there. A stored path to a server is only tried if the object is on
the same one.
