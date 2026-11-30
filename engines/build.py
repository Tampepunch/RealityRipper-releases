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
import time
from datetime import UTC, datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
PINS = json.loads((HERE / "engines.json").read_text(encoding="utf-8"))
WINDOWS = sys.platform == "win32"
MACOS = sys.platform == "darwin"
EXE = ".exe" if WINDOWS else ""
TRIPLET = "x64-windows-rr" if WINDOWS else "arm64-osx-rr" if MACOS else "x64-linux-rr"
#: macOS version the programs must run on (also in triplets/arm64-osx-rr.cmake)
MACOS_TARGET = "14.0"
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


def install_dependencies(root_vcpkg: Path, work: Path) -> Path:
    """Build OpenMVS's libraries with vcpkg (manifest engines/openmvs/vcpkg.json).

    A separate step before OpenMVS's own configure, so that the installed tree can be
    repaired (fix_pkgconfig) before OpenMVS reads it.
    """
    installed = work / "vcpkg_installed"
    run(
        [
            root_vcpkg / ("vcpkg" + EXE),
            "install",
            # our manifest: upstream's, with OpenCV reduced to what the tools use (see the file)
            f"--x-manifest-root={HERE / 'openmvs'}",
            f"--x-install-root={installed}",
            f"--overlay-triplets={HERE / 'triplets'}",
            f"--triplet={TRIPLET}",
            f"--host-triplet={TRIPLET}",
            "--clean-after-build",
        ],
        env=dict(os.environ, VCPKG_ROOT=str(root_vcpkg)),
    )
    fix_pkgconfig(installed / TRIPLET)
    return installed


def fix_pkgconfig(prefix: Path) -> None:
    """Repair pkg-config files that name a library vcpkg did not install (MSVC static builds).

    libjxl 0.12 writes ``-ljxl-static`` into ``libjxl.pc`` when built statically with MSVC,
    but installs ``jxl.lib``; OpenMVS takes JPEG XL's libraries from pkg-config and then fails
    to link (LNK1181). Only ``<name>-static`` entries whose ``<name>.lib`` exists are changed.
    """
    if not WINDOWS:
        return
    lib = prefix / "lib"
    for pc in sorted((lib / "pkgconfig").glob("*.pc")):
        text = pc.read_text(encoding="utf-8")
        fixed = text
        for name in sorted(set(re.findall(r"-l([A-Za-z0-9_.+-]+)", text))):
            plain = name.removesuffix("-static")
            if plain != name and not (lib / f"{name}.lib").exists() and (lib / f"{plain}.lib").exists():
                fixed = re.sub(rf"-l{re.escape(name)}(?=\s|$)", f"-l{plain}", fixed)
                print(f"{pc.name}: -l{name} -> -l{plain} (vcpkg installed {plain}.lib)")
        if fixed != text:
            pc.write_text(fixed, encoding="utf-8")


