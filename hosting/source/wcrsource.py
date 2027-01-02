#!/usr/bin/env python3
"""Builds and publishes the official WinConveyoR package source.

    wcrsource.py lock    [package...]              download the upstream files, write their SHA-256
    wcrsource.py build   <mirror dir> [package...] build the packages into a mirror directory
    wcrsource.py publish <built dir> <mirror dir>  add what is new to a live mirror
    wcrsource.py verify  <mirror dir>              check every list, hash and dependency

See hosting/source/README.md.
"""
import sys
from argparse import ArgumentParser
from bz2 import open as open_bz2
from collections.abc import Iterable
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from gzip import open as open_gzip
from hashlib import sha256
from html import escape
from json import dumps
from os import chmod, environ, getpid
from os.path import abspath, dirname, join
from pathlib import Path
from re import escape as escape_regex
from re import sub
from shutil import copyfile, copyfileobj, copytree, rmtree
from stat import S_ISLNK
from subprocess import PIPE, CalledProcessError, run
from tarfile import open as open_tar
from tempfile import TemporaryDirectory
from time import sleep
from urllib.request import Request, urlopen
from zipfile import ZipFile

HERE = dirname(abspath(__file__))
sys.path.insert(0, environ.get("WCR_SERVER_DIR", join(HERE, "..", "mirror-server")))

from src.builder import YAMLConfigReader
from src.builder.config import ConfigError
from src.common import check_token, get_resource, hash_file, replace_file, version_key
from src.package import MirrorServer
from src.wizard import InstructionLoader, WizardArgument
from yaml import safe_dump, safe_load

RECIPES = Path(HERE, "packages")
PLATFORMS = ("windows", "linux")
LAYOUTS = ("bin", "tree", "meta")
ARCHITECTURE = "x64"
KEEP_BACKUPS = 10
LICENSE_PREFIXES = ("license", "licence", "copying", "unlicense", "notice")
DOWNLOAD_ATTEMPTS = 4
TAR_EXTENSIONS = (".tar.gz", ".tgz", ".tar.xz", ".txz", ".tar.bz2", ".tbz")

class SourceError(Exception):
    pass

# ── Recipes ──────────────────────────────────────────────────────────────────

class Recipe:
    def __init__(self, path: Path):
        self.path = path
        self.data = safe_load(path.read_text(encoding="utf8"))

        for field in ("name", "description", "homepage", "license", "layout", "versions"):
            if (not self.data.get(field)):
                raise SourceError(f"{path.name}: missing '{field}'")

        self.name = check_token("package", self.data["name"])
        self.layout = self.data["layout"]
        self.depends = self.data.get("depends", [])
        self.versions = self.data["versions"]

        if (path.stem != self.name):
            raise SourceError(f"{path.name}: should be named {self.name}.yaml")
        if (self.layout not in LAYOUTS):
            raise SourceError(f"{path.name}: layout should be one of {LAYOUTS}")
        if (self.layout != "meta" and (not self.data.get("urls") or not self.data.get("commands"))):
            raise SourceError(f"{path.name}: 'urls' and 'commands' are required")
        for version in self.versions:
            check_token("version", version)

    def variants(self):
        for version, hashes in self.versions.items():
            if (self.layout == "meta"):
                yield (version, "any", None)
                continue
            for platform in PLATFORMS:
                if (platform in hashes):
                    yield (version, platform, hashes[platform])

    def fill(self, url: str, version: str) -> str:
        """{version}, and any other value that the version gives"""
        values = {key: value for key, value in self.versions[version].items() if key not in PLATFORMS}
        return (url.format(version=version, **values))

    def url(self, version: str, platform: str) -> str:
        return (self.fill(self.data["urls"][platform], version))

    def commands(self, platform: str, version: str) -> dict:
        """command name -> file in the upstream archive"""
        commands = self.data["commands"]

        if (isinstance(commands, dict)):
            return ({name: paths[platform].format(version=version) for name, paths in commands.items()})
        return ({name: name + (".exe" if platform == "windows" else "") for name in commands})

