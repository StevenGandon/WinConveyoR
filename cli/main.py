#!/usr/bin/env python3
import os
import sys
from sys import exit
from traceback import format_exc

from libwconr import *
from src import *
from src.packaging import get_resource, is_frozen

WIZARD_ASSETS = "assets/wizard"
ASSETS_ENV = "WCR_ASSETS_PATH"
# from sources: where scripts/lib puts the library, or the folder in WCR_LIB
LIBRARY_DIRS = ("dist/linux-amd64/lib", "dist/macos-arm64/lib", "dist/windows-amd64/lib", "lib/libwconr/build")

def main() -> int:
    if (not is_frozen()):
        for directory in (os.environ["WCR_LIB"],) if "WCR_LIB" in os.environ else LIBRARY_DIRS:
            add_dll_registry_path(get_resource(directory))

    # the lib defaults to the repository assets (build machine path): in the
    # executable, point it to the bundled copy (wizard VM instruction sets)
    if (is_frozen()):
        os.environ.setdefault(ASSETS_ENV, get_resource(WIZARD_ASSETS))
        restore_library_path()

    status = 0

    try:
        init()
    except OSError as e:
        sys.stderr.write(f"{sys.argv[0]}: {e}\n")
        return (1)

    try:
        cli: CLI = CLI()
    except ArgumentHandlerException as e:
        sys.stderr.write(f"wcr: {e}\n")
        return (1)

    try:
        status = cli.run()
    except KeyboardInterrupt:
        cli.say_interrupted()
        status = EXIT_INTERRUPTED
    except Exception:
        sys.stderr.write(f"{sys.argv[0]}: Unhandled exception: {format_exc()}\n")
        status = 1
    cli.close()
    return (status)

if (__name__ == "__main__"):
    exit(main())
