#!/usr/bin/env python3
"""Builds the standalone programs with PyInstaller: python scripts/build_program.py <group>...

Groups: cli, daemon, server, devtools. The result goes to dist/<system>/bin. The library
(scripts/lib) must be built before cli and daemon."""
import sys
from ast import Import, ImportFrom, parse, walk
from itertools import chain
from pathlib import Path
from subprocess import run

ROOT = Path(__file__).resolve().parents[1]
SYSTEMS = {
    "win32": ("windows-amd64", "*.dll"),
    "darwin": ("macos-arm64", "*.dylib"),
    "linux": ("linux-amd64", "*.so")
}
SYSTEM, LIBRARY_PATTERN = SYSTEMS[sys.platform]
LIBRARIES = ROOT / "dist" / SYSTEM / "lib"
OUTPUT = ROOT / "dist" / SYSTEM / "bin"
WORK = ROOT / "build" / SYSTEM / "pyinstaller"

WIZARD = ("assets/wizard", "assets/wizard")
VERSION = ("assets/VERSION", "assets")
MIRROR_SERVER = "hosting/mirror-server"
# the client compiles the YAML procedures with the sources of the packager (cli/src/cli/procedure.py)
PACKAGER = [(f"{MIRROR_SERVER}/src/{part}", f"packager/{part}") for part in ("builder", "common", "wizard")]

# group: (program, script, (file or folder, place in the program)..., needs the library)
GROUPS = {
    "cli": [("wcr", "cli/main.py", [WIZARD, VERSION, ("assets/cli", "assets/cli"), *PACKAGER], True)],
    "daemon": [("wcr-daemon", "daemon/main.py", [WIZARD, VERSION], True)],
    "server": [
        ("wcrmgr", f"{MIRROR_SERVER}/wcrmgr.py", [], False),
        ("wcrmirror", f"{MIRROR_SERVER}/wcrmirror.py", [], False),
        ("wcrpackager", f"{MIRROR_SERVER}/wcrpackager.py", [WIZARD], False),
        ("wcrgenkey", f"{MIRROR_SERVER}/wcrgenkey.py", [], False),
        ("wcrgencert", f"{MIRROR_SERVER}/wcrgencert.py", [], False)
    ],
    "devtools": [("header_gen", "tools/header_to_py.py", [("tools/langpacks", "langpacks")], False)]
}

def _packager_modules() -> list:
    """what the sources of the packager import: shipped as data, PyInstaller does not read them"""
    modules: set = set()

    for source in chain.from_iterable((ROOT / folder).rglob("*.py") for folder, _ in PACKAGER):
        for node in walk(parse(source.read_text(encoding="utf-8"))):
            if (isinstance(node, Import)):
                modules.update(alias.name for alias in node.names)
            elif (isinstance(node, ImportFrom) and node.level == 0):
                modules.add(node.module)
    return (sorted(modules))

def _library_arguments() -> list:
    libraries = sorted(LIBRARIES.glob(LIBRARY_PATTERN))

    if (not any(library.stem == "libwconr" for library in libraries)):
        sys.exit(f"libwconr not found in {LIBRARIES}: run the build script of scripts/lib first.")
    return ([f"--add-binary={library}:." for library in libraries])

def build(name: str, script: str, data: list, needs_library: bool):
    command = [
        sys.executable, "-m", "PyInstaller", str(ROOT / script), "--name", name,
        "--console", "--onefile", "--noconfirm", "--optimize", "2",
        "--distpath", str(OUTPUT), "--workpath", str(WORK / name), "--specpath", str(WORK / name)
    ]

    command.extend(f"--add-data={ROOT / source}:{place}" for source, place in data)
    if (name == "wcr"):
        command.extend(f"--hidden-import={module}" for module in _packager_modules())
    if (needs_library):
        command.extend(_library_arguments())
    if (sys.platform == "win32"):
        command.append(f"--manifest={ROOT / 'assets' / 'windows' / 'program.manifest'}")
        command.append(f"--icon={ROOT / 'assets' / 'icon.ico'}")
    run(command, check=True, cwd=ROOT)

def main() -> int:
    groups = sys.argv[1:]

    if (not groups or any(group not in GROUPS for group in groups)):
        sys.stderr.write(f"usage: build_program.py <{'|'.join(GROUPS)}>...\n")
        return (1)
    for group in groups:
        for program in GROUPS[group]:
            build(*program)
    return (0)

if (__name__ == "__main__"):
    sys.exit(main())