def load_recipes(names: Iterable = ()) -> list:
    recipes = {path.stem: Recipe(path) for path in sorted(RECIPES.glob("*.yaml"))}

    for recipe in recipes.values():
        for item in recipe.depends:
            if (item not in recipes):
                raise SourceError(f"{recipe.name}: unknown dependency '{item}'")
    if (not names):
        return (list(recipes.values()))

    selected, pending = [], list(names)
    while (pending):
        name = pending.pop(0)
        if (name not in recipes):
            raise SourceError(f"no recipe for '{name}'")
        if (name not in selected):
            selected.append(name)
            pending.extend(recipes[name].depends)
    return ([recipes[name] for name in sorted(selected)])

def changed_recipes(reference: str) -> list:
    """Names of the recipes added or modified since a git reference"""
    files = run(
        ["git", "diff", "--name-only", "--diff-filter=d", reference, "HEAD", "--", str(RECIPES)],
        cwd=HERE, stdout=PIPE, text=True, check=True
    ).stdout.split()
    return (sorted(Path(file).stem for file in files if file.endswith(".yaml")))

def read_source(location: str, path: str) -> str:
    if (not location.startswith(("http://", "https://"))):
        return (Path(location, path).read_text(encoding="utf8"))
    with urlopen(Request(f"{location.rstrip('/')}/{path}", headers={"User-Agent": "wcrsource"}), timeout=60) as fp:
        return (fp.read().decode("utf8"))

def published(location: str) -> tuple:
    """Names, and (name, version, machine) of the packages of a source (directory or address)"""
    registers = {line.split(",")[0]: line.split(",")[2] for line in read_source(location, "pkgs.list").splitlines()}

    def variants(name: str) -> list:
        entries = read_source(location, registers[name].lstrip("/")).split("\n\n")
        fields = [dict(line.split(": ", 1) for line in entry.splitlines()) for entry in entries if entry.strip()]
        return ([(name, item["Version"], item["Machine"]) for item in fields])

    with ThreadPoolExecutor(8) as pool:
        return (set(registers), {item for found in pool.map(variants, registers) for item in found})

# ── Upstream files ───────────────────────────────────────────────────────────

def cache_dir() -> Path:
    path = Path(environ.get("WCR_SOURCE_CACHE", join(HERE, ".cache")))
    path.mkdir(parents=True, exist_ok=True)
    return (path)

def download(url: str) -> Path:
    path = cache_dir() / f"{sha256(url.encode()).hexdigest()[:16]}-{url.rsplit('/', 1)[-1]}"

    if (path.is_file()):
        return (path)

    print(f"  downloading {url}", flush=True)
    temp = path.with_name(f"{path.name}.{getpid()}.tmp")
    for attempt in range(1, DOWNLOAD_ATTEMPTS + 1):
        try:
            with (
                urlopen(Request(url, headers={"User-Agent": "wcrsource"}), timeout=60) as response,
                open(temp, "wb") as fp,
            ):
                copyfileobj(response, fp)
            break
        except OSError as e:
            if (attempt == DOWNLOAD_ATTEMPTS):
                raise SourceError(f"cannot download {url} ({e})") from e
            sleep(2 ** attempt)
    temp.replace(path)
    return (path)

def fetch(recipe: Recipe, version: str, platform: str, expected: str) -> Path:
    path = download(recipe.url(version, platform))
    actual = hash_file(path)

    if (not expected):
        raise SourceError(f"{recipe.name} {version} {platform}: no SHA-256, run: wcrsource.py lock {recipe.name}")
    if (actual != expected):
        path.unlink()
        raise SourceError(f"{recipe.name} {version} {platform}: SHA-256 is {actual}, the recipe says {expected}")
    return (path)

def unpack_zip(archive: Path, destination: Path):
    """extractall forgets the rights and the symbolic links that Unix archives have"""
    with ZipFile(archive) as fp:
        for item in fp.infolist():
            path, mode = Path(fp.extract(item, destination)), item.external_attr >> 16
            if (S_ISLNK(mode)):
                target = path.read_text(encoding="utf8")
                if (not (path.parent / target).resolve().is_relative_to(destination.resolve())):
                    raise SourceError(f"{archive.name}: '{item.filename}' leads out of the archive")
                path.unlink()
                path.symlink_to(target)
            elif (mode & 0o111 and not item.is_dir()):
                chmod(path, 0o755)

