#!/usr/bin/env python3
"""Uses an installed WinConveyoR the way a person does, on the system it was installed on:

    python installer/check_programs.py <folder of the programs>

Starts every program it finds, then installs, runs and removes a package of hosting/mirror-example
in a home folder of its own."""
import json
import sys
from contextlib import contextmanager
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from os import environ
from pathlib import Path
from subprocess import PIPE, STDOUT, run
from tempfile import TemporaryDirectory
from threading import Thread

ROOT = Path(__file__).resolve().parents[1]
MIRROR = ROOT / "hosting" / "mirror-example"
WINDOWS = sys.platform == "win32"
SUFFIX = ".exe" if WINDOWS else ""
TIMEOUT = 120
# arguments that only show something, and a text they show
PROGRAMS = {
    "wcr": (["--version"], "wcr"),
    "wcr-daemon": (["--version"], "wcr-daemon"),
    "wcrmirror": (["--help"], "Usage"),
    "wcrmgr": (["--help"], "Usage"),
    "wcrpackager": (["--help"], "Usage"),
    "wcrgenkey": (["one", "argument", "too", "many"], "too many"),
    "wcrgencert": (["--help"], "usage"),
    "header_gen": ([str(ROOT / "lib" / "libwconr" / "include" / "libwconr.h"), "python"], "register_function")
}
PACKAGE = "wizard_demo"

class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *_):
        pass

@contextmanager
def source():
    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(QuietHandler, directory=str(MIRROR)))
    Thread(target=server.serve_forever, daemon=True).start()
    yield (f"http://127.0.0.1:{server.server_port}")
    server.shutdown()

def home_of(folder: Path) -> tuple:
    """(environment, folder where the packages go): nothing of the person is read or changed"""
    env = dict(environ)
    local = folder / "AppData" / "Local"

    if (WINDOWS):
        local.mkdir(parents=True)
        env.update(USERPROFILE=str(folder), LOCALAPPDATA=str(local), APPDATA=str(folder / "AppData" / "Roaming"))
        return (env, local / "Programs")
    env.pop("XDG_CONFIG_HOME", None)
    env["HOME"] = str(folder)
    return (env, folder / ".local")

def call(program: Path, *arguments, env: dict = None, folder: Path = None) -> str:
    result = run([str(program), *arguments], stdout=PIPE, stderr=STDOUT, env=env, cwd=folder, timeout=TIMEOUT)
    output = result.stdout.decode(errors="replace")

    if (env and result.returncode != 0):
        raise SystemExit(f"{program.name} {' '.join(arguments)}: status {result.returncode}\n{output}")
    return (output)

def main() -> int:
    if (len(sys.argv) != 2):
        print(__doc__, file=sys.stderr)
        return (2)

    folder = Path(sys.argv[1]).resolve()
    with TemporaryDirectory(ignore_cleanup_errors=True) as temporary:
        home = Path(temporary)
        for name, (arguments, expected) in PROGRAMS.items():
            program = folder / f"{name}{SUFFIX}"
            if (not program.exists()):
                print(f"{name}: not installed")
                continue
            output = call(program, *arguments, folder=home)
            if (expected not in output):
                raise SystemExit(f"{name} does not work:\n{output}")
            print(f"{name}: starts")

        wcr = folder / f"wcr{SUFFIX}"
        if (not wcr.exists()):
            raise SystemExit(f"wcr is not in {folder}")
        env, prefix = home_of(home)
        header = prefix / "include" / "wizard_demo.h"
        with source() as address:
            for src in json.loads(call(wcr, "source", "--json", env=env)):
                call(wcr, "source", "remove", src["url"], env=env)
            call(wcr, "source", "add", address, env=env)
            call(wcr, "update", env=env)
            call(wcr, "install", PACKAGE, "--yes", env=env)
        if (not header.is_file()):
            raise SystemExit(f"{header} is not installed")
        call(wcr, "uninstall", PACKAGE, env=env)
        if (header.exists()):
            raise SystemExit(f"{header} is still there")
    print(f"wcr: installs and removes {PACKAGE}")
    return (0)

if (__name__ == "__main__"):
    sys.exit(main())
