# Third-party notices

`pljxl.exe` built by this project is statically linked against the open-source
components listed below. Their license texts are bundled with the binary
distribution (`pljxl-<version>-windows-x64.zip`, in `licenses/`) and are also
present in the corresponding source directories / submodules.

## Components linked into the binaries

| Component | Revision | License | Copyright / project |
|---|---|---|---|
| **libjxl** (JPEG XL reference implementation) | `191cf7e1` (v0.13.0 + post-release fixes, 2026-12-16; reports 0.14.0) | BSD-3-Clause (+ `PATENTS` additional patent grant) | Copyright (c) the JPEG XL Project Authors — https://github.com/libjxl/libjxl |
| **Highway** | `457c8917` | Apache-2.0 OR BSD-3-Clause (one contrib file under CC0-1.0) | Copyright (c) the Highway Authors / Google LLC — https://github.com/google/highway |
| **Brotli** | `db24a98a` | MIT | Copyright (c) 2009, 2010, 2013-2016 by the Brotli Authors — https://github.com/google/brotli |
| **skcms** | `96d9171c` | BSD-3-Clause | Copyright (c) 2018 Google Inc. — https://github.com/google/skcms |

- `libjxl` is built with the bundled `highway`, `brotli` and `skcms`
  submodules. Only the core libraries (`jxl`, `jxl_cms`, `jxl_threads`) and
  their dependencies are linked; `lib/extras`, the upstream tools and the
  `skcms`-alternative CMS `lcms2` are not built or linked.
- `JxlEncoderAddJPEGFrame` (lossless JPEG transcoding) is part of the core
  `jxl` library, so libjpeg-turbo is not required or linked.
- `pljxl.exe` additionally uses Windows Imaging Component (WIC) and other
  Windows system DLLs provided by the operating system; those are not
  redistributed with this project.

### Not linked into the binaries of this build

The following libjxl submodules are not initialized by the build and are not
compiled or linked:

- **Little CMS 2** (MIT) — only used when `JPEGXL_ENABLE_SKCMS=OFF`
- **sjpeg** (Apache-2.0) — only used for the optional `JPEGXL_ENABLE_SJPEG`
- **libpng** / **zlib** — only used by the upstream tools
- **libjpeg-turbo** — only used by the upstream tools (`cjxl` / `djxl`)
- **googletest** / **testdata** — tests only

## Test-only dependencies (not part of the distributed binaries)

`tests/requirements.txt` installs packages into a local Python virtual
environment for generating synthetic test images and running the test-suite.
They are not linked into or distributed with the executables:

- Pillow — MIT-CMU License
- numpy — BSD-3-Clause (with 0BSD, MIT, Zlib and CC0-1.0 components)
- tifffile — BSD-3-Clause
- imagecodecs — BSD-3-Clause (its wheels bundle additional codecs under their
  own permissive licenses; used for decoding/encoding JPEG XL in the tests)

The test helper `jxlprobe.exe` (built only for the test-suite, not
distributed) links the same libjxl static libraries as `pljxl.exe`.

## License files bundled with the binaries

`dist/licenses/` in `pljxl-<version>-windows-x64.zip` contains:

- `jxl-LICENSE` — BSD-3-Clause license of libjxl
- `jxl-PATENTS` — additional patent grant from the libjxl project
- `LICENSE.highway` — Apache-2.0, BSD-3-Clause and CC0-1.0 texts for Highway
- `LICENSE.brotli` — MIT license of Brotli
- `LICENSE.skcms` — BSD-3-Clause license of skcms
- `LICENSE.pltools-common` — BSD-3-Clause license of the vendored pltools common core

The zip also includes `LICENSE` and this `THIRD_PARTY_NOTICES.md`.

## Notes

- The libjxl source tree is used unmodified as a git submodule pinned to
  `191cf7e134add38459a460624ddb5fe7a16a176c` (v0.13.0 plus post-release fixes
  from main; upstream reports 0.14.0). Its `LICENSE` and `PATENTS` files are
  kept in the submodule.
- The pljxl-specific code in this repository is licensed under the
  BSD-3-Clause license, Copyright (c) 2026 QQK; see `LICENSE`. Generic helpers
  come from the separate **pltools common core** project
  (https://github.com/QuunQuickKick/plcommon), also BSD-3-Clause, Copyright (c)
  2026 QQK, vendored at a fixed commit under `common/pltools-common/` (see
  `common/pltools-common.pin.json`). Its license text is bundled as
  `licenses/LICENSE.pltools-common`.
- XMP metadata is copied as raw bytes by this project's own code; no
  third-party XMP toolkit or SDK is used.
- The executables are built with MSVC and statically link the Microsoft C/C++
  runtime; redistribution of that runtime is covered by the Microsoft Visual
  Studio license terms and requires no separate open-source notice.
- `DxO` and `PhotoLab` are trademarks of DxO Labs. `Google`, `libjxl` and
  `JPEG XL` are trademarks or projects of Google LLC. This is an unofficial
  project and is not affiliated with, sponsored by, or endorsed by DxO Labs
  or Google LLC.
