# File formats

A LightWave object is an IFF file: a `FORM` with a type, and chunks in it. A chunk has
a name of four letters, a length of 32 bits, and its data. All numbers are big-endian,
and data with an odd length is followed by one more byte.

| Type | Saved by | Layers | Blocks in a surface |
|---|---|---|---|
| `LWOB` | LightWave 5 and earlier | No | 16-bit lengths |
| `LWLO` | Modeler of LightWave 5, with all of its layers | Yes | 16-bit lengths |
| `LWO2` | LightWave 6 to 2015, Modo, and other programs | Yes | 16-bit lengths |
| `LWO3` | LightWave 2018 and later | Yes | Nested forms with 32-bit lengths |

BlenderLight goes by the type in the file, not by the file name. Other types, such as
Modo's `LXOB`, are refused. Chunks that aren't known are skipped.

## Things that all formats share

**Strings** end with a zero byte, and with a second one if the length is odd. They are
read as UTF-8, or as Windows-1252 if they aren't valid UTF-8.

**Point and polygon numbers** have 2 bytes in `LWOB`. In the later formats they have 2
bytes, or 4 bytes if the first one is `FF`.

**Tags and corner maps** (`PTAG` and `VMAD`) count polygons from the start of the last
`POLS` chunk, whatever is in it. If that chunk has bones, curves, or metaballs, they
must not go to the faces before it.

**A missing last padding byte** is accepted, because some programs leave it out.

## LWOB and LWLO

| Chunk | What is done with it |
|---|---|
| `PNTS` | Points |
| `SRFS` | Surface names. Polygons count them from 1. |
| `POLS` | Polygons, each with its surface |
| `PCHS` | Polygons that are subdivided |
| `CRVS` | Curves, see [Geometry](geometry.md#curves) |
| `SURF` | A surface, see [Materials](materials.md) |
| `LAYR` | The start of a layer, only in `LWLO` |

Details of the surface blocks:

- `VLUM`, `VDIF`, `VSPC`, `VRFL`, and `VTRN` are floats, and win over the integers in
  `LUMI`, `DIFF`, `SPEC`, `REFL`, and `TRAN`. An integer of 256 is 100%.
- A value that is missing is zero. This includes diffuse, so a surface without `DIFF`
  and `VDIF` is black.
- Of `FLAG`, the bits for luminous and smoothing are used. Luminous only counts if the
  surface has no luminosity value.
- Smoothing is off without its bit, even if the surface has an angle in `SMAN`. If the
  bit is set and there is no angle, 89.5 degrees is used.
- The wrap modes in `TWRP` are 0 black, 1 clamp, 2 repeat, and 3 mirror. `LWO2` has the
  same modes in another order.
- `TFRQ` and `TSP0` to `TSP2` are old names of `TIP0` and `TFP0` to `TFP2`.

**Left out:** shaders (`SHDR`, `SDAT`), falloff and velocity of textures (`TFAL`,
`TVEL`), world coordinates, the seam of a reflection image (`RSAN`), edges and glow
(`EDGE`, `GLOW`), and the other bits of `FLAG`. An image name that ends in
"(sequence)" or "(clip)" isn't found, because no file has that name.

**Background layers:** the lowest bit of the flags in `LAYR` is 1 for a layer in the
foreground, and 0 for one in the background. In `LWO2` the same bit means *hidden*.
Background layers are imported as hidden objects.

**Detail polygons:** a negative surface number means that detail polygons follow. The
document advises to ignore them. BlenderLight imports them like any other polygon, so
that nothing is lost, but a detail polygon with the same points as another is left out.

## LWO2

| Chunk | What is read | What is left out |
|---|---|---|
| `LAYR` | Number, hidden flag, pivot, name, parent | |
| `PNTS` | Points | |
| `POLS` | `FACE`, `PTCH`, `SUBD`, `BONE`, `CURV` | `MBAL` |
| `TAGS` | All | |
| `PTAG` | `SURF`, `PART`, `SMGP`, `BONE`, `BNUP` | `COLR`, and others |
| `VMAP` | `TXUV`, `WGHT`, `MORF`, `SPOT`, `RGB `, `RGBA`, `NORM`, `PICK` | `MNVW`, `MBAL`, and others |
| `VMAD` | `TXUV`, `RGB `, `RGBA`, `NORM`, and `WGHT` with the name "Edge Weight" | Other weights, and others |
| `CLIP` | `STIL`, `STCC`, `ISEQ`, `ANIM`, `XREF` | Changes to the image, such as `CONT` and `NEGA` |
| `SURF` | See below | The source surface, see below |
| `ENVL`, `BBOX`, `VMPA`, `DESC`, `TEXT`, `ICON` | | All |

If the first points come before a `LAYR` chunk, they get a layer of their own.

**Clips:** of a sequence (`ISEQ`) the first image is used, and of `ANIM` the file name.
The first of these blocks that is known counts, later ones are ignored.

**Surface blocks that are read:** `COLR`, `DIFF`, `LUMI`, `SPEC`, `REFL`, `TRAN`,
`GLOS`, `RIND`, `RBLR`, `BUMP`, `SMAN`, `RFOP`, `RIMG`, and `BLOK`.

**Surface blocks that are left out:** `TRNL`, `TBLR`, `SHRP`, `TROP`, `TIMG`, `RSAN`,
`SIDE`, `CLRH`, `CLRF`, `ADTR`, `GLOW`, `GVAL`, `LINE`, `ALPH`, `VCOL`, and the nodes in
`NODS`.

**Source surface:** a surface can name another one that it takes its values from. That
name is skipped, so a value that is only in the source surface is missing.

**Envelopes:** a block that can change over time has its value first and the number of
the envelope after it. The value is used, and the envelope isn't.

## LWO3

The geometry is in the same chunks as in `LWO2`, and the same code reads it. Clips and
surfaces are different. [The structure of LWO3](lwo3.md) describes them.

## Where files differ from the documents

| Subject | The document | The files |
|---|---|---|
| Smoothing angle in `LWOB` | Degrees | Radians. The test files have 1.562, which is 89.5 degrees. |
| Points in `LWO2` | Relative to the pivot of the layer | Not relative to it. `hierarchy.lwo` and `hierarchy_smoothed.lwo` have four layers with exactly the same points and other pivots. |
| Vertex normals | Not mentioned | `VMAP` and `VMAD` of the type `NORM`. In files from Modo they are mirrored, see [Geometry](geometry.md#normals). |
| Catmull-Clark surfaces | Not mentioned | `POLS` of the type `SUBD`. No test file has them. |

The documents that this compares with are listed in the
[references](lightwave-handler-research.md#format-documents).

## Known faults

Both are about [bones](geometry.md#bones), which no test file has:

- **The roll of a bone** is often wrong. It is made from the up direction in `BNUP`, but
  a vertical bone gets the same roll for each of the four level directions.
- **Bones in more than one `POLS` chunk** of a layer get the wrong names and rolls. Their
  tags are counted from the first bone of the layer, not from the start of the last
  chunk.
