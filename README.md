# WinConveyoR

WinConveyoR is an advanced package manager for Windows, designed to modernise the software ecosystem and offer an experience similar to Linux managers (apt, pacman, dnf, etc.).

The project aims to fill the gap for a comprehensive, powerful and extensible tool that enables:

- Consistent dependency management,
- The creation, compilation and distribution of packages,
- Strong integration with Windows internal mechanisms,
- Extension via a public API, a low-level library and a community marketplace.

This project is being developed as part of the Technical track of the Epitech Innovative Project and is designed to be highly configurable, secure, modular and scalable for both users and third-party developers.

![The WinConveyoR graphical interface](doc/user/images/gui-discover.png)

**Want to use it now?** Follow the [Quick start](doc/user/quick-start.md), or open the
[complete user guide](doc/user/README.md).

**Want to change it or build on it?** Read the [developer guide](doc/dev/README.md).


## Badges

[![GPLv3 License](https://img.shields.io/badge/License-GPL%20v3-yellow.svg)](https://github.com/StevenGandon/WinConveyoR/blob/main/LICENSE/)
![Commits](https://img.shields.io/github/commit-activity/t/StevenGandon/WinConveyoR)
![Issues](https://img.shields.io/github/issues/StevenGandon/WinConveyoR)


## Table of Contents

- [Features](#features)
- [What WinConveyoR does not do](#what-winconveyor-does-not-do)
- [Requirements](#requirements)
- [Installation](#installation)
- [Usage](#usage)
- [Documentation](#documentation)
- [API](#api)
- [Configuration](#configuration)
- [Contributing](#contributing)
- [Support](#support)
- [License](#license)
- [Privacy Policy](#privacy-policy)
- [Authors](#authors)


## Features

- No Telemetry
- Cross Platform
- GUI Interface
- Community HUB
- Several versions of a package at the same time
- System integration: environment variables, `PATH`, shortcuts, services, Windows registry
- Offline Mode (`search` and `list`)
- Auto Update (with the optional background service)


## What WinConveyoR does not do

- It does not install packages from winget, Chocolatey, apt or any other manager. It uses its
  own package format and its own sources.
- It does not provide a public package source yet. You use a source that you were given, or
  [host your own](doc/user/host-a-mirror.md).
- It does not compile packages when it installs them: packages contain ready-to-use files.
- It does not check what a package does. The checksums prove that an archive was not altered,
  not that it is safe. Use sources that you trust.

The [known limits](doc/user/troubleshooting.md#known-limits) give the details.


## Requirements

#### To run
- **Linux:** x86-64, Ubuntu 24.04+ or any distribution with **glibc ≥ 2.39**.
  *Known issue:* the server tools (`wcrmirror`, `wcrmgr`, …) shipped up to
  v1.0.4-dev were built against glibc 2.42 and fail on older systems; `wcr` itself
  is not affected.
- **Windows:** Windows 10 / 11, x64.
- **macOS:** Apple Silicon (arm64).

#### To build from source
- CMake, Make, GCC
- OpenSSL and zlib development headers
- Python 3.12 and PyInstaller
- Internet access during the first build: CMake downloads **curl 8.24.0**
  (curl.se), **cJSON 1.7.18** (GitHub) and **libxml2 2.14.5** (gitlab.gnome.org)
- Node.js 22 or later (GUI only)


## Installation

Releases are published on the
[Releases page](https://github.com/StevenGandon/WinConveyoR/releases). Current
builds are tagged `vX.Y.Z-dev` and marked as pre-releases, so pick the tag you want
there (`/releases/latest/` does not point to them). The examples below use
`v1.0.4-dev`.

Each release contains:

| File | Content |
|------|---------|
| `WinConveyoR-<version>-linux-amd64.run` | Linux installer (recommended) |
| `WinConveyoR-<version>-windows-amd64-setup.exe` | Windows installer (recommended) |
| `WinConveyoR-<version>-macos-arm64.pkg` | macOS installer |
| `WinConveyoR-GUI-windows-amd64-setup.exe`, `WinConveyoR-GUI-linux-amd64.AppImage`, `WinConveyoR-GUI-macos-arm64.dmg` | [Graphical interface](doc/user/graphical-interface.md#install-it), with its own `wcr` |
| `WinConveyoR-linux-amd64.zip`, `WinConveyoR-windows-amd64.zip`, `WinConveyoR-macos-arm64.zip` | Portable archives: `bin/` (wcr + server/dev tools), `lib/` (libwconr + bundled libraries), `include/` |
| `SHA256SUMS.txt` | Checksums |

### Linux

**Installer (recommended):**

```bash
VERSION=1.0.4-dev
curl -LO "https://github.com/StevenGandon/WinConveyoR/releases/download/v$VERSION/WinConveyoR-$VERSION-linux-amd64.run"
sh "WinConveyoR-$VERSION-linux-amd64.run" --accept-license
```

It installs to `/usr/local` when run as root, `~/.local` otherwise. Useful options:
`--prefix DIR`, `--components cli,server,devtools,daemon` (or `all`), `--no-modify-path`,
`--uninstall`. Run with `--help` for details.

**Portable archive:**

```bash
VERSION=1.0.4-dev
curl -LO "https://github.com/StevenGandon/WinConveyoR/releases/download/v$VERSION/WinConveyoR-linux-amd64.zip"
unzip WinConveyoR-linux-amd64.zip -d WinConveyoR
mkdir -p ~/.local/bin && cp WinConveyoR/bin/* ~/.local/bin/   # make sure ~/.local/bin is in your PATH
wcr --help
```

`wcr` is self-contained; `lib/` and `include/` are only needed to build against
libwconr. To verify a download: `sha256sum -c --ignore-missing SHA256SUMS.txt`.

**From source:**

```bash
sudo apt install git cmake gcc g++ make libssl-dev zlib1g-dev python3 python3-venv
git clone https://github.com/StevenGandon/WinConveyoR.git
cd WinConveyoR
python3 -m venv .venv && . .venv/bin/activate
pip install pyinstaller ./lib/wrappers/python -r cli/requirements.txt
bash scripts/lib/build_linux.sh    # -> dist/linux-amd64/lib/libwconr.so
bash scripts/cli/build_linux.sh    # -> dist/linux-amd64/bin/wcr
./dist/linux-amd64/bin/wcr --help
```

Run the scripts with `bash`, not `sh`. Optional: `scripts/server/build_linux.sh`
(mirror tools, after `pip install -r hosting/mirror-server/requirements.txt`),
`scripts/daemon/build_linux.sh` and `scripts/devtools/build_linux.sh`. All outputs go to
`dist/linux-amd64/`.

### Windows

**Installer (recommended):** download
`WinConveyoR-<version>-windows-amd64-setup.exe` from the
[Releases page](https://github.com/StevenGandon/WinConveyoR/releases) and run it.

**Portable archive:** download `WinConveyoR-windows-amd64.zip`, extract it, and
run `bin\wcr.exe --help` (add `bin\` to your `PATH` to use `wcr` anywhere).

**From source:** requires [MSYS2](https://www.msys2.org/) installed in
`C:\msys64` with the MinGW-w64 toolchain and OpenSSL, CMake, Python 3.12 and
PyInstaller, all in your `PATH`. Then, from the repository root:

```bat
pip install pyinstaller .\lib\wrappers\python -r cli\requirements.txt
scripts\lib\build_windows.bat
scripts\cli\build_windows.bat
```

Outputs go to `dist\windows-amd64\`.

### macOS

Download the `.pkg` installer or `WinConveyoR-macos-arm64.zip` from the
[Releases page](https://github.com/StevenGandon/WinConveyoR/releases).


## Usage

```text
wcr <command> [package] [options]
```

| Command | Description |
|---------|-------------|
| `update` (`-u`) | Sync package lists from the configured sources |
| `search [text]` | List or search the available packages |
| `info <name>[:version]` | Show package variants, or the details of one version |
| `options <name>` | Show the install options of a package |
| `install <name>` (`-i`) | Install a package |
| `uninstall <name>` | Uninstall a package |
| `purge <name>` | Uninstall a package and delete its data |
| `list` | List installed packages |
| `outdated` | List the packages that have a newer version |
| `upgrade [name]` | Upgrade all packages, or a specific one |
| `check [name]` | Check the package lists, or a downloaded package |
| `integrations [name]` | Show what packages registered in the system |
| `source [add\|remove] [address]` | Show, add or remove sources |
| `register` / `login` | Create an account / log in |
| `help` (`-h`) | Show help |

Options for `install`: `-y` (default values, no questions), `--prefix DIR`,
`--set NAME=value,...` and `--procedure FILE`. See
[Install options](doc/user/install-options.md) and the
[command reference](doc/user/command-reference.md).

Display options: `--no-color`, `--no-ansi`, `--ascii`, `-ts/--terminal-support`,
`-chst/--charset`. `--json` prints JSON, which is also the
default for most commands when the output is not a terminal.

### First `wcr update`

`wcr` downloads packages from **sources** (mirrors). Without configuration it uses
the public one, `https://91.134.65.7`:

```console
$ wcr update
✓ https://91.134.65.7
✓ Package lists updated.
$ wcr install ripgrep
```

To try your own mirror, start one with the example packages shipped in the repository:

```bash
git clone https://github.com/StevenGandon/WinConveyoR.git
cd WinConveyoR/hosting/mirror-server
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
cp -r ../mirror-example /tmp/wcr-mirror
WCR_DIR=/tmp/wcr-mirror python3 wcrmirror.py      # listens on port 1674
```

Then, in another terminal:

```console
$ wcr source add localhost:1674
$ wcr update
✓ https://91.134.65.7
✓ localhost:1674
✓ Package lists updated.
```
The update succeeds as long as one source answers.

```console
$ wcr search gcc
NAME  VERSION
gcc   1.0.0

1 package available.
```

To use another mirror, add it: `wcr source add https://packages.example.org`.


## Documentation

| I want to | Read |
|-----------|------|
| Install WinConveyoR | [Installation](doc/user/installation.md) |
| Install my first package | [Quick start](doc/user/quick-start.md) |
| Use `wcr` every day | [Everyday tasks](doc/user/everyday-tasks.md) and [Command reference](doc/user/command-reference.md) |
| Add a source | [Configuration](doc/user/configuration.md) |
| Use the desktop application | [Graphical interface](doc/user/graphical-interface.md) |
| Run checks and updates in the background | [Background service](doc/user/background-service.md) |
| Create a package | [Create a package](doc/user/create-a-package.md) |
| Run a package server | [Host a mirror](doc/user/host-a-mirror.md) |
| Understand what a package changes | [Versions and system integration](doc/user/versions-and-integration.md) |
| Solve a problem | [Troubleshooting](doc/user/troubleshooting.md) |
| Work on WinConveyoR, or use its library | [Developer guide](doc/dev/README.md) |


## API

The API manages the accounts and the packages of the
[community hub](doc/user/community-hub.md). To start it with its database (Docker needed):

```bash
cd api
docker compose up
```

It listens on <http://localhost:8010>, and <http://localhost:8010/docs> describes every
request and lets you try them. Set your own `SECRET_KEY` before any real use.

| Request | Effect | Sign-in |
|---------|--------|---------|
| `POST /api/v1/auth/register` | Create an account | No |
| `POST /api/v1/auth/login` | Get an access token | No |
| `GET /api/v1/users/me` | Your account | Yes |
| `GET /api/v1/users/{id}` | An account | No |
| `PUT`, `DELETE /api/v1/users/{id}` | Change or delete your account | Yes |
| `GET /api/v1/packages?q=text` | List or search the packages | No |
| `POST /api/v1/packages` | Share a package (`archive` and `config` files) | Yes |
| `GET /api/v1/packages/{id}` | Details of a package | No |
| `GET /api/v1/packages/{id}/download` | Download a package | No |
| `DELETE /api/v1/packages/{id}` | Delete your package | Yes |
| `GET /api/v1/packages/{id}/source/` | The package as a source, for `wcr install --source` | No |

For the requests that need a sign-in, send the token in the
`Authorization: Bearer <token>` header:

```bash
curl -X POST http://localhost:8010/api/v1/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email": "ann@example.com", "password": "your-password"}'
```

More in the [hub API guide](doc/dev/hub-api.md).


## Configuration

The client reads its configuration from **`~/.config/wcr/config`**
(`%USERPROFILE%\.config\wcr\config` on Windows). If the file
does not exist, `wcr` uses the public source; the file is written
after the first `wcr update` in which at least one source succeeds.

`wcr source` manages this file for you.

Format — one `key=value` per line, one `source=` line per mirror:

```ini
cache_path=/home/<user>/.cache/wcr
source=http https://91.134.65.7
source=wcr localhost:1674
```

| Key | Meaning |
|-----|---------|
| `cache_path` | Where downloaded packages are cached |
| `source=<protocol> <address>` | A mirror. `<protocol>` is `http` (URL) or `wcr` (`host:port`). |
| `access_key=<key>` | *(optional)* Access key for the source on the line above, if the mirror requires one |
| `server_pubkey=<path>` | *(optional)* Path to the mirror's public RSA key, for the source on the line above |


## Contributing

Contributions are always welcome! See [`CONTRIBUTING.md`](CONTRIBUTING.md) for
ways to get started.


## Support

If you encounter an issue or have a question, open an issue on
[GitHub Issues](https://github.com/StevenGandon/WinConveyoR/issues) — bug reports,
feature requests and questions are all welcome.

## License

[GPL v3](https://github.com/StevenGandon/WinConveyoR/blob/main/LICENSE)

## Privacy Policy

See our complete [Privacy Policy](doc/privacy_policy.md) for full details on data collection and your rights.


## Authors

- [@Steven GANDON](https://www.github.com/StevenGandon)
- [@Thomas VIDAL SAVELLI](https://www.github.com/thomasvsl)


## Acknowledgements

Thank you to everyone who reports a problem, tests a build, writes documentation or sends
code. The complete list is on the
[contributors page](https://github.com/StevenGandon/WinConveyoR/graphs/contributors).

WinConveyoR relies on [curl](https://curl.se), [cJSON](https://github.com/DaveGamble/cJSON),
[libxml2](https://gitlab.gnome.org/GNOME/libxml2) and OpenSSL. Their licences are in
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
