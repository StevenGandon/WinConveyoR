#!/usr/bin/python3

import sys
from os.path import isfile
from string import hexdigits
from sys import exit

from src import *
from src.arghandler import *
from src.cli.commands import *
from src.cli.middlewares import *

USAGE = """Usage: wcrmgr <host> [--port=<port>] [--key=<public key>] [--secure]

Manages the packages of a wcrmirror server, once connected type help for the commands.

  --port     port of the server (default: 1674)
  --key      public key file of an encrypted server
  --secure   also encrypt the answers of the server"""

def main():
    style = Style.detect(sys.stdout)
    argsettings = ArgumentParserSettings(2, 2)

    argsettings.define_argument(str, "program")
    argsettings.define_argument(str, "host")

    argsettings.define_parameter("--port", int)
    argsettings.define_parameter("--key", str)

    argsettings.define_option("--secure")

    argsettings.define_option("-h", is_help=True)
    argsettings.define_option("--help", is_help=True)
    argsettings.define_option("-?", is_help=True)

    argsettings.validate()


    try:
        argparser = ArgumentParser(sys.argv, argsettings)
    except ArgumentHandlerException as e:
        sys.stderr.write(f"{sys.argv[0]}: {e}\n")
        return (1)

    if ("-h" in argparser.options or "--help" in argparser.options or "-?" in argparser.options):
        print(USAGE)
        return (0)

    if ("--key" in argparser.parameters):
        Message.PUBLIC_KEY = PublicSecurityKey.from_file(argparser.parameters["--key"].value)
    else:
        print(style.warning("warning: no client side encryption, use --key to provide a server public key."))

    if ("--secure" in argparser.options):
        private_key = PrivateSecurityKey.generate()
    else:
        print(style.warning("warning: no server message encryption, use --secure to enable it."))
        private_key = None

    if (not is_terminal(sys.stdin)):
        print(style.error("wcrmgr needs a terminal."))
        return (1)

    try:
        nc = NetworkCLI(
            argparser.arguments[1].value,
            1674 if "--port" not in argparser.parameters else argparser.parameters["--port"].value,
        )
    except ConnectionError as e:
        print(style.error(f"failed to connect to server. ({e})"))
        return 1

    nc.add_command(CLICommand(
        "connect",
        connect_command,
        [
            CLICommandArg("password", CLICommandArg.ARG_MANDATORY)
        ],
        "Open a session as administrator"
    ))

    nc.add_command(CLICommand(
        "user",
        user_command,
        [
            CLICommandArg("password", CLICommandArg.ARG_MANDATORY)
        ],
        "Open a read only session (access key)"
    ))

    nc.add_command(
        CLICommand(
            "get_hash",
            gh_command,
            [
                CLICommandArg(
                    "session_id",
                    CLICommandArg.ARG_MANDATORY,
                    argument_parser=int,
                    argument_checker=lambda x: x.isnumeric(),
                )
            ],
            "Checksum of the package list",
        ),
        True,
    )

    nc.add_command(
        CLICommand(
            "get_listing",
            gl_command,
            [
                CLICommandArg(
                    "session_id",
                    CLICommandArg.ARG_MANDATORY,
                    argument_parser=int,
                    argument_checker=lambda x: x.isnumeric(),
                )
            ],
            "Packages with their latest version",
        ),
        True,
    )

    nc.add_command(
        CLICommand(
            "get_pkg_listing",
            gpkl_command,
            [
                CLICommandArg(
                    "session_id",
                    CLICommandArg.ARG_MANDATORY,
                    argument_parser=int,
                    argument_checker=lambda x: x.isnumeric(),
                ),
                CLICommandArg("package_name", CLICommandArg.ARG_MANDATORY),
            ],
            "Builds of a package, each with its hash",
        ),
        True,
    )

    nc.add_command(
        CLICommand(
            "get_pkg_metadata",
            gpkm_command,
            [
                CLICommandArg(
                    "session_id",
                    CLICommandArg.ARG_MANDATORY,
                    argument_parser=int,
                    argument_checker=lambda x: x.isnumeric(),
                ),
                CLICommandArg("package_name", CLICommandArg.ARG_MANDATORY),
                CLICommandArg("location_hash", CLICommandArg.ARG_MANDATORY),
            ],
            "Details of a build",
        ),
        True,
    )

    nc.add_command(
        CLICommand(
            "disconnect",
            disconnect_command,
            [
                CLICommandArg(
                    "session_id",
                    CLICommandArg.ARG_MANDATORY,
                    argument_parser=int,
                    argument_checker=lambda x: x.isnumeric(),
                )
            ],
            "Close the session",
        ),
        True,
    )

    nc.add_command(CLICommand(
        "list_sessions",
        list_sessions_command,
        [],
        "Sessions opened here"
    ))

    nc.add_command(
        CLICommand(
            "switch_session",
            switch_session_command,
            [
                CLICommandArg(
                    "session_id",
                    CLICommandArg.ARG_OPTIONAL,
                    argument_parser=lambda x: int(x, 16),
                    argument_checker=lambda x: all(c in hexdigits for c in x),
                )
            ],
            "Use another session, or none",
        )
    )

    nc.add_command(
        CLICommand(
            "list_packages",
            list_packages_command,
            [
                CLICommandArg(
                    "session_id",
                    CLICommandArg.ARG_MANDATORY,
                    argument_parser=int,
                    argument_checker=lambda x: x.isnumeric(),
                )
            ],
            "Names of the packages",
        ),
        True,
    )

    nc.add_command(
        CLICommand(
            "write",
            write_command,
            [
                CLICommandArg(
                    "session_id",
                    CLICommandArg.ARG_MANDATORY,
                    argument_parser=int,
                    argument_checker=lambda x: x.isnumeric(),
                )
            ],
            "Save the changes on the server",
        ),
        True,
    )

    nc.add_command(
        CLICommand(
            "new_pkg",
            new_pkg_command,
            [
                CLICommandArg(
                    "session_id",
                    CLICommandArg.ARG_MANDATORY,
                    argument_parser=int,
                    argument_checker=lambda x: x.isnumeric(),
                ),
                CLICommandArg("package_name", CLICommandArg.ARG_MANDATORY),
            ],
            "Declare a new package",
        ),
        True,
    )

    nc.add_command(
        CLICommand(
            "add_pkg",
            add_pkg_command,
            [
                CLICommandArg(
                    "session_id",
                    CLICommandArg.ARG_MANDATORY,
                    argument_parser=int,
                    argument_checker=lambda x: x.isnumeric(),
                ),
                CLICommandArg(
                    "package_data", CLICommandArg.ARG_MANDATORY, argument_checker=lambda x: isfile(x), type_name="file"
                ),
                CLICommandArg(
                    "package_archive",
                    CLICommandArg.ARG_MANDATORY,
                    argument_checker=lambda x: isfile(x),
                    type_name="file",
                ),
            ],
            "Send a build made by wcrpackager",
        ),
        True,
    )

    nc.add_command(
        CLICommand(
            "purge_pkg",
            purge_pkg_command,
            [
                CLICommandArg(
                    "session_id",
                    CLICommandArg.ARG_MANDATORY,
                    argument_parser=int,
                    argument_checker=lambda x: x.isnumeric(),
                ),
                CLICommandArg("package_name", CLICommandArg.ARG_MANDATORY),
            ],
            "Remove a package and all its builds",
        ),
        True,
    )

    nc.add_command(
        CLICommand(
            "remove_pkg",
            remove_pkg_command,
            [
                CLICommandArg(
                    "session_id",
                    CLICommandArg.ARG_MANDATORY,
                    argument_parser=int,
                    argument_checker=lambda x: x.isnumeric(),
                ),
                CLICommandArg("package_name", CLICommandArg.ARG_MANDATORY),
                CLICommandArg("package_hash", CLICommandArg.ARG_MANDATORY),
            ],
            "Remove one build",
        ),
        True,
    )

    nc.add_command(CLICommand(
        "quit",
        quit_command,
        [],
        "Leave"
    ))

    nc.add_command(
        CLICommand(
            "undo",
            undo_command,
            [
                CLICommandArg(
                    "session_id",
                    CLICommandArg.ARG_MANDATORY,
                    argument_parser=int,
                    argument_checker=lambda x: x.isnumeric(),
                )
            ],
            "Cancel the last change",
        ),
        True,
    )

    nc.add_command(
        CLICommand(
            "redo",
            redo_command,
            [
                CLICommandArg(
                    "session_id",
                    CLICommandArg.ARG_MANDATORY,
                    argument_parser=int,
                    argument_checker=lambda x: x.isnumeric(),
                )
            ],
            "Apply it again",
        ),
        True,
    )

    nc.add_command(
        CLICommand(
            "list_backups",
            list_backups_command,
            [
                CLICommandArg(
                    "session_id",
                    CLICommandArg.ARG_MANDATORY,
                    argument_parser=int,
                    argument_checker=lambda x: x.isnumeric(),
                )
            ],
            "States saved by write",
        ),
        True,
    )

    nc.add_command(
        CLICommand(
            "restore_backup",
            restore_backup_command,
            [
                CLICommandArg(
                    "session_id",
                    CLICommandArg.ARG_MANDATORY,
                    argument_parser=int,
                    argument_checker=lambda x: x.isnumeric(),
                ),
                CLICommandArg("backup_name", CLICommandArg.ARG_MANDATORY),
            ],
            "Go back to one of them",
        ),
        True,
    )

    try:
        nc.run(private_key)
    except Exception as e:
        print(style.error(f"{e}"))
        return (1)
    nc.close()
    return (0)

if (__name__ == "__main__"):
    exit(main())