def unpack(archive: Path, url: str, destination: Path, command: str) -> Path:
    """Extracts any upstream format, returns the directory that holds the content."""
    destination.mkdir(parents=True)

    if (url.endswith(".zip")):
        unpack_zip(archive, destination)
    elif (url.endswith(TAR_EXTENSIONS)):
        with open_tar(archive) as fp:
            fp.extractall(destination, filter="tar")
    elif (url.endswith((".bz2", ".gz"))):
        opener = open_bz2 if url.endswith(".bz2") else open_gzip
        with opener(archive) as source, open(destination / command, "wb") as fp:
            copyfileobj(source, fp)
    else:
        copyfile(archive, destination / command)

    entries = list(destination.iterdir())
    return (entries[0] if len(entries) == 1 and entries[0].is_dir() else destination)

# ── Package content and procedure ────────────────────────────────────────────

# "%~dp0" is the current folder, not the one of the script, when a script calls "name" between quotes
# and finds it in PATH: it is right again in a subroutine
WINDOWS_SHIM = r"""@echo off
goto start
:find_folder
set "wcr_folder=%~dp0"
exit /b
:start
setlocal
call :find_folder
"%wcr_folder%..\opt\{package}\{path}" %*
"""

def shim(platform: str, package: str, target: str) -> tuple:
    if (platform == "windows"):
        path = target.replace("/", "\\")
        return (".cmd", WINDOWS_SHIM.format(package=package, path=path).replace("\n", "\r\n"))
    return ("", "#!/bin/sh\n" f'exec "$(dirname -- "$(readlink -f -- "$0")")/../opt/{package}/{target}" "$@"\n')

def install_command(steps: dict, source: str, name: str):
    steps["install"].append({"copy": {"from": source, "to": "${MACHINE_BIN}/" + name}})
    steps["install"].append({"chmod": {"path": "${MACHINE_BIN}/" + name, "mode": 0o755}})
    steps["uninstall"].append({"remove": {"path": "${MACHINE_BIN}/" + name}})

def add_binaries(recipe: Recipe, version: str, platform: str, content: Path, assets: Path, steps: dict):
    for command, filename in recipe.commands(platform, version).items():
        found = sorted((p for p in content.rglob(filename) if p.is_file()), key=lambda p: (len(p.parts), str(p)))
        if (not found):
            raise SourceError(f"{recipe.name} {platform}: '{filename}' is not in the upstream archive")
        name = command + (".exe" if platform == "windows" else "")
        copyfile(found[0], assets / name)
        chmod(assets / name, 0o755)
        install_command(steps, name, name)

    if (platform == "linux"):
        for page in sorted(content.rglob("*.1")):
            copyfile(page, assets / page.name)
            steps["install"].append({"mkdir": {"path": "${MACHINE_MAN}/man1"}})
            steps["install"].append({"copy": {"from": page.name, "to": "${MACHINE_MAN}/man1/" + page.name}})
            steps["uninstall"].append({"remove": {"path": "${MACHINE_MAN}/man1/" + page.name}})

def add_tree(recipe: Recipe, version: str, platform: str, content: Path, assets: Path, steps: dict):
    target = "${PREFIX}/opt/" + recipe.name

    copytree(content, assets / "tree", symlinks=True)
    steps["install"].append({"mkdir": {"path": "${PREFIX}/opt"}})
    steps["install"].append({"mkdir": {"path": target}})
    if (platform == "windows"):
        steps["install"].append({"copy_tree": {"from": "tree", "to": target}})
    else:
        # keeps the symbolic links and the execution bits
        steps["install"].append({"run": {"tool": "cp", "args": ["-R", "-P", "-p", "tree/.", target]}})
    steps["uninstall"].append({"remove_tree": {"path": target}})

    for command, path in recipe.commands(platform, version).items():
        if (not (content / path).exists()):
            raise SourceError(f"{recipe.name} {platform}: '{path}' is not in the upstream archive")
        chmod(assets / "tree" / path, 0o755)
        extension, script = shim(platform, recipe.name, path)
        (assets / f"{command}{extension}").write_bytes(script.encode())
        install_command(steps, command + extension, command + extension)

