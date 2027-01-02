#!/usr/bin/python3

import sys
from os.path import getsize, isdir
from sys import argv, exit

from src import *

USAGE = """Usage: {0} <assets directory> <config.yaml>
       {0} --wizard <config.yaml> <output.WIZARD>

The first form builds a package: <name>_<architecture>_<machine>_<version>.tar.gz and
its infos_* file are written to ./temp, ready for the add_pkg command of wcrmgr.
The second form only compiles the procedure, to override the one of a package:
wcr install <package> --procedure=<output.WIZARD>
"""
HELP_OPTIONS = ("-h", "--help", "-?")
WIZARD_OPTION = "--wizard"

STYLE = Style.detect(sys.stdout)

def _show(messages):
    for message in messages:
        print(STYLE.error(f"{message}") if isinstance(message, ConfigError) else STYLE.warning(f"{message}"))

def build_package(assets_path: str, config_path: str) -> int:
    if (not isdir(assets_path)):
        print(STYLE.error(f"{assets_path}: not a directory."))
        return (1)

    config, messages = read_config(config_path)
    _show(messages)
    if (config is None):
        return (1)

    with ProgressLine("Packing", STYLE) as progress:
        archive, infos = config.to_package_builder(assets_path).generate_package(progress)
    print(STYLE.ok(f"{archive} ({human_size(getsize(archive))})"))
    print(STYLE.ok(infos))
    return (0)

def compile_wizard(config_path: str, output_path: str) -> int:
    _show(compile_procedure(config_path, output_path))
    print(STYLE.ok(output_path))
    return (0)

def main() -> int:
    if (len(argv) > 1 and argv[1] in HELP_OPTIONS):
        print(USAGE.format(argv[0]))
        return (0)

    try:
        if (len(argv) == 4 and argv[1] == WIZARD_OPTION):
            return (compile_wizard(argv[2], argv[3]))
        if (len(argv) == 3 and argv[1] != WIZARD_OPTION):
            return (build_package(argv[1], argv[2]))
    except Exception as e:
        print(STYLE.error(f"failed: {e}"))
        return (1)

    print(USAGE.format(argv[0]))
    return (1)

if (__name__ == "__main__"):
    exit(main())