def build_openmvs(work: Path, root_vcpkg: Path, out: Path, jobs: int) -> dict[str, str]:
    pins = PINS["openmvs"]
    src = work / "openMVS"
    checkout(pins["repo"], pins["commit"], src)
    for patch in pins["patches"]:
        run(["git", "-C", src, "apply", "--whitespace=nowarn", HERE / patch])
    installed = install_dependencies(root_vcpkg, work)
    build = work / "openmvs-build"
    args = [
        "-DCMAKE_BUILD_TYPE=Release",
        f"-DCMAKE_TOOLCHAIN_FILE={root_vcpkg / 'scripts' / 'buildsystems' / 'vcpkg.cmake'}",
        f"-DVCPKG_TARGET_TRIPLET={TRIPLET}",
        f"-DVCPKG_HOST_TRIPLET={TRIPLET}",
        f"-DVCPKG_OVERLAY_TRIPLETS={HERE / 'triplets'}",
        f"-DVCPKG_INSTALLED_DIR={installed}",
        f"-DVCPKG_MANIFEST_DIR={HERE / 'openmvs'}",
        "-DVCPKG_MANIFEST_INSTALL=OFF",  # installed above
        "-DOpenMVS_USE_CUDA=OFF",
        "-DOpenMVS_USE_PYTHON=OFF",
        "-DOpenMVS_BUILD_VIEWER=OFF",
        "-DOpenMVS_USE_BREAKPAD=OFF",
        "-DOpenMVS_ENABLE_TESTS=OFF",
        "-DOpenMVS_ENABLE_IPO=OFF",
    ]
    if WINDOWS:
        # static C/C++ runtime (/MT), matching the x64-windows-rr triplet. OpenMVS's own
        # BUILD_STATIC_RUNTIME edits compiler flags, which CMake >= 3.15 (policy CMP0091) no
        # longer uses for the runtime, so the CMake variable is set as well.
        args += ["-DBUILD_STATIC_RUNTIME=ON", "-DCMAKE_MSVC_RUNTIME_LIBRARY=MultiThreaded"]
    if MACOS:
        args.append(f"-DCMAKE_OSX_DEPLOYMENT_TARGET={MACOS_TARGET}")
        libomp = macos_libomp(work)  # Apple clang has no OpenMP: link LLVM's libomp statically
        # Tell FindOpenMP everything instead of letting it probe: its probe for AppleClang did
        # not accept this libomp (OpenMVS then builds single-threaded). If the flags are wrong
        # the OpenMVS build fails visibly instead.
        flags = f"-Xclang -fopenmp -I{libomp / 'include'}"
        args += [
            f"-DOpenMP_libomp_LIBRARY={libomp / 'lib' / 'libomp.a'}",
            f"-DOpenMP_ROOT={libomp}",
            f"-DOpenMP_C_FLAGS={flags}",
            f"-DOpenMP_CXX_FLAGS={flags}",
            "-DOpenMP_C_LIB_NAMES=libomp",
            "-DOpenMP_CXX_LIB_NAMES=libomp",
        ]
    env = dict(os.environ, VCPKG_ROOT=str(root_vcpkg))
    configure = ["cmake", "-S", src, "-B", build, *generator(), *args]
    print("+", " ".join(str(c) for c in configure), flush=True)
    res = subprocess.run([str(c) for c in configure], env=env, text=True, capture_output=True, check=False)
    print(res.stdout, res.stderr, flush=True)
    if res.returncode != 0:
        raise SystemExit(f"configuring OpenMVS failed (exit code {res.returncode})")
    if "Can't find OpenMP" in res.stdout:  # OpenMVS would build, but run on one core
        print_openmp_probe(build)
        raise SystemExit("OpenMVS's configure did not find OpenMP")
    run(["cmake", "--build", build, "--config", "Release", "--parallel", jobs, "--target", *pins["tools"]], env=env)

    dest = out / "openmvs"
    (dest / "LICENSES" / "vcpkg").mkdir(parents=True, exist_ok=True)
    for tool in pins["tools"]:
        shutil.copy2(find_program(build, tool), dest / (tool + EXE))
    if WINDOWS:
        bundle_vc_openmp(dest)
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
    # vcpkg's static zlib (1.3), which OpenMVS's build installed, instead of the copy bundled
    # with assimp (1.2.11 from 2017): its fdopen() macro breaks with current macOS SDKs, and one
    # zlib for both engines means one source to publish. assimp's own FindZLIB only knows the
    # names z, zlib and zdll, while vcpkg names the static MSVC library zs.lib, so the files
    # are given explicitly.
    prefix = work / "vcpkg_installed" / TRIPLET
    zlib = next((prefix / "lib" / n for n in ("zs.lib", "zlib.lib", "libz.a") if (prefix / "lib" / n).is_file()), None)
    if zlib is None:
        raise SystemExit(f"vcpkg's static zlib is not in {prefix / 'lib'}")
    args = [
        "-DCMAKE_BUILD_TYPE=Release",
        "-DBUILD_SHARED_LIBS=OFF",
        "-DASSIMP_BUILD_TESTS=OFF",
        "-DASSIMP_BUILD_SAMPLES=OFF",
        "-DASSIMP_BUILD_ASSIMP_TOOLS=ON",
        "-DASSIMP_BUILD_ZLIB=OFF",
        f"-DZLIB_ROOT={prefix.as_posix()}",
        f"-DZLIB_INCLUDE_DIR={(prefix / 'include').as_posix()}",
        f"-DZLIB_LIBRARY_REL={zlib.as_posix()}",
        f"-DZLIB_LIBRARY_DBG={zlib.as_posix()}",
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


def macos_minimum_versions(path: Path) -> set[str]:
    """Minimum macOS versions recorded in a Mach-O file or in every object of a static library."""
    text = run(["otool", "-l", path], capture_output=True).stdout
    found = set(re.findall(r"\bminos (\d+(?:\.\d+)*)", text))  # LC_BUILD_VERSION
    found |= set(re.findall(r"cmd LC_VERSION_MIN_MACOSX\s+cmdsize \d+\s+version (\d+(?:\.\d+)*)", text))
    return found


def _version_tuple(v: str) -> tuple[int, ...]:
    return tuple(int(x) for x in v.split("."))


def print_openmp_probe(build: Path) -> None:
    """Show why CMake's FindOpenMP failed: its test compilations in CMakeConfigureLog.yaml."""
    log = build / "CMakeFiles" / "CMakeConfigureLog.yaml"
    if not log.exists():
        return
    lines = log.read_text(encoding="utf-8", errors="replace").splitlines()
    hits = [i for i, line in enumerate(lines) if "OpenMP" in line]
    shown: set[int] = set()
    for i in hits[:20]:
        for j in range(max(0, i - 2), min(len(lines), i + 40)):
            if j not in shown:
                shown.add(j)
                print(lines[j])


def checkout_sparse(repo: str, commit: str, dest: Path, paths: list[str]) -> None:
    """Only ``paths`` of ``repo`` at ``commit`` (LLVM is far too big to fetch whole)."""
    if not (dest / ".git").exists():
        dest.mkdir(parents=True, exist_ok=True)
        run(["git", "init", "-q", dest])
        run(["git", "-C", dest, "remote", "add", "origin", repo])
    run(["git", "-C", dest, "sparse-checkout", "set", "--cone", *paths])
    run(["git", "-C", dest, "fetch", "-q", "--depth", "1", "--filter=blob:none", "origin", commit])
    run(["git", "-C", dest, "checkout", "-q", "--force", "FETCH_HEAD"])


def macos_libomp(work: Path) -> Path:
    """LLVM's OpenMP runtime as a static ``libomp.a`` built for macOS 14, from the pinned source.

    Apple's clang has no OpenMP runtime. Homebrew's libomp is compiled for the macOS it was
    built on (the runner's, newer than 14) and Homebrew no longer offers it for 14, so it is
    built here (a minute) with the same deployment target as everything else. Its objects
    are checked to be built for 14.0.
    """
    pins = PINS["llvm-openmp"]
    src = work / "llvm-project"
    checkout_sparse(pins["repo"], pins["commit"], src, pins["paths"])
    build, dest = work / "libomp-build", work / "libomp-macos14"
    run(
        [
            "cmake", "-S", src / "runtimes", "-B", build, "-G", "Ninja",
            "-DLLVM_ENABLE_RUNTIMES=openmp",
            "-DCMAKE_BUILD_TYPE=Release",
            f"-DCMAKE_INSTALL_PREFIX={dest}",
            f"-DCMAKE_OSX_DEPLOYMENT_TARGET={MACOS_TARGET}",
            "-DCMAKE_OSX_ARCHITECTURES=arm64",
            "-DLIBOMP_ENABLE_SHARED=OFF",
            "-DLIBOMP_INSTALL_ALIASES=OFF",
            "-DLIBOMP_OMPT_SUPPORT=OFF",
            "-DLIBOMP_OMPD_SUPPORT=OFF",
            "-DOPENMP_ENABLE_LIBOMPTARGET=OFF",
            "-DLLVM_INCLUDE_TESTS=OFF",
        ]
    )  # fmt: skip
    run(["cmake", "--build", build, "--target", "omp"])
    run(["cmake", "--install", build])
    library = dest / "lib" / "libomp.a"
    versions = macos_minimum_versions(library)
    if not versions or any(_version_tuple(v) > _version_tuple(MACOS_TARGET) for v in versions):
        raise SystemExit(f"{library} is built for macOS {sorted(versions)}, not {MACOS_TARGET}")
    print(f"libomp {pins['tag']} for macOS {MACOS_TARGET}: {library}")
    return dest


def pe_imports(program: Path) -> list[str]:
    """DLL names a Windows program imports (import and delay-load tables), read from the file."""
    import struct

    data = program.read_bytes()
    pe = struct.unpack_from("<I", data, 0x3C)[0]
    if data[pe : pe + 4] != b"PE\0\0":
        raise SystemExit(f"{program.name} is not a PE file")
    sections_count, optional_size = (
        struct.unpack_from("<H", data, pe + 6)[0],
        struct.unpack_from("<H", data, pe + 20)[0],
    )
    optional = pe + 24
    directories = optional + (112 if struct.unpack_from("<H", data, optional)[0] == 0x20B else 96)
    sections = [struct.unpack_from("<8sIIII", data, optional + optional_size + 40 * i) for i in range(sections_count)]

    def offset(rva: int) -> int:
        for _name, vsize, va, raw_size, raw in sections:
            if va <= rva < va + max(vsize, raw_size):
                return rva - va + raw
        raise SystemExit(f"{program.name}: address {rva:#x} is outside every section")

    def name_at(rva: int) -> str:
        start = offset(rva)
        return data[start : data.index(b"\0", start)].decode("ascii")

    names = []
    for index, size, name_field in ((1, 20, 12), (13, 32, 4)):  # imports, delay-load imports
        rva = struct.unpack_from("<I", data, directories + 8 * index)[0]
        if not rva:
            continue
        pos = offset(rva)
        while any(data[pos : pos + size]):
            names.append(name_at(struct.unpack_from("<I", data, pos + name_field)[0]))
            pos += size
    return names


#: the Visual C++ runtime DLLs: not part of Windows (the redistributable installs them), so a
#: program may only use them if they are shipped next to it
VC_REDIST = re.compile(r"^(vcruntime|msvcp|vcomp|concrt|vccorlib|mfc)\d", re.IGNORECASE)


def windows_foreign_dlls(program: Path) -> list[str]:
    system32 = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32"
    foreign = []
    for dll in pe_imports(program):
        beside = (program.parent / dll).is_file()
        system = dll.lower().startswith(("api-ms-win-", "ext-ms-win-")) or (system32 / dll).is_file()
        if not beside and (not system or VC_REDIST.match(dll)):
            foreign.append(dll)
    return foreign


def bundle_vc_openmp(program_dir: Path) -> None:
    """Copy MSVC's OpenMP runtime (vcomp140.dll) next to programs that import it.

    /MT links the C/C++ runtime statically, but MSVC's OpenMP runtime exists only as a DLL,
    which Windows does not have unless the Visual C++ redistributable is installed (it is on
    CI runners, so only the import check below notices). It is redistributable code of
    Visual Studio and part of the compiler (a "System Library" for the GPL).
    """
    users = [p for p in sorted(program_dir.glob("*.exe")) if "vcomp140.dll" in [d.lower() for d in pe_imports(p)]]
    if not users:
        return
    vswhere = (
        Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"))
        / "Microsoft Visual Studio"
        / "Installer"
        / "vswhere.exe"
    )
    install = Path(
        run([vswhere, "-latest", "-products", "*", "-property", "installationPath"], capture_output=True).stdout.strip()
    )
    found = sorted(install.glob("VC/Redist/MSVC/*/x64/Microsoft.VC*.OpenMP/vcomp140.dll"))
    if not found:
        raise SystemExit(f"vcomp140.dll not found under {install}\\VC\\Redist (needed by {[p.name for p in users]})")
    shutil.copy2(found[-1], program_dir / "vcomp140.dll")
    print(f"bundled {found[-1]} for {[p.name for p in users]}")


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


#: Windows exit codes of a program that could not load or crashed (NTSTATUS)
NTSTATUS = {
    0xC0000005: "access violation",
    0xC000007B: "a DLL is built for another architecture",
    0xC0000135: "a DLL was not found",
    0xC0000139: "a function was not found in a DLL",
    0xC0000409: "stack buffer overrun or fail-fast exit",
}


def describe_exit(code: int) -> str:
    """An exit code, with the meaning of a Windows loader failure or crash."""
    status = code & 0xFFFFFFFF
    if WINDOWS and status >= 0xC0000000:
        meaning = NTSTATUS.get(status)
        return f"{code} ({status:#010x}{': ' + meaning if meaning else ''})"
    return str(code)


def log_tails(folder: Path, since: float, lines: int = 20) -> str:
    """The last lines of the log files written into ``folder`` since ``since`` (OpenMVS writes one)."""
    parts = []
    for log in sorted(folder.glob("*.log")):
        if log.stat().st_mtime >= since:
            tail = log.read_text(encoding="utf-8", errors="replace").splitlines()[-lines:]
            parts.append(f"--- {log.name}, last {len(tail)} lines:\n" + "\n".join(tail))
    return "\n".join(parts)


def smoke_test(out: Path) -> None:
    """Every program needs only system libraries and starts, printing its banner into a pipe
    (RealityRipper reads the programs' output through pipes: progress and error messages)."""
    programs = [(out / "openmvs" / (t + EXE), ["--help"], "OpenMVS") for t in PINS["openmvs"]["tools"]]
    programs.append((out / "assimp" / ("assimp" + EXE), ["version"], "Asset Import"))
    for program, args, banner in programs:
        if WINDOWS:
            foreign = windows_foreign_dlls(program)
        else:
            foreign = [d for d in dependencies(program) if not SYSTEM_LIBS.search(d)]
        if foreign:
            raise SystemExit(f"{program.name} depends on non-system libraries: {foreign}")
        started = time.time() - 1
        res = subprocess.run(
            [str(program), *args], cwd=out, capture_output=True, text=True, errors="replace", timeout=120, check=False
        )
        if banner.lower() not in (res.stdout + res.stderr).lower():
            raise SystemExit(
                f"{program.name} did not print its banner ({banner!r}) into the pipe; exit code "
                f"{describe_exit(res.returncode)}\nstdout:\n{res.stdout}\nstderr:\n{res.stderr}\n"
                + log_tails(out, started)
            )
        if MACOS:
            minimum = macos_minimum_versions(program)
            if minimum != {MACOS_TARGET}:
                raise SystemExit(f"{program.name} is built for macOS {sorted(minimum)}, not {MACOS_TARGET}")
        print(f"ok {program.name}", flush=True)
    if MACOS:  # OpenMP must be inside the programs (statically), or OpenMVS runs on one core
        densify = out / "openmvs" / "DensifyPointCloud"
        symbols = run(["nm", "-U", densify], capture_output=True).stdout  # defined symbols
        if "___kmpc_fork_call" not in symbols:
            raise SystemExit("DensifyPointCloud has no OpenMP runtime linked in: it would run on one core")
        print("ok OpenMP runtime linked in", flush=True)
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
