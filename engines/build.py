"""Build the engines RealityRipper runs as separate programs: OpenMVS and assimp.

    python engines/build.py --out DIR [--work DIR] [--jobs N]

Everything is pinned in ``engines/engines.json`` (source commits, vcpkg commit, patches) and
linked statically through the vcpkg triplets in ``engines/triplets``, so the programs need
nothing but the operating system. Output::

    DIR/openmvs/<the tools in engines.json>[.exe]
    DIR/openmvs/LICENSES/   OpenMVS licence and copyright, the copyright file of every
                            vcpkg port linked into it (vcpkg/<port>.txt)
    DIR/assimp/assimp[.exe]
    DIR/assimp/LICENSES/    assimp licence and the licences of its bundled contrib code
    DIR/BUILDINFO.json      what was built, from which commits, with which compiler

Each program is started once at the end, and on Linux and macOS its library dependencies
are checked: only system libraries are allowed.

Licences: OpenMVS is AGPL-3.0 (it links CGAL, GPL-3.0-or-later); assimp is BSD-3-Clause.
The complete corresponding source of these builds is published with every engines release.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import re
import shutil
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
PINS = json.loads((HERE / "engines.json").read_text(encoding="utf-8"))
WINDOWS = sys.platform == "win32"
MACOS = sys.platform == "darwin"
EXE = ".exe" if WINDOWS else ""
TRIPLET = "x64-windows-rr" if WINDOWS else "arm64-osx-rr" if MACOS else "x64-linux-rr"
HOMEBREW_LIBOMP = Path("/opt/homebrew/opt/libomp/lib/libomp.a")
# libraries a program may load from the system: macOS by location, Linux by name (the C/C++
# runtimes and OpenMP; anything else must be linked in statically)
SYSTEM_LIBS = (
    re.compile(r"^(/usr/lib/|/System/Library/)")
    if MACOS
    else re.compile(
        r"(linux-vdso|ld-linux|libc\.so|libm\.so|libdl\.so|libpthread|librt\.so|libgcc_s|libstdc\+\+|libgomp)"
    )
)


def run(cmd: list[object], **kwargs: object) -> subprocess.CompletedProcess[str]:
    print("+", " ".join(str(c) for c in cmd), flush=True)
    return subprocess.run([str(c) for c in cmd], check=True, text=True, **kwargs)  # type: ignore[call-overload]


def checkout(repo: str, commit: str, dest: Path) -> None:
    if not (dest / ".git").exists():
        dest.mkdir(parents=True, exist_ok=True)
        run(["git", "init", "-q", dest])
        run(["git", "-C", dest, "remote", "add", "origin", repo])
    run(["git", "-C", dest, "fetch", "-q", "--depth", "1", "origin", commit])
    run(["git", "-C", dest, "checkout", "-q", "--force", "FETCH_HEAD"])
    run(["git", "-C", dest, "clean", "-fdxq"])


def vcpkg(work: Path) -> Path:
    root = work / "vcpkg"
    checkout(PINS["vcpkg"]["repo"], PINS["vcpkg"]["commit"], root)
    if WINDOWS:
        run([root / "bootstrap-vcpkg.bat", "-disableMetrics"])
    else:
        run([root / "bootstrap-vcpkg.sh", "-disableMetrics"])
    return root


def generator() -> list[str]:
    return ["-G", "Visual Studio 17 2022", "-A", "x64"] if WINDOWS else ["-G", "Ninja"]


def find_program(build: Path, name: str) -> Path:
    hits = [p for p in build.rglob(name + EXE) if p.is_file() and os.access(p, os.X_OK)]
    if not hits:
        raise SystemExit(f"{name}{EXE} was not built")
    return min(hits, key=lambda p: len(p.parts))


def build_openmvs(work: Path, root_vcpkg: Path, out: Path, jobs: int) -> dict[str, str]:
    pins = PINS["openmvs"]
    src = work / "openMVS"
    checkout(pins["repo"], pins["commit"], src)
    for patch in pins["patches"]:
        run(["git", "-C", src, "apply", "--whitespace=nowarn", HERE / patch])
    build = work / "openmvs-build"
    args = [
        "-DCMAKE_BUILD_TYPE=Release",
        f"-DCMAKE_TOOLCHAIN_FILE={root_vcpkg / 'scripts' / 'buildsystems' / 'vcpkg.cmake'}",
        f"-DVCPKG_TARGET_TRIPLET={TRIPLET}",
        f"-DVCPKG_HOST_TRIPLET={TRIPLET}",
        f"-DVCPKG_OVERLAY_TRIPLETS={HERE / 'triplets'}",
        f"-DVCPKG_INSTALLED_DIR={work / 'vcpkg_installed'}",
        # our manifest: upstream's, with OpenCV reduced to what the tools use (see the file)
        f"-DVCPKG_MANIFEST_DIR={HERE / 'openmvs'}",
        "-DOpenMVS_USE_CUDA=OFF",
        "-DOpenMVS_USE_PYTHON=OFF",
        "-DOpenMVS_BUILD_VIEWER=OFF",
        "-DOpenMVS_USE_BREAKPAD=OFF",
        "-DOpenMVS_ENABLE_TESTS=OFF",
        "-DOpenMVS_ENABLE_IPO=OFF",
    ]
    if WINDOWS:
        args.append("-DBUILD_STATIC_RUNTIME=ON")  # /MT, matching the x64-windows-rr triplet
    if MACOS:
        args.append("-DCMAKE_OSX_DEPLOYMENT_TARGET=14.0")
        if HOMEBREW_LIBOMP.exists():  # Apple clang has no OpenMP; link Homebrew's libomp statically
            args += [f"-DOpenMP_libomp_LIBRARY={HOMEBREW_LIBOMP}", "-DOpenMP_ROOT=/opt/homebrew/opt/libomp"]
        else:
            args.append("-DOpenMVS_USE_OPENMP=OFF")
    env = dict(os.environ, VCPKG_ROOT=str(root_vcpkg))
    run(["cmake", "-S", src, "-B", build, *generator(), *args], env=env)
    run(["cmake", "--build", build, "--config", "Release", "--parallel", jobs, "--target", *pins["tools"]], env=env)

    dest = out / "openmvs"
    (dest / "LICENSES" / "vcpkg").mkdir(parents=True, exist_ok=True)
    for tool in pins["tools"]:
        shutil.copy2(find_program(build, tool), dest / (tool + EXE))
    shutil.copy2(src / "LICENSE", dest / "LICENSES" / "OpenMVS-LICENSE.txt")
    shutil.copy2(src / "COPYRIGHT.md", dest / "LICENSES" / "OpenMVS-COPYRIGHT.md")
    for copyright_file in sorted((work / "vcpkg_installed" / TRIPLET / "share").glob("*/copyright")):
        shutil.copy2(copyright_file, dest / "LICENSES" / "vcpkg" / f"{copyright_file.parent.name}.txt")
    return {"vcpkg_ports": installed_ports(work / "vcpkg_installed")}


def installed_ports(installed: Path) -> dict[str, str]:
    """Port -> version of everything vcpkg built, from its ``<port>_<version>_<triplet>.list`` files.

    The engines workflow checks that the dependency sources it publishes cover all of them.
    """
    ports = {}
    for f in sorted((installed / "vcpkg" / "info").glob(f"*_{TRIPLET}.list")):
        port, version = f.name[: -len(f"_{TRIPLET}.list")].split("_", 1)
        ports[port] = version
    return ports


def build_assimp(work: Path, out: Path, jobs: int) -> None:
    pins = PINS["assimp"]
    src = work / "assimp"
    checkout(pins["repo"], pins["commit"], src)
    build = work / "assimp-build"
    args = [
        "-DCMAKE_BUILD_TYPE=Release",
        "-DBUILD_SHARED_LIBS=OFF",
        "-DASSIMP_BUILD_TESTS=OFF",
        "-DASSIMP_BUILD_SAMPLES=OFF",
        "-DASSIMP_BUILD_ASSIMP_TOOLS=ON",
        # vcpkg's static zlib (1.3), which OpenMVS's build installed, instead of the copy
        # bundled with assimp (1.2.11 from 2017): its fdopen() macro breaks with current macOS
        # SDKs, and one zlib for both engines means one source to publish
        "-DASSIMP_BUILD_ZLIB=OFF",
        f"-DZLIB_ROOT={work / 'vcpkg_installed' / TRIPLET}",
        "-DZLIB_USE_STATIC_LIBS=ON",
        "-DASSIMP_WARNINGS_AS_ERRORS=OFF",
        "-DASSIMP_INSTALL=OFF",
    ]
    if WINDOWS:
        args += ["-DUSE_STATIC_CRT=ON", "-DCMAKE_MSVC_RUNTIME_LIBRARY=MultiThreaded"]
    if MACOS:
        args.append("-DCMAKE_OSX_DEPLOYMENT_TARGET=14.0")
    run(["cmake", "-S", src, "-B", build, *generator(), *args])
    run(["cmake", "--build", build, "--config", "Release", "--parallel", jobs, "--target", "assimp_cmd"])
    dest = out / "assimp"
    (dest / "LICENSES").mkdir(parents=True, exist_ok=True)
    shutil.copy2(find_program(build, "assimp"), dest / ("assimp" + EXE))
    shutil.copy2(src / "LICENSE", dest / "LICENSES" / "assimp-LICENSE.txt")
    for lic in sorted((src / "contrib").rglob("*")):
        if "zlib" in lic.relative_to(src / "contrib").parts:
            continue  # not used: zlib comes from vcpkg (below)
        if lic.is_file() and re.match(r"(?i)^(licen[cs]e|copying)", lic.name):
            name = "contrib-" + "-".join(lic.relative_to(src / "contrib").parts)
            shutil.copy2(lic, dest / "LICENSES" / name)
    shutil.copy2(work / "vcpkg_installed" / TRIPLET / "share" / "zlib" / "copyright", dest / "LICENSES" / "zlib.txt")


def dependencies(program: Path) -> list[str]:
    if MACOS:
        lines = run(["otool", "-L", program], capture_output=True).stdout.splitlines()[1:]
        return [line.split()[0] for line in lines if line.strip()]
    if not WINDOWS:
        lines = run(["ldd", program], capture_output=True).stdout.splitlines()
        return [
            (line.split("=>")[-1].split()[0] if "=>" in line else line.split()[0]) for line in lines if line.strip()
        ]
    return []


def smoke_test(out: Path) -> None:
    programs = [(out / "openmvs" / (t + EXE), ["--help"], "OpenMVS") for t in PINS["openmvs"]["tools"]]
    programs.append((out / "assimp" / ("assimp" + EXE), ["version"], "Asset Import"))
    for program, args, banner in programs:
        res = subprocess.run(
            [str(program), *args], cwd=out, capture_output=True, text=True, errors="replace", timeout=120, check=False
        )
        if banner.lower() not in (res.stdout + res.stderr).lower():
            raise SystemExit(f"{program.name} did not start properly:\n{res.stdout}\n{res.stderr}")
        foreign = [d for d in dependencies(program) if not SYSTEM_LIBS.search(d)]
        if foreign:
            raise SystemExit(f"{program.name} depends on non-system libraries: {foreign}")
        print(f"ok {program.name}", flush=True)
    for log in out.glob("*.log"):  # OpenMVS writes a log file into the working folder
        log.unlink()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--work", type=Path, default=Path("build-engines"))
    ap.add_argument("--jobs", type=int, default=os.cpu_count() or 2)
    args = ap.parse_args()
    out, work = args.out.resolve(), args.work.resolve()
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    work.mkdir(parents=True, exist_ok=True)

    root_vcpkg = vcpkg(work)
    info = build_openmvs(work, root_vcpkg, out, args.jobs)
    build_assimp(work, out, args.jobs)
    smoke_test(out)
    compiler = run(["cmake", "--version"], capture_output=True).stdout.splitlines()[0]
    (out / "BUILDINFO.json").write_text(
        json.dumps(
            {
                "built": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "platform": f"{sys.platform}-{platform.machine()}",
                "triplet": TRIPLET,
                "cmake": compiler,
                "pins": PINS,
                **info,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    print(f"engines built into {out}")


if __name__ == "__main__":
    main()
