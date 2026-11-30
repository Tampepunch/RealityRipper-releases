"""Check that the published dependency sources cover every platform's engines build.

    python engines/check_sources.py ASSETS_DIR

``ASSETS_DIR`` holds what the engines workflow is about to publish: one
``RealityRipper-engines-<id>-<platform>.(tar.gz|zip)`` per platform and
``RealityRipper-engines-<id>-dependency-sources.json`` (written by ``engines/source.py``).
Each build lists the vcpkg ports it installed in ``engines/BUILDINFO.json``; a port that
the dependency sources lack (for example one only Windows needs) would leave that build
without its corresponding source, so the workflow stops before publishing.
"""

from __future__ import annotations

import json
import sys
import tarfile
import zipfile
from pathlib import Path


def buildinfo(archive: Path) -> dict:
    if archive.suffix == ".zip":
        with zipfile.ZipFile(archive) as z:
            return json.loads(z.read("engines/BUILDINFO.json"))
    with tarfile.open(archive) as t:
        member = t.extractfile("engines/BUILDINFO.json")
        if member is None:
            raise SystemExit(f"{archive.name} has no engines/BUILDINFO.json")
        return json.loads(member.read())


def main(argv: list[str]) -> int:
    assets = Path(argv[0])
    listings = list(assets.glob("RealityRipper-engines-*-dependency-sources.json"))
    if len(listings) != 1:
        raise SystemExit(f"expected one dependency-sources.json in {assets}, found {len(listings)}")
    covered = json.loads(listings[0].read_text(encoding="utf-8"))["ports"]
    archives = sorted(
        p
        for p in assets.glob("RealityRipper-engines-*")
        if p.name.endswith((".tar.gz", ".zip")) and "-source" not in p.name
    )
    if not archives:
        raise SystemExit(f"no engines archives in {assets}")
    problems = []
    for archive in archives:
        ports = buildinfo(archive).get("vcpkg_ports") or {}
        if not isinstance(ports, dict) or not ports:
            problems.append(f"{archive.name}: BUILDINFO.json lists no vcpkg ports")
            continue
        missing = [f"{port} {v}" for port, v in sorted(ports.items()) if covered.get(port) != v]
        problems += [f"{archive.name}: no source for {m} in the dependency sources" for m in missing]
        print(f"{archive.name}: {len(ports)} vcpkg ports, {len(ports) - len(missing)} covered")
    for p in problems:
        print("::error::" + p)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
