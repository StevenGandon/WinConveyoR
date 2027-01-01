# Troubleshooting

- [Installation](#installation)
- [Sources](#sources)
- [Packages](#packages)
- [Display](#display)
- [Known limits](#known-limits)
- [Frequent questions](#frequent-questions)
- [Report a problem](#report-a-problem)

## Installation

### `wcr` is not found

Open a **new** terminal: the installers change the `PATH` for new sessions only. If it is not
enough, check that this folder is in your `PATH`:

| System | Folder |
|--------|--------|
| Windows | `bin` in the installation folder |
| Linux, installed for you | `~/.local/bin` |
| Linux with `sudo`, macOS | `/usr/local/bin` |

On Linux, add it for your account like this:

```bash
echo 'export PATH="$HOME/.local/bin:$PATH"' >> ~/.profile
. ~/.profile
```

### An installed program is not found

`wcr` puts programs in the `bin` folder of the prefix, which is not always in the `PATH`:
`~/.local/bin` on Linux and macOS, `%LOCALAPPDATA%\Programs\bin` on Windows. Add it as above.

### `GLIBC_2.xx not found`

Your Linux distribution is too old. WinConveyoR needs glibc 2.39 or later. Use a more recent
distribution, or [build from source](installation.md#build-from-source).

### `non-interactive installs require --accept-license`

The Linux installer runs without a terminal. Add `--accept-license` and
`--components`.

## Sources

### A source fails during `wcr update`

`wcr` cannot reach this source. The line shows its address and the reason (in a file or a
script: `sync failed for <address>`).

- If the last line says `Package lists updated`, another source answered: nothing to do.
- If you never wrote a configuration file, `wcr` uses the public source `https://91.134.65.7`.
  Check your connection, or [add another source](configuration.md#sources).
- If the address is the one you were given, check it, check your connection and the port.
- For a protected source, check the access key and the path of the public key.

### `No packages found`

Run `wcr update` first. If the message stays, no source has a package with this name.

## Packages

### `not found in any source`

| Line below | What to do |
|------------|------------|
| `package '...' not found` | The name does not exist. Check it with `wcr search`. |
| `no build of '...' for ...` | The package exists, but not for your computer. `wcr info <package>` shows the systems. |
| Nothing about the package | The version does not exist. `wcr info <package>` shows the versions. |

### `failed from all sources`

The package was found but could not be installed. Read the lines below this one (in a file or a
script, they come before):

| Message | What to do |
|---------|------------|
| `invalid user '...' for option ...` | Give a user that exists on this computer |
| `install procedure failed` | A step failed, often because a folder is not writable. Choose another `--prefix`. |

Add `--verbose` to see every step.

### `several versions of '...' are installed`

Add the version: `wcr uninstall <package>:<version>`.

### `already belongs to another installed package`

This is a warning, not a failure. See
[When two packages want the same thing](versions-and-integration.md#when-two-packages-want-the-same-thing).

### A new variable or command is not visible

Open a new terminal. On Linux, log out and back in if that is not enough.

### `cannot verify`

`wcr check` needs a source that knows the package, and the name must be right. Check your
connection and run `wcr update`.

### `MISMATCH`

The archive in your cache is not the one that the source announces. Uninstall the package, run
`wcr update` and install it again. If the message comes back, tell the person who manages the
source.

### `wcr uninstall` leaves files

Each package lists the files it removes. Files created later by the program, such as its
settings, stay. Delete them by hand.

## Display

### Strange characters or colours

Try `wcr --ascii --no-color <command>`. `--no-ansi` also removes the progress bar. To never have
colours, set the environment variable `NO_COLOR` to `1`.

## Known limits

These limits exist in the current version.

- Services are not supported on macOS.
- A package that installs a service on Windows needs an administrator terminal.
- `wcr check` verifies the downloaded archive, not the installed files.
- The dependencies of a package stay when you remove it.
- There is no public source and no public community hub yet.

## Frequent questions

**Does `wcr` need administrator rights?**
No, as long as you install in the default folders.

**Can I use `wcr` offline?**
Yes for `search`, `list`, `integrations` and `uninstall`. The commands `update`, `info`, `install`,
`upgrade`, `outdated` and `check` need a connection to a source.

**Does WinConveyoR send information about me?**
There is no telemetry. `wcr` contacts only your sources, and the community hub when you use
`register` or `login`. See the [Privacy policy](../privacy_policy.md).

**How do I free disk space?**
Delete the archives in the cache, but not the rest:
[what you can delete](configuration.md#files-used-by-wcr).

**How do I move my packages to another computer?**
Copy your configuration file, run `wcr update`, then install the packages shown by `wcr list`
on the first computer.

**How do I start again from zero?**
Uninstall all your packages first, then delete `~/.config/wcr` and `~/.cache/wcr`.

## Report a problem

Open an [issue](https://github.com/StevenGandon/WinConveyoR/issues) with your system, the
result of `wcr --version`, the exact command and its
complete output. Remove access keys and passwords first.