def add_licenses(recipe: Recipe, version: str, content: Path | None, assets: Path, steps: dict):
    folder = "${PREFIX}/share/licenses/" + recipe.name
    licenses = assets / "licenses"
    licenses.mkdir()

    (licenses / "SOURCE.txt").write_text(
        f"{recipe.name} {version}\n{recipe.data['homepage']}\nLicense: {recipe.data['license']}\n",
        encoding="utf8",
        newline="\n",
    )
    if (content is not None):
        for item in sorted(content.iterdir()):
            if (item.is_file() and item.name.lower().startswith(LICENSE_PREFIXES)):
                copyfile(item, licenses / item.name)
        if (len(list(licenses.iterdir())) == 1):
            if ("license_url" not in recipe.data):
                raise SourceError(f"{recipe.name}: no license file in the upstream archive, set 'license_url'")
            copyfile(download(recipe.fill(recipe.data["license_url"], version)), licenses / "LICENSE.txt")

    for path in ("${PREFIX}/share", "${PREFIX}/share/licenses", folder):
        steps["install"].append({"mkdir": {"path": path}})
    for item in sorted(licenses.iterdir()):
        steps["install"].append({"copy": {"from": f"licenses/{item.name}", "to": f"{folder}/{item.name}"}})
    steps["uninstall"].append({"remove_tree": {"path": folder}})

def build_variant(recipe: Recipe, version: str, platform: str, expected: str, workdir: Path) -> Path:
    assets = workdir / "assets"
    assets.mkdir()
    steps: dict = {"install": [], "uninstall": []}
    content = None

    if (recipe.layout != "meta"):
        archive = fetch(recipe, version, platform, expected)
        first = next(iter(recipe.commands(platform, version).values()))
        content = unpack(archive, recipe.url(version, platform), workdir / "upstream", first)
        (add_binaries if recipe.layout == "bin" else add_tree)(recipe, version, platform, content, assets, steps)
    add_licenses(recipe, version, content, assets, steps)

    config_path = workdir / "config.yaml"
    config_path.write_text(safe_dump({"wizard": {
        "version": 1,
        "metadata": {
            "name": recipe.name, "description": recipe.data["description"], "version": version, "deps": recipe.depends,
            "machine": platform, "architecture": "any" if platform == "any" else ARCHITECTURE
        },
        "install": {"steps": steps["install"]},
        "uninstall": {"steps": steps["uninstall"]}
    }}, sort_keys=False), encoding="utf8")

    config = YAMLConfigReader(str(config_path))
    config.parse()
    while (config.has_message()):
        message = config.pop_message()
        if (isinstance(message, ConfigError)):
            raise SourceError(f"{recipe.name}: {message}")

    config.to_package_builder(str(assets), temp_dir=str(workdir / "out")).generate_package()
    return (next((workdir / "out").glob("*.tar.gz")))

def build_job(recipe: Recipe, version: str, platform: str, expected: str, workdir: Path) -> Path:
    workdir.mkdir()
    archive = build_variant(recipe, version, platform, expected, workdir)
    rmtree(workdir / "assets")
    rmtree(workdir / "upstream", ignore_errors=True)
    return (archive)

def init_wizard():
    instructions = InstructionLoader()
    instructions.load(get_resource("assets/wizard/typedef_x64.xml"))
    instructions.load(get_resource("assets/wizard/instructions_v0.xml"))

    for name, (size, is_str) in instructions.data_types.items():
        WizardArgument._ARGS[name] = size
        if (is_str and name not in WizardArgument._STR_ARGS):
            WizardArgument._STR_ARGS.append(name)
    YAMLConfigReader._OP_KEYS.update(instructions.instructions_set[1])

# ── Index page ───────────────────────────────────────────────────────────────

