# RealityRipper — releases

RealityRipper is a photogrammetry application for Windows, macOS and Linux. Give it photos
and/or videos and get back a measured, textured 3D model in (almost) any 3D format.

This repository only publishes the installers. **No release has been published yet**:
RealityRipper is in development.

## Download

Open [Releases](../../releases) and download the file for your system:

| System | First installation | Used by the app's own updater |
|---|---|---|
| Windows 10/11 (x64) | `RealityRipper-<version>-Setup.exe` | the same installer |
| macOS 14 or newer (Apple Silicon) | `RealityRipper-<version>-macOS-arm64.dmg` | `RealityRipper-<version>-macOS-arm64.zip` |
| Linux (x86_64) | `RealityRipper-<version>-x86_64.AppImage` | the same AppImage |

## First start: security warnings

The builds are not signed with paid code-signing certificates (yet), so the operating
system warns you the first time:

* **Windows:** "Windows protected your PC" → *More info* → *Run anyway*.
* **macOS:** the first open is blocked. Open *System Settings → Privacy & Security*, scroll
  down and click *Open Anyway*. Move the app to *Applications* before you start it, so that
  it can update itself.
* **Linux:** make the AppImage executable (`chmod +x RealityRipper-*.AppImage`), then run it.

## Updates

RealityRipper checks this repository for new versions by itself and offers to install them
(you can also check by hand: *Help → Check for updates*). Every update is signed. The app
installs it only if the signature matches RealityRipper's update key and the download
matches its checksum.

## Source code and licence

RealityRipper is free software, licensed under the GNU General Public License, version 3 or
later (GPL-3.0-or-later). Each release includes:

* `RealityRipper-<version>-source.tar.gz`: the complete source code of that version;
* the source code of the bundled OpenMVS engine (AGPL-3.0) and of RealityRipper's patches to it.

The "Source code (zip / tar.gz)" links that GitHub adds to every release contain only this
README, not the application.

## Engines

The [`engines/`](engines) folder holds the recipe for the OpenMVS and assimp programs that
RealityRipper ships, and the `engines` workflow builds them for every platform. Those builds
appear here as pre-releases named `engines-…`; they are not app releases.
