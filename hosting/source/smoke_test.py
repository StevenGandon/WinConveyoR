#!/usr/bin/env python3
"""Installs, runs and uninstalls packages with the real client.

    smoke_test.py <wcr command> [package...]

The client must already reach a source that holds the packages (wcr update is run first).
"""
import sys
from os import environ, pathsep
from os import name as os_name
from pathlib import Path
from shlex import split
from subprocess import DEVNULL, PIPE, STDOUT, TimeoutExpired, run
from tempfile import TemporaryDirectory

from wcrsource import load_recipes

PLATFORM = "windows" if os_name == "nt" else "linux"
TIMEOUT = 300

class Failure(Exception):
    pass

def execute(command: list, cwd: str = None, env: dict = None) -> str:
    try:
        result = run(
            command, stdout=PIPE, stderr=STDOUT, stdin=DEVNULL, timeout=TIMEOUT, cwd=cwd, env=env, text=True,
            errors="replace"
        )
    except (OSError, TimeoutExpired) as e:
        raise Failure(f"{' '.join(map(str, command))}: {e}") from e
    if (result.returncode != 0):
        raise Failure(f"{' '.join(map(str, command))}: exit code {result.returncode}\n{result.stdout.strip()}")
    return (result.stdout)

def executable(prefix: Path, command: str):
    for extension in (("", ) if PLATFORM == "linux" else (".exe", ".cmd")):
        path = prefix / "bin" / f"{command}{extension}"
        if (path.is_file()):
            return (path)
    raise Failure(f"'{command}' was not installed in {prefix / 'bin'}")

def run_commands(recipe, prefix: Path):
    # a package finds its dependencies like the user does, not the Java of this machine
    env = {name: value for name, value in environ.items() if name != "JAVA_HOME"}
    env["PATH"] = f"{prefix / 'bin'}{pathsep}{environ['PATH']}"
    tests = recipe.data.get("test", {})

    for command in recipe.commands(PLATFORM, ""):
        path, arguments = executable(prefix, command), tests.get(command, ["--version"])
        output = execute([path, *arguments], cwd=prefix.parent, env=env) if arguments is not None else "installed"
        print(f"  {command}: {(output.strip().splitlines() or ['ok'])[0]}", flush=True)

def check(client: list, recipe, recipes: dict):
    expected = [recipes[item] for item in recipe.depends]
    if (recipe.layout != "meta"):
        expected.append(recipe)
    if (not all(any(platform in (PLATFORM, "any") for _, platform, _ in item.variants()) for item in expected)):
        print(f"  not for {PLATFORM}", flush=True)
        return

    # the older versions too: they are in the source like the newest, which has no version here
    older = [version for version, platform, _ in recipe.variants() if platform == PLATFORM][1:]
    for target, items in ((recipe.name, expected), *((f"{recipe.name}:{version}", [recipe]) for version in older)):
        if (older):
            print(f"  {target}", flush=True)
        check_install(client, target, items)

def check_install(client: list, target: str, items: list):
    with TemporaryDirectory(prefix="wcrsmoke-", ignore_cleanup_errors=True) as folder:
        prefix = Path(folder, "prefix")
        prefix.mkdir()
        execute([*client, "install", target, f"--prefix={prefix}", "--yes"])
        try:
            for item in items:
                run_commands(item, prefix)
        finally:
            # after a failure too: the next package would find its dependency installed, but in this folder
            for name in dict.fromkeys((target.split(":")[0], *(x.name for x in items))):
                execute([*client, "uninstall", name])
        left = [str(p.relative_to(prefix)) for p in prefix.rglob("*") if not p.is_dir()]
        if (left):
            raise Failure(f"files left after the uninstall: {', '.join(left[:10])}")

def main() -> int:
    if (len(sys.argv) < 2):
        print(__doc__, file=sys.stderr)
        return (2)

    client = split(sys.argv[1], posix=PLATFORM != "windows")
    recipes = {recipe.name: recipe for recipe in load_recipes()}
    failures = 0

    environ["PYTHONUTF8"] = "1"
    print(execute([*client, "update"]).strip(), flush=True)
    for name in (sys.argv[2:] or recipes):
        print(name, flush=True)
        try:
            check(client, recipes[name], recipes)
        except Failure as e:
            print(f"error: {name}: {e}", file=sys.stderr, flush=True)
            failures += 1

    print(f"{failures} failure(s).")
    return (1 if failures else 0)

if (__name__ == "__main__"):
    sys.exit(main())
