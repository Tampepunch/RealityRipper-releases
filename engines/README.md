# Engines

RealityRipper runs two external engines as separate programs:

* [OpenMVS](https://github.com/cdcseacave/openMVS): dense point cloud, mesh, refinement and
  texture (`InterfaceCOLMAP`, `DensifyPointCloud`, `ReconstructMesh`, `RefineMesh`,
  `TextureMesh`). Licence: AGPL-3.0 (it links CGAL, GPL-3.0-or-later).
* [assimp](https://github.com/assimp/assimp): the `assimp` command-line tool for FBX, 3DS, X,
  STEP and X3D export. Licence: BSD-3-Clause.

This folder is the complete recipe for the programs RealityRipper ships. The `engines`
workflow (`.github/workflows/engines.yml`) builds them for Linux x86_64, Windows x64 and macOS
on Apple Silicon and publishes them as the pre-release `engines-<recipe id>`, together with
their complete source. The recipe id is a hash of this folder without its `*.md` files
(documentation does not change what is built).

| File | Purpose |
|---|---|
| `engines.json` | pinned commits: OpenMVS `v2.4.0`, assimp `v6.0.6`, vcpkg `2026.10.16`, and LLVM `llvmorg-23.1.6` (only the folders that build the OpenMP runtime, for macOS); patches; tools |
| `openmvs/README.md` | the OpenMVS patches and the texture bugs of 2.4.0 they fix, in detail |
| `openmvs/patches/0001-upstream-eeedab7-texture-fixes.patch` | OpenMVS's own commit `eeedab7` (2026-02-27, not in a release yet): fixes black textures, a seam-levelling abort and oversized texture atlases |
| `openmvs/patches/0002-opencv-before-4.11-jpegxl-guard.patch` | lets OpenMVS build against OpenCV older than 4.11 (harmless with newer) |
| `openmvs/patches/0003-windows-keep-redirected-stdout.patch` | Windows: the tools print to a redirected stdout instead of a console of their own, so the program running them gets their progress and error messages |
| `openmvs/vcpkg.json` | OpenMVS's dependency manifest: upstream's, with OpenCV reduced to what the tools use (core, imgproc, imgcodecs, calib3d and the image codecs). Upstream keeps OpenCV's default features, which on Linux build GTK and the whole X11 stack from source for `highgui`, plus DNN, G-API and video capture, none of which the tools use |
| `triplets/` | vcpkg triplets: static libraries, release only; static C runtime on Windows; macOS 14+ |
| `build.py` | builds both engines, collects licence files, checks that each program needs only system libraries and starts, printing its banner into a pipe; lists the vcpkg ports it built in `BUILDINFO.json` |
| `source.py` | collects the complete corresponding source (recipe, OpenMVS, assimp, vcpkg recipes, library sources) and lists the ports those sources are for |
| `check_sources.py` | run before publishing: every port any platform built must be covered by the published library sources |
| `RELEASE_NOTES.md` | text of the engines pre-releases |

Build locally (needs CMake, Ninja, a C++ compiler, git; on Windows Visual Studio 2022). On
macOS, `build.py` also builds LLVM's OpenMP runtime (`libomp.a`) for macOS 14 from the pinned
LLVM source, because Apple's clang has none and Homebrew's is built for newer macOS versions;
the programs then run multi-threaded and still start on macOS 14 (both are checked):

```bash
python engines/build.py --out dist/engines --work build-engines
```

The first build compiles OpenCV, Boost, CGAL and the other libraries through vcpkg and takes
about an hour; `VCPKG_BINARY_SOURCES` can point to a cache for later builds.

The patches modify OpenMVS and are licensed under the AGPL-3.0 like OpenMVS itself.
