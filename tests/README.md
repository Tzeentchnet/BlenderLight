# Test files

`scripts/validate_blender52.py` imports every `.lwo` file in these folders:

| Folder | Files | From |
|---|---|---|
| `basic/src` | 21 | [blender-import-lwo](https://github.com/nangtani/blender-import-lwo) |
| `assimp/src` | 53 | The test models of [Assimp](https://github.com/assimp/assimp/tree/master/test) |
| `lwo_interceptor/src` | 1 | blender-import-lwo, which doesn't say who made the model |

The images are the ones that the objects refer to. Some objects refer to images
that aren't here, which tests an import without them.

## License

The test files aren't part of the add-on that users install.

- `rifle.lwo`, and the files in `LWSReferences`, are copyright of Elias Tsiantas.
  The notes next to them have the source and the terms.
- `earthCylindric.jpg` is in the
  [public domain](https://commons.wikimedia.org/wiki/File:Lambert-cylindrical-equal-area-projection.jpg).
  `earthSpherical.jpg` is from NASA.
- The other files in `assimp/src` are under the license of Assimp:

```text
Open Asset Import Library (assimp)

Copyright (c) 2006-2026, assimp team
All rights reserved.

Redistribution and use of this software in source and binary forms,
with or without modification, are permitted provided that the
following conditions are met:

* Redistributions of source code must retain the above
  copyright notice, this list of conditions and the
  following disclaimer.

* Redistributions in binary form must reproduce the above
  copyright notice, this list of conditions and the
  following disclaimer in the documentation and/or other
  materials provided with the distribution.

* Neither the name of the assimp team, nor the names of its
  contributors may be used to endorse or promote products
  derived from this software without specific prior
  written permission of the assimp team.

THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS
"AS IS" AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT
LIMITED TO, THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR
A PARTICULAR PURPOSE ARE DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT
OWNER OR CONTRIBUTORS BE LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL,
SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT
LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES; LOSS OF USE,
DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND ON ANY
THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT
(INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE
OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
```