def write_index(mirror: MirrorServer):
    packages = []

    for name in sorted(mirror.packages):
        package = mirror.packages[name]
        if (not package.loaded):
            package.load()
        variants = package._sorted_listing()
        for item in variants:
            if (not item.loaded):
                item.load()
        if (not variants):
            continue
        packages.append(
            {
                "name": name,
                "latest": package.latest,
                "description": variants[0].package_data.get("description", ""),
                "depends": variants[0].package_data.get("depends", []),
                "variants": [
                    {
                        "version": v.version,
                        "architecture": v.architecture,
                        "machine": v.machine,
                        "size": v.package_data.get("size", 0),
                        "sha256": v.package_data.get("SHA256", ""),
                    }
                    for v in variants
                ],
            }
        )

    rows = "\n".join(
        f"<tr><td><code>{escape(p['name'])}</code></td><td>{escape(p['latest'])}</td>"
        f"<td>{escape(', '.join(sorted({v['machine'] for v in p['variants']})))}</td>"
        f"<td>{escape(p['description'])}</td></tr>"
        for p in packages
    )
    page = Path(HERE, "index.template.html").read_text(encoding="utf8")
    replace_file(join(mirror.location, "index.json"), dumps(packages, indent=2).encode())
    replace_file(
        join(mirror.location, "index.html"),
        page.replace("@COUNT@", str(len(packages))).replace("@ROWS@", rows).encode(),
    )


# ── Commands ─────────────────────────────────────────────────────────────────

def command_lock(args) -> int:
    for recipe in load_recipes(args.packages):
        text = recipe.path.read_text(encoding="utf8")

        for version, platform, expected in recipe.variants():
            if (expected is None or (expected and not args.force)):
                continue
            digest = hash_file(download(recipe.url(version, platform)))
            pattern = rf'("{escape_regex(version)}":(?:\n    .*)*?\n    {platform}: )"[0-9a-f]*"'
            # a version starts with a digit: \g<1>, not \1
            text = sub(pattern, rf'\g<1>"{digest}"', text, count=1)
            print(f"{recipe.name} {version} {platform} {digest}", flush=True)
        recipe.path.write_text(text, encoding="utf8", newline="\n")
    return (0)

def command_select(args) -> int:
    names = changed_recipes(args.since)
    index, count = map(int, args.part.split("/"))
    print(*names[index - 1::count])
    return (0)

def command_build(args) -> int:
    location = Path(args.mirror)
    known, there = published(args.missing_from) if args.missing_from else (set(), set())

    location.mkdir(parents=True, exist_ok=True)
    mirror = MirrorServer(str(location), load=True)

    jobs = [
        (recipe, version, platform, expected)
        for recipe in load_recipes(args.packages)
        for version, platform, expected in recipe.variants()
        if (not args.platform or platform in (args.platform, "any")) and (recipe.name, version, platform) not in there
    ]
    if (not jobs):
        print("nothing to build.")
        return (0)
    failed = 0
    with TemporaryDirectory(prefix="wcrsource-") as workdir, ProcessPoolExecutor(initializer=init_wizard) as pool:
        builds = [pool.submit(build_job, *job, Path(workdir, str(i))) for i, job in enumerate(jobs)]
        # added in the order of the recipes, whatever finishes first: same source, same pkgs.list
        for (recipe, version, platform, _), build in zip(jobs, builds, strict=False):
            try:
                archive = build.result()
            except (SourceError, ValueError, OSError) as e:
                print(f"wcrsource: {e}", file=sys.stderr, flush=True)
                failed += 1
                continue
            print(f"{recipe.name} {version} {platform}", flush=True)
            mirror.add_package_register(recipe.name).add_package_listing({
                "version": version, "architecture": "any" if platform == "any" else ARCHITECTURE, "machine": platform,
                "description": recipe.data["description"], "deps": recipe.depends
            }, str(archive))
            rmtree(archive.parent, ignore_errors=True)
    if (failed):
        raise SourceError(f"{failed} package(s) failed.")

    mirror.write()
    rmtree(mirror.backup_path, ignore_errors=True)
    write_index(mirror)
    return (verify(args.mirror, known))

