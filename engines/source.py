"""Collect the complete corresponding source of an engines build (AGPL-3.0 / GPL).

    python engines/source.py --out DIR [--work DIR]

Writes two files into DIR:

* ``source.tar.gz``: this recipe (``engines/``), the OpenMVS and assimp sources at the pinned
  commits (unpatched; the patches are in the recipe and ``engines/build.py`` applies them),
  and vcpkg's port recipes at the pinned commit;
* ``dependency-sources.tar``: the source archives of every library vcpkg builds into
  OpenMVS (OpenCV, Boost, CGAL, Eigen, GMP, MPFR, libjxl, ...), exactly as vcpkg downloads
  them for the Linux triplet; the other platforms use the same sources.

Together with ``engines/build.py`` they rebuild the published programs.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import tarfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
PINS = json.loads((HERE / "engines.json").read_text(encoding="utf-8"))
TRIPLET = "x64-linux-rr"


def run(cmd: list[object], **kwargs: object) -> None:
    print("+", " ".join(str(c) for c in cmd), flush=True)
    subprocess.run([str(c) for c in cmd], check=True, **kwargs)  # type: ignore[call-overload]


def fetch(repo: str, commit: str, dest: Path) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    run(["git", "init", "-q", dest])
    run(["git", "-C", dest, "remote", "add", "origin", repo])
    run(["git", "-C", dest, "fetch", "-q", "--depth", "1", "origin", commit])
    run(["git", "-C", dest, "checkout", "-q", "FETCH_HEAD"])


def archive(repo: Path, prefix: str, tar: tarfile.TarFile, work: Path) -> None:
    """Add ``repo`` at HEAD under ``prefix/`` (exactly the committed files)."""
    tmp = work / f"{prefix}.tar"
    run(["git", "-C", repo, "archive", "--format=tar", f"--prefix={prefix}/", "-o", tmp, "HEAD"])
    with tarfile.open(tmp) as inner:
        for member in inner.getmembers():
            tar.addfile(member, inner.extractfile(member) if member.isfile() else None)
    tmp.unlink()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--work", type=Path, default=Path("build-source"))
    args = ap.parse_args()
    out, work = args.out.resolve(), args.work.resolve()
    out.mkdir(parents=True, exist_ok=True)
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)

    for name in ("openmvs", "assimp", "vcpkg"):
        fetch(PINS[name]["repo"], PINS[name]["commit"], work / name)
    run([work / "vcpkg" / "bootstrap-vcpkg.sh", "-disableMetrics"])
    downloads = work / "downloads"
    run(
        [
            work / "vcpkg" / "vcpkg",
            "install",
            "--only-downloads",
            f"--x-manifest-root={work / 'openmvs'}",
            f"--x-install-root={work / 'installed'}",
            f"--overlay-triplets={HERE / 'triplets'}",
            f"--triplet={TRIPLET}",
            f"--host-triplet={TRIPLET}",
            f"--downloads-root={downloads}",
        ],
        env=dict(os.environ, VCPKG_ROOT=str(work / "vcpkg")),
    )

    with tarfile.open(out / "source.tar.gz", "w:gz") as tar:
        tar.add(HERE, arcname="recipe/engines", filter=lambda m: None if "__pycache__" in m.name else m)
        archive(work / "openmvs", "openMVS", tar, work)
        archive(work / "assimp", "assimp", tar, work)
        archive(work / "vcpkg", "vcpkg", tar, work)
    with tarfile.open(out / "dependency-sources.tar", "w") as tar:
        for f in sorted(p for p in downloads.iterdir() if p.is_file() and not p.name.endswith(".part")):
            tar.add(f, arcname=f"vcpkg-downloads/{f.name}")
    for f in sorted(out.iterdir()):
        print(f"{f.name}: {f.stat().st_size / 2**20:.1f} MiB")


if __name__ == "__main__":
    main()
