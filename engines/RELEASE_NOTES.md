**Not an app release.** These are the engines that RealityRipper runs as separate programs,
built for each platform by the `engines` workflow of this repository from the recipe in
[`engines/`](../../tree/main/engines). RealityRipper's own releases include them; to install
RealityRipper, download the [latest release](../../releases/latest).

| File | Contents |
|---|---|
| `…-linux-x86_64.tar.gz`, `…-windows-x86_64.zip`, `…-macos-arm64.tar.gz` | OpenMVS tools and the assimp command-line tool, statically linked, with their licence files |
| `…-source.tar.gz` | the recipe, OpenMVS and assimp sources at the pinned commits, vcpkg's port recipes, and the parts of LLVM that build the OpenMP runtime of the macOS programs |
| `…-dependency-sources.tar` | the source archives of every library linked into OpenMVS |
| `…-dependency-sources.json` | which vcpkg ports (and versions) those archives are for, with their SHA-256 |

OpenMVS is licensed under the AGPL-3.0 (it links CGAL, GPL-3.0-or-later); assimp under the
BSD-3-Clause licence. The two source files are the complete corresponding source of these builds.