def command_publish(args) -> int:
    built = MirrorServer(args.built, load=True, recursive_load=True)
    live = MirrorServer(args.mirror, load=True)
    changes = 0

    if (not built.packages):
        raise SourceError(f"{args.built}: no package to publish")
    Path(args.mirror).mkdir(parents=True, exist_ok=True)

    for name, package in built.packages.items():
        register = live.add_package_register(name)
        if (not register.loaded):
            register.load()
        for listing in package.listing.values():
            data = listing.package_data
            current = register.listing.get(listing.location)
            if (current and not current.loaded):
                current.load()
            if (current and current.package_data.get("SHA256") == data["SHA256"]):
                continue
            print(f"publishing {name} {listing.version} {listing.architecture} {listing.machine}", flush=True)
            register.add_package_listing({
                "version": listing.version, "architecture": listing.architecture, "machine": listing.machine,
                "description": data["description"], "deps": data["depends"]
            }, join(built.location, data["address"].lstrip("/")))
            changes += 1

    if (changes):
        backup = live.write()
        live.prune_backups(KEEP_BACKUPS)
        print(f"{changes} package(s) published, previous state saved as '{backup}'.")
    else:
        print("nothing to publish.")
    write_index(live)
    return (command_verify(args))

def command_verify(args) -> int:
    return (verify(args.mirror))

def verify(location: str, elsewhere: Iterable = ()) -> int:
    """elsewhere: names of the packages that the dependencies find in another source"""
    mirror = MirrorServer(location, load=True, recursive_load=True)
    errors, count = [], 0

    if (hash_file(join(mirror.location, "pkgs.list")) != Path(mirror.location, "checksum.hsh").read_text().strip()):
        errors.append("checksum.hsh does not match pkgs.list")
    for name, package in mirror.packages.items():
        if (hash_file(join(mirror.location, package.location.lstrip("/"))) != package.hash):
            errors.append(f"{name}: the register does not match its hash in pkgs.list")
        if (package.listing and package.latest != max((x.version for x in package.listing.values()), key=version_key)):
            errors.append(f"{name}: wrong latest version '{package.latest}'")
        for item in package.listing.values():
            data, archive = item.package_data, Path(mirror.location, item.package_data["address"].lstrip("/"))
            count += 1
            if (not archive.is_file() or hash_file(archive) != data["SHA256"]):
                errors.append(f"{name} {item.version} {item.machine}: archive missing or altered")
            for dependency in data["depends"]:
                if (dependency not in mirror.packages and dependency not in elsewhere):
                    errors.append(f"{name}: dependency '{dependency}' is not in the source")

    for item in errors:
        print(f"error: {item}", file=sys.stderr)
    if (not errors):
        print(f"{len(mirror.packages)} packages, {count} variants: ok.")
    return (1 if errors else 0)

def main() -> int:
    parser = ArgumentParser(prog="wcrsource", description="Build and publish the WinConveyoR package source.")
    commands = parser.add_subparsers(dest="command", required=True)

    lock = commands.add_parser("lock", help="download the upstream files and write their SHA-256 in the recipes")
    lock.add_argument("packages", nargs="*")
    lock.add_argument("--force", action="store_true", help="also replace the hashes already there")
    lock.set_defaults(run=command_lock)

    build = commands.add_parser("build", help="build the packages into a mirror directory")
    build.add_argument("mirror")
    build.add_argument("packages", nargs="*", help="only these packages and their dependencies")
    build.add_argument("--platform", choices=PLATFORMS)
    build.add_argument("--missing-from", metavar="SOURCE", help="only what this source (directory or URL) lacks")
    build.set_defaults(run=command_build)

    select = commands.add_parser("select", help="print the names of the recipes changed since a git reference")
    select.add_argument("since")
    select.add_argument("--part", default="1/1", help="one part of them, like 2/4")
    select.set_defaults(run=command_select)

    publish = commands.add_parser("publish", help="add the new packages of a built directory to a live mirror")
    publish.add_argument("built")
    publish.add_argument("mirror")
    publish.set_defaults(run=command_publish)

    verify = commands.add_parser("verify", help="check a mirror directory")
    verify.add_argument("mirror")
    verify.set_defaults(run=command_verify)

    args = parser.parse_args()
    try:
        return (args.run(args))
    except (SourceError, CalledProcessError, ValueError, OSError) as e:
        print(f"wcrsource: {e}", file=sys.stderr)
        return (1)

if (__name__ == "__main__"):
    sys.exit(main())
