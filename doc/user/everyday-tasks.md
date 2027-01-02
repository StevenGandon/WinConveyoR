# Everyday tasks

| I want to | Command |
|-----------|---------|
| Refresh the list of available packages | `wcr update` |
| Find a package | `wcr search <text>` |
| See the versions of a package | `wcr info <package>` |
| Install a package | `wcr install <package>` |
| See what is installed | `wcr list` |
| See what can be upgraded | `wcr outdated` |
| Install the newer versions | `wcr upgrade` |
| Check a downloaded package | `wcr check <package>` |
| Remove a package | `wcr uninstall <package>` |
| Remove a package and its data | `wcr purge <package>` |
| Remove the dependencies that are no longer needed | `wcr autoremove` |
| Free the space of the downloaded archives | `wcr clean` |

## Refresh the list of packages

```bash
wcr update
```

This downloads the list of packages from your sources. It does not change the packages you
have installed. Run it before you search, install or upgrade.
`wcr check` tells you whether your copy of the lists is still current.

`wcr` keeps a copy of the list, so `wcr search` and `wcr list` also work without a network
connection.

## Find a package

```bash
wcr search          # everything
wcr search gcc      # names that contain "gcc"
wcr info gcc        # versions, architectures and systems
wcr info gcc:1.0.0  # description, size and checksums of one version
```

`wcr info` asks your sources, so it needs a connection.

## Install a package

```bash
wcr install gcc
```

The packages that `gcc` depends on are installed at the same time. You can name several packages:
`wcr install ripgrep fzf jq`.

Some packages ask questions, for example where to put the files. Press **Enter** to keep
the value between brackets. With `-y`, `wcr` uses the default values and asks nothing:

```bash
wcr install -y gcc
```

To set the answers in advance, or to choose another folder, see
[Install options and procedures](install-options.md).

### Choose a version, an architecture or a system

Write the package as `name:version@architecture#system`. Each part after the name is
optional.

| You write | You get |
|-----------|---------|
| `gcc` | The most recent version made for your computer |
| `gcc:1.0.0` | Version 1.0.0 |
| `gcc@x64` | A build for x64 processors |
| `"gcc:1.0.0@x64#windows"` | Exactly this build |

Keep the quotes when you use `#`: many shells treat what follows as a comment. The possible
values are those that `wcr info gcc` displays.

`wcr` never chooses a build for another system. If there is none for yours, it says so:

```text
no build of 'gcc' for linux/x64 (see 'wcr info gcc', force one with gcc#<machine>)
```

You can also [keep several versions](versions-and-integration.md#several-versions-at-the-same-time)
of the same package.

### Where the files go

| Files | Linux and macOS | Windows |
|-------|-----------------|---------|
| Base folder (prefix) | `~/.local` | `%LOCALAPPDATA%\Programs` |
| Programs | `bin` in the prefix | `bin` in the prefix |
| Libraries | `lib` in the prefix | `lib` in the prefix |
| Headers | `include` in the prefix | `include` in the prefix |
| Manual pages | `share/man` in the prefix | `share\man` in the prefix |

This is a convention: each package decides what it installs. `wcr` works in your account and
needs no administrator rights as long as you keep these folders.

## See what is installed

```console
$ wcr list
NAME     VERSION
libgmp   1.0.0    (dependency)
libmpfr  1.0.0    (dependency)
gcc      1.0.0

3 packages installed.
```

Packages installed only because another one needs them are marked `(dependency)`.

## Update your packages

```bash
wcr update          # refresh the list first
wcr outdated        # what is newer in the sources
wcr upgrade         # everything
wcr upgrade gcc     # only gcc
```

The last line tells you what happened:

```text
1 upgraded, 2 up to date.
```

An upgrade replaces the old version. It keeps the folder and the answers you gave when you
installed the package. If the new version cannot be installed, the old one is put back.

## Check a package

```console
$ wcr check gcc
✓ gcc:1.0.0  OK
    Expected  6c790f6f...
    Actual    6c790f6f...
```

`wcr` compares the SHA-256 checksum of the archive in your cache with the one that the
source announces. A different checksum means that the archive is damaged or was modified:
uninstall the package and install it again.

This check covers the downloaded archive, not the installed files. `NOT IN CACHE` means that the
archive was deleted, which is harmless.

## Remove a package

```bash
wcr uninstall gcc
```

If several versions are installed, name the one to remove: `wcr uninstall gcc:1.0.0`.

`wcr purge gcc` also deletes the data that the program keeps, if the package says what they are.

The packages that came as dependencies stay, and `wcr` tells you when nothing needs them any more:

```bash
wcr autoremove
```

`wcr clean` deletes the archives kept after the installations. The installed packages do not
need them.

## Use `wcr` in a script

Add `--json` to the commands that show information. When the output does not go to a terminal,
most of them print JSON without it, and `wcr` asks no question:

```bash
wcr list --json | python3 -m json.tool
wcr install -y gcc || echo "installation failed"
```

`wcr` returns `0` for a success and `1` for a failure. The formats are in the
[Command reference](command-reference.md#json-output).
