# OpenMVS in the engines

RealityRipper runs the OpenMVS command-line tools (`InterfaceCOLMAP`, `DensifyPointCloud`,
`ReconstructMesh`, `RefineMesh`, `TextureMesh`) as separate programs. This folder holds what
`engines/build.py` builds them from, besides the pins in `engines.json`:

| Item | Purpose |
|---|---|
| Upstream | <https://github.com/cdcseacave/openMVS>, tag `v2.4.0` (commit `58117204`), AGPL-3.0 |
| `patches/0001-upstream-eeedab7-texture-fixes.patch` | **Required.** Upstream's own commit `eeedab7` (branch `develop`, 2026-02-27), which no release contains yet. It fixes three texture bugs of 2.4.0: black textures, a seam-levelling crash and oversized texture atlases (below) |
| `patches/0002-opencv-before-4.11-jpegxl-guard.patch` | lets OpenMVS build against OpenCV older than 4.11; harmless with newer |
| `patches/0003-windows-keep-redirected-stdout.patch` | **Required on Windows.** The tools keep a redirected stdout, so RealityRipper receives their progress and error messages (below) |
| `vcpkg.json` | the libraries: upstream's manifest with OpenCV reduced to what the tools use (see the file) |

The patches modify OpenMVS and are under its licence (AGPL-3.0). Patch 0001 is upstream's
code, taken unchanged except that its `.gitignore` hunk is left out.

## The texture bugs of 2.4.0 (fixed by patch 0001)

### Black textures
Symptom: with TextureMesh's default options (global and local seam levelling on) the texture
atlas is ~25–40 % black and the textured faces sample those black areas, so the model looks
black with coloured specks. With `--global-seam-leveling 0 --local-seam-leveling 0` the
texture is correct. Other projects hit the same problem with the official 2.4.0 release.

Cause: OpenMVS 2.4.0 changed `Sampler::Sample` to take the stored pixel type (`ITYPE`) and
the result type (`OTYPE`) separately, but `TImage<TYPE>::sample<SAMPLER, INTERTYPE>` passes
`INTERTYPE` for both. Sampling an `Image8U3` as `Color` (3 floats) therefore reinterprets the
bytes as floats. Seam levelling samples the source photos that way, so its colour
corrections are garbage. The fix passes the image's own `TYPE` as `ITYPE`. Images that
are already float (RefineMesh) behave as before. The photometric normal refinement
(`Scene::EstimatePointCloudNormals`) samples 8-bit images the same way and is fixed too.

### Seam-levelling crash
`MeshTexture::GlobalSeamLeveling` gives every vertex one row of the solution vector per
patch it belongs to, but in 2.4.0 it only finds the patches of seam vertices plus the patch
of the last face seen. A vertex where two patches touch only at that vertex therefore lacks a
row for one of them; colouring that patch calls `unordered_map::at` with a missing key inside
an OpenMP loop, and TextureMesh aborts. Upstream now assigns the rows from the faces
themselves.

### Oversized texture atlases
When the patches do not fit into the first atlas size, `MeshTexture::GenerateTexture`
retries with a bigger size, but 2.4.0 uses `MAXF(2 × size, max-texture-size)` instead of
`MINF`. The retry therefore jumps straight to `--max-texture-size` (8192 by default), for
example 8192 × 8192 where the next size up, 2048 × 2048, would have been enough. When the
sizes are not powers of two the atlas can even exceed the limit.

### History of the fix
RealityRipper's synthetic benchmark found the black textures, and we first shipped our own one-line
patch. On 2026-11-30 we found that the OpenMVS maintainer had made the identical change on
2026-02-27, in commit `eeedab7` ("texture: fix corner case in global seam leveling logic"),
together with the two other fixes. No release contains it yet (newest tag `v2.4.0`,
2026-01-20), so patch 0001 is now that upstream commit
(RealityRipper's decision record ADR-023). Nothing needs to be reported upstream.

### Verification (RealityRipper's synthetic benchmark)
* Our one-line patch versus unpatched 2.4.0: the face colours of the textured model correlate
  with the source photos at r ≈ 0.7–0.8 (r ≈ 0 before), and the near-black share of the
  atlas drops from ~35 % to under 1 %.
* Upstream `eeedab7` versus our one-line patch, same mesh and options as the pipeline:
  near-black share 0 %, one 2048 × 2048 atlas, and per-face colours equal within
  TextureMesh's run-to-run variation (r = 0.992–0.998 per channel and a mean difference of
  2.2/255, both between the two builds and between two runs of the same build; the
  multi-threaded view selection is not bit-for-bit repeatable).
* Atlas size, same scene with `--texture-size-multiple 100` so that the first size does not
  fit: 2.4.0 with our one-line patch made an 8192 × 8192 atlas, `eeedab7` a 3800 × 3800 one
  (4.6 times fewer pixels).
* RealityRipper's unit tests cover its own safety net (below).

Safety net for unpatched builds (for example an OpenMVS 2.4.0 the user installed): if
TextureMesh crashes with seam levelling on, or the atlas comes out more than 5 % near-black,
RealityRipper's texture stage textures again without seam levelling and reports a warning.

## Output on Windows (patch 0003)
Symptom: run by another program with stdout connected to a pipe, every Windows build of
OpenMVS 2.4.0 prints nothing into the pipe, not even its banner. The engines workflow's start
check found it: `InterfaceCOLMAP.exe --help` "did not start properly", with empty output.
RealityRipper would have shown no progress during the dense, mesh and texture stages, and no
error message when a tool failed.

Cause: in MSVC builds, `LogConsole::Open()` (`libs/Common/Log.cpp`), which every tool calls
first, allocates a console and reopens stdin, stdout and stderr on `CONIN$`/`CONOUT$`,
whatever they were connected to. The messages and the progress lines then go to that console:
a hidden one when the program was started without a window, as RealityRipper starts it.
Linux and macOS builds print to stdout and are not affected.

Fix: when stdout is already a pipe or a file, the console log prints there and nothing is
reopened; `Close()` then has nothing to close. Run from a terminal, the tools behave as
before. Upstream's `develop` has the same idea behind a debug switch (`_HEADLESS_DEBUG`,
2026), not in a release. The patch also prints log messages with `"%s"` instead of using them
as the `printf` format, which upstream has since fixed too (a `%` in a message was undefined
behaviour).

Verification: the start check runs every tool with stdout and stderr connected to pipes and
requires the OpenMVS banner in what it reads; it failed before the patch.

### When OpenMVS releases a new version
If `git tag --contains eeedab7` (in a full clone of OpenMVS) lists the new tag: set the tag
and commit in `engines.json`, delete patch 0001 (and drop it from `engines.json`), check
whether patches 0002 and 0003 still apply or are still needed (0003: does a Windows tool,
run with its output in a pipe, print there?), let the workflow build, and run
RealityRipper's benchmark integration test against the new engines before RealityRipper pins
them. RealityRipper keeps its safety net either way.

## Licence obligations
OpenMVS is AGPL-3.0, and it links CGAL (GPL-3.0-or-later). Every engines release therefore
carries the complete corresponding source: this recipe, OpenMVS at the pinned commit (the
patches are applied by `build.py`) and the source of every library linked into it
(`../source.py`).
