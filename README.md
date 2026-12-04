# RealityRipper — releases

RealityRipper is a photogrammetry application for Windows, macOS and Linux. Give it photos
and/or videos and get back a measured, textured 3D model in (almost) any 3D format.

This repository only publishes the installers. RealityRipper is in **beta**:
[Releases](../../releases) lists every version, newest first, each with what it can do and its
known limitations. It reads photos in almost any format and, from 0.1.0b4 on, HEIC photos and
videos too, with your system's own decoders ([below](#heic-photos-and-videos)).

## Download

Open [Releases](../../releases) and download the file for your system:

| System | First installation | Used by the app's own updater |
|---|---|---|
| Windows 10/11 (x64) | `RealityRipper-<version>-Setup.exe` | the same installer |
| macOS 14 or newer (Apple Silicon) | `RealityRipper-<version>-macOS-arm64.dmg` | `RealityRipper-<version>-macOS-arm64.zip` |
| Linux x86_64 with glibc 2.35 or newer (Ubuntu 22.04, Debian 12, Fedora 36 or newer) | `RealityRipper-x86_64.AppImage` (up to 0.1.0b3 `RealityRipper-<version>-x86_64.AppImage`) | the same AppImage |

The AppImage has no version in its name: it keeps its name when it updates itself, and
*Help → About* shows the version.

## First start: security warnings

The builds are not signed with paid code-signing certificates (yet), so the operating
system warns you the first time:

* **Windows:** "Windows protected your PC" → *More info* → *Run anyway*.
* **macOS:** the first open is blocked. Open *System Settings → Privacy & Security*, scroll
  down and click *Open Anyway*. Move the app to *Applications* before you start it, so that
  it can update itself.
* **Linux:** make the AppImage executable (`chmod +x RealityRipper-x86_64.AppImage`), then run
  it. It needs FUSE, which desktop systems have; without it, run it with
  `--appimage-extract-and-run`.

## HEIC photos and videos

RealityRipper reads them with your system's own decoders, so its downloads contain no HEVC or
H.264 decoder of their own. When a file cannot be read, the app says what to install.

* **Windows:** H.264 videos (most cameras and phones) need nothing. HEIC photos need the *HEIF
  Image Extensions* and the *HEVC Video Extensions* from the Microsoft Store (many PCs have the
  latter already), HEVC videos the HEVC Video Extensions, AV1 and VP9 videos their extensions;
  the app links the one that is missing. Other videos are read with FFmpeg if it is installed
  (`winget install --id Gyan.FFmpeg -e`). N editions of Windows need the Media Feature Pack.
* **macOS:** HEIC photos, MP4 and MOV videos (H.264, HEVC, ProRes) and, from macOS 15 on, a
  camcorder's MTS files need nothing. Other videos, such as MKV or AVI, are read with FFmpeg
  from Homebrew (`brew install ffmpeg`).
* **Linux:** the app uses FFmpeg and libheif's tools from your distribution, for example
  `sudo pacman -S ffmpeg libheif` on Arch and CachyOS, or
  `sudo apt install ffmpeg libheif-examples libheif-plugin-libde265` on Ubuntu 24.04. On
  Fedora, HEVC needs the full FFmpeg and `libheif-freeworld` from RPM Fusion; the app says so
  when it meets such a file. After installing, add the files again; no restart is needed.

## Updates

RealityRipper checks this repository for new versions by itself and offers to install them
(you can also check by hand: *Help → Check for updates*). Every update is signed. The app
installs it only if the signature matches RealityRipper's update key and the download
matches its checksum. `SHA256SUMS.txt` in each release lists the checksums of all its files.

## Command line

Everything the app does can also be run from a terminal, for scripts and batch work. Call
the program below with a command; without one it opens the desktop app.

| System | Program |
|---|---|
| Windows | `realityripper-cli.exe` in the installation folder (by default `%LOCALAPPDATA%\Programs\RealityRipper`) |
| macOS | `/Applications/RealityRipper.app/Contents/MacOS/RealityRipper` |
| Linux | the AppImage itself |

`--help` lists the commands: for example `new`, `add` and `run` build a model, `export` writes
it in any of the export formats, and `measure` and `scale` measure and set the true scale
between two points given in model coordinates (`--a X Y Z --b X Y Z`; the desktop app shows
the coordinates of every point you pick). `<command> --help` explains a command.

## Source code and licence

RealityRipper is free software, licensed under the GNU General Public License, version 3 or
later (GPL-3.0-or-later). Each release includes:

* `RealityRipper-<version>-source.tar.gz`: the complete source code of that version;
* `appimage-runtime-<tag>-source.tar.gz`: the source of the runtime at the start of the
  AppImage (it contains libfuse, LGPL-2.1);
* `THIRD_PARTY_NOTICES-<platform>.txt`: every component an installer contains, with its licence.

The bundled engines (OpenMVS, AGPL-3.0, with RealityRipper's patches; assimp, BSD-3-Clause)
come from an `engines-…` pre-release of this repository, which carries their complete source;
each release names the one it uses.

The "Source code (zip / tar.gz)" links that GitHub adds to every release contain only this
README, not the application.

## Engines

The [`engines/`](engines) folder holds the recipe for the OpenMVS and assimp programs that
RealityRipper ships, and the `engines` workflow builds them for every platform. Those builds
appear here, with their complete source, as pre-releases named `engines-…`; they are not app
releases, and a published one is never replaced or deleted while an app release uses it.
