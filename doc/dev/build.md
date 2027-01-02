# Build

Run every command from the root of the repository.

- [What you need](#what-you-need)
- [Library and programs](#library-and-programs)
- [Run without packaging](#run-without-packaging)
- [Other parts](#other-parts)
- [Windows and macOS](#windows-and-macos)
- [Problems](#problems)

## What you need

On Ubuntu 24.04 or later:

```bash
sudo apt install git cmake gcc g++ make libssl-dev zlib1g-dev python3 python3-venv
python3 -m venv .venv && . .venv/bin/activate
pip install pyinstaller ./lib/wrappers/python -r cli/requirements.txt \
    -r hosting/mirror-server/requirements.txt
```

The code uses C23, so GCC 13 or later. Python must be 3.12 or later.

## Library and programs

```bash
bash scripts/lib/build_linux.sh          # first: the others include it
bash scripts/cli/build_linux.sh          # wcr
bash scripts/daemon/build_linux.sh       # wcr-daemon
bash scripts/server/build_linux.sh       # wcrmirror, wcrmgr, wcrpackager, wcrgenkey, wcrgencert
bash scripts/devtools/build_linux.sh     # header_gen
```

The first build of the library downloads curl, cJSON and libxml2. The versions are in
`lib/libwconr/CMakeLists.txt`.

The result is in `dist/linux-amd64`:

| Folder | Content |
|--------|---------|
| `bin` | The programs, each in a single file |
| `lib` | `libwconr.so` and the libraries it needs |
| `include` | Headers |

`scripts/build_program.py` makes the programs with PyInstaller. To add a program, add a line to
its `GROUPS` table.

| Script | Result |
|--------|--------|
| `scripts/lib/build_linux.sh` | Normal build |
| `scripts/lib/build_linux-debug.sh` | Debug symbols and sanitizers (address, undefined behaviour), in `dist/linux-amd64-debug` |
| `scripts/lib/build_linux-test.sh` | Builds and runs the [unit tests](testing.md) |

## Run without packaging

Faster while you work. Only the library must be built:

```bash
python cli/main.py list
python daemon/main.py --once
```

After a change in `lib/wrappers/python`, install it again, or use `pip install -e` once.

To keep your own packages and settings out of your tests, use another home folder. The client
keeps everything there:

```bash
export HOME=$(mktemp -d)
```

A source to test with:

```bash
cp -r hosting/mirror-example /tmp/mirror
WCR_DIR=/tmp/mirror python hosting/mirror-server/wcrmirror.py     # localhost:1674
```

## Other parts

| Part | Guide |
|------|-------|
| Graphical interface | [Graphical interface](gui.md) |
| Hub API | [Hub API](hub-api.md#run-it) |
| Servers with Docker | [hosting/README.md](../../hosting/README.md) (French) |
| Official packages | [hosting/source/README.md](../../hosting/source/README.md) (French) |

## Windows and macOS

| | Windows | macOS |
|---|---------|-------|
| Tools | [MSYS2](https://www.msys2.org/) in `C:\msys64` with MinGW-w64 and OpenSSL, CMake, Python 3.12 | Xcode command line tools, CMake, OpenSSL, Python 3.12 |
| Scripts | `scripts\lib\build_windows.bat`... | `scripts/lib/build_macos.sh`... |
| Result | `dist\windows-amd64` | `dist/macos-arm64` |

The exact steps of a clean machine are in `.github/workflows/build.yaml`.

## Problems

| Message | Solution |
|---------|----------|
| `libwconr not found in ...: run the build script of scripts/lib first.` | Build the library before the programs |
| `Could NOT find OpenSSL` | Install `libssl-dev` |
| A warning stops the build of the library | Warnings are errors (`-Werror`). Fix the cause. |
| CMake keeps an old setting | Delete the `build` folder |
