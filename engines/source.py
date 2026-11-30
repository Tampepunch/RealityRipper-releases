"""Collect the complete corresponding source of an engines build (AGPL-3.0 / GPL).

    python engines/source.py --out DIR [--work DIR]

Writes two files into DIR:

* ``source.tar.gz``: this recipe (``engines/``), the OpenMVS and assimp sources at the pinned
  commits (unpatched; the patches are in the recipe and ``engines/build.py`` applies them),
  vcpkg's port recipes at the pinned commit, and the parts of LLVM that build the OpenMP
  runtime linked into the macOS programs;
* ``dependency-sources.tar``: the source archives of every library vcpkg builds into
  OpenMVS (OpenCV, Boost, CGAL, Eigen, GMP, MPFR, libjxl, ...), exactly as vcpkg downloads
  them for the Linux triplet;
* ``dependency-sources.json``: the vcpkg ports (with versions) those archives are for, and
  the archives' SHA-256. The engines workflow checks that the ports every platform's build
  installed (``BUILDINFO.json``) are all in this list before it publishes anything.

Together with ``engines/build.py`` they rebuild the published programs.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import tarfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
PINS = json.loads((HERE / "engines.json").read_text(encoding="utf-8"))
TRIPLET = "x64-linux-rr"


def run(cmd: list[object], **kwargs: object) -> subprocess.CompletedProcess[str]:
    print("+", " ".join(str(c) for c in cmd), flush=True)
    return subprocess.run([str(c) for c in cmd], check=True, text=True, **kwargs)  # type: ignore[call-overload]


#: one entry of vcpkg's install plan: "  * boost-math[core]:x64-linux-rr@1.92.0#1"
PLAN_ENTRY = re.compile(r"^\s+\*?\s*([a-z0-9-]+)(?:\[[^\]]*\])?:[a-z0-9-]+@([^\s#]+)", re.MULTILINE)


def fetch(repo: str, commit: str, dest: Path, sparse: list[str] | None = None) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    run(["git", "init", "-q", dest])
    run(["git", "-C", dest, "remote", "add", "origin", repo])
    if sparse:  # only these folders (LLVM is far too big to fetch whole)
        run(["git", "-C", dest, "sparse-checkout", "set", "--cone", *sparse])
        run(["git", "-C", dest, "fetch", "-q", "--depth", "1", "--filter=blob:none", "origin", commit])
    else:
        run(["git", "-C", dest, "fetch", "-q", "--depth", "1", "origin", commit])
    run(["git", "-C", dest, "checkout", "-q", "FETCH_HEAD"])


def archive(repo: Path, prefix: str, tar: tarfile.TarFile, work: Path, paths: list[str] | None = None) -> None:
    """Add ``repo`` at HEAD (or only ``paths`` of it) under ``prefix/`` (exactly the committed files)."""
    tmp = work / f"{prefix}.tar"
    run(["git", "-C", repo, "archive", "--format=tar", f"--prefix={prefix}/", "-o", tmp, "HEAD", *(paths or [])])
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
    llvm = PINS["llvm-openmp"]
    fetch(llvm["repo"], llvm["commit"], work / "llvm-project", sparse=llvm["paths"])
    run([work / "vcpkg" / "bootstrap-vcpkg.sh", "-disableMetrics"])
    downloads = work / "downloads"
    plan = run(
        [
            work / "vcpkg" / "vcpkg",
            "install",
            "--only-downloads",
            f"--x-manifest-root={HERE / 'openmvs'}",  # the manifest engines/build.py uses
            f"--x-install-root={work / 'installed'}",
            f"--overlay-triplets={HERE / 'triplets'}",
            f"--triplet={TRIPLET}",
            f"--host-triplet={TRIPLET}",
            f"--downloads-root={downloads}",
        ],
        env=dict(os.environ, VCPKG_ROOT=str(work / "vcpkg")),
        capture_output=True,
    )
    print(plan.stdout, plan.stderr)
    ports = dict(PLAN_ENTRY.findall(plan.stdout))
    if not ports:
        raise SystemExit("could not read vcpkg's install plan")

    with tarfile.open(out / "source.tar.gz", "w:gz") as tar:
        tar.add(HERE, arcname="recipe/engines", filter=lambda m: None if "__pycache__" in m.name else m)
        archive(work / "openmvs", "openMVS", tar, work)
        archive(work / "assimp", "assimp", tar, work)
        archive(work / "vcpkg", "vcpkg", tar, work)
        archive(work / "llvm-project", "llvm-project", tar, work, llvm["paths"])
    archives = sorted(p for p in downloads.iterdir() if p.is_file() and not p.name.endswith(".part"))
    with tarfile.open(out / "dependency-sources.tar", "w") as tar:
        for f in archives:
            tar.add(f, arcname=f"vcpkg-downloads/{f.name}")
    listing = {
        "triplet": TRIPLET,
        "vcpkg": PINS["vcpkg"],
        "ports": dict(sorted(ports.items())),
        "archives": {f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in archives},
    }
    (out / "dependency-sources.json").write_text(json.dumps(listing, indent=2) + "\n", encoding="utf-8")
    for f in sorted(out.iterdir()):
        print(f"{f.name}: {f.stat().st_size / 2**20:.1f} MiB")


if __name__ == "__main__":
    main()
