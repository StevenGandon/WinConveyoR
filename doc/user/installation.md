# Installation

- [Before you start](#before-you-start)
- [Windows](#windows)
- [Linux](#linux)
- [macOS](#macos)
- [Portable archives](#portable-archives)
- [Build from source](#build-from-source)
- [Check the installation](#check-the-installation)

## Before you start

| System | Requirement |
|--------|-------------|
| Windows | Windows 10 or 11, 64-bit |
| Linux | x86-64 with glibc 2.39 or later (Ubuntu 24.04 or later) |
| macOS | Apple Silicon (arm64) |

Downloads are on the
[Releases page](https://github.com/StevenGandon/WinConveyoR/releases). Development
builds are tagged `vX.Y.Z-dev` and marked as pre-releases, so choose the tag
yourself: the "latest" link may not lead to them. In this page, replace `<version>`
with the version you chose, without the leading `v` (for example `1.0.4-dev`).

The installers offer the same components on every system:

| Component | Programs | Who needs it |
|-----------|----------|--------------|
| CLI | `wcr` | Everyone. Always installed. |
| Server | `wcrmirror`, `wcrmgr`, `wcrpackager`, `wcrgenkey`, `wcrgencert` | You want to host or create packages |
| Developer tools | `header_gen` and the C headers | You write software that uses `libwconr` |
| Daemon | `wcr-daemon` | You want automatic checks in the background |

The [graphical interface](graphical-interface.md#install-it) is a separate file of the same
release, `WinConveyoR-GUI-...`. It works alone or next to the command line client.

## Windows

1. Download `WinConveyoR-<version>-windows-amd64-setup.exe`.
2. Run it and accept the licence.
3. Choose **Full**, **Minimal** (only `wcr`) or **Custom**.
4. Keep **Add WinConveyoR to the PATH environment variable** selected, so that `wcr`
   works in any terminal.
5. Open a **new** terminal and run `wcr help`.

By default the installation is for your account only and needs no administrator
rights. The setup program lets you choose to install for all users instead.

### Install without any window

```bat
WinConveyoR-<version>-windows-amd64-setup.exe /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /CURRENTUSER /COMPONENTS=core,server /TASKS=addtopath
```

| Option | Effect |
|--------|--------|
| `/DIR="C:\path"` | Installation folder |
| `/COMPONENTS=` | Any of `core`, `server`, `devtools`, `daemon`, separated by commas |
| `/TASKS=` | `addtopath` (PATH), `devenv` (sets `WINCONVEYOR_HOME`, needs `devtools`) |
| `/CURRENTUSER` or `/ALLUSERS` | For you only, or for everyone (administrator) |

### Remove

Use **Settings > Apps > Installed apps > WinConveyoR > Uninstall**. The packages you
installed with `wcr` stay in place, so uninstall them first if you no longer want them.

## Linux

Download the `.run` file, then start it:

```bash
sh WinConveyoR-<version>-linux-amd64.run
```

The installer shows the licence and asks which components you want. It installs in
`~/.local`, or in `/usr/local` if you run it with `sudo`.

| Option | Effect |
|--------|--------|
| `--accept-license` | Accept the licence. Required when there is no terminal to answer in. |
| `--components cli,server,devtools,daemon` | Choose the components. `all` selects everything. |
| `--prefix DIR` | Install somewhere else |
| `--no-modify-path` | Do not change your `PATH` |
| `--uninstall` | Remove WinConveyoR |
| `--help` | Show all the options |

For an installation with no question at all:

```bash
sh WinConveyoR-<version>-linux-amd64.run --accept-license --components cli,daemon
```

If the installer had to change your `PATH`, log out and back in, or run
`. ~/.profile`.

### Update

Run the installer of the new version with the same `--prefix` and list the components
you want again. It replaces the program and keeps your configuration and your packages.

### Remove

```bash
~/.local/lib/winconveyor/uninstall.sh          # installed for you
sudo /usr/local/lib/winconveyor/uninstall.sh   # installed with sudo
```

The packages you installed, your settings in `~/.config/wcr` and the cache in `~/.cache/wcr` are kept.

> **Do not delete `~/.cache/wcr` while packages are still installed.** It contains the
> list of installed packages and what `wcr` needs to uninstall them.

## macOS

1. Download `WinConveyoR-<version>-macos-arm64.pkg`.
2. Open it and choose the components.
3. Open a new Terminal window and run `wcr help`.

If the package is not signed, macOS refuses to open it the first time. Go to
**System Settings > Privacy & Security** and choose **Open Anyway**.

The program is in `/usr/local/winconveyor`, with links in `/usr/local/bin`. To remove it:

```bash
sudo /usr/local/winconveyor/uninstall.sh
```

## Portable archives

`WinConveyoR-windows-amd64.zip`, `WinConveyoR-linux-amd64.zip` and
`WinConveyoR-macos-arm64.zip` need no installation. Extract the archive and run `wcr`
from its `bin` folder. Add this folder to your `PATH` to use `wcr` everywhere.

```bash
unzip WinConveyoR-linux-amd64.zip -d WinConveyoR
chmod +x WinConveyoR/bin/*
./WinConveyoR/bin/wcr help
```

To check a download on Linux, put `SHA256SUMS.txt` in the same folder and run:

```bash
sha256sum -c --ignore-missing SHA256SUMS.txt
```

On Windows, compare the result of this command with the line in `SHA256SUMS.txt`:

```powershell
Get-FileHash .\WinConveyoR-windows-amd64.zip -Algorithm SHA256
```

## Build from source

### Linux

```bash
sudo apt install git cmake gcc g++ make libssl-dev zlib1g-dev python3 python3-venv
git clone https://github.com/StevenGandon/WinConveyoR.git
cd WinConveyoR
python3 -m venv .venv
. .venv/bin/activate
pip install pyinstaller ./lib/wrappers/python -r cli/requirements.txt

bash scripts/lib/build_linux.sh
bash scripts/cli/build_linux.sh
./dist/linux-amd64/bin/wcr --version
```

The first build downloads curl, cJSON and libxml2, so it needs an Internet connection.
Two other parts are optional:

```bash
pip install -r hosting/mirror-server/requirements.txt
bash scripts/server/build_linux.sh     # wcrmirror, wcrmgr, wcrpackager, wcrgenkey, wcrgencert

pip install -r daemon/requirements.txt
bash scripts/daemon/build_linux.sh     # wcr-daemon
```

All the programs go to `dist/linux-amd64/bin`. Run the scripts with `bash`, not `sh`,
and from the root of the repository.

### Windows

You need [MSYS2](https://www.msys2.org/) in `C:\msys64` with the MinGW-w64 toolchain and
OpenSSL, as well as CMake and Python 3.12, all in your `PATH`. From the root of the
repository:

```bat
pip install pyinstaller .\lib\wrappers\python -r cli\requirements.txt
scripts\lib\build_windows.bat
scripts\cli\build_windows.bat
```

The result is in `dist\windows-amd64`.

### macOS

Use the same steps as on Linux with the `build_macos.sh` scripts.

## Check the installation

The number depends on the version you installed.

```console
$ wcr --version
wcr 1.0.0
```

If the terminal answers "command not found", see
[Troubleshooting](troubleshooting.md#wcr-is-not-found).

Next step: [Quick start](quick-start.md).
