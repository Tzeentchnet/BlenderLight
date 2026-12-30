# The structure of LWO3

We found no public document of `LWO3`. This is what the six `LWO3` test files have.
They have 61 surfaces, all with a Standard material and with the number 1700 in `VERS`,
so other materials, nodes, and versions are missing here. Three.js also reads this
format, see the [references](lightwave-handler-research.md#other-programs).

## The whole file

```text
FORM LWO3
  OTAG          a type and a name, such as TXUV and "Texture"
  TAGS          the same as in LWO2, and so are the next ones
  LAYR
  PNTS
  BBOX
  VMPA, VMAP
  POLS
  PTAG
  VMPA, VMAD
  FORM CLIP     one for each image
  FORM SURF     one for each surface
```

`LAYR` to `VMAD` repeat for each layer. `OTAG` isn't in the `LWO2` document. It is
skipped, because the maps have the same names.

## Forms and unnamed blocks

A block with a name has a length of 32 bits, and one more byte if that is odd. A `FORM`
has its type first and then more blocks.

Many forms start with a block whose name is four spaces. It has the main value of the
form. For example, `FORM OPAC` has such a block with the type and the opacity. The data
of that block is the same as in the `LWO2` block with the name of the form.

## Clips

```text
FORM CLIP
  "    "        the number of the clip, 32 bits
  FORM STIL
    "    "      the path of the image
  FLAG
```

The test files only have still images. Clips of another type are left out, with a
warning.

## Surfaces

```text
FORM SURF
  "    "        the name of the surface, and the name of its source surface
  VERS
  SMAN          optional, the same as in LWO2
  SIDE          optional, the same as in LWO2
  FORM NODS     the nodes
    FORM NROT   how the node editor looked
    NVER
    FORM NNDS   each node is an NSRV and the FORM NTAG after it
      NSRV      the type of the node, such as "Standard"
      FORM NTAG
        NRNM    the type again
        NNME    the name of this node, such as "Standard (1)"
        NCRD    its place in the editor
        NMOD
        FORM NDTA
          FORM SATR
            FORM META
              VERS
              ENUM
              FORM ADAT
                FORM ENTR   one for each setting, see below
        NPRW, NPLA or NCOM
    FORM NCON   the connections
      INME      the node that gets something
      IINM      its input
      IINN      the node that gives it
      IONM      the output of that node
  FORM SSHA     the shader of the surface, "Photoreal Integrator"
    SSHN        its name
    FORM SSHD   its settings, also as FORM ENTR
```

The order of `SMAN`, `SIDE`, and the forms isn't always this one. The names in this map
are what we think that the blocks are for.

Every surface in the test files has the nodes Surface, Input, and Standard. The only
connection is from the output Material of Standard to the input Material of Surface.

## Settings

Each setting is an entry with a name:

```text
FORM ENTR
  NAME          "Color"
  FLAG
  TAG           pairs of strings, such as FORMAT and "Percent"
  FORM VALU
    "    "      the type, such as "vparam3"
    FORM VALU
      "    "    how many numbers, 32 bits, and then each number as a 64-bit float
    FORM TXTR   optional, the texture
      FORM BLOK one for each layer
```

| Type | Value |
|---|---|
| `vparam3` | Three numbers, for a color or vector |
| `vparam` | One number |
| `double` | A 64-bit float, in the block with the type |
| `int` | An integer of 32 bits, in the block with the type |
| `ClipID` | A clip. The block has nothing after the type if there is none. |

A Standard node has these entries. The ones that BlenderLight uses are in bold:

> **Color**, **Luminosity**, **Diffuse**, **Specular**, **Glossiness**,
> **Reflection**, **Transparency**, **Refraction Index**, Refraction Blur,
> Translucency, Color Highlight, Color Filter, Diffuse Sharpness, **Bump** (only its
> texture), **Bump Height**

If a material has entries with the names Roughness and Metallic, they are used too. No
test file has them.

The shader has the entries AlphaChannel, ConstantAlpha, Glossy Reflections, Reflection
Options, Refraction Options, Reflection Map Seam Angle, Reflection Map Image, Refraction
Map Seam Angle, and Refraction Map Image. They are all left out, so an `LWO3` surface
never has a reflection image.

## Texture layers

```text
FORM BLOK
  FORM IMAP     or FORM PROC for a procedural texture
    "    "      the ordinal, which sorts the layers
    CHAN        always "txtr", the channel is the entry that the texture is in
    FORM OPAC   the type and the opacity
    ENAB
    NEGA
  FORM TMAP
    FORM CNTR, FORM SIZE, FORM ROTA, FORM FALL
    OREF
    CSYS
  AXIS
  PROJ, IMAG, WRAP, FORM WRPW, FORM WRPH, VMAP, AAST, PIXB    of an image
  VALU, FORM FUNC                                             of a procedural texture
```

An `IMAG` of 0 means that the layer has no image. The parameters in `FORM FUNC` are the
same as in `LWO2`.

## How BlenderLight finds the values

It doesn't follow the connections. It takes every `FORM ENTR` in the surface, at any
depth, and uses the ones with a known name. That works for a surface with one material.
If a surface has more than one, the last value of each name wins, and the texture layers
of all of them are stacked.
