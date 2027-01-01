# WinConveyoR user guide

WinConveyoR installs, updates and removes software from the command line, in the
way `apt` or `pacman` do. The command is `wcr`.

New here? Read [Installation](installation.md), then the
[Quick start](quick-start.md). It takes about ten minutes.

## Use WinConveyoR

| Page | What you will find |
|------|--------------------|
| [Installation](installation.md) | Install, update and remove WinConveyoR on Windows, Linux and macOS |
| [Quick start](quick-start.md) | Install your first package, step by step |
| [Everyday tasks](everyday-tasks.md) | Search, install, update, check and remove packages |
| [Versions and system integration](versions-and-integration.md) | Keep several versions, and see what packages change in your system |
| [Install options and procedures](install-options.md) | Choose where files go, who owns them, or replace the whole install procedure |
| [Configuration](configuration.md) | Sources, access keys, cache, file locations, environment variables |
| [Command reference](command-reference.md) | Every command, option, output format and exit code |
| [Graphical interface](graphical-interface.md) | The desktop application, page by page |
| [Community hub and accounts](community-hub.md) | Create an account, share a package |
| [Background service](background-service.md) | Automatic updates, integrity checks and watched folders with `wcr-daemon` |
| [Troubleshooting](troubleshooting.md) | Error messages, known limits, frequent questions |

## Provide packages

| Page | What you will find |
|------|--------------------|
| [Create a package](create-a-package.md) | From a folder of files to a package ready to publish |
| [Host a mirror](host-a-mirror.md) | Run a package server, protect it, manage its packages |

## Words used in this guide

- **Package**: an archive that contains files and the procedure to install them.
- **Source** (or **mirror**): a server that `wcr` downloads packages from.
- **Variant**: one build of a package, for a given version, processor architecture
  and system.
- **Procedure**: the list of steps that installs or removes a package.
- **Prefix**: the folder in which packages are installed.

## Going further

To work on WinConveyoR itself, read the [developer guide](../dev/README.md).

These documents describe the internals. You do not need them to use `wcr`.

- [Package configuration format](../config_documentation.md) (French)
- [`.WIZARD` file format](../wizard_file_format.md) (French)
- [WCR network protocol](../protocol_rfc.md) (French)
- [Cryptography](../cryptographic_documentation.md) (French)
- [Privacy policy](../privacy_policy.md)
